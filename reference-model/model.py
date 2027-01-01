"""Independent finite-state escrow/request-home model (Python 3.11+, stdlib only).

The global record tuple is an explorer-only history, not a service or an oracle
available to admission. Read/write decisions use the peer's applied records.
All state is immutable; durable state survives crash/restart.
"""
from dataclasses import dataclass, replace
from typing import NamedTuple

PEERS = ("A", "B")
INITIAL = (2, 1)
# These are canonical (target, arguments) representatives, not actual hashes.
PAYLOADS = (("stock", 1), ("stock", 2), ("other", 1))
# (database, principal, immutable home domain, unique operation id)
TOKENS = (("db", "alice", "home-A", "op-0"), ("db", "bob", "home-B", "op-0"))


class Record(NamedTuple):
    kind: str
    origin: int
    request: int
    payload: int
    epoch: int
    parents: int
    sequence: int


class Action(NamedTuple):
    kind: str
    peer: int = 0
    request: int = 0
    payload: int = 0
    epoch: int = 0
    index: int = 0


class Outcome(NamedTuple):
    status: str
    receipt: int = -1


@dataclass(frozen=True, slots=True)
class Config:
    name: str
    requests: tuple = (0, 1)
    payloads: tuple = (0,)
    transfers: int = 1
    migration: bool = False
    mutant: str = ""


@dataclass(frozen=True, slots=True)
class State:
    log: tuple = ()
    applied: tuple = (0, 0)
    inbox: tuple = (0, 0)
    rights: tuple = INITIAL
    orders: tuple = (0, 0)
    receipts: tuple = (0, 0)
    up: int = 3
    linked: bool = True
    # 0 A active; 1 staged (A active); 2 A fenced; 3 certificate at B;
    # 4 B active. 5 is the deliberate split-authority negative control.
    phase: int = 0
    staged: int = 0
    frontier: int = 0


def setat(pair, p, value):
    return pair[:p] + (value,) + pair[p+1:]


