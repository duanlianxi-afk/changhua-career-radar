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
    def test_no_special_education(self):
        self.assertIn('特教助理',EXCLUDED)

if __name__=='__main__': unittest.main()
