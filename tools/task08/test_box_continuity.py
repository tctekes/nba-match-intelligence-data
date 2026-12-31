import copy
import unittest
from unittest.mock import patch

import box_continuity as c
import build_accepted_candidate as build
from test_multi_source_recovery import fixture


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.e, self.n = fixture()
        self.gid = self.e[0]["game_id"]
        self.key = ("2026-11-16", ("BOS","ORL"))
        self.ids = {self.key: self.gid}
        competitors = [dict(team=dict(abbreviation=r["team_abbreviation"], displayName=r["team_abbreviation"]),
                            homeAway=r["team_home_away"], score=r["team_score"]) for r in self.e]
        event = dict(id=self.gid, status={"type":{"completed":True}}, competitions=[dict(competitors=competitors)])
        self.docs = {self.key[0]:dict(events=[event])}
        reader = c.parser()
        self.fields, self.tov = reader.espn_release_pair(self.e,c.event_for(self.docs,self.key,self.gid))
        self.pdf = self.enterContext(patch.object(reader,"pdf_fields",return_value=(
            copy.deepcopy(self.fields),self.tov,dict(url="test",sha256="c"*64))))
        self.live = self.enterContext(patch.object(c,"summary",return_value=(
            self.fields,dict(url="test",sha256="a"*64))))
        self.csv = self.enterContext(patch.object(c.recovery,"source_csv"))

    def run_case(self, espn, nba):
        self.csv.side_effect = [(espn,"d"*64),(nba,"e"*64)]
        return c.restore({},self.ids,self.docs)

    def test_delayed_csv(self):
        groups, conflicts, info = self.run_case([], self.n)
        self.assertFalse(conflicts)
        self.assertEqual(groups[self.key][0]["turnovers"],"12")
        self.assertEqual(len(info["fallback_source_shas"]),2)
        self.assertEqual(info["nba_reports"][0]["espn_game_id"],self.gid)

    def test_release_outage(self):
        self.csv.side_effect = OSError()
        self.assertFalse(c.restore({},self.ids,self.docs)[1])
        self.pdf.assert_called_once()

    def test_conflict_quarantines_both_sides(self):
        self.fields["BOS"]["field_goal_attempts"] += 1
        self.fields["ORL"]["turnovers"] -= 1
        groups, conflicts, _ = self.run_case([], [])
        self.assertEqual(set(groups)-set(conflicts),set())
        self.assertEqual(set(conflicts[self.key]["mismatches"]["nba_pdf"]),{"BOS","ORL"})

    def test_original_path_keeps_disagreement(self):
        self.n[0]["field_goals_attempted"]="91"
        self.assertIn(self.key,self.run_case(self.e,self.n)[1])
        self.pdf.assert_not_called()

    def test_no_summary_use_release_pdf(self):
        self.live.return_value=None
        self.assertFalse(self.run_case(self.e,[])[1])
        self.pdf.assert_called_once()

    def test_no_summary_use_bsl_pdf(self):
        self.live.return_value=None
        _,pair,_=c.recovery.one_fallback(self.gid,self.e,c.recovery.official_index({"1":self.n}))
        self.assertEqual(build.compare_full_box_stats({self.key:pair},self.ids,self.docs,[]),({},2))

    def test_no_second_source(self):
        self.live.return_value=None
        with self.assertRaisesRegex(ValueError,"independent"):
            self.run_case([],self.n)

    def test_mismatched_side(self):
        self.e[0]["team_home_away"]="away"
        with self.assertRaisesRegex(ValueError,"side"):
            self.run_case(self.e,[])

    def test_absent_pdf(self):
        self.pdf.side_effect=OSError()
        with self.assertRaises(OSError):
            self.run_case([],[])
