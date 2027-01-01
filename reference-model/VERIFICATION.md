# Reference-model verification report — issues #2, #29 and #33

**Status:** bounded model checked; reproducible reference evidence, not production qualification · 2027-01-01

**Architecture baseline:** main commit `243503492e7ef4cd732fda5d87681cb000000ebd`, PRD and 4+1 architecture draft 0.2. This model implements the reference-model portion of R03–R05, R14, R17; S1–S3, S5, S9 and the order-home part of S12. It is independent of the future production counter.

## Protocol decision

Use complementary mechanisms, not a choice between them:

- **Request idempotency:** the persisted token is (database, principal, stable home domain, unique operation ID). At first admission the home binds canonical target/argument digest, even on a deferred new admission; subsequent differing payloads are refused. A committed/rejected receipt is immutable. Unverified requests are not automatically routed to a new home.
- **Causally closed, idempotent replication:** durable immutable records have a writer identity and monotonic origin sequence, parents, and atomic effects. Peers stage missing predecessors, apply an authenticated record once, and merge authorized equal histories by record identity. This is an operation-log/set-union style of CRDT reconciliation, not last-writer-wins request arbitration. Never re-execute a historical predicate.
- **Escrow:** independent holders spend only their locally available units. Outbound transfer debits at durable send; inbound transfer credits exactly once on causally valid apply. Timeout cannot replenish the sender.
- **Exclusive request-home authority:** receiving a request or possessing escrow rights does not authorize a new decision. A non-home peer without terminal evidence returns UNKNOWN. A replica with terminal evidence can return the same receipt. A client may retry unchanged indefinitely.
- **Fenced migration:** stage checkpoint while old home can write; fence old home durably; transmit final frontier certificate; activate successor only with complete history and fence evidence. Phase transitions survive restart. Do not activate on directory hints or timeout. Logical home identity and receipt identity do not change with epoch.

Idempotent merge alone cannot protect an irreversible business decision. With A holding 2 and B holding 1 unit, the correct model commits one sale at A (remaining rights 1,1). In the receiver-is-home mutant, lost reply followed by partition/retry at B produces **two** sales/debits (remaining rights 1,0) yet only **one** distinct request key. Conservation still holds! A request-key/LWW merge can conceal that second decision but cannot undo its effect. The saved S9 negative witness therefore distinguishes stock conservation from request finality. Identical replication of one previously authorized effect is safe; two separately authorized effects must never be silently collapsed.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Active home A
    participant B as Independent peer B
    C->>A: Submit T, digest D
    A->>A: Atomic debit, order, receipt, outbox
    A--xC: Reply lost
    Note over A,B: Partition; B retains spendable stock
    C->>B: Retry T, D
    B-->>C: UNKNOWN (no effects)
    Note over A,B: Heal
    A->>B: Deliver original commit and parents
    C->>B: Lookup T, D
    B-->>C: Original receipt
