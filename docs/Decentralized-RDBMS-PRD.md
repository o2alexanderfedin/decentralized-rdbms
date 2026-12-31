# Decentralized relational database
## Product requirements document

**Draft 0.3 · 31 December 2026 · Proposed release criteria with bounded model evidence**

For product, engineering and QA. The companion [technical architecture](Decentralized-RDBMS-Architecture.md) maps each requirement to a 4+1 scenario. The name is descriptive. No product name, delivery date or benchmark result is implied.

## 1. Product decision

Build an embeddable relational database that lets independent peers make **irrevocable decisions while disconnected** where the application can establish sufficient authority locally. When a transaction depends on an unresolved conflict, the database must defer it or coordinate before acknowledging success. Applications can distinguish a final decision from the progress of replication.

The first product test is a warehouse that continues dispensing stock when its uplink fails. A cashier must know whether to release merchandise. An operator must be able to reconcile orders without canceling a confirmed sale. A developer should express the rule once and use the same transaction on a browser and a native peer.

### Who needs what

| User | Decision the product must support | Evidence of success |
|---|---|---|
| Application developer | Which commands work offline and why? | An explain result identifies the required rights, predicates and participants before execution. |
| Field operator | Can I act on the receipt? | A confirmed operation survives restart and replay. Ambiguous requests have a lookup path. |
| Database operator | Can I transfer authority or recover a peer? | Inspection shows outstanding grants, missing dependencies, durable copies and unresolved decisions. |
| Data owner, optional profile | Where may this query run and what may leave? | An enforced policy and an owner-visible audit record explain placement and release. |

## 2. Guarantees and boundaries

The product offers two transaction contracts. An ordinary SQL transaction requests **serializable** execution by default. An application explicitly selects **convergent** execution for registered operations with documented merge semantics. The runtime may satisfy either contract locally when it can prove the required conditions. It never weakens the contract on timeout.

| Contract | Successful commit promises | During a partition |
|---|---|---|
| Serializable | Participating serializable operations over the protected conflict domain admit a serial history, including decisions based on reads and ranges. | Proceeds with complete local authority, or waits for coordination. |
| Convergent | Atomic effects, causal dependencies, declared invariants and the promised business outcome survive every admissible merge. | Proceeds with compatible effects or sufficient preallocated rights. |

A convergent read can be stale. A client may request a minimum causal frontier, meaning a set of earlier transactions that must be visible. A peer missing that history waits or returns an explicit unavailable result. A cross-peer read must use a coherent snapshot or fail. Mixed transactions that cannot protect all relevant dependencies must be rejected or coordinated. No global serial history is promised for arbitrary offline reads.

**Finality** means reconciliation cannot invalidate an acknowledged business decision. A later authorized return may change stock. The original sale remains a valid sale. **Durability** identifies how many independent copies must survive before success. A local-only receipt cannot survive permanent loss of its sole copy. **Convergence** requires surviving records, compatible rules and eventual delivery among authorized replicas with matching subscriptions.

**Request identity and recovery.** The application persists the full request token before sending it. A stable home authority is bound at issuance, not chosen by the receiving node or changed on retry. A peer with no verified decision or authority must defer or report unknown, even if it has enough rights for an independent sale. A different request token is a different logical operation; application-level business keys need their own invariants. At first valid admission, the home durably binds the canonical target and argument digest, even if the admissible command is deferred for lack of rights. Deferral consumes no rights and is not a terminal decision; an altered payload under the same token cannot replace the binding.

**Composition of guarantees.** Idempotency and causal CRDT-style reconciliation apply an authorized immutable effect once and converge equal histories. Escrow prevents overspending. Neither alone prevents two peers with spare rights from making independent irrevocable decisions for the same request. Stable request-home authority prevents that conflict before reconciliation; safe handoff preserves the same token and receipt history. A request-key or last-writer-wins merge must not conceal already committed duplicate business effects.

**External effects.** A committed receipt establishes a database decision, not completion of an external API call. External-effect delivery is a separate opt-in P1 workflow with a durable effect intent, stable idempotency key and observable delivery status. Arbitrary third-party APIs do not inherit exactly-once guarantees. If an ambiguous delivery cannot be safely resolved, stop automatic retries and expose reconciliation rather than invalidating the database decision.

