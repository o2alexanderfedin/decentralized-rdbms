#!/usr/bin/env python3
"""Deterministic exhaustive BFS and replayable failure traces. No dependencies."""
import argparse
from collections import Counter, deque
from dataclasses import asdict, replace
import json
from pathlib import Path

from model import PEERS, Action, Config, State, actions, edge_violations, step, violations
from survivor import LossFailure, Survivor, check_loss, loss_counters

PROFILES = (
    Config("core"),
    Config("payloads", requests=(0,), payloads=(0,1,2)),
    Config("migration", requests=(0,), migration=True),
    Config("transfer-chain", requests=(0,), transfers=2),
    Config("combined", migration=True),
    Config("migration-payloads", requests=(0,), payloads=(0,1,2), migration=True),
    Config("multiright", payloads=(0,1)),
)
MUTANTS = (
    ("receiver_is_home", "unauthorized-new-decision"),
    ("double_credit", "conservation"),
    ("skip_dependencies", "causal-closure"),
    ("forget_migrated_history", "duplicate-decision"),
    ("timeout_activation", "overlapping-authority"),
    ("fractured_commit", "fractured-visibility"),
    ("premature_activation", "incomplete-handoff"),
    ("stale_epoch", "unauthorized-new-decision"),
    ("retract_receipt", "retracted-decision"),
)


def encode_state(s):
    value = asdict(s)
    value["log"] = [r._asdict() for r in s.log]
    return value


def replay(config, sequence):
    s = State()
    result = []
    for a in sequence:
        n, out = step(s,a,config)
        result.append({"action": a._asdict(), "result": out._asdict(),
                       "violations": edge_violations(s,a,n,out), "state": encode_state(n)})
        s = n
    return result


def trace(config, sequence, lost_replies=()):
    steps = replay(config,sequence)
    for i, item in enumerate(steps):
        if i in lost_replies:
            item["client_observation"] = "reply-lost"
        elif item["action"]["kind"] in ("submit", "lookup"):
            item["client_observation"] = item["result"]["status"]
    return {"profile": asdict(config), "initial": encode_state(State()),"steps": steps}


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def path_to(parents, s):
    path = []
    while parents[s] is not None:
        s, a = parents[s]
        path.append(a)
    return list(reversed(path))


def drain(s,c,path=None):
    """One constructive fair repair continuation with no new business writes."""
    def advance(a):
        nonlocal s
        n, out = step(s,a,c)
        if path is not None:
            path.append(a)
        errors = edge_violations(s,a,n,out)
        s = n
        return errors

    for p in (0,1):
        if not s.up & (1 << p):
            if errs := advance(Action("restart",p)):
                return errs
    if not s.linked:
        if errs := advance(Action("heal")):
            return errs
    full = (1 << len(s.log)) - 1
    for i in range(len(s.log)):  # original append order is a topological order
        for p in (0,1):
            if not s.applied[p] & (1 << i):
                for a in (Action("deliver",p,index=i), Action("apply",p,index=i)):
                    if errs := advance(a):
                        return errs
    if (s.applied != (full,full) or s.inbox != (0,0) or
            s.orders[0] != s.orders[1] or s.receipts[0] != s.receipts[1]):
        return ["nonconvergence"]
    if c.migration:
        for phase, a in ((1,Action("fence")), (2,Action("handoff",1)), (3,Action("activate",1))):
            if s.phase == phase:
                errs = advance(a)
                if errs or s.phase != phase+1:
                    return errs or ["migration-no-progress-after-repair"]
    return sorted(violations(s))