```

## Exact model bounds and assumptions

Two trusted, nonforking peers A/B; one stock resource; fixed genesis of 3 units allocated 2/1; all records have the same permitted subscription. Two token identities use distinct principals/home domains and the same opaque operation ID to test namespacing. Token 0 belongs to stable home-A, token 1 to stable home-B. Payload 0 is stock quantity 1; 1 is stock quantity 2; 2 is an unsupported target (terminal refusal). Digests are symbolic canonical values, not cryptography. A token outside the defined catalog returns UNKNOWN.

The durable model keeps per-peer grants, applied/inbox sets, order and receipt projections, and immutable records. A record's stable identity is (origin, sequence); the bit position is only an explorer index. Parent bitsets equal the origin's applied frontier at append, including previous origin records. A staged transfer is not credited until applied. A sale simultaneously updates the local grant, order projection, receipt and append-only log/outbox. Crash/restart only toggles process availability; it neither loses a committed record nor grants new authority. Crash before an atomic action or after it models the two durable outcomes; real storage atomicity is an assumption to qualify.

The global list is a ghost history for the checker and stable record indexing, not a coordinator or a cross-peer dedup index. Admission only looks at locally applied record IDs and locally durable authority evidence. The global transfer-count ceiling is an exploration scheduler bound, **not** a deployment protocol. No synthetic external time, failure probabilities or count of attempts are used. Loss of a reply is a client observation with no durable-state change (explicit in S9 trace). A lost network packet is omission of delivery; durable records can always be retried when both peers return. Reordering, staging, duplicate delivery, crash and partition actions are separately enumerated.

Migration models home-A moving A→B once, with a distinct stock-holder domain at each peer. Escrow grants stay with their existing holders; moving an order-home does not give B A's grant. Separate transfer records are required to move stock rights. The stage mask represents a durable, nonauthoritative candidate checkpoint; the fence frontier represents the old writer's final cut. Installing a certified successor with incomplete history is forbidden. This is a surrender model, not a quorum or a transferable offline-wallet implementation. During partition, migration can block indefinitely and old-home writes stop once fenced.

## Exhaustive exploration

BFS starts from genesis and checks each permitted transition, including no-ops. It deduplicates exact immutable states, not by lossy hashing or symmetry. All queues drain to exhaustion with no depth cutoff. The finite event bounds are fixed by requests, single terminal decision/binding and transfer count. A no-op retry, duplicate or arbitrary crash/partition cycle is represented by a checked edge to an already seen state; no extra depth bound on such cycles is needed. Edges include all permitted choices of receiver, token, symbolic payload, epoch, record delivery order, apply and fault interleaving. Sequential actor transitions enumerate both possible linearizations of simultaneous submissions. This does not simulate concurrent writes inside an actor's transaction.

| Profile | Tokens | Payloads | Max transfers | Home migration | Reachable states | Checked edges | Repair cuts | Maximum shortest path |
|---|---:|---|---:|---|---:|---:|---:|---:|
| core | 2 | 1 unit | 1 | No | 3,440 | 30,552 | 430 | 12 |
| payloads | 1 | 1/2 units, invalid target | 1 | No | 984 | 10,442 | 123 | 9 |
| migration | 1 | 1 unit | 1 | Yes | 4,512 | 35,967 | 564 | 13 |
| transfer-chain | 1 | 1 unit | 2 | No | 2,480 | 17,066 | 310 | 12 |
| combined | 2 | 1 unit | 1 | Yes | 56,112 | 575,203 | 7,014 | 19 |
| migration-payloads | 1 | 1/2 units, invalid target | 1 | Yes | 12,056 | 168,599 | 1,507 | 16 |
| multiright | 2 | 1/2 units | 1 | No | 16,072 | 208,582 | 2,009 | 15 |
| **Total across profiles** | | | | | **95,656** | **1,046,411** | **11,957** | |

Counts are sums across distinct profile graphs, not counts of globally distinct schedules; 702,091 edges are stutters. Repair checks normalize only volatile fault bits; then they construct a no-new-writes continuation by restoring connectivity/processes, delivering all outstanding records in topological order, and completing any already initiated handoff. The repair oracle checks equality of authorized applied histories/order sets/receipt sets and empty staging, and checks conserved actual grants. The continuation is constructive conditional progress, not a proof of all possible unfair schedules. A delivery schedule can stall forever without eventual availability.

### Oracles checked at every explored edge

| Property | Check |
|---|---|
| Conservation and nonnegative grants | From immutable history, independently account for each debit, credit and in-transit transfer; compare materialized spendable amounts. Available A+B + spent + in-transit = 3. Also check nonnegative logical projections at causally closed cuts. |
| Home uniqueness and admission | At most one terminal record per full token; payload binding immutable; every new request record authorized at the origin and correct pre-step epoch. |
| Causal closure | Parents precede child; applied sets contain required parents; origin sequence is contiguous and includes predecessor chain. |
| Monotone decisions and atomic visibility | Prior history prefix, applied, orders and receipts never shrink; independent reconstruction of order/receipt sets must match visible state; final response points to an applied matching record. |
| Deferred/unknown/lookup | Unknown and digest mismatch do not mutate state; deferred may bind a digest but cannot debit or publish outcome; lookup is side-effect free. |
| Fenced ownership | Both writers never active for one home; checkpoint/fence frontier monotone; activation requires final frontier at B. Epoch is checked for new authority, not used to invalidate old committed effects. |
| Convergence after repair | Equal applied log and complete order/receipt projections, no stranded staged dependencies after delivery drains. |

## Permanent peer loss (#33)

For each of the same 11,957 durable cuts, the checker independently loses A and B. It crashes the lost peer, partitions the link and restarts only the survivor if necessary. The lost peer's durable state stays frozen. The survivor receives nothing new. It tries its own queued records in append order. Parents always have lower indices, so one pass reaches a fixed point. The checker verifies every remaining record lacks a parent, and every applicable transfer credits the survivor once.

B attempts activation even when it must refuse. In phases 0–2 it lacks a durable certificate. In phase 3 it needs every record in the certified frontier applied locally. Phase 4 already has B active. Activation changes only the phase. A retains home-A authority in phases 0–1 and stays fenced thereafter if B disappears. B retains home-B authority throughout.

Each configured lookup and submission starts independently from that fixed point, using the same epoch choices as BFS. An independent oracle checks the local receipt, binding, epoch, authority and quantity. Exact retries must return the identical outcome and receipt with no further state change. Every step also runs the existing edge checks, including global decision uniqueness, conservation, monotonic history and receipt visibility.

**Measured results across seven profiles** with 23,914 loss cases, 138,950 independent probes and 138,950 retries. With A lost in phase 3, B could activate in 1,568 of 2,496 cases. Of those, 898 already had the frontier and 670 required inbox records. The other 928 stayed blocked.

| Lost peer | Probe | Committed | Rejected | Deferred | Unknown | Digest mismatch |
|---|---|---:|---:|---:|---:|---:|
| A | Lookup | 13,028 | 398 | 0 | 10,206 | 5,056 |
| A | Submit | 19,442 | 793 | 3,319 | 10,113 | 7,120 |
| B | Lookup | 14,145 | 535 | 0 | 8,688 | 5,320 |
| B | Submit | 21,930 | 1,054 | 558 | 9,375 | 7,870 |

All terminal lookups replay existing receipts. Of the terminal submissions, 1,238 committed and 49 rejected **new** decisions. The other 40,134 commits and 1,798 rejections replayed prior receipts. Counts exclude the retry and describe alternative branches. These are bounded counts, with no probability weighting or claim to enumerate every future survivor schedule.

| Lost peer | Survivor rights | Inaccessible rights | Pending transfers | Spent units | Inbox transfers credited | Inbox transfers blocked |
|---|---:|---:|---:|---:|---:|---:|
| A | 5,741 | 9,073 | 4,059 | 16,998 | 1,705 | 330 |
| B | 9,893 | 4,036 | 4,944 | 16,998 | 820 | 27 |

The first four columns of quantities sum to three units **per cut**, measured after settling and before probes. The final two columns count inbox processing and add no extra units. A pending transfer includes any sent transfer lacking recipient application, even if never delivered. Only the survivor's own grant and local records are directly observable. Exact remote balances, global spend and outstanding transfers use explorer history. An operator cannot infer them from silence or issue replacement stock on that basis.

[Schema 2 evidence](evidence/verification.json) groups each profile by lost peer under `lost_peer`. Absent outcome keys count as zero. The `new` and `replay` counters split terminal submissions. The `phase_3` breakdown applies to B surviving. The included traces cover A lost in phases [0](evidence/loss-phase0.json), [1](evidence/loss-phase1.json), [2](evidence/loss-phase2.json), 3 ([blocked](evidence/loss-phase3-blocked.json), [ready](evidence/loss-phase3-ready.json), [inbox-assisted](evidence/loss-phase3-assisted.json)) and [4](evidence/loss-phase4.json), plus [fenced A](evidence/loss-fenced-A.json), [replica receipt replay](evidence/loss-replica.json) and [blocked credit](evidence/loss-blocked-credit.json).

Three directed negative controls must fail on the post-loss edge. [Early activation](evidence/loss-early.json) violates the handoff frontier. [Crediting a dependent transfer](evidence/loss-unearned.json) violates causal closure. [Seizing A's grant](evidence/loss-seizure.json) violates materialized ownership even though the sum still balances. The replay test reconstructs every action and compares the full state, outcome and invariant names.

## BFS negative controls (all detected, shortest witness length)

Each mutant differs from the safe transition system by a deliberate broken rule. The checker halts at the first violation for that mutant and writes a replayable JSON trace containing actions, results, state snapshots and invariant names. The exact S9 witness is additionally recorded even though unauthorized admission is detected earlier by BFS.

| Mutant | Expected failure | Steps |
|---|---|---:|
| Receiver becomes home | Unauthorized new decision | 1 |
| Duplicate transfer credit | Conservation/materialized rights | 4 |
| Skip causal dependencies | Causal closure | 4 |
| Forget migrated request history | Duplicate decision | 8 |
| Activate on timeout without fencing | Overlapping authority | 2 |
| Fractured order/receipt commit | Fractured visibility | 1 |
| Activate before final frontier | Incomplete handoff | 5 |
| Admit stale old epoch | Unauthorized new decision | 3 |
| Retract receipt on restart | Retracted decision | 3 |

The negative controls are deliberately not production code paths. Running their counterexamples is required for a successful verification run, so a broken or vacuous checker does not silently pass.

## Directed acceptance tests

The 14 original tests cover exact S9 lost reply, two concurrent-arrival orders, altered target and arguments, terminal refusal/retry, independent offline multi-unit sales exhausting all rights, insufficient rights/defer then transfer, reordered transfer and sale with staged restart, transfer chain and duplicate replay, interrupted handoff including post-checkpoint writes, stale routes/epochs, migration of a deferred binding, the duplicate-effect/merge-key distinction, and replay of every saved trace. Six additional tests cover survivor-only processing, receipt finality, independent probes, retry regression, premature activation and coverage counts.

Evidence: [verification.json](evidence/verification.json), [S9 positive](evidence/s9-lost-reply.json), [S9 duplicate negative](evidence/s9-duplicate-negative.json), and the nine mutation-specific JSON files. In JSON, peer index 0=A and 1=B; request/payload indices refer to the catalog in model.py; receipt indexes and bit masks refer to the record list in that state. A lost client reply does not delete a receipt. The named record fields include origin and sequence.

## Executed, not claimed

Executed on Linux x86_64, Python 3.12.16, standard library only. Run `sh reference-model/check.sh` to reproduce counts, regenerate evidence and compare it byte-for-byte, then run all directed tests. No random seeds are required for exact BFS. No benchmark claims are made.

**Still pending:** production Rust implementation; native/browser persistence fixtures (including S9, S10 and stale profile/clone checks); real SQL/OPFS crash boundaries; authenticated issuance, signature/route/certificate validation; durable nonforking device qualification; grant issuer lineage and multi-resource/multi-actor constraints; physical holder migration/regrant and quorum reconfiguration; arbitrary serializable SQL; external effects; independent review; 10,000 seeded 3–5 peer schedules from the PRD. This model cannot establish production durability or prove safety beyond its explicit finite bounds. A larger all-combinations state graph was not completed; the seven closed profiles above are the verified scopes. No production code or release criteria are weakened.

## References

- [Issue #33](https://github.com/o2alexanderfedin/slicesql/issues/33)
- [Issue #2](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/2)
- [Issue #29](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/29)
- [Architecture baseline draft 0.2 (pinned)](https://github.com/o2alexanderfedin/decentralized-rdbms/blob/243503492e7ef4cd732fda5d87681cb000000ebd/docs/Decentralized-RDBMS-Architecture.md) · [Current architecture](../docs/Decentralized-RDBMS-Architecture.md)
- [PRD baseline draft 0.2 (pinned)](https://github.com/o2alexanderfedin/decentralized-rdbms/blob/243503492e7ef4cd732fda5d87681cb000000ebd/docs/Decentralized-RDBMS-PRD.md) · [Current PRD](../docs/Decentralized-RDBMS-PRD.md)
