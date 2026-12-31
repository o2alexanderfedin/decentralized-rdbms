"""Directed acceptance scenarios complement exact graph exploration."""
import json
from pathlib import Path
import unittest

from model import Action, Config, State, edge_violations, step
from verify import PROFILES, drain, trace, s9_actions


class Scenario(unittest.TestCase):
    def setUp(self):
        self.c = Config("directed",payloads=(0,1,2),transfers=2,migration=True)
        self.s = State()

    def do(self, k, p=0, t=0, v=0, e=0, i=0, expected=None):
        a = Action(k,p,t,v,e,i)
        n, out = step(self.s,a,self.c)
        self.assertEqual(edge_violations(self.s,a,n,out),[],a)
        if expected is not None:
            self.assertEqual(out.status,expected,a)
        self.s = n
        return out

    def sync(self, p, i):
        self.do("deliver",p,i=i,expected="staged")
        self.do("apply",p,i=i,expected="applied")

    def test_s9_lost_reply_exact(self):
        history = trace(PROFILES[0],s9_actions(),lost_replies=(0,))
        self.assertEqual(history["steps"][0]["client_observation"],"reply-lost")
        self.assertEqual(history["steps"][2]["result"]["status"],"unknown")
        self.assertEqual(history["steps"][-1]["result"],history["steps"][0]["result"])
        self.assertEqual(history["steps"][-1]["state"]["rights"],(1,1))
        self.assertEqual(len(history["steps"][-1]["state"]["log"]),1)
        self.assertTrue(all(not x["violations"] for x in history["steps"]))

    def test_simultaneous_arrivals_either_order(self):
        for first in (0,1):
            self.s = State(linked=False)
            for p in (first,1-first):
                self.do("submit",p,expected="committed" if p == 0 else "unknown")
            self.assertEqual(self.s.rights,(1,1))
            self.assertEqual(len(self.s.log),1)

    def test_payload_and_target_digest_conflicts(self):
        self.do("submit",expected="committed")
        committed = self.s
        for v in (1,2):
            self.do("submit",v=v,expected="digest-mismatch")
            self.do("submit",1,v=v,expected="unknown")
        self.assertEqual(self.s,committed)
        self.sync(1,0)
        for v in (1,2):
            self.do("submit",1,v=v,expected="digest-mismatch")
        self.do("submit",t=99,expected="unknown")

    def test_terminal_rejection_is_not_reopened(self):
        receipt = self.do("submit",v=2,expected="rejected")
        self.do("crash")
        self.do("restart")
        self.assertEqual(self.do("submit",v=2),receipt)
        self.do("submit",v=0,expected="digest-mismatch")
        self.assertEqual(self.s.rights,(2,1))

    def test_independent_home_offline_and_multiright_sale(self):
        self.do("partition")
        self.do("submit",v=1,expected="committed")
        self.do("submit",1,t=1,expected="committed")
        self.assertEqual(self.s.rights,(0,0))
        self.assertEqual(len(self.s.log),2)
        self.assertEqual(drain(self.s,self.c),[])

    def test_deferred_binds_and_later_resolves_after_transfer(self):
        self.do("submit",1,t=1,v=1,expected="deferred")
        self.assertEqual(self.s.rights,(2,1))
        self.assertEqual(self.s.orders,(0,0))
        self.do("submit",1,t=1,v=0,expected="digest-mismatch")
        self.do("transfer",0,expected="sent")
        self.sync(1,1)
        self.do("submit",1,t=1,v=1,expected="committed")
        self.assertEqual(self.s.rights,(1,0))
        self.assertEqual(drain(self.s,self.c),[])

    def test_staged_reordered_transfer_survives_crash_and_duplicate_transfer(self):
        self.do("submit",0,expected="committed")  # record 0 at A
        self.do("transfer",0,expected="sent")    # record 1 depends on 0
        self.do("deliver",1,i=1,expected="staged")
        self.do("apply",1,i=1,expected="waiting-parents")
        self.do("crash",1)
        self.do("restart",1)
        self.do("apply",1,i=1,expected="waiting-parents")
        self.sync(1,0)
        self.do("apply",1,i=1,expected="applied")
        frozen = self.s
        self.do("deliver",1,i=1,expected="duplicate")
        self.assertEqual(self.s,frozen)
        self.assertEqual(self.s.rights,(0,2))
        self.assertEqual(drain(self.s,self.c),[])

    def test_reordered_sale_after_transfer_chain(self):
        self.do("transfer",0,expected="sent")  # A -> B, record 0
        self.sync(1,0)
        self.do("transfer",1,expected="sent")  # B -> A, record 1
        self.sync(0,1)
        self.do("submit",0,v=1,expected="committed") # record 2
        # B has both prerequisites here; replay sale and verify no redo.
        self.sync(1,2)
        before = self.s
        self.do("deliver",1,i=2,expected="duplicate")
        self.assertEqual(self.s,before)

    def test_sale_delivery_before_missing_predecessor(self):
        # A creates a transfer then a sale. B receives the dependent sale first.
        self.do("transfer",0,expected="sent")
        self.do("submit",0,expected="committed")
        self.do("deliver",1,i=1,expected="staged")
        self.do("apply",1,i=1,expected="waiting-parents")
        self.assertEqual(self.s.orders[1],0)
        self.assertEqual(self.s.receipts[1],0)
        self.do("crash",1)
        self.do("restart",1)
        self.sync(1,0)
        self.do("apply",1,i=1,expected="applied")
        self.assertEqual(self.s.orders,self.s.receipts)
        self.assertEqual(self.s.orders[0],self.s.orders[1])

    def test_handoff_final_delta_crashes_stale_route_and_original_receipt(self):
        self.do("stage",expected="candidate-staged")
        self.do("submit",1,e=1,expected="unknown")
        self.do("crash",1)
        self.do("restart",1)
        original = self.do("submit",0,expected="committed") # after staging
        self.do("fence",expected="old-fenced")
        self.do("crash",0)
        self.do("activate",1,expected="unavailable")
        self.do("restart",0)
        self.do("handoff",1,expected="certificate-durable")
        self.do("activate",1,expected="unavailable") # final delta missing
        self.sync(1,0)
        self.do("crash",0)
        self.do("crash",1)
        self.do("restart",1)
        self.do("activate",1,expected="successor-active") # durable cert survives
        self.assertEqual(self.do("submit",1,e=1),original)
        self.do("submit",1,v=1,e=1,expected="digest-mismatch")
        self.do("restart",0)
        self.assertEqual(self.do("submit",0,e=0),original)
        self.assertEqual(len(self.s.log),1)
        self.assertEqual(self.s.rights,(1,1))

    def test_stale_new_command_and_unreachable_old_home(self):
        self.do("stage")
        self.do("partition")
        self.do("activate",1,expected="unavailable")
        self.do("fence")
        self.do("submit",0,expected="unknown")
        self.do("submit",1,e=1,expected="unknown")
        self.do("heal")
        self.do("handoff",1)
        self.do("activate",1)
        self.do("submit",0,e=0,expected="unknown")
        self.do("submit",1,e=0,expected="unknown")
        self.do("submit",1,e=1,expected="committed")
        self.assertEqual(self.s.rights,(2,0))

    def test_deferred_binding_migrates(self):
        self.do("transfer",0)
        self.do("submit",0,v=1,expected="deferred") # only one A right
        self.do("stage")
        self.do("fence")
        self.do("handoff",1)
        self.sync(1,0)
        self.sync(1,1)
        self.do("activate",1,expected="successor-active")
        self.do("submit",1,v=0,e=1,expected="digest-mismatch")
        self.do("submit",1,v=1,e=1,expected="committed")
        self.assertEqual(self.s.rights,(1,0))

    def test_merge_by_request_key_hides_two_independent_effects(self):
        from dataclasses import replace
        history = trace(replace(PROFILES[0],mutant="receiver_is_home"),s9_actions()[:3],(0,))
        end = history["steps"][-1]
        sales = [r for r in end["state"]["log"] if r["kind"] == "sale"]
        self.assertEqual(len(sales),2)
        self.assertEqual(len({r["request"] for r in sales}),1)
        self.assertEqual(end["state"]["rights"],(1,0))
        self.assertIn("duplicate-decision",end["violations"])
        self.assertNotIn("conservation",end["violations"])

    def test_saved_counterexamples_replay(self):
        # Evidence files are generated by verify.py and committed with the patch.
        for path in sorted((Path(__file__).parent/"evidence").glob("*.json")):
            data = json.loads(path.read_text())
            if "steps" not in data:
                continue
            cfg = dict(data["profile"])
            cfg["requests"] = tuple(cfg["requests"])
            cfg["payloads"] = tuple(cfg["payloads"])
            sequence = [Action(**entry["action"]) for entry in data["steps"]]
            lost = [i for i,entry in enumerate(data["steps"])
                    if entry.get("client_observation") == "reply-lost"]
            actual = json.loads(json.dumps(trace(Config(**cfg),sequence,lost)))
            self.assertEqual(actual,data,path.name)


if __name__ == "__main__":
    unittest.main()