def explore(c, limit=0):
    initial = State()
    parents = {initial: None}
    queue = deque([(initial,0)])
    outcomes, action_counts, phases = Counter(), Counter(), Counter()
    checked = set()
    losses = {peer: loss_counters() for peer in PEERS}
    transitions = stutters = max_depth = 0
    while queue:
        s, depth = queue.popleft()
        phases[s.phase] += 1
        max_depth = max(max_depth,depth)
        # All three continuations choose their own availability. Deduplicate
        # only volatile flags and keep the reached state for exact replay.
        if not c.mutant:
            cut = replace(s,up=3,linked=True)
            if cut not in checked:
                checked.add(cut)
                errs = drain(cut,c)
                if errs:
                    repair = []
                    drain(s,c,repair)
                    return {"failure": errs, "trace": trace(c,path_to(parents,s)+repair),
                            "failure_kind": "drain"}
                for lost, peer in enumerate(PEERS):
                    try:
                        check_loss(s, c, lost, losses[peer])
                    except LossFailure as exc:
                        return {"failure": exc.errors, "failure_kind": "loss-" + peer,
                                "trace": trace(c, path_to(parents, s) + exc.path)}
        for a in actions(s,c):
            n, out = step(s,a,c)
            transitions += 1
            outcomes[out.status] += 1
            action_counts[a.kind] += 1
            errs = edge_violations(s,a,n,out)
            if errs:
                return {"failure": errs, "trace": trace(c,path_to(parents,s)+[a]),
                        "discovered_states":len(parents), "transitions":transitions,
                        "counterexample_length":depth+1}
            if n == s:
                stutters += 1
            if n not in parents:
                parents[n] = (s,a)
                queue.append((n,depth+1))
                if limit and len(parents) > limit:
                    return {"incomplete":True,"discovered_states":len(parents)}
    return {"loss_cases":sum(sum(v["cases_by_phase"].values()) for v in losses.values()),
            "states":len(parents),"transitions":transitions,"stutters":stutters,
            "maximum_shortest_path":max_depth,"drained_cuts":len(checked),
            "lost_peer":losses,
            "outcomes":dict(outcomes),"actions":dict(action_counts),"phases":dict(phases)}


def s9_actions():
    # Treat the first successful call's reply as lost (network observation,
    # not a rollback). The retry has the identical database/principal/home/op ID.
    return [
        Action("submit",0), Action("partition"), Action("submit",1),
        Action("crash",0), Action("restart",0), Action("heal"),
        Action("deliver",1,index=0),Action("apply",1,index=0),
        Action("lookup",1),
    ]


def loss_examples():
    """Directed cuts and one independent probe per successful trace."""
    stage = [Action("stage")]
    fenced = stage + [Action("fence")]
    certified = fenced + [Action("handoff", 1)]
    missing = [Action("transfer")] + certified
    queued = missing + [Action("deliver", 1)]
    blocked = [Action("submit"), Action("transfer"), Action("deliver", 1, index=1)]
    successor = Action("submit", 1, epoch=1)
    yield "phase0", [], 0, successor, "", None
    yield "phase1", stage, 0, successor, "", None
    yield "phase2", fenced, 0, successor, "", None
    yield "phase3-blocked", missing, 0, successor, "", None
    yield "phase3-assisted", queued, 0, successor, "", None
    yield "phase3-ready", certified, 0, successor, "", None
    yield "phase4", certified + [Action("activate", 1)], 0, successor, "", None
    yield "fenced-A", fenced, 1, Action("submit"), "", None
    yield "replica", [Action("submit"), Action("deliver", 1)], 0, Action("submit", 1), "", None
    yield "blocked-credit", blocked, 0, Action("submit", 1, 1), "", None
    yield "early", missing, 0, None, "premature_activation", "incomplete-handoff"
    yield "seizure", certified, 0, None, "seize_grant", "materialized-rights"
    yield "unearned", blocked, 0, None, "skip_dependencies", "causal-closure"


