"""One deterministic, isolated continuation per lost peer and durable cut."""
from collections import Counter
from dataclasses import replace

from model import (INITIAL, PAYLOADS, Action, Outcome, amount, bits, edge_violations,
                   request_actions, step)


def balances(s, p):
    """Ghost accounting. Never pass remote balances to the admission oracle."""
    pending = sum(r.kind == "transfer" and not s.applied[1-r.origin] & (1 << i)
                  for i, r in enumerate(s.log))
    spent = sum(amount(r) for r in s.log if r.kind == "sale")
    return {"survivor": s.rights[p], "inaccessible": s.rights[1-p],
            "pending": pending, "spent": spent}


def expected_request(s, a):
    """Predict from local receipts, bindings, authority and grant only."""
    p, token, epoch = a.peer, a.request, a.epoch
    if token == 1:
        authorized = p == 1 and epoch == 0
    elif p == 0:
        authorized = s.phase in (0, 1) and epoch == 0
    else:
        authorized = s.phase == 4 and epoch == 1

    for i in bits(s.receipts[p]):
        r = s.log[i]
        if r.request == token:
            if r.payload != a.payload:
                return Outcome("digest-mismatch"), None
            return Outcome("committed" if r.kind == "sale" else "rejected", i), None

    if not authorized:
        return Outcome("unknown"), None
    bound = next((s.log[i].payload for i in bits(s.applied[p])
                  if s.log[i].request == token), None)
    if bound is not None and bound != a.payload:
        return Outcome("digest-mismatch"), None
    if a.kind == "lookup":
        return Outcome("unknown"), None
    target, qty = PAYLOADS[a.payload]
    if target != "stock":
        return Outcome("rejected", len(s.log)), "reject"
    if s.rights[p] < qty:
        return Outcome("deferred"), "bind" if bound is None else None
    return Outcome("committed", len(s.log)), "sale"


class LossFailure(Exception):
    def __init__(self, errors, path):
        self.errors = sorted(errors)
        self.path = path
        super().__init__(self.errors, path)


class Survivor:
    def __init__(self, config, lost):
        self.config = config
        self.peer = 1 - lost
        self.path = []

    def advance(self, s, a):
        self.path.append(a)
        n, out = step(s, a, self.config)
        errors = set(edge_violations(s, a, n, out))
        p = self.peer
        if a.kind in ("partition", "crash", "restart"):
            if replace(n, up=s.up, linked=s.linked) != s:
                errors.add("loss-changed-durable-state")
        else:
            if (a.peer != p or a.kind not in ("apply", "activate", "lookup", "submit")
                    or n.linked or n.up != 1 << p):
                errors.add("loss-isolation")
            for field in ("applied", "inbox", "rights", "orders", "receipts"):
                if getattr(n, field)[1-p] != getattr(s, field)[1-p]:
                    errors.add("lost-peer-changed")
        if errors:
            raise LossFailure(errors, self.path)
        return n, out

    def settle(self, s):
        p = self.peer
        if s.up & (1 << (1-p)):
            s, _ = self.advance(s, Action("crash", 1-p))
        if s.linked:
            s, _ = self.advance(s, Action("partition"))
        if not s.up & (1 << p):
            s, _ = self.advance(s, Action("restart", p))

        if s.up != 1 << p or s.linked:
            raise LossFailure(["loss-isolation"], self.path)

        # Parent indices strictly precede children. One pass in append order
        # reaches the fixed point, even for records delivered in reverse order.
        before = s
        credits = blocked = 0
        for i in bits(before.inbox[p]):
            r = before.log[i]
            ready = not (r.parents & ~s.applied[p])
            n, out = self.advance(s, Action("apply", p, index=i))
            bit = 1 << i
            if ready:
                credits += int(r.kind == "transfer")
                if (out.status != "applied" or n.applied[p] != s.applied[p] | bit
                        or n.inbox[p] != s.inbox[p] ^ bit or n.log != s.log
                        or (n.phase, n.frontier, n.staged) != (s.phase, s.frontier, s.staged)):
                    raise LossFailure(["local-apply"], self.path)
            else:
                blocked += int(r.kind == "transfer")
                if n != s or out.status != "waiting-parents":
                    raise LossFailure(["missing-dependency"], self.path)
            s = n
        if (any(not (s.log[i].parents & ~s.applied[p]) for i in bits(s.inbox[p]))
                or s.rights[p] != before.rights[p] + credits):
            raise LossFailure(["survivor-fixed-point"], self.path)

        activation = None
        if p == 1 and self.config.migration:
            # Exercise refusal too. Missing evidence must block activation,
            # while a complete certified frontier must suffice.
            n, out = self.advance(s, Action("activate", 1))
            if s.phase == 3 and not (s.frontier & ~s.applied[1]):
                activation = "inbox-assisted" if s.frontier & ~before.applied[1] else "ready"
                if n != replace(s, phase=4) or out.status != "successor-active":
                    raise LossFailure(["successor-no-progress"], self.path)
            else:
                if s.phase == 3:
                    activation = "blocked"
                if n != s or out.status != "unavailable":
                    raise LossFailure(["unjustified-activation"], self.path)
            s = n
        totals = balances(s, p)
        if min(totals.values()) < 0 or sum(totals.values()) != sum(INITIAL):
            raise LossFailure(["loss-conservation"], self.path)
        return s, totals, credits, blocked, activation

    def probe(self, s, a):
        expected, append = expected_request(s, a)
        n, out = self.advance(s, a)
        if out != expected:
            raise LossFailure(["survivor-response"], self.path)
        if append is None:
            if n != s:
                raise LossFailure(["survivor-unexpected-effect"], self.path)
        else:
            p = self.peer
            if (len(n.log) != len(s.log) + 1
                    or n.log[-1][:5] != (append, p, a.request, a.payload, a.epoch)
                    or n.applied[p] != s.applied[p] | (1 << len(s.log))
                    or n.inbox != s.inbox or n.phase != s.phase
                    or n.frontier != s.frontier or n.staged != s.staged):
                raise LossFailure(["survivor-request-effect"], self.path)
        again, retry = self.advance(n, a)
        if again != n or retry != out:
            raise LossFailure(["retry-identity"], self.path)
        return out, append


def loss_counters():
    return {key: Counter() for key in ("cases_by_phase", "phase_3", "explorer_units",
                                      "transfers", "lookup", "submit", "new", "replay")}


def check_loss(cut, c, lost, stats):
    run = Survivor(c, lost)
    settled, totals, credits, blocked, activation = run.settle(cut)
    stats["cases_by_phase"][cut.phase] += 1
    if activation:
        stats["phase_3"][activation] += 1
    stats["explorer_units"].update(totals)
    stats["transfers"].update(credited=credits, blocked=blocked)
    prefix = len(run.path)
    for a in request_actions(c, run.peer):
        # Each probe branches from the same fixed point. Keep only its own
        # actions for a replayable counterexample, including an exact retry.
        del run.path[prefix:]
        out, append = run.probe(settled, a)
        stats[a.kind][out.status] += 1
        if a.kind == "submit" and out.receipt >= 0:
            stats["new" if append else "replay"][out.status] += 1