### User-visible decision flow

```mermaid
flowchart TD
    Q[Submit stable home-bound request token] --> H{Verified home authority or receipt?}
    H -->|No| U[Report unknown or defer without effects]
    H -->|Yes| K{Known request?}
    K -->|Yes| L[Return stored outcome or resolve pending decision]
    K -->|No| P{Policy permits execution?}
    P -->|No| X[Reject before commit]
    P -->|Yes| A{Sufficient local authority and durability?}
    A -->|Yes| C[Commit atomically]
    A -->|No| W{Coordination allowed and reachable?}
    W -->|No| D[Defer without confirming]
    W -->|Yes| V[Validate with participating actors]
    V -->|Agreed| C
    V -->|Definitive refusal| X
    V -->|Lost reply| U
    C --> R[Return final receipt]
    C --> S[Replicate authorized effects]
    C -.-> E[Dispatch committed external intent if enabled]
    E -.-> O[Track delivery outcome separately]
```

## 3. Scope and sequencing

| Increment | Deliverable | Exit condition |
|---|---|---|
| P0 · Offline vertical slice | Rust core, embedded SQL, native and browser peers, typed operations, durable local receipts, static actor assignments, transferable stock rights, direct peer sync | S1–S3, S5, S9 and S10 pass, including cross-peer retries, local-store loss and duplicate delivery tests. Unsupported distributed SQL fails explicitly. |
| P1 · Coordinated release | Replicated authority, authenticated routing and safe handoff, cross-actor serializable transactions, consistent distributed reads, schema transitions, bounded history retention, optional external-effect delivery | S1–S7 and S9–S12 pass. Cross-mode dependencies and recovery have independent review. |
| P2 · Optional integrations | O2 transport and capability host, sovereign placement, Digital White Room (DWR), SliceFS snapshot adapter | Each enabled extension passes its own conformance suite. S8 gates the sovereignty and DWR integration. |

P0 supports tables with explicit primary keys, local constraints and indexes, parameterized reads, local joins and aggregates, and registered mutations. A table with unrestricted local writes must be isolated from replicated invariants. Cross-peer arbitrary DDL, transparent compatibility with a particular SQL wire protocol, and unrestricted offline multi-writer SQL are outside P0.

The standalone product needs no O2 account, private/public classification, DWR provider, global transaction service or blockchain. Untrusted anonymous peers may relay opaque messages. Byzantine-safe spending by arbitrary disconnected devices is outside the proposed trust model.

## 4. Functional requirements

**Must** means release-blocking for the assigned increment. Scenario IDs refer to the architecture document.

