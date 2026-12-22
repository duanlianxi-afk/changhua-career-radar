#!/usr/bin/env python3
"""Daily job-feed refresh for the PUBLIC site only. Standard-library Python 3.11+.

Scope intentionally conservative. Official DGPA Open Data may not cover municipal
contract staff, community colleges, schools or private jobs. Never fabricate job
URLs or claim a vacancy has been individually verified from an automated feed.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CURATED = ROOT / 'curated_jobs.json'
OUTPUT = ROOT / 'jobs.json'
STATUS = ROOT / 'sync_status.json'
# Govt open data dataset: https://data.gov.tw/dataset/7229
FEED_URLS = [
    'https://www.dgpa.gov.tw/op/want/wantjob_today.xml',
    'https://web3.dgpa.gov.tw/WANT03FRONT/AP/WANTF00003.aspx?GETJOB=Y',
]
TZ = timezone(timedelta(hours=8))
# Open Data schema does not guarantee a per-listing URL. Do not invent one.
OFFICIAL_SEARCH = 'https://web3.dgpa.gov.tw/want03front/AP/WANTF00001.aspx'
EXCLUDED = ('特教助理', '特殊教育學生助理', '特殊教育助理')
# PUBLIC feed policy: only explicit non-civil-service contract / project positions.
# A location/date match alone never establishes civil-service eligibility.
# Unknown titles (e.g. 科員, 辦事員, 幹事, 職務代理人 alone) are omitted
# pending human review, rather than published as usable vacancies.
NON_CIVIL_TITLE = re.compile(
    r'約[\s\u3000]*(?:聘|僱|雇|用)|聘僱人員|聘用人員|'
    r'契約(?:進用|人員|僱用|雇用|聘用)|'
    r'臨時(?:人員|約聘|約僱|約用|聘用|僱用|雇用|工)|'
    r'(?:計畫|專案)(?:助理|約用|約聘|約僱|約雇)|'
    r'短期(?:約聘|約僱|約用|聘用|僱用|雇用)'
)
# Do NOT exclude boilerplate such as 公務人員任用法第28條；many non-civil
# servants are subject to it as well. Only reject explicit qualification demands.
FORMAL_REQUIRED = re.compile(
    r'(?<![不無])(?:需|須|應|限|具備|具有|具)[^。；\n]{0,24}'
    r'(?:公務人員(?:考試及格|任用資格)|現職公務人員|銓敘(?:審定|任用)|'
    r'(?:高|普)考(?:試)?及格|薦任(?:資格|職等)|委任(?:資格|職等))'
)

def eligible_non_civil_title(title, rec=None):
    """Require positive evidence of contract status; unknowns do not publish."""
    if not NON_CIVIL_TITLE.search(title or ''):
        return False
    if rec:
        qualifications = ' '.join(filter(None, (
            text_field(rec, ALIASES['requirements']),
            text_field(rec, ['任用資格', '職缺資格', 'QUALIFICATION', 'QUALIFICATIONS'])
        )))
        if FORMAL_REQUIRED.search(qualifications):
            return False
    return True
AREA = ('彰化縣', '彰化市', '彰化鄉', '彰化縣政府', '伸港鄉', '二水鄉', '二林鎮', '溪湖鎮', '員林市', '鹿港鎮', '和美鎮', '花壇鄉', '芬園鄉', '福興鄉', '秀水鄉', '埔鹽鄉', '埔心鄉', '大村鄉', '田中鎮', '社頭鄉', '永靖鄉', '田尾鄉', '埤頭鄉', '竹塘鄉', '芳苑鄉', '大城鄉', '北斗鎮', '線西鄉', '溪州鄉', '烏日區')
ALIASES = {
  'title': ['職稱','徵才職稱','職務名稱','職缺名稱','JOB_NAME','JOB_TITLE','TITLE','NAME'],
  'employer': ['徵才機關','機關名稱','用人機關','機關','ORG_NAME','AGENCY','AGENCY_NAME'],
  'location': ['工作地點','工作地址','工作區域','工作縣市','LOCATION','WORK_LOCATION','WORK_ADDRESS','WORK_PLACE','WORKPLACE','AREA'],
  'deadline': ['DATE_TO','有效期間','有效起迄日期','有效起迄日','徵才有效期間','公告期間','報名期間','報名期限','報名截止時間','報名截止日期','截止日期','截止日','報名截止日','應徵截止日','應徵截止日期','受理截止日','有效期限','有效迄日','截止時間','期限','END_DATE','ENDDATE','JOB_END','JOB_DATE','DATES','VALID_PERIOD','VALIDUNTIL','APPLYENDDATE'],
  'requirements': ['資格條件','資格','應徵資格','REQUIREMENTS','JOB_QUALIFICATION'],
  'duties': ['工作項目','工作內容','職務內容','DUTIES','JOB_CONTENT'],
  'url': ['VIEW_URL','網址','職缺網址','詳細網址','公告網址','URL','LINK','JOB_URL'],
  'kind': ['人員區分','人員類別','任用類別','PERSONNEL_TYPE','CATEGORY'],
}

def key(tag):
    return tag.rsplit('}',1)[-1].replace('_','').replace(' ','').upper()

def text_field(rec, names):
    target = {key(x) for x in names}
    for k, v in rec.items():
        if key(k) in target and v: return v.strip()
    return ''

def find_deadline_period(rec):
    """Return the most credible end/validity field, not arbitrary dates in duties.

    DGPA deployments have used multiple field labels; prefer a known period or
    explicit deadline. Unknown fields do not silently become published dates.
    """
    # The official DGPA XML uses DATE_FROM/DATE_TO in compact ROC format,
    # e.g. DATE_TO=1151231. DATE_TO is validity end, not necessarily
    # the last instant an agency accepts applications.
    official_end = text_field(rec, ['DATE_TO'])
    if official_end:
        return official_end
    exact = text_field(rec, ALIASES['deadline'])
    if exact:
        return exact
    candidates=[]
    for field,value in rec.items():
        label=key(field)
        if not value:
            continue
        if any(word in label for word in ('截止','期限','有效期間','有效起迄','公告期間','報名期間','收件迄','徵才迄','應徵迄','效期','有效迄','VALIDPERIOD','VALIDUNTIL','APPLYEND','DATEEND','ENDDATE')):
            candidates.append(value.strip())
    # For split date fields, prefer dates ending an application interval.
    dated=[x for x in candidates if normalize_date(x)]
    if dated:
        return max(dated,key=normalize_date)
    return candidates[0] if candidates else ''

def normalize_date(s):
    """Convert last date in DGPA interval to ISO, including ROC compact formats.

    A missing or ambiguous date deliberately remains empty so an unverified job
    cannot be advertised as currently open.
    """
    if not s:
        return ''
    s = str(s).translate(str.maketrans('０１２３４５６７８９／－．～', '0123456789/-.~'))
    # 115/12/22, 115.12.22, 115年12月22日, 2026-12-22
    hits = re.findall(r'(?<!\d)(\d{2,4})\s*(?:[/.-]|年)\s*(\d{1,2})\s*(?:[/.-]|月)\s*(\d{1,2})\s*日?(?!\d)', s)
    # Some DGPA formats use 7-digit ROC dates like 1151222 (or YYYYMMDD).
    if not hits:
        chunks = re.findall(r'(?<!\d)(?:\d{7}|\d{8})(?!\d)', s)
        hits = [(x[:-4], x[-4:-2], x[-2:]) for x in chunks]
    parsed = []
    for y,m,d in hits:
        year=int(y)
        if year < 1911: year += 1911
        try: parsed.append(date(year,int(m),int(d)))
        except ValueError: continue
    # If interval end is month/day without a year, use the year of the last full date.
    # e.g. 115/12/22 ~ 12/31 (do not guess across new year).
    if parsed and len(parsed)==1 and re.search(r'[~至到]', s):
        shorts=re.findall(r'(?<!\d)(\d{1,2})\s*[/.-]\s*(\d{1,2})(?!\d)', s)
        if len(shorts)>1:
            month,day=map(int,shorts[-1]); start=parsed[0]
            try:
                end=date(start.year,month,day)
                if end>=start: parsed.append(end)
            except ValueError: pass
    return max(parsed).isoformat() if parsed else ''

def records_from_xml(raw: bytes):
    if len(raw)>22_000_000: raise ValueError('Feed exceeds 22 MB')
    root=ET.fromstring(raw)
    # Parse candidate record nodes by direct child/attribute fields; no assumptions about wrapper names.
    for el in root.iter():
        if len(el)<3 or len(el)>80: continue
        rec={}
        for child in el:
            if len(child): continue
            val=''.join(child.itertext()).strip()
            if val: rec[child.tag]=val
        rec.update({k:v for k,v in el.attrib.items() if v})
        if text_field(rec,ALIASES['title']) and text_field(rec,ALIASES['employer']):
            yield rec

def locate(place):
    """Only accept locations clearly in Changhua County or Wuri District."""
    place = place or ''
    if '烏日區' in place or ('烏日' in place and '臺中' in place):
        return '臺中市','烏日區'
    # Do not import arbitrary Taichung postings: only Wuri District is in scope.
    if ('臺中' in place or '台中' in place) and '彰化' not in place:
        return None
    if not any(x in place for x in AREA): return None
    for city in AREA:
        if city in ('彰化縣','彰化鄉','彰化縣政府','烏日區'): continue
        if city in place: return '彰化縣',city
    return '彰化縣','彰化縣（詳細地點待核對）'

def analyze_feed(raw, today=None):
    """Return candidates and transparent stage-by-stage diagnostics.

    Do not publish unchecked jobs. Count rejected jobs without exposing personal
    or employer-contact data in the public status file.
    """
    today = today or datetime.now(TZ).date()
    counts={'recordsRecognized':0,'locationConfirmed':0,'dateToPresent':0,'deadlineParsed':0,
            'openAtCheck':0,'excludedSpecialEd':0,'missingLocation':0,
            'missingOrInvalidDeadline':0,'expired':0,'duplicates':0,
            'provisionalUndated':0,'withConfirmedDeadline':0,
            'excludedFormalOrUnclear':0,'nonCivilServiceMatched':0}
    samples=[];fields={};jobs=[];seen=set()
    for rec in records_from_xml(raw):
        counts['recordsRecognized']+=1
        for k in rec:
            fields[k.rsplit('}',1)[-1]] = fields.get(k.rsplit('}',1)[-1],0)+1
        title=text_field(rec,ALIASES['title'])
        employer=text_field(rec,ALIASES['employer'])
        where=text_field(rec, ['工作地點','工作縣市','工作區域','LOCATION','WORK_LOCATION','WORK_PLACE','WORKPLACE','AREA'])
        address=text_field(rec,['工作地址','WORK_ADDRESS'])
        period=find_deadline_period(rec)
        # Test location *and* address; first can be code or generic county.
        p1=locate(address)
        p2=locate(where)
        result=p1 or p2
        if len(samples)<3:
            # Only public district/date evidence, no phone, email, or full address.
            samples.append({'locationText':where[:55], 'addressHasChanghua':('彰化' in address),
               'addressHasWuri':('烏日' in address), 'deadlineText':period[:65],
               'deadlineParsed':normalize_date(period)})
        if not result:
            counts['missingLocation']+=1
            continue
        counts['locationConfirmed']+=1
        # Employment type must be verified BEFORE any job is advertised.
        # Official open data contains many regular civil-servant vacancies.
        if not eligible_non_civil_title(title, rec):
            counts['excludedFormalOrUnclear']+=1
            continue
        counts['nonCivilServiceMatched']+=1
        if text_field(rec,['DATE_TO']):
            counts['dateToPresent']+=1
        until=normalize_date(period)
        if not until:
            counts['missingOrInvalidDeadline']+=1
            # The DGPA 'today' XML is a current-validity listing, but without
            # an end date we may NOT assert a job is accepting applications.
            # Show a clearly provisional entry for follow-up checking only.
            counts['provisionalUndated']+=1
        else:
            counts['deadlineParsed']+=1
            if until<today.isoformat():
                counts['expired']+=1
                continue
            counts['openAtCheck']+=1
            counts['withConfirmedDeadline']+=1
        if any(w in title for w in EXCLUDED):
            counts['excludedSpecialEd']+=1
            continue
        url=text_field(rec,ALIASES['url']);p=urlparse(url)
        direct=(p.scheme=='https' and bool(p.netloc) and
                not p.netloc.lower().endswith(('example.com','google.com')))
        if not direct: url=OFFICIAL_SEARCH
        ident='dgpa-'+hashlib.sha256((employer+'|'+title+'|'+where+'|'+address).encode()).hexdigest()[:18]
        if ident in seen:
            counts['duplicates']+=1
            continue
        seen.add(ident)
        region,city=result
        job={
          'id':ident,'title':title[:130], 'employer':employer[:130],
          'city':city,'region':region,'sector':'公部門','category':'事求人／公部門',
          'salary':'依官方公告', 'published':'', 'deadline':until,
          'url':url, 'source':'行政院人事行政總處事求人開放資料',
          'lastSeen':today.isoformat(),
          'status':('待核實：未取得公告有效迄日' if not until else '官方公告有效期內：實際收件截止時間及資格待核對'),
          'verification':('官方當日資料收錄，但公告有效迄日未核實；請至事求人查詢；非單筆公告連結'
                          if not until else ('公告有效迄日已解析，實際收件截止時間及資格待核實' if direct
                          else '公告有效迄日已解析；非單筆公告連結，實際收件截止時間及資格請至事求人核實')),
          'summary':(('請到事求人以機關與職稱搜尋原始公告。' if not direct else '')+text_field(rec,ALIASES['duties']))[:400],
          'requirements':text_field(rec,ALIASES['requirements'])[:1200],
          'schedule':'以原公告為準','contract':'以原公告為準',
        }
        jobs.append(job)
    return jobs,counts,samples,sorted(fields,key=fields.get,reverse=True)[:22]

def parse_feed(raw):
    return analyze_feed(raw)[0]

def load_curated():
    obj=json.loads(CURATED.read_text(encoding='utf-8'))
    assert isinstance(obj.get('jobs'),list)
    jobs=[]; ids=set()
    for j in obj['jobs']:
        assert j.get('id') and j.get('title') and j.get('url')
        if any(w in j['title'] for w in EXCLUDED): continue
        if j['id'] in ids: raise ValueError('Duplicate curated ID: '+j['id'])
        ids.add(j['id']); jobs.append(j)
    return obj,jobs

def run(now=None,disable_feed=False):
    today=(now or datetime.now(TZ)).date().isoformat()
    curated,base=load_curated()
    feed_jobs=[];feed_status='官方來源暫時無法匯入';notes=[]
    diag={};field_names=[];sample_values=[]
    if disable_feed:
        feed_status='測試模式：未連接外部資料'
    else:
        for link in FEED_URLS:
            try:
                req=urllib.request.Request(link,headers={'User-Agent':'PublicJobRadar/1.0 (open government job listings)'})
                with urllib.request.urlopen(req,timeout=22) as res:
                    raw=res.read(22_000_001)
                    if len(raw)>22_000_000: raise ValueError('Data too large')
                found=list(records_from_xml(raw))
                if not found: raise ValueError('No recognizable records; format may have changed')
                feed_jobs,diag,sample_values,field_names=analyze_feed(raw, datetime.fromisoformat(today).date())
                feed_status='已取得官方開放資料' if feed_jobs else '已取得官方資料，無可安全匯入項目'
                notes.append(f'{link}: records={len(found)}, area={diag.get("locationConfirmed",0)}, dated={diag.get("deadlineParsed",0)}, matched={len(feed_jobs)}')
                break
            except Exception as e:
                notes.append(f'{link}: {type(e).__name__} {str(e)[:180]}')
    # Preserve records from prior automated runs even if the feed later fails.
    previous=[]
    if OUTPUT.exists():
        try:
            previous=json.loads(OUTPUT.read_text(encoding='utf-8')).get('jobs',[])
            if not isinstance(previous,list): previous=[]
        except (OSError,ValueError,TypeError): previous=[]
    previous_ids={j.get('id') for j in previous if isinstance(j,dict)}
    newly_added=sum(1 for j in feed_jobs if j['id'] not in previous_ids)
    ids={j['id'] for j in base}
    got_valid_feed=bool(diag.get('recordsRecognized',0))
    fresh_ids={j['id'] for j in feed_jobs}
    for j in previous:
        if not isinstance(j,dict) or not j.get('id') or j['id'] in ids:
            continue
        if j['id'].startswith('dgpa-'):
            # Remove previously auto-imported civil-service or uncertain jobs,
            # including during short feed outages. Curated listings are untouched.
            if not eligible_non_civil_title(j.get('title','')):
                continue
            if got_valid_feed:
                # An item no longer in today's official feed is no longer
                # presented as a currently available public vacancy.
                continue
            # If the official feed fails, keep only entries seen recently;
            # older ones can misleadingly appear open forever.
            last=j.get('lastSeen','')
            if not last or last < (datetime.fromisoformat(today).date()-timedelta(days=1)).isoformat():
                continue
            j={**j,'status':'官方來源無法重新確認，請核實是否仍招募',
               'verification':'官方來源本次不可用；資格、報名期限與最新狀態待確認'}
        base.append(j);ids.add(j['id'])
    for j in feed_jobs:
        if j['id'] in ids:
            continue
        base.append(j);ids.add(j['id'])
    # Curated jobs retain historical info; feed-only jobs absent from a valid
    # current feed are not advertised. No personal application data is stored.
    merged={'updatedAt':curated.get('updatedAt','2026-12-22'),'jobs':base}
    if feed_jobs:
        merged['updatedAt']=today
    OUTPUT.write_text(json.dumps(merged,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    STATUS.write_text(json.dumps({'lastChecked':today,'feedStatus':feed_status,'newImported':newly_added, 'feedMatched':len(feed_jobs), 'provisionalUndated':diag.get('provisionalUndated',0), 'totalJobs':len(base), 'diagnostics':diag, 'sampleFormats':sample_values, 'seenFieldNames':field_names, 'note':'\n'.join(notes)[:1100] or '未查核外部來源'},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(feed_status, 'jobs:',len(base),'imported:',newly_added,'diagnostics:',diag)

if __name__=='__main__':
    run(disable_feed='--offline' in sys.argv)
