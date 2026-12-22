import sys, unittest
from pathlib import Path
from datetime import date
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from sync import normalize_date, analyze_feed, find_deadline_period

class FeedTests(unittest.TestCase):
    def test_roc_dates(self):
        self.assertEqual(normalize_date('115/12/22~115/12/31'), '2026-12-31')
        self.assertEqual(normalize_date('115年12月22日～115年12月31日'), '2026-12-31')
        self.assertEqual(normalize_date('1151222~1151231'), '2026-12-31')
        self.assertEqual(normalize_date('115/12/22 ~ 12/31'), '2026-12-31')
        self.assertEqual(normalize_date('沒有日期'), '')
    def test_alias_variation(self):
        xml=b'<root><item><title>admin</title><employer>Dept</employer><location>Changhua</location></item></root>'
        self.assertEqual(find_deadline_period({'有效起迄日期':'115/12/22 ~ 115/12/28'}),'115/12/22 ~ 115/12/28')
        self.assertEqual(find_deadline_period({'收件截止時間':'2026-12-28 17:00'}),'2026-12-28 17:00')
    def test_dated(self):
        xml='''<root><item><職稱>行政約僱</職稱><徵才機關>公所</徵才機關><工作地址>彰化縣二水鄉</工作地址><有效起迄日期>115/12/21~115/12/29</有效起迄日期></item></root>'''.encode()
        jobs,d,_,_=analyze_feed(xml,date(2026,12,22))
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['deadline'],'2026-12-29')
        self.assertEqual(d['deadlineParsed'],1)
        self.assertEqual(d['provisionalUndated'],0)
    def test_official_date_to_and_view_url(self):
        # Official DGPA example schema: DATE_TO=1091231 is ROC 2020-12-31.
        self.assertEqual(normalize_date('1091231'), '2020-12-31')
        self.assertEqual(find_deadline_period({'DATE_FROM':'1151218','DATE_TO':'1151229'}),'1151229')
        xml='''<ROOT><ROW><ORG_NAME>某彰化機關</ORG_NAME><TITLE>行政人員</TITLE><WORK_ADDRESS>彰化縣彰化市</WORK_ADDRESS><DATE_FROM>1151218</DATE_FROM><DATE_TO>1151229</DATE_TO><VIEW_URL>https://web3.dgpa.gov.tw/want03front/AP/WANTF00002.aspx</VIEW_URL></ROW></ROOT>'''.encode()
        jobs,d,_,_=analyze_feed(xml,date(2026,12,22))
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['deadline'],'2026-12-29')
        self.assertEqual(d['deadlineParsed'],1)
        self.assertEqual(d['dateToPresent'],1)
        self.assertEqual(jobs[0]['url'],'https://web3.dgpa.gov.tw/want03front/AP/WANTF00002.aspx')
        self.assertIn('收件截止時間',jobs[0]['verification'])
    def test_official_expired_date_to_removed(self):
        xml='''<ROOT><ROW><ORG_NAME>某彰化機關</ORG_NAME><TITLE>行政人員</TITLE><WORK_ADDRESS>彰化縣彰化市</WORK_ADDRESS><DATE_TO>1151220</DATE_TO></ROW></ROOT>'''.encode()
        jobs,d,_,_=analyze_feed(xml,date(2026,12,22))
        self.assertEqual(jobs,[])
        self.assertEqual(d['expired'],1)
    def test_date_from_is_not_deadline(self):
        xml='''<ROOT><ROW><ORG_NAME>某彰化機關</ORG_NAME><TITLE>行政人員</TITLE><WORK_ADDRESS>彰化縣彰化市</WORK_ADDRESS><DATE_FROM>1151218</DATE_FROM></ROW></ROOT>'''.encode()
        jobs,d,_,_=analyze_feed(xml,date(2026,12,22))
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['deadline'],'')
        self.assertEqual(d['dateToPresent'],0)
        self.assertEqual(d['provisionalUndated'],1)
    def test_current_feed_without_date_is_provisional(self):
        xml='''<root><item><職稱>行政約用</職稱><徵才機關>某機關</徵才機關><工作地址>臺中市烏日區</工作地址><任用說明>依公告</任用說明></item></root>'''.encode()
        jobs,d,_,_=analyze_feed(xml,date(2026,12,22))
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['deadline'],'')
        self.assertEqual(jobs[0]['status'],'待核實：未取得公告有效迄日')
        self.assertIn('非單筆', jobs[0]['verification'])
        self.assertEqual(d['provisionalUndated'],1)
    def test_excludes_special_ed(self):
        xml='''<root><item><職稱>特教助理員</職稱><徵才機關>某機關</徵才機關><工作地址>彰化縣彰化市</工作地址><有效期間>115/12/21~115/12/31</有效期間></item></root>'''.encode()
        jobs,d,_,_=analyze_feed(xml,date(2026,12,22))
        self.assertEqual(jobs,[])
        self.assertEqual(d['excludedSpecialEd'],1)
    def test_out_of_scope_rejected(self):
        xml='''<root><item><職稱>行政約僱</職稱><徵才機關>某機關</徵才機關><工作地址>臺中市西區</工作地址><有效期間>115/12/21~115/12/31</有效期間></item></root>'''.encode()
        jobs,d,_,_=analyze_feed(xml,date(2026,12,22))
        self.assertEqual(jobs,[])
if __name__=='__main__': unittest.main()