| ID | Increment | Must deliver | Acceptance evidence |
|---|---|---|---|
| R01 | P0 | Embed the same transaction semantics in native Rust and a browser worker with persistent local SQL. | The same fixture produces equivalent receipts and rows on both targets after restart. |
| R02 | P0 | Explain admission and distinguish committed, rejected, deferred and unknown outcomes. | A deferred request produces no business effect. A lost reply resolves by the original ID. |
| R03 | P0 | Commit a multi-table order, stock consumption, receipt and outgoing record atomically. | Fault injection at each persistence boundary yields either the whole sale or no sale. |
| R04 | P0 | Enforce nonnegative stock across independently spendable grants and directed transfers. | A disconnected peer cannot spend unreceived rights or reuse transferred rights. |
| R05 | P0 | Synchronize directly with duplicate, missing and reordered messages. | Missing dependencies stay invisible. Equal histories yield equal canonical projections. |
| R06 | P0 | Execute an approved WASM command where the actor holds data. | A procedure cannot bypass registered operations. A trap before commit leaves no effects. |
| R07 | P0 | Expose rights, replication progress, durable copy count and blocked operations. | An operator distinguishes a missing peer from an exhausted grant without reading private rows. |
| R08 | P1 | Enforce exclusive key claims, mutable foreign keys and protected range reads. | Conflicting claims never both succeed. Write-skew and phantom histories fail serializability checks or abort before commit. |
| R09 | P1 | Commit across actors without a permanent global coordinator. | Losing the initiator at each protocol phase preserves a single decision. Recovery finishes after relevant quorums return. |
| R10 | P1 | Transfer ownership safely and support schema changes, checkpoints and rejoining peers. | An obsolete writer cannot fork authority. A delayed valid sale remains interpretable and deduplicated. |
| R11 | P1 | Offer consistent multi-peer reads and a minimum causal frontier. | No read sees half of a transaction. Missing snapshots cause wait or explicit refusal. |
| R12 | P2 | Allow optional per-dataset placement, release and joint processing policies. | A forbidden export fails closed. Disabling the extension preserves standalone operation for unrestricted datasets. |
| R13 | P2 | Keep confidential execution separate from durable transaction decisions. | Destroying the room cannot undo a decided transaction or create a second effect on retry. |
| R14 | P0 | Bind each logical request to one stable home authority, independently of the receiving peer. | A simultaneous or lost-response retry at a disconnected non-home peer cannot create a second sale, even with spare rights. Return the prior receipt, defer or report unknown. [#29](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/29) · S9 |
| R15 | P0 | Distinguish restart, sole-copy destruction and stale/clone recovery; never recreate spending rights from uncertain storage. | Browser restart returns original receipt. Origin reset before independent sync reports recovery unavailable and quarantines grants. Clonable/rollback-prone offline state is not eligible for scarce authoritative grants without independently verified nonforking evidence. [#28](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/28) · S10 |
| R16 | P1 | Persist optional external-effect intents with the business decision; dispatch with durable stable effect IDs and track outcome separately. | Crash before commit produces no effect. Lost delivery response is replayed only against a qualified idempotent receiver; otherwise stop on unknown and reconcile. [#26](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/26) · S11 |
| R17 | P1 | Authenticate actor routing and migrate authority/state without overlapping writers or losing deduplication/receipts. | Stale routes and interrupted handoff cannot create a second authority. An old valid effect replays once; a stale new command is refused. [#27](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/27) · S12 |

## 5. Worked acceptance example

The inventory owner starts with ten units. It grants six to A and four to B. A sells five and B sells four while disconnected. B then requests another unit. The request is deferred even though one unit remains elsewhere. After reconnection, A transfers its last right to B. B retries the deferred request and completes it once.

```mermaid
sequenceDiagram
    participant A as Warehouse A
    participant B as Warehouse B
    Note over A,B: Link down. A holds 6 rights and B holds 4
    A->>A: Confirm order for 5
    B->>B: Confirm order for 4
    B->>B: Defer order for 1
    Note over A,B: Link restored
    A->>A: Persist transfer and surrender 1 right
    A->>B: Deliver transfer and dependencies
    B->>B: Retry deferred order and confirm 1
    B->>A: Synchronize committed orders
    Note over A,B: Three sales remain final. Zero stock remains
```

A transfer retry, a duplicate order message or repeated synchronization must leave the same three sales and zero stock. A single request for two units with only one right must fail as a whole. Applications may explicitly split a request before submission.

### Additional failure acceptance gates

- **S9 / cross-peer retry:** A commits one sale, its response is lost, and B receives the same request while disconnected and holding stock rights of its own. B lacks the home decision and must not spend. After reconnection, the client retrieves A's receipt. Exactly one order, one receipt and one debit.
- **S10 / origin reset:** separately restart a browser worker with intact storage and erase a synthetic origin before independent synchronization. The former recovers the original receipt; the latter cannot claim rejection, recreate the grant or infer zero prior effects. Mark recovery unavailable and quarantine. Use only an isolated test profile.
- **S11 / external delivery:** a fake receiver accepts an intent and the response is lost. An idempotent receiver yields one logical effect under replay. If the receiver cannot deduplicate or prove its outcome, delivery becomes unknown and needs reconciliation. Database commit remains final.
- **S12 / actor migration:** relocate the stable authority under interrupted handoff; preserve its receipts, prepared state, grants and frontier. A stale location must not authorize a second writer. No automatic reclamation of a disconnected holder's rights.

## 6. Qualification and measurement

These are release gates, not claims of production qualification. No implementation performance has been measured.

**Bounded model evidence (31 December 2026).** The [independent executable model and report](../reference-model/VERIFICATION.md) ([#2](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/2), [#29](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/29), [PR #31](https://github.com/o2alexanderfedin/decentralized-rdbms/pull/31)) exhausts seven documented finite two-peer profiles with three total rights: 95,656 reachable states, 1,046,411 checked transitions, 11,957 constructive repair cuts, no positive-model safety violations, nine detected negative controls and 14 passing directed tests. `sh reference-model/check.sh` reproduces the report's machine-readable evidence and tests. Counts sum across profiles; this is not an exhaustive Cartesian product of all bounds or an unbounded proof.

This satisfies the **bounded reference-model portion** of the safety gate and provides model-level convergence, S9 retry and order-home handoff evidence. The retry counterexample specifically shows two committed sales under one request key while rights conservation still holds. Production Rust/SQL durability, authenticated issuance and routing, native/browser S9/S10 fixtures, holder/quorum handoff, larger seeded simulations and every other applicable release gate remain required.

| Gate | Test method | Passing criterion |
|---|---|---|
| Safety · bounded reference model | Exhaustively explore the specified finite two-peer, three-right profiles. | Zero negative rights, duplicate effects, fractured transactions or retracted receipts at any observed step. Record explored state and edge counts; detect deliberate negative controls. Bounded evidence above. |
| Safety · larger simulation | Run 10,000 seeded schedules across 3–5 peers with partitions, restarts, transfers and retries. | Same safety criteria; record seeds and observed state/transition counts. Pending. |
| Convergence | Stop writes, restore delivery and drain every queue. Compare normalized business state, outstanding grants and receipt sets for identical subscriptions. | Exact agreement for every test schedule. No unexplained pending dependencies. |
| Retry and recovery | Run S9 and S10 in native and isolated browser fixtures; test stale backup and unavailable authority. | Zero duplicate effects, no false rejected receipt or reused uncertain grant; distinguish same-store recovery from physical loss. |
| External delivery (P1) | Inject failures on both sides of a fake receiver around the durable delivery intent and acknowledgment. | No dispatch before commit; one logical effect for qualified idempotent receiver, explicitly unresolved non-idempotent delivery. |
| Authority handoff (P1) | Crash every handoff phase, replay stale routes and delayed valid commits. | No overlapping authorization or lost receipt, with progress conditional on authoritative evidence. |
| Portability | Replay the same fixed corpus on Linux x86-64 and a Chromium worker using persistent storage. | Identical semantic output. Unsupported durability modes fail explicitly. |
| Locality | Disconnect all network transports and inspect admission traces. | Zero synchronous remote calls on admitted local operations, including cached WASM execution. |
| Performance | Compare direct embedded SQL with the registered sale on identical storage, sync settings and data. Run 5 trials of 10,000 orders per target. | Publish p50/p95/p99 latency, throughput, durable writes, bytes per sale and peak memory. Investigate median p95 overhead above 2× before release. |
| Catch-up | Replay 10,000 missing sales with 50 ms RTT and 10 Mbit/s per link, recording payload size, retries and time to equal state. | All effects arrive exactly once logically. Publish measured catch-up time and bandwidth before setting an SLA. |
| Optional privacy | Capture outbound traffic, persisted state, diagnostic logs and recovery traces for S8. | No forbidden fields or room secrets outside their allowed domains. No release after lease termination. |

## 7. Release decisions still open

- Which deployment profiles require a second durable copy before operators may release goods? Local durability is the pilot default.
- Which browsers and storage retention policies qualify for authoritative offline grants? Until verified, use nonauthoritative replicas on unsupported devices.
- How long may rights remain inaccessible after device loss? The safety default is indefinite quarantine until recovery evidence exists.
- Which external receivers support durable idempotency and queryable outcomes? Define per-adapter guarantees and default unknown/manual reconciliation for others.
- How is stable request-home binding encoded, authenticated and retained through migration? Validate offline issuance and cross-peer routing before release.
- Which SQL dialect and compatibility level should follow the pilot? Base the choice on real applications and the embedded-engine evaluation.

The architecture records proposed mechanisms, alternatives and evidence needed to resolve these questions.
