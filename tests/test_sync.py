import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from sync import normalize_date, records_from_xml, parse_feed, locate, EXCLUDED

class SyncTest(unittest.TestCase):
    def test_roc_deadline(self):
        self.assertEqual(normalize_date('115/12/18 至 115/12/31'),'2026-12-31')
    def test_location(self):
        self.assertEqual(locate('臺中市烏日區某處'),('臺中市','烏日區'))
        self.assertIsNone(locate('臺中市西區某處'))
    def test_record_parser(self):
        raw=b'<root><item><TITLE>Office</TITLE><AGENCY>Changhua</AGENCY><WORK_LOCATION>Changhua</WORK_LOCATION><END_DATE>2027/01/15</END_DATE><JOB_URL>https://example.org/job/one</JOB_URL></item></root>'
        self.assertEqual(len(list(records_from_xml(raw))),1)
    def test_missing_direct_url_keeps_official_candidate(self):
        xml='''<root><item><職稱>約僱行政助理</職稱><徵才機關>彰化縣某公所</徵才機關><工作地點>彰化縣伸港鄉</工作地點><有效期間>115/12/20~115/12/31</有效期間><工作項目>一般行政</工作項目></item></root>'''.encode('utf-8')
        result=parse_feed(xml)
        self.assertEqual(len(result),1)
        self.assertIn('非單筆', result[0]['verification'])
        self.assertIn('dgpa.gov.tw',result[0]['url'])
    def test_no_special_education(self):
        self.assertIn('特教助理',EXCLUDED)

if __name__=='__main__': unittest.main()
