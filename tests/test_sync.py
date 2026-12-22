import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from sync import normalize_date, analyze_feed, parse_feed, locate

class ParsingTests(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(normalize_date('115/12/22～115/12/31'), '2026-12-31')
        self.assertEqual(normalize_date('1151222～1151231'), '2026-12-31')
        self.assertEqual(normalize_date('115年12月22日 至 115年12月31日'), '2026-12-31')
        self.assertEqual(normalize_date('２０２６／１２／２４'), '2026-12-24')
        self.assertEqual(normalize_date('無截止日期'), '')

    def test_area_safety(self):
        self.assertEqual(locate('45-彰化縣'), ('彰化縣','彰化縣（詳細地點待核對）'))
        self.assertEqual(locate('臺中市烏日區'), ('臺中市','烏日區'))
        self.assertIsNone(locate('臺中市西區'))

    def test_falls_back_to_address(self):
        xml = '''<root><item>
          <職稱>一般行政約僱</職稱><徵才機關>某政府機關</徵才機關>
          <工作地點>45</工作地點><工作地址>彰化縣彰化市某處</工作地址>
          <有效期間>1151222~1151231</有效期間>
        </item></root>'''.encode('utf-8')
        jobs,diag,sample,fields=analyze_feed(xml, __import__('datetime').date(2026,12,22))
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['city'],'彰化市')
        self.assertEqual(diag['locationConfirmed'],1)
        self.assertEqual(diag['deadlineParsed'],1)
        self.assertEqual(diag['recordsRecognized'],1)
        self.assertIn('非單筆',jobs[0]['verification'])
        self.assertIn('有效期間',fields)

    def test_diagnostics_rejection_reasons(self):
        raw = '''<root>
         <item><職稱>A</職稱><徵才機關>Agency</徵才機關><工作地點>臺中市西區</工作地點><有效期間>115/12/20~115/12/29</有效期間></item>
         <item><職稱>B</職稱><徵才機關>Agency</徵才機關><工作地點>彰化縣</工作地點><有效期間>日期不明</有效期間></item>
         <item><職稱>C</職稱><徵才機關>Agency</徵才機關><工作地點>彰化縣</工作地點><有效期間>115/10/20</有效期間></item>
         </root>'''.encode()
        jobs,diag,_,_=analyze_feed(raw, __import__('datetime').date(2026,12,22))
        self.assertEqual(len(jobs),0)
        self.assertEqual(diag['recordsRecognized'],3)
        self.assertEqual(diag['missingLocation'],1)
        self.assertEqual(diag['missingOrInvalidDeadline'],1)
        self.assertEqual(diag['expired'],1)

if __name__ == '__main__': unittest.main()