def bits(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def amount(r):
    return 1 if r.kind == "transfer" else PAYLOADS[r.payload][1]


def active(s, p, token, epoch, c):
    if c.mutant == "receiver_is_home":
        return epoch == 0
    if c.mutant == "stale_epoch" and token == 0 and p == 0 and epoch == 0:
        return True
    if token == 1:
        return p == 1 and epoch == 0
    return ((p == 0 and epoch == 0 and s.phase in (0, 1, 5))
            or (p == 1 and epoch == 1 and s.phase in (4, 5)))


def known(s, p, token, c):
    history = [(i, s.log[i]) for i in bits(s.applied[p])
               if s.log[i].request == token and s.log[i].kind != "transfer"]
    if c.mutant == "forget_migrated_history" and token == 0 and p == 1 and s.phase == 4:
        history = [(i, r) for i, r in history if r.origin == p]
    terminal = next(((i, r) for i, r in history if r.kind in ("sale", "reject")), None)
    return history[0][1].payload if history else None, terminal


def apply(s, p, i, c):
    """One atomic materialization; no historical command/predicate rerun."""
    r = s.log[i]
    bit = 1 << i
    if s.applied[p] & bit:
        if c.mutant == "double_credit" and r.kind == "transfer" and r.origin != p:
            return replace(s, rights=setat(s.rights, p, s.rights[p] + 1))
        return s
    if r.parents & ~s.applied[p] and c.mutant != "skip_dependencies":
        return s
    delta = 0
    if r.kind == "transfer":
        delta = -1 if r.origin == p else 1
    elif r.kind == "sale" and r.origin == p:
        delta = -amount(r)
    orders, receipts = s.orders[p], s.receipts[p]
    if r.kind == "sale":
        orders |= bit
    if r.kind in ("sale", "reject"):
        if c.mutant != "fractured_commit":
            receipts |= bit
    return replace(s, applied=setat(s.applied,p,s.applied[p] | bit),
                   inbox=setat(s.inbox,p,s.inbox[p] & ~bit),
                   rights=setat(s.rights,p,s.rights[p]+delta),
                   orders=setat(s.orders,p,orders), receipts=setat(s.receipts,p,receipts))


def append(s, p, kind, token, payload, epoch, c):
    sequence = 1 + sum(s.log[i].origin == p for i in bits(s.applied[p]))
    r = Record(kind, p, token, payload, epoch, s.applied[p], sequence)
    return apply(replace(s, log=s.log+(r,)), p, len(s.log), c)


def step(s, a, c):
    """Return successor and result. Inapplicable actions are not generated."""
    p, t, v, e, i = a.peer, a.request, a.payload, a.epoch, a.index
    k = a.kind
    if k == "partition":
        return replace(s, linked=False), Outcome("partition")
    if k == "heal":
        return replace(s, linked=True), Outcome("heal")
    if k == "crash":
        return replace(s, up=s.up & ~(1 << p)), Outcome("crashed")
    if k == "restart":
        n = replace(s, up=s.up | (1 << p))
        if c.mutant == "retract_receipt":
            n = replace(n,receipts=setat(n.receipts,p,0))
        return n, Outcome("restarted")
    if not s.up & (1 << p):
        return s, Outcome("unknown")
    if k in ("submit", "lookup"):
        if not 0 <= t < len(TOKENS) or not 0 <= v < len(PAYLOADS):
            return s, Outcome("unknown")
        bound, final = known(s,p,t,c)
        if bound is not None and bound != v:
            return s, Outcome("digest-mismatch" if final or active(s,p,t,e,c) else "unknown")
        if final:
            j, r = final
            return s, Outcome("committed" if r.kind == "sale" else "rejected", j)
        if k == "lookup" or not active(s,p,t,e,c):
            return s, Outcome("unknown")
        target, qty = PAYLOADS[v]
        if target != "stock":
            n = append(s,p,"reject",t,v,e,c)
            return n, Outcome("rejected",len(s.log))
        if s.rights[p] < qty:
            if bound is None:
                s = append(s,p,"bind",t,v,e,c)
            return s, Outcome("deferred")
        n = append(s,p,"sale",t,v,e,c)
        return n, Outcome("committed",len(s.log))
    if k == "transfer":
        if s.rights[p] <= 0 or sum(r.kind == "transfer" for r in s.log) >= c.transfers:
            return s, Outcome("deferred")
        return append(s,p,"transfer",-1,0,0,c), Outcome("sent")
    if k == "deliver":
        if not s.linked or s.up != 3 or not s.applied[1-p] & (1 << i):
            return s, Outcome("unavailable")
        if s.applied[p] & (1 << i):
            # Duplicate delivery is processed even if already applied.
            return apply(s,p,i,c), Outcome("duplicate")
        return replace(s,inbox=setat(s.inbox,p,s.inbox[p] | (1 << i))), Outcome("staged")
    if k == "apply":
        if not s.inbox[p] & (1 << i):
            return s, Outcome("absent")
        n = apply(s,p,i,c)
        return n, Outcome("applied" if n != s else "waiting-parents")
    if k == "stage" and c.migration and s.phase == 0 and s.linked and s.up == 3:
        return replace(s, phase=1, staged=s.applied[0]), Outcome("candidate-staged")
    if k == "fence" and c.migration and s.phase == 1 and p == 0:
        return replace(s, phase=2, frontier=s.applied[0]), Outcome("old-fenced")
    if k == "handoff" and c.migration and s.phase == 2 and s.linked and s.up == 3:
        return replace(s, phase=3), Outcome("certificate-durable")
    if k == "activate" and c.migration and p == 1:
        if c.mutant == "timeout_activation" and s.phase == 1:
            return replace(s,phase=5), Outcome("unsafe-activation")
        if s.phase == 3 and (c.mutant == "premature_activation" or s.frontier & ~s.applied[1] == 0):
            if c.mutant == "seize_grant":
                return replace(s, phase=4, rights=(0, sum(s.rights))), Outcome("successor-active")
            return replace(s,phase=4), Outcome("successor-active")
    return s, Outcome("unavailable")


def request_actions(c, p):
    for t in c.requests:
        for v in c.payloads:
            for e in ((0,1) if c.migration and t == 0 else (0,)):
                yield Action("submit",p,t,v,e)
            yield Action("lookup",p,t,v)


def actions(s,c):
    yield Action("partition" if s.linked else "heal")
    for p in (0,1):
        yield Action("crash" if s.up & (1 << p) else "restart",p)
        if not s.up & (1 << p):
            continue
        yield from request_actions(c, p)
        if c.transfers:
            yield Action("transfer",p)
        for i in bits(s.applied[1-p]):
            if s.linked and s.up == 3:
                yield Action("deliver",p,index=i)
        for i in bits(s.inbox[p]):
            yield Action("apply",p,index=i)
    if c.migration:
        if s.phase == 0 and s.linked and s.up == 3:
            yield Action("stage")
        if s.phase == 1 and s.up & 1:
            yield Action("fence")
        if s.phase == 2 and s.linked and s.up == 3:
            yield Action("handoff",1)
        if s.phase in (1,3) and s.up & 2:
            yield Action("activate",1)


def violations(s):
    """Independent audit over all durable records and materialized peer state."""
    errors = set()
    full = (1 << len(s.log)) - 1
    if s.phase == 5:
        errors.add("overlapping-authority")
    if s.phase >= 2 and s.staged & ~s.frontier:
        errors.add("incomplete-fence-frontier")
    if s.phase == 4 and s.frontier & ~s.applied[1]:
        errors.add("incomplete-handoff")
    decisions, bindings = {}, {}
    spent = transit = 0
    expected = list(INITIAL)
    origin_masks = [0,0]
    for i,r in enumerate(s.log):
        if r.sequence != origin_masks[r.origin].bit_count()+1 or origin_masks[r.origin] & ~r.parents:
            errors.add("origin-chain")
        origin_masks[r.origin] |= 1 << i
        if r.parents & ~((1 << i) - 1):
            errors.add("invalid-parent")
        if not s.applied[r.origin] & (1 << i):
            errors.add("lost-durable-origin")
        if r.kind == "transfer":
            expected[r.origin] -= 1
            if s.applied[1-r.origin] & (1 << i):
                expected[1-r.origin] += 1
            else:
                transit += 1
            continue
        if r.request in bindings and bindings[r.request] != r.payload:
            errors.add("changed-request-binding")
        bindings[r.request] = r.payload
        if r.kind in ("sale","reject"):
            if r.request in decisions:
                errors.add("duplicate-decision")
            decisions[r.request] = i
        if r.kind == "sale":
            spent += amount(r)
            expected[r.origin] -= amount(r)
    if tuple(expected) != s.rights:
        errors.add("materialized-rights")
    if min(s.rights) < 0:
        errors.add("negative-rights")
    if sum(s.rights) + transit + spent != sum(INITIAL):
        errors.add("conservation")
    for p in (0,1):
        if (s.applied[p] | s.inbox[p]) & ~full or s.applied[p] & s.inbox[p]:
            errors.add("invalid-inbox")
        orders = receipts = 0
        # Logical projection of any causally closed cut, not the live spendable grant.
        cut = list(INITIAL)
        for i in bits(s.applied[p]):
            r = s.log[i]
            if r.parents & ~s.applied[p]:
                errors.add("causal-closure")
            if r.kind == "transfer":
                cut[r.origin] -= 1
                cut[1-r.origin] += 1
            elif r.kind == "sale":
                cut[r.origin] -= amount(r)
                orders |= 1 << i
                receipts |= 1 << i
            elif r.kind == "reject":
                receipts |= 1 << i
        if min(cut) < 0:
            errors.add("negative-projected-rights")
        if orders != s.orders[p] or receipts != s.receipts[p]:
            errors.add("fractured-visibility")
    return errors


def edge_violations(s,a,n,out):
    errors = violations(n)
    if n.log[:len(s.log)] != s.log:
        errors.add("nonmonotone-history")
    for p in (0,1):
        if s.applied[p] & ~n.applied[p] or s.receipts[p] & ~n.receipts[p] or s.orders[p] & ~n.orders[p]:
            errors.add("retracted-decision")
    for r in n.log[len(s.log):]:
        if r.parents != s.applied[r.origin]:
            errors.add("missing-local-frontier")
        if r.kind == "transfer":
            continue
        valid = ((r.request == 1 and r.origin == 1 and r.epoch == 0) or
                 (r.request == 0 and ((r.origin == 0 and r.epoch == 0 and s.phase in (0,1)) or
                                      (r.origin == 1 and r.epoch == 1 and s.phase == 4))))
        if not valid:
            errors.add("unauthorized-new-decision")
    if out.status in ("committed","rejected"):
        i = out.receipt
        if not 0 <= i < len(n.log):
            errors.add("unbacked-receipt")
        else:
            r = n.log[i]
            if (not n.receipts[a.peer] & (1 << i) or r.request != a.request or
                r.payload != a.payload or r.kind != ("sale" if out.status == "committed" else "reject")):
                errors.add("invalid-receipt")
    if a.kind == "lookup" and n != s:
        errors.add("effect-on-lookup")
    if out.status == "deferred" and (s.rights != n.rights or s.orders != n.orders or
          s.receipts != n.receipts or any(r.kind != "bind" for r in n.log[len(s.log):])):
        errors.add("effect-on-deferred")
    if out.status in ("unknown","digest-mismatch") and n != s:
        errors.add("effect-on-unknown")
    return sorted(errors)
