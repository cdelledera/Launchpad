import itertools
import math
import unittest
from launchpad.scoring import FIELDS, PLATFORMS, TIKTOK, WEIGHTS, formula_catalog, measured_age, score

class ScoreCoverage(unittest.TestCase):
    def test_every_missing_zero_positive_pattern(self):
        for platform in PLATFORMS:
            for state in itertools.product((None, 0, 7), repeat=9):
                result = score(dict(zip(FIELDS, state)), platform)
                n = result["score"]
                self.assertTrue(n is None or math.isfinite(n) and 0 <= n <= 100, (platform,state))
                self.assertEqual(n is None, result["method"] in ("insufficient","conflicting_zero"))
                self.assertEqual(result["observed"], sum(v is not None for v in state))
                self.assertEqual(result["scenario"], "".join("?" if v is None else "0" if v == 0 else "+" for v in state))
                self.assertEqual(result["engagement_formula"] is not None, any(v is not None for v in state[4:]))
                if result["play_adjustment"] is not None:
                    self.assertGreater(state[0], 0)
                    self.assertIsNotNone(state[3])
                if result["exposure_per_follower"] is not None:
                    self.assertGreater(state[1], 0)
                if state[0] is None and state[3] is not None:
                    self.assertEqual(result["source"], "plays")
                    self.assertIsNone(result["play_adjustment"])
                if result["method"] == "conflicting_zero":
                    self.assertIn("inconsistent", result["formula"])

    def test_all_engagement_subsets_against_independent_reference(self):
        sample = {"likes":100, "comments":4, "saves":20, "shares":8, "reposts":1}
        for bits in itertools.product((0,1), repeat=5):
            active = {k:sample[k] for bit,k in zip(bits,WEIGHTS) if bit}
            w = sum(WEIGHTS[k]*v for k,v in active.items())
            for plays in (None,0,10000,15000,27000):
                metrics = dict(active, views=10000, followers=5000, age_hours=24, plays=plays)
                bonus = .25 * min(max(plays / 10000 - 1, 0), 1) if plays is not None else 0
                x = 2 * (1 + min(w / 10000, 1)) * (1 + bonus)
                g = score(metrics)
                self.assertEqual(g["score"], round(100*x/(1+x),2))
                for k in WEIGHTS: self.assertEqual(k in (g["engagement_formula"] or ""), k in active)
                self.assertEqual(g["weighted_engagement"], w if active else None)

    def test_missing_reasons_and_observed_zero(self):
        data = dict(views=1000, followers=1000, age_hours=24, likes=600, comments=0)
        g = score(data, reasons={"likes":"hidden","comments":"disabled"})
        self.assertEqual(g["score"],50)
        self.assertIsNone(g["weighted_engagement"])
        self.assertEqual(g["states"]["likes"],"hidden")
        self.assertEqual(g["states"]["comments"],"disabled")
        zero = score(dict(views=1000,followers=1000,age_hours=24,likes=0,comments=0))
        self.assertEqual(zero["weighted_engagement"],0)
        self.assertNotEqual(zero["comparison_group"],g["comparison_group"])
        for reason in ("hidden","disabled","not_applicable","invalid","missing","not_reported"):
            for k in FIELDS:
                masked = score({key:10 for key in FIELDS},reasons={k:reason})
                self.assertIsNone(masked["metrics"][k])
                self.assertEqual(masked["states"][k],reason)

    def test_guards_and_fallbacks(self):
        self.assertEqual(score({"views":0,"followers":30})["score"],0)
        self.assertIsNone(score({"views":0,"followers":30,"likes":2})["score"])
        self.assertEqual(score({"plays":600,"followers":300})["method"],"play_reach")
        self.assertEqual(score({"views":50,"followers":0,"likes":1})["score"],2)
        self.assertEqual(score({"followers":100,"likes":100})["score"],50)
        self.assertIsNone(score({"likes":100})["score"])
        self.assertIsNone(score({})["score"])
        self.assertIsNone(score({"age_hours":measured_age(300,200)})["metrics"]["age_hours"])
        for x in ("invalid",True,-1,float("inf"),float("nan"),2**53):
            self.assertEqual(score({"views":x})["states"]["views"],"invalid")
        self.assertEqual(score(dict(views=1,followers=1,age_hours=0))["age_adjustment"],2)
        self.assertEqual(score(dict(views=1,followers=1,age_hours=6))["age_adjustment"],2)
        self.assertEqual(score(dict(views=10,followers=20,plays=1000))["play_adjustment"],.25)

    def test_catalog_size(self):
        self.assertEqual(sum(1 for _ in formula_catalog("Instagram")),1+3**9)

    def test_tiktok_scores_the_same_lift_and_engagement_across_creator_sizes(self):
        for followers, typical in [(10_000, 1_000), (1_000_000, 100_000), (None, 100_000)]:
            views = 3 * typical
            metrics = dict(followers=followers, views=views, likes=views // 20, age_hours=24)
            grade = score(metrics, "TikTok", model=TIKTOK, baseline=(5, typical))
            self.assertEqual((grade["method"], grade["score"], grade["baseline_lift"]),
                             ("creator_reach_engagement", 67.5, 3))
            for thin_history in [None, (4, None), (5, 0)]:
                grade = score(metrics, "TikTok", model=TIKTOK, baseline=thin_history)
                self.assertEqual((grade["method"], grade["score"]), ("tiktok_engagement_only", 50))

    def test_tiktok_hidden_metrics_and_zero_views(self):
        def grade(metrics, reasons=None, baseline=(5, 100)):
            return score(metrics, "TikTok", reasons, TIKTOK, baseline=baseline)
        hidden = grade({"views":300,"likes":9,"comments":0}, {"likes":"hidden","comments":"disabled"})
        self.assertEqual((hidden["score"], hidden["method"]), (75, "creator_reach"))
        self.assertIsNone(grade({"views":300}, baseline=None)["score"])
        self.assertEqual(grade({"views":0,"likes":0})["score"], 0)
        self.assertIsNone(grade({"views":0,"likes":1})["score"])
        self.assertIsNone(grade({"followers":1_000_000})["score"])
        self.assertEqual(grade({"shares":20})["score"], 50)
        self.assertIsNone(grade({"shares":20}, baseline=None)["score"])
        self.assertEqual(grade({"views":100,"likes":0}, baseline=None)["score"], 0)
