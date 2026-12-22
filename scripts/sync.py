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
EXCLUDED = ('特教助理', '特殊教育學生助理', '特殊教育助理')
AREA = ('彰化縣', '彰化市', '彰化鄉', '彰化縣政府', '伸港鄉', '二水鄉', '二林鎮', '溪湖鎮', '員林市', '鹿港鎮', '和美鎮', '花壇鄉', '芬園鄉', '福興鄉', '秀水鄉', '埔鹽鄉', '埔心鄉', '大村鄉', '田中鎮', '社頭鄉', '永靖鄉', '田尾鄉', '埤頭鄉', '竹塘鄉', '芳苑鄉', '大城鄉', '北斗鎮', '線西鄉', '溪州鄉', '烏日區')
ALIASES = {
  'title': ['職稱','徵才職稱','職務名稱','職缺名稱','JOB_NAME','JOB_TITLE','TITLE','NAME'],
  'employer': ['徵才機關','機關名稱','用人機關','機關','ORG_NAME','AGENCY','AGENCY_NAME'],
  'location': ['工作地點','工作地址','工作區域','工作縣市','LOCATION','WORK_LOCATION','WORK_ADDRESS'],
  'deadline': ['有效期間','報名期限','截止日期','有效期限','END_DATE','JOB_DATE','DATES'],
  'requirements': ['資格條件','資格','應徵資格','REQUIREMENTS','JOB_QUALIFICATION'],
  'duties': ['工作項目','工作內容','職務內容','DUTIES','JOB_CONTENT'],
  'url': ['網址','職缺網址','詳細網址','公告網址','URL','LINK','JOB_URL'],
  'kind': ['人員區分','人員類別','任用類別','PERSONNEL_TYPE','CATEGORY'],
}

def key(tag):
    return tag.rsplit('}',1)[-1].replace('_','').replace(' ','').upper()

def text_field(rec, names):
    target = {key(x) for x in names}
    for k, v in rec.items():
        if key(k) in target and v: return v.strip()
    return ''

def normalize_date(s):
    # supports YYYY-MM-DD, YYYY/MM/DD, ROC YYY/MM/DD. For date ranges use last date.
    dates = re.findall(r'(\d{2,4})[/-](\d{1,2})[/-](\d{1,2})', s or '')
    if not dates: return ''
    y,m,d = dates[-1]
    year = int(y) + (1911 if int(y) < 1911 else 0)
    try: return date(year,int(m),int(d)).isoformat()
    except ValueError: return ''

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
    if '烏日' in place: return '臺中市', '烏日區'
    if not any(x in place for x in AREA) or ('臺中' in place and '烏日' not in place): return None
    for city in AREA:
        if city in ('彰化縣','彰化鄉','彰化縣政府'): continue
        if city in place: return '彰化縣',city
    return '彰化縣','彰化縣（詳細地點待核對）'

def parse_feed(raw):
    jobs=[]
    seen=set()
    for rec in records_from_xml(raw):
        title=text_field(rec,ALIASES['title'])
        employer=text_field(rec,ALIASES['employer'])
        place=text_field(rec,ALIASES['location'])
        place_result=locate(place)
        if not place_result: continue
        if any(w in title for w in EXCLUDED): continue
        until=normalize_date(text_field(rec,ALIASES['deadline']))
        if not until or until < date.today().isoformat(): continue
        url=text_field(rec,ALIASES['url'])
        p=urlparse(url)
        # Only publish entries with an exact, safe-to-click individual announcement URL.
        if p.scheme!='https' or not p.netloc: continue
        if p.netloc.lower().endswith(('example.com','google.com')): continue
        ident='dgpa-'+hashlib.sha256((employer+'|'+title+'|'+until+'|'+url).encode()).hexdigest()[:18]
        if ident in seen: continue
        seen.add(ident)
        region,city=place_result
        job={
          'id':ident,'title':title[:130], 'employer':employer[:130],
          'city':city,'region':region,'sector':'公部門','category':'事求人／公部門',
          'salary':'依官方公告', 'published':'', 'deadline':until,
          'url':url, 'source':'行政院人事行政總處事求人開放資料',
          'verification':'官方資料自動匯入，資格尚未人工核實',
          'summary':text_field(rec,ALIASES['duties'])[:400],
          'requirements':text_field(rec,ALIASES['requirements'])[:1200],
          'schedule':'以原公告為準', 'contract':'以原公告為準',
        }
        jobs.append(job)
    return jobs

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
                feed_jobs=parse_feed(raw)
                feed_status='已取得官方開放資料' if feed_jobs else '已取得官方資料，無可安全匯入項目'
                notes.append(f'{link}: records={len(found)}, imported={len(feed_jobs)}')
                break
            except Exception as e:
                notes.append(f'{link}: {type(e).__name__} {str(e)[:180]}')
    ids={j['id'] for j in base}
    for j in feed_jobs:
        if j['id'] not in ids: base.append(j);ids.add(j['id'])
    # Expired jobs are retained to preserve history and shown/hidden by the site using deadline.
    # Critically, no personal application information exists in this public repository.
    merged={'updatedAt':curated.get('updatedAt','2026-12-22'),'jobs':base}
    if feed_jobs:
        merged['updatedAt']=today
    OUTPUT.write_text(json.dumps(merged,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    STATUS.write_text(json.dumps({'lastChecked':today,'feedStatus':feed_status,'newImported':len(feed_jobs), 'totalJobs':len(base), 'note':'\n'.join(notes)[:1100] or '未查核外部來源'},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(feed_status, 'jobs:',len(base),'imported:',len(feed_jobs))

if __name__=='__main__':
    run(disable_feed='--offline' in sys.argv)