def loss_evidence(output):
    results = {}
    base = next(c for c in PROFILES if c.name == "combined")
    for name, prefix, lost, probe, mutant, expected in loss_examples():
        c = replace(base, mutant=mutant)
        s = State()
        for a in prefix:
            n, out = step(s, a, c)
            if a not in actions(s, c) or edge_violations(s, a, n, out):
                raise ValueError(f"invalid loss fixture prefix: {name}, {a}")
            s = n
        run = Survivor(c, lost)
        errors = []
        try:
            settled, *_ = run.settle(s)
            if probe:
                run.probe(settled, probe)
        except LossFailure as exc:
            errors = exc.errors
        history = trace(c, prefix + run.path)
        write_json(output / f"loss-{name}.json", history)
        last = history["steps"][-1]
        passed = (expected in errors and expected in last["violations"]
                  if expected else not errors)
        results[name] = {"lost": PEERS[lost], "phase": s.phase, "expected": expected,
                         "violations": errors, "passed": passed}
    return results


def run(output,limit,profiles):
    output.mkdir(parents=True,exist_ok=True)
    report = {"schema":2,"bounds":{"peers":2,"initial_rights":[2,1],
               "request_tokens":2,"migration":"home-A A to B, once",
               "retry_fault_bound":"unbounded no-op cycles collapsed by exact state equality"},
              "positive":{}, "negative":{}}
    ok = True
    for c in PROFILES:
        if profiles and c.name not in profiles:
            continue
        stats = explore(c,limit)
        if "trace" in stats:
            write_json(output/(c.name+"-unexpected.json"),stats.pop("trace"))
        report["positive"][c.name] = {"config":asdict(c),**stats}
        print(c.name, {k:v for k,v in stats.items() if k not in ("outcomes","actions","phases","lost_peer")},flush=True)
        ok &= "states" in stats
    if not profiles:
        report["loss_examples"] = loss_evidence(output)
        for name, case in report["loss_examples"].items():
            if case["expected"] or not case["passed"]:
                print("loss-" + name, case, flush=True)
            ok &= case["passed"]
        for mutant, expected in MUTANTS:
            base = PROFILES[2] if mutant in ("forget_migrated_history","timeout_activation","stale_epoch","premature_activation") else PROFILES[0]
            c = replace(base, name=mutant, mutant=mutant)
            stats = explore(c,limit)
            if "trace" in stats:
                write_json(output/(mutant+".json"),stats.pop("trace"))
            detected = expected in stats.get("failure",[])
            report["negative"][mutant] = {"expected":expected,"detected":detected,**stats}
            print(mutant,report["negative"][mutant],flush=True)
            ok &= detected
        good = trace(PROFILES[0],s9_actions(),lost_replies=(0,))
        bad = trace(replace(PROFILES[0],mutant="receiver_is_home"),s9_actions()[:3],lost_replies=(0,))
        write_json(output/"s9-lost-reply.json",good)
        write_json(output/"s9-duplicate-negative.json",bad)
        correct = good["steps"][-1]["state"]
        broken = bad["steps"][-1]["state"]
        sales = [r for r in broken["log"] if r["kind"] == "sale"]
        report["s9"] = {
            "correct_sales": len([r for r in correct["log"] if r["kind"] == "sale"]),
            "correct_rights": correct["rights"],
            "negative_sales": len(sales),
            "negative_rights": broken["rights"],
            "negative_unique_request_keys": len({r["request"] for r in sales}),
            "negative_conservation_violated": "conservation" in bad["steps"][-1]["violations"],
        }
        ok &= (not any(x["violations"] for x in good["steps"]) and
               "duplicate-decision" in bad["steps"][-1]["violations"] and
               report["s9"]["correct_sales"] == 1 and
               report["s9"]["negative_sales"] == 2 and
               report["s9"]["negative_unique_request_keys"] == 1)
    report["passed"] = bool(ok)
    write_json(output/"verification.json",report)
    return 0 if ok else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,default=Path(__file__).parent/"evidence")
    p.add_argument("--limit",type=int,default=0,help="abort with failure if discovered states exceed limit")
    p.add_argument("--profile",action="append",choices=[c.name for c in PROFILES])
    args = p.parse_args()
    raise SystemExit(run(args.output,args.limit,args.profile))
