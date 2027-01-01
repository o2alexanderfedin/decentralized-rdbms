"""Permanent loss regressions. The existing replay test covers all JSON traces."""
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from model import Action, Config, Outcome, State, step
from survivor import LossFailure, Survivor, check_loss, loss_counters
from verify import PROFILES


class PermanentLoss(unittest.TestCase):
    config = Config("directed", payloads=(0, 1, 2), migration=True)

    def cut(self, *prefix):
        s = State()
        for a in prefix:
            s, _ = step(s, a, self.config)
        return s

    def test_transfer_requires_local_parents_even_with_certificate(self):
        prefix = (Action("submit"), Action("transfer"), Action("stage"), Action("fence"),
                  Action("handoff", 1), Action("deliver", 1, index=1))
        blocked = self.cut(*prefix)
        s, totals, credits, waiting, activation = Survivor(self.config, 0).settle(blocked)
        self.assertEqual((s.phase, s.inbox[1], credits, waiting, activation),
                         (3, 2, 0, 1, "blocked"))
        self.assertEqual(totals, dict(survivor=1, inaccessible=0, pending=1, spent=1))

        queued = self.cut(*prefix, Action("deliver", 1), Action("crash", 1))
        run = Survivor(self.config, 0)
        s, totals, credits, waiting, activation = run.settle(queued)
        self.assertEqual((s.phase, s.inbox[1], credits, waiting, activation),
                         (4, 0, 1, 0, "inbox-assisted"))
        self.assertEqual(totals, dict(survivor=2, inaccessible=0, pending=0, spent=1))
        self.assertEqual((s.up, s.linked), (2, False))
        self.assertEqual([a.kind for a in run.path],
                         ["crash", "partition", "restart", "apply", "apply", "activate"])
        self.assertEqual(Survivor(self.config, 0).settle(s)[:3], (s, totals, 0))

    def test_fenced_replica_replays_rejection_and_cannot_decide(self):
        cut = self.cut(Action("stage"), Action("fence"), Action("handoff", 1),
                       Action("activate", 1), Action("submit", 1, 0, 2, 1), Action("deliver"))
        run = Survivor(self.config, 1)
        s, *_ = run.settle(cut)
        self.assertEqual(run.probe(s, Action("submit", payload=2)), (Outcome("rejected", 0), None))
        self.assertEqual(run.probe(s, Action("lookup")), (Outcome("digest-mismatch"), None))
        self.assertEqual(run.probe(s, Action("submit", request=1)), (Outcome("unknown"), None))
        fenced = self.cut(Action("stage"), Action("fence"))
        s, *_ = run.settle(fenced)
        self.assertEqual(run.probe(s, Action("submit")), (Outcome("unknown"), None))

    def test_one_right_two_independent_homes(self):
        cut = self.cut(Action("stage"), Action("fence"), Action("handoff", 1))
        stats = loss_counters()
        check_loss(cut, self.config, 0, stats)
        # Both tokens can use B's single right on separate branches. Neither
        # can spend A's two rights, even with a complete certificate.
        self.assertEqual(stats["new"], {"committed": 2, "rejected": 2})
        self.assertEqual(stats["submit"], {"unknown": 3, "committed": 2,
                                          "rejected": 2, "deferred": 2})
        self.assertEqual(stats["lookup"], {"unknown": 6})
        self.assertEqual(stats["explorer_units"]["inaccessible"], 2)

    def test_retry_cannot_hide_an_existing_receipt(self):
        run = Survivor(self.config, 0)
        s, *_ = run.settle(State())
        a = Action("submit", 1, 1)
        n, original = step(s, a, self.config)
        # A side-effect-free UNKNOWN is legal on some edges. The retry
        # oracle must independently reject it after this successful sale.
        with patch("survivor.step", side_effect=[(n, original), (n, Outcome("unknown"))]):
            with self.assertRaises(LossFailure) as caught:
                run.probe(s, a)
        self.assertEqual(caught.exception.errors, ["retry-identity"])
        self.assertEqual(caught.exception.path[-2:], [a, a])

    def test_timeout_cannot_replace_certificate(self):
        c = replace(self.config, mutant="timeout_activation")
        with self.assertRaises(LossFailure) as caught:
            Survivor(c, 0).settle(self.cut(Action("stage")))
        self.assertIn("overlapping-authority", caught.exception.errors)

    def test_coverage_and_accounting(self):
        report = json.loads((Path(__file__).parent / "evidence/verification.json").read_text())
        activated = Counter()
        cases = 0
        for c in PROFILES:
            row = report["positive"][c.name]
            cuts = row["drained_cuts"]
            self.assertEqual(row["loss_cases"], 2 * cuts)
            cases += row["loss_cases"]
            for lost in ("A", "B"):
                data = row["lost_peer"][lost]
                self.assertEqual(sum(data["cases_by_phase"].values()), cuts)
                self.assertEqual(sum(data["explorer_units"].values()), 3 * cuts)
                lookups = len(c.requests) * len(c.payloads)
                epochs = len(c.payloads) if c.migration and 0 in c.requests else 0
                self.assertEqual(sum(data["lookup"].values()), cuts * lookups)
                self.assertEqual(sum(data["submit"].values()), cuts * (lookups + epochs))
                for status in ("committed", "rejected"):
                    self.assertEqual(data["submit"].get(status, 0),
                                     data["new"].get(status, 0) + data["replay"].get(status, 0))
            activated.update(row["lost_peer"]["A"]["phase_3"])
        self.assertEqual(cases, 23914)
        self.assertEqual(activated, {"ready": 898, "inbox-assisted": 670, "blocked": 928})
        for name, reason in (("early", "incomplete-handoff"), ("seizure", "materialized-rights"),
                             ("unearned", "causal-closure")):
            case = report["loss_examples"][name]
            self.assertTrue(case["passed"])
            self.assertIn(reason, case["violations"])
