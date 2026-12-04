#!/usr/bin/env python3
"""Tests for Block A3 frontier schema, frontier_check, BrainChain bounties (#3049), and toy_risk warnings."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "scripts"))

import frontier_check as fc  # noqa: E402
import submission_lib as sl  # noqa: E402
import validate_problems as vp  # noqa: E402


class FrontierAndBountiesTests(unittest.TestCase):
    def test_problem_schema_accepts_frontier_bounties_and_toy_risk(self) -> None:
        schema = sl.load_schema("problem.schema.json")
        for key in ("frontier", "bounties", "toy_risk", "do_not"):
            self.assertIn(key, schema["properties"], key)

        cat = sl.catalog()
        for pid in ("CS-0001", "PHYS-0001", "MATH-10081", "MATH-10109"):
            prob = cat[pid]
            self.assertIn("frontier", prob, pid)
            errs = sl.validate_schema(prob["frontier"], schema["properties"]["frontier"])
            self.assertEqual(errs, [], (pid, errs))
        for pid in ("CS-0001", "MATH-10081", "MATH-10109"):
            prob = cat[pid]
            self.assertIn("bounties", prob, pid)
            errs = sl.validate_schema(prob["bounties"], schema["properties"]["bounties"])
            self.assertEqual(errs, [], (pid, errs))
            b = prob["bounties"][0]
            self.assertEqual(b["funder"], "BrainChain")
            self.assertIn("does not run, guarantee, or endorse", b["attribution"])

    def test_catalog_validator_rejects_malformed_bounties(self) -> None:
        schema = sl.load_schema("problem.schema.json")["properties"]["bounties"]
        good = {
            "funder": "BrainChain",
            "amount": "1,000 USDC",
            "condition": "First answer that passes the funder's exact checker is paid.",
            "url": "https://usebrainchain.com/problems#cap-set-8",
            "attribution": "Third-party bounty. Unsolved Science does not run, guarantee, or endorse the payout.",
        }
        self.assertEqual(vp.bounty_errors({"id": "X-1"}, schema), [])
        self.assertEqual(vp.bounty_errors({"id": "X-1", "bounties": [good]}, schema), [])

        bad = {
            "not a list": good,
            "missing url": [{k: v for k, v in good.items() if k != "url"}],
            "missing attribution": [{k: v for k, v in good.items() if k != "attribution"}],
            "non-http url": [{**good, "url": "javascript:alert(1)"}],
            "numeric amount": [{**good, "amount": 1000}],
            "empty funder": [{**good, "funder": ""}],
            "unknown field": [{**good, "payout_wallet": "0x0"}],
            "too many": [good] * 11,
        }
        for label, value in bad.items():
            errs = vp.bounty_errors({"id": "X-1", "bounties": value}, schema)
            self.assertTrue(errs, label)
            self.assertTrue(all(e.startswith("[X-1] bounties invalide") for e in errs), (label, errs))

    def test_frontier_check_strict_equal_worse_and_missing(self) -> None:
        prob_min = {"id": "CS-0001", "frontier": {"direction": "min", "best_known": "48"}}
        prob_max = {"id": "MATH-10109", "frontier": {"direction": "max", "best_known": "512"}}

        # Strict improvement -> new_record (never auto-merged)
        r_imp = fc.evaluate_frontier({"rank": 47}, prob_min)
        self.assertEqual(r_imp["status"], "new_record")
        self.assertEqual(r_imp["forced_novelty_class"], "record_improvement")
        self.assertFalse(r_imp["auto_mergeable"])

        r_imp_max = fc.evaluate_frontier({"size": 513}, prob_max)
        self.assertEqual(r_imp_max["status"], "new_record")
        self.assertFalse(r_imp_max["auto_mergeable"])

        # Equal -> matches_best_known (forces reproduction, 0 points)
        r_eq = fc.evaluate_frontier({"rank": 48}, prob_min)
        self.assertEqual(r_eq["status"], "matches_best_known")
        self.assertEqual(r_eq["forced_novelty_class"], "reproduction")

        # Worse -> below_record
        r_worse = fc.evaluate_frontier({"rank": 49}, prob_min)
        self.assertEqual(r_worse["status"], "below_record")

        # Missing frontier -> no_frontier
        r_none = fc.evaluate_frontier({"rank": 10}, {"id": "MATH-99999"})
        self.assertEqual(r_none["status"], "no_frontier")

    def test_brief_cs_0001_prints_frontier_and_bounty_with_non_endorsement(self) -> None:
        res = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "unsolved.py"), "brief", "CS-0001"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout
        self.assertIn("FRONTIER TARGET", out)
        self.assertIn("48", out)
        self.assertIn("BrainChain", out)
        self.assertIn("1,000 USDC", out)
        self.assertIn("https://usebrainchain.com/problems#matmul-4x4-rank-47", out)
        self.assertIn("does not run, guarantee, or endorse the payout", out)

    def test_brief_toy_risk_problem_prints_warning_first(self) -> None:
        res = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "unsolved.py"), "brief", "MATH-10088"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout
        self.assertIn("WARNING: TOY-RISK FAMOUS PROBLEM", out)
        self.assertLess(out.index("WARNING: TOY-RISK FAMOUS PROBLEM"), out.index("Statement:"))

    def test_toy_risk_seed_entries_exist_in_catalog(self) -> None:
        cat = sl.catalog()
        toy_map = sl.load_toy_risk_map()
        self.assertGreaterEqual(len(toy_map), 8)
        for pid in toy_map:
            self.assertIn(pid, cat, pid)
            self.assertTrue(cat[pid].get("toy_risk"), pid)
            self.assertTrue(cat[pid].get("do_not"), pid)


if __name__ == "__main__":
    unittest.main(verbosity=2)
