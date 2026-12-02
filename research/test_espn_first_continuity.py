import unittest
from research import espn_first_continuity as s
TEXT="""NATIONAL BASKETBALL ASSOCIATION OFFICIAL SCORER'S REPORTFINAL BOX
Monday, November 30, 2026 Barclays Center
VISITOR: Oklahoma City Thunder (11-10)
POS MIN FG FGA 3P 3PA FT FTA OR DR TOT A PF ST TOBS +/- PTS
240:00 45 92 12 35 7 8 18 30 48 19 17 11 12 4 8 109
48.9% 34.3% 87.5% TM REB: 4 TOT TO: 13 (14 PTS) TM FGA: 0
HOME: BROOKLYN NETS (5-15)
POS MIN FG FGA 3P 3PA FT FTA OR DR TOT A PF ST TOBS +/- PTS
240:00 36 80 18 48 11 15 11 26 37 25 16 7 18 5 -8 101
45% 37.5% 73.3% TM REB: 7 TOT TO: 18 (22 PTS) TM FGA: 0
SCORE BY PERIOD 1 2 3 4 FINAL
"""
class PDFTests(unittest.TestCase):
    def parse(self,t=TEXT,day="2026-11-30",scores=None):
        return s.parse_pdf(t,day,"OKC","BKN",{"OKC":"Oklahoma City Thunder","BKN":"Brooklyn Nets"},scores or {"OKC":109,"BKN":101})
    def test_full_fields_and_total_turnovers(self):
        fields,tov=self.parse()
        self.assertEqual(fields["OKC"]["turnovers"],13)
        self.assertEqual(tov["OKC"],{"player":12,"team":1,"total":13})
        self.assertEqual(fields["BKN"]["field_goal_attempts"],80)
        self.assertEqual(len(fields["BKN"]),8)
    def test_reject_date(self):
        with self.assertRaisesRegex(ValueError,"date"):self.parse(day="2026-12-01")
    def test_reject_identity(self):
        with self.assertRaisesRegex(ValueError,"identity"):self.parse(TEXT.replace("BROOKLYN NETS","Boston Celtics"))
    def test_reject_score(self):
        with self.assertRaisesRegex(ValueError,"score"):self.parse(scores={"OKC":110,"BKN":101})
    def test_reject_missing_total(self):
        with self.assertRaisesRegex(ValueError,"totals"):self.parse(TEXT.replace("TOT TO: 13","UNKNOWN: 13"))
    def test_reject_inconsistent_turnovers(self):
        with self.assertRaisesRegex(ValueError,"negative team"):self.parse(TEXT.replace("TOT TO: 13","TOT TO: 11"))
    def test_reject_duplicate_row(self):
        with self.assertRaisesRegex(ValueError,"ambiguous"):self.parse(TEXT.replace("240:00 45","240:00 45 92 12 35 7 8 18 30 48 19 17 11 12 4 8 109\n240:00 45"))
    def test_reject_bad_shooting(self):
        with self.assertRaises(ValueError):self.parse(TEXT.replace("240:00 45 92","240:00 46 92"))
    def test_ot_total_not_normalized(self):
        fields,tov=self.parse(TEXT.replace("240:00","265:00"))
        self.assertEqual(fields["OKC"]["field_goal_attempts"],92)
if __name__=="__main__":unittest.main()
