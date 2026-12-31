# Decentralized relational database
## Technical architecture · Kruchten 4+1

**Draft 0.3 · 31 December 2026 · Proposed design with bounded model evidence**

Companion to the [product requirements](Decentralized-RDBMS-PRD.md). The diagrams describe logical responsibilities and proposed message flows. The protocols require implementation and fault testing before their production guarantees can be claimed. The [independent bounded reference model](../reference-model/VERIFICATION.md) supplies limited design evidence, not a production correctness proof.

| View | Primary reader | Question |
|---|---|---|
| Logical | Application and database engineers | What state, authority and promises does each actor own? |
| Process | Runtime and reliability engineers | How do concurrency, replication and recovery preserve those promises? |
| Development | Implementers | What do we build, import and isolate behind interfaces? |
| Physical | Operators and data owners | Which components and data may reside on which machines? |
| +1 Scenarios | Product, QA and reviewers | Which executions demonstrate or falsify each requirement? |

**Decision summary.** Use a portable Rust transaction core over embedded SQL. Give each actor an explicit conflict domain. Admit offline operations using exclusive authority, preallocated rights or a documented merge rule. Use replicated atomic commit for transactions requiring multiple live authorities. Keep O2, SliceFS and confidential execution behind optional adapters.

## 1. Logical view

### 1.1 Responsibilities

```mermaid
flowchart TB
    App[Application or agent] --> API[SQL and typed commands]
    API --> Plan[Plan reads, writes and predicates]
    Plan --> Policy[Check placement and capabilities]
    Policy --> Gate[Transaction admission]
    Gate --> Local[Local actor or delegated rights]
    Gate --> Multi[Participating authority groups]
    Local --> Store[Local SQL transaction]
    Multi --> Store
    Store --> Receipt[Decision and receipt]
    Store --> Log[Durable outbox]
    Log --> Sync[Peer synchronization]
    Sync --> Inbox[Stage and validate incoming records]
    Inbox --> Store
    Policy -.-> Room[Optional Digital White Room]
    Room -.-> Gate
```

| Object | Identity and lifecycle | Responsibility |
|---|---|---|
| Database | Stable database ID and authenticated genesis configuration | Defines schema versions, trusted issuers, replica membership rules and supported contracts. |
| Actor | Stable database, aggregate type and partition key | Serializes changes to an aggregate, including related tables and index entries. A physical node hosts many actors. |
| Authority | Actor or protected index range, generation and writer set | Names the only writers able to make particular decisions. A locator is a routing hint. |
| Grant | Issuer, holder, resource, unique allocation and restrictions | Confers a bounded right. Its consumption and transfer history determines the remaining amount. |
| Command | Database, principal, stable home authority, unique request token and canonical argument/target digest | Identifies one logical request across peers and generations. A conflicting digest under the same token is rejected by its home; an unverified peer cannot decide. |
| External effect | Committed transaction ID, effect ordinal, stable destination and payload digest | An immutable intent to a separately authorized receiver; delivery status is not the database decision. |
| Commit | Transaction ID, origin sequence, causal parents, rules version and atomic effects | Represents one business decision. Only authorized projections travel to subscribers. |
| Receipt | Request identity, outcome, transaction ID, causal frontier and durability scope | Allows a caller to distinguish committed work from pending synchronization. |

### 1.2 Where authority lives

Each invariant has a named conflict domain. A customer actor may own its orders while a separate normalized-name index owns username claims. A warehouse may consume delegated stock rights without controlling the inventory owner. A shared database file can contain many actors. Actor placement, replication membership and privacy ownership are independent.

| Operation | Required evidence before commit | Reconciliation |
|---|---|---|
| Append immutable event | Unique origin sequence and authorization | Union by event ID |
| Sell N units | Exclusive control of at least N available rights plus authority to create the order | Apply the complete transaction once |
| Claim a username | Exclusive key reservation or coordinated unique-index insertion under versioned normalization | Replicate the decided claim |
| Reference a deletable parent | Local common authority, durable reference permit blocking deletion, or coordinated parent check and child insert | Preserve the validated relationship |
| Edit a collaborative field | Declared CRDT semantics that preserve the promised outcome | Merge by the field type |
| Arbitrary conditional update | Protected read and write sets, absent keys and predicates | Apply the decided effects in the protected order |

**Ownership alone is insufficient.** With x and y initially zero, A can own x and set it to one after reading y as zero. B can own y and symmetrically set it to one. Both commits cannot be explained by a single serial execution. The planner must protect the read predicates too. Where a predicate cannot be scoped safely, lock a larger range or decline the operation.

### 1.3 Invariants and composition

1. **Finality.** Every acknowledged successful request maps to one durable logical effect. Reconciliation cannot turn it into a loser. Subsequent authorized changes have distinct request IDs.
2. **Conservation.** For a fixed supply Q, spent units plus available rights plus in-transit rights equal Q at every causally closed observation. Never count the same transfer at both endpoints. Every available quantity is nonnegative.
3. **Atomic visibility.** Each reader observes all relevant effects of a transaction or none. A subscriber applies its complete authorized projection and prerequisite evidence together.
4. **Convergence.** Replicas with identical subscription, rules and accepted history compute the same canonical state. Concurrent operations must commute under their declared semantics or have prior ordering evidence.
5. **Authority continuity.** A writer cannot resume from an old snapshot with spending power already used. Each grant has one nonforking issuer history and one serial spending history per holder.
6. **Policy continuity.** An opted-in placement or output restriction follows rows, derived columns, intermediate results, logs, checkpoints and recovery copies.

7. **Request-home uniqueness.** Only the stable home authority (or its safely transferred successor) may create a terminal decision for a request token. Replicas may return verified receipts without reexecuting. Binding a different home creates a different identity; separate business-key uniqueness is an application invariant.
8. **External-effect separation.** A committed external intent can be delivered, pending or unresolved independently of database finality. Never interpret a failed reply as proof of no effect.

These invariants are independent. In the bounded negative S9 trace, A and B each spend a valid local right for the same logical request, so conservation remains true while request-home uniqueness and finality fail. Deduplicating the order by request key during merge would hide, not undo, the second decision. Use an idempotent union of immutable authorized records for reconciliation, escrow for scarce-resource admission and stable home authority for exactly one terminal decision. Do not use last-writer-wins to resolve independently committed decisions.

A convergent operation needs an argument that all admissible concurrent effects preserve the invariant **and the outcome returned to the caller**. Invariant confluence alone does not prove serializability or preserve arbitrary return values. For instance, a receipt may promise five units sold. It cannot promise the latest global stock count while offline.

Classify the complete transaction, including triggers, secondary indexes and foreign keys. A serializable operation touching outstanding offline rights must honor the full outstanding allocation, or freeze and reconcile those grants before proceeding. A quorum cannot revoke outstanding offline authority by changing a generation number. Configure unsupported combinations to fail closed.

## 2. Process view

### 2.1 Local command execution

Run a bounded actor mailbox per active partition. Serialize mutation admission and persistence in the same local database transaction. A worker may speculate against a snapshot, then revalidate every dependency before publishing. Never await a remote call with a local SQL write transaction open.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Actor
    participant D as Embedded SQL
    participant P as Peer
    C->>A: Submit sale with stable request ID
    A->>D: Begin and look up request
    alt Existing final decision
        D-->>A: Stored receipt
    else New authorized sale
        A->>D: Check rights and consume five
        A->>D: Insert order, receipt and signed outbox record
        A->>D: Commit with required durability
        D-->>A: Durable outcome
    end
    A-->>C: Return same final receipt
    A->>P: Send pending records asynchronously
    P->>P: Validate dependencies and apply atomically
    P-->>A: Acknowledge durable frontier
```

If validation fails, discard the uncommitted work. A deferred command reserves no rights and can be retried against new evidence. A definitive rejection closes that request. If the reply disappears after a possible commit, return UNKNOWN until the original authority resolves it. A lost client connection cannot trigger a second sale at another disconnected writer. The request token carries an authenticated stable home-domain designation bound at issuance (database, principal, home domain, opaque operation ID); persist the token before submission. P0 static assignments define accepted home mappings. At first valid admission, the active home durably binds the canonical target and argument digest, including when the request is deferred for lack of rights. This binding is nonterminal and consumes no rights; a later changed digest is refused without altering the original binding or decision. The home records terminal outcomes once. Never derive a new home from a retry's receiving node or changed payload; reject unverified homes and use an explicit exclusive reservation protocol if a future dynamic issuance mode is added. A non-home peer may forward, return a verified receipt, or report deferred/unknown; absence of a local row is not proof of rejection. Preserve receipt/digest evidence through authority migration and compaction. A different token is a different request, not automatically deduplicated by business intent.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Stable home A
    participant B as Peer B
    C->>A: Submit stable request token T
    A->>A: Atomically commit receipt T
    A--xC: Reply lost
    Note over A,B: Partition, B holds independent stock rights
    C->>B: Retry same T
    B-->>C: Unknown or deferred, no debit
    Note over A,B: Connectivity restored
    C->>B: Lookup T
    B->>A: Fetch verified decision
    A-->>B: Original receipt
    B-->>C: Original receipt, no reexecution
```

**Minimal local tables**

| Relation | Key and critical fields |
|---|---|
| actor_head | actor ID, authority generation, last sequence, previous digest |
| grants | grant ID, resource, holder, initial amount, cumulative consumption |
| transfers | transfer ID, source grant, destination, amount, causal parent |
| requests | stable home domain, principal and request token (unique within database), canonical target/input digest, decision, receipt |
| commits | transaction ID, unique origin and sequence, parent references, schema and operation versions, effect manifest |
| outbox / inbox | transaction ID and subscription, payload, delivery or staging state |
| external_intents (P1) | stable effect ID, transaction ID, destination, payload digest, immutable authorized intent, delivery ledger |
| applied | projection ID and transaction ID, durable applied frontier |
| intents / decisions | transaction ID, participant set digest, locked ranges, staged effects and terminal decision |

Store business rows, rights consumption, sequence advancement, receipt and outbox in one transactional store. Never acknowledge based on an in-memory CRDT mutation or on two unrelated successful file writes. Maintain a recoverable idempotency record through compaction. External hooks consume a separate committed outbox with downstream idempotency keys. No raw external I/O is available inside the guest or SQL commit.

### 2.1.1 External effects and ambiguous delivery (P1)

Derive a stable effect ID from database/transaction identity, effect ordinal and destination; store canonical payload digest and authorization separately. Insert the effect intent within the same SQL commit as the business decision. A dispatcher may only act for committed authorized intents. Persist a delivery attempt before sending, bound retry/backoff, and record a receiver receipt or verified lookup with its effect ID. A receiver must enforce durable idempotency and reject conflicting payloads under the same effect ID for an exactly-once *logical* effect guarantee. Delivery can remain pending after the database is committed. A qualified adapter may retry the same immutable intent after response loss; an unqualified/non-idempotent receiver that cannot establish the outcome transitions to UNKNOWN and halts automatic retry. A replacement dispatcher must not send an unresolved non-idempotent attempt; authorization may expire before dispatch and must be rechecked. Operator reconciliation or a new compensation command cannot rewrite original database history. Do not claim delivery exactly once in general or simulate this by simply suppressing effects.

```mermaid
stateDiagram-v2
    [*] --> Pending: Atomic database commit with intent
    Pending --> Attempting: Authorized durable attempt
    Attempting --> Delivered: Verified receiver receipt
    Attempting --> Pending: Safe idempotent retry
    Attempting --> Unknown: Ambiguous unsafe retry
    Unknown --> Delivered: Verified reconciliation
    Unknown --> Refused: Verified non-delivery, explicit closure
```

Fault-test these states against a fake receiver, not a real payment or messaging system. Test crash before commit, before dispatch, after receiver acceptance and before local acknowledgment, restart, stale dispatcher and duplicate delivery. Database receipt and external delivery ledger remain independently inspectable.

### 2.2 Rights transfer and peer reconciliation

A holder derives spendable rights from its initial allocation plus accepted inbound transfers less durable outbound transfers and local consumption. Only the holder can increase its own consumption or outgoing transfer counters. Use checked integer arithmetic. Validate each transfer against a fixed genesis and the sender's unbroken sequence.

```mermaid
sequenceDiagram
    participant A as Holder A
    participant B as Holder B
    A->>A: Debit transferable rights and persist transfer T
    Note over A,B: T is in transit and unavailable to A
    A->>B: Deliver T with issuer and causal evidence
    B->>B: Validate and credit once by transfer ID
    B--xA: Acknowledgment lost
    A->>B: Redeliver T
    B-->>A: Return existing durable acknowledgment
    B->>B: Spend using T as a causal dependency
```

A timeout never restores the sender's rights. A lost recipient can strand capacity. Restoring a backup requires an independently verified current frontier or a read-only recovery mode. A sole offline writer that can be cloned or rolled back cannot safely hold scarce grants under this design.

Peers exchange scoped frontier summaries, fetch gaps through authenticated streams and stage out-of-order records. Verify origin, chain, dependencies, grant lineage, effect schema and membership applicable at issuance. Missing evidence causes staging. A fork causes quarantine and an operator alert. Detection alone cannot preserve both conflicting promises. Sensitive grants require trusted nonforking state or online quorum decisions.

Apply validated effects and advance the frontier in one SQL transaction. Never re-execute a historical SQL predicate against newer state. Use periodic anti-entropy to recover missed gossip. Bound inbox bytes per principal and apply backpressure before accepting local work that cannot be persisted. A checkpoint records the causal frontier, rules versions, rights and deduplication state. A returning peer must reconcile unsent operations before replacing its local state. Retain unresolved dependencies and grants even after ordinary history compaction.

### 2.3 Coordinated serializable execution

For P1 use rigorous two-phase locking over keys, gaps and ranges with a replicated transaction record. Each participating authority group maintains a consensus log. A deterministic participant group hosts the decision for that transaction. No global sequencer or dedicated coordinator is required.

```mermaid
sequenceDiagram
    participant I as Initiating peer
    participant M as Decision group
    participant A as Actor group A
    participant B as Actor group B
    I->>M: Register transaction and participant digest
    I->>A: Lock and validate first domain
    I->>B: Lock and validate next domain
    A->>M: Durable prepared vote
    B->>M: Durable prepared vote
    alt All required votes match
        M->>M: Replicate COMMIT once
    else Refusal or authorized cancellation before decision
        M->>M: Replicate ABORT once
    end
    M-->>A: Deliver decision
    M-->>B: Deliver decision
    M-->>I: Return outcome if reachable
    Note over A,B: Prepared participants recover by querying M
```

- Freeze the participant list and request digest before prepare. Acquire locks in canonical domain and range order. Restart uncommitted planning if a dynamic dependency expands the set.
- Persist prepared intents and lock ownership before voting. Rebuild those locks before serving after failover. Release them only after applying the unique durable decision. A prepared participant cannot abort on its own timeout.
- A replacement manager reads the same replicated record. Consensus serializes abort and commit proposals. A missing quorum may block progress indefinitely. Never treat absence of a reply as proof of abort.
- Readers encountering unresolved intents wait or resolve the decision. Serializable distributed reads acquire compatible locks across all relevant domains. Convergent reads use a common causally closed frontier with retained versions or wait. Independently reading the latest row at every peer can fracture an order.
- A replicated group transfers membership using the chosen consensus library's safe reconfiguration protocol. A single disconnected writer requires explicit surrender with its last durable sequence and outstanding grants reconciled. Directory records alone cannot authorize failover.

### 2.3.1 Actor discovery and fenced migration

Resolve a stable actor/home domain to a location through authenticated directory hints, peer discovery or local routing cache. The location is not the authority. Validate generation, current writer membership, grant and prior handoff evidence before accepting a write; a stale, unauthenticated or uncertain location can only redirect with verified evidence or return unavailable. A migration transfers the complete authoritative state: committed frontier, receipts/request-home deduplication, outstanding grants, pending effect ledger, schema/rule versions, prepared locks and decisions. Snapshot staging is nonauthoritative. Activate only after commitment of safe reconfiguration or explicit surrender by the previous unique offline authority and reconciliation of outstanding grants. Never infer reclamation from a TTL, timeout or disconnected device. A quorum-backed group may change membership using its proven reconfiguration protocol; a disconnected single holder requires surrender or independent evidence that no unaccounted spend can survive. A crashed migration recovers the recorded phase, not a new owner election based on routing.

```mermaid
sequenceDiagram
    participant O as Old authority
    participant N as Candidate host
    participant R as Routing peer
    O->>N: Stage checkpoint, receipts and frontier
    Note over O,N: Candidate cannot acknowledge writes
    O->>O: Fence/surrender or commit safe quorum transition
    O->>N: Verified handoff plus final delta
    N->>N: Verify complete state and activate new generation
    N->>R: Publish authenticated routing hint
    R->>N: Retry existing token T
    N-->>R: Existing receipt, no reexecution
```

The bounded model distinguishes the order-home domain from the escrow-holder domain. Moving a request home does not automatically relocate or recreate a stock grant held by a different actor: spending power moves only through explicit authorized transfer/reconciliation. The modeled surrender path persists a nonauthoritative staged checkpoint, fences the old home at its final frontier, transfers durable final-frontier evidence and activates the new epoch only once its full causal history and request bindings/receipts are installed. An incomplete handoff blocks progress; the logical home and receipt identities remain unchanged. This is a model of single-writer surrender, not a proof of quorum reconfiguration or physical grant-holder migration.

The transition must never grant overlapping write authority. If evidence is incomplete, progress stops; valid old committed effects remain interpretable and replay exactly once. Epoch fencing blocks *new* stale writes but cannot revoke an outstanding offline grant. S12 qualifies all failure phases.

### 2.4 Optional sovereign execution

First filter candidate execution sites by binding policy, then optimize locality and cost. Local computation is a performance option for ordinary tables. With an owner restriction, every operator, spill file, index, cache and output path must satisfy that restriction. The default deployment has no mandatory data classification.

```mermaid
flowchart TD
    Q[Query fragment] --> P{Placement restrictions enabled?}
    P -->|No| F[Choose allowed low-cost site]
    P -->|Yes| L{Can owner-local execution suffice?}
    L -->|Yes| O[Execute at owner and filter outputs]
    L -->|No| G{All required inputs delegatable?}
    G -->|No| X[Refuse this plan]
    G -->|Yes| W[Authorize contract and verify fresh room]
    W --> D[Run bounded workload and declassify]
    D --> V[Validate candidate effects at actor authorities]
    V --> T[Use ordinary transaction admission]
```

Use the O2 Digital White Room RFC v0.1, sections 9, 10, 19–27, 43, 54 and 62–64. PRIVATE_LOCAL cannot enter a room. PRIVATE_DELEGATABLE requires an explicit input grant. Bind workload, query plan, policy, recipients, room identity, evidence, nonce and lease. Release inputs only after every required participant verifies the environment. The room receives scoped handles and has no ambient network or persistent-write authority.

A room may produce recipient-specific approved results or proposed mutations. Bind proposals to the request ID, input versions, contract, room instance and validity bounds. A durable actor validates the approval and current versions before admitting a mutation. Expiry before admission requires fresh authorization. A room cannot own the only decision record. After a decision, recovery uses authorized durable evidence even when the room has been destroyed. Release commit-dependent business results only after the decision. A fresh room gets a new identity, while retries preserve the business request ID.

Keep confidential inputs and intermediate state out of shared logs, gossip, public content addresses and crash dumps. An approved result can itself reveal information. Enforce recipient, cardinality, precision and repeat-query limits outside the workload. Attestation establishes a measured environment under a specified trust model. It cannot establish algorithm correctness or prevent double spending by itself.
## 3. Development view

### 3.1 Proposed Rust workspace

Arrows show source dependencies. Host adapters implement ports owned by the portable core. Standalone builds must pass CI with optional integrations disabled.

```mermaid
flowchart TB
    Native[Native host] --> Runtime[Actor runtime]
    Browser[Browser worker host] --> Runtime
    Runtime --> Planner[SQL planner and command registry]
    Runtime --> Sync[Replication and recovery]
    Runtime --> Tx[Transaction admission]
    Planner --> Model[Types, rules and ports]
    Sync --> Model
    Tx --> Model
    Storage[Embedded SQL adapter] --> Model
    Network[libp2p adapter] --> Model
    Raft[Consensus adapter] --> Model
    Plugins[O2, DWR and SliceFS adapters] --> Model
    Sim[Deterministic test host] --> Runtime
```

| Module | Owns | Constraint |
|---|---|---|
| model | Canonical records, typed effects, versioned rules, errors, storage and transport traits | No native sockets, OS threads, wall-clock reads or O2 dependencies |
| transaction | Admission, rights accounting, conflict detection and decision state machine | Pure transition logic with explicit durable actions |
| runtime | Actor activation, mailboxes, cancellation and resource limits | Never expose direct SQL writes that bypass registered admission |
| sql | Binding, constraints, plan classification, local execution and explain | Reject unknown write paths. Include generated effects in validation. |
| replication | Scoped logs, frontier exchange, staging and checkpoints | Gossip hints are disposable. Durable gap repair is required. |
| hosts | Native executor, browser worker, WASM imports, storage and networking | Supply volatile time and I/O through injected interfaces |
| integrations | Optional O2 capabilities, DWR, SliceFS and external SQL providers | No implicit privilege elevation when an adapter is missing |

### 3.2 Build versus reuse

The linked projects are candidates. Pin exact revisions, review licensing and transitive dependencies, and verify browser compatibility before selection.

| Component | Proposed use | Qualification or fallback |
|---|---|---|
| [SQLite](https://sqlite.org/wasm/doc/trunk/persistence.md) and [Turso](https://github.com/tursodatabase/turso) | Start with SQLite native and WASM in a worker. Evaluate Turso for a Rust-native engine. | Crash-test atomic receipts, quota failure and multi-tab writer exclusion. SQLite changesets alone lack business semantics. |
| [libp2p](https://github.com/libp2p/rust-libp2p) | Native authenticated streams and discovery. Browser host may inject js-libp2p. | Verify cross-language wire fixtures, reconnect and relay paths. Keep DHT and gossip outside authority decisions. |
| [p2panda](https://github.com/p2panda/p2panda) | Evaluate core signed operations and sync over the transport port. | Check sequence, fork handling, scoped log disclosure and WASM build. Do not inherit retrospective revocation semantics. |
| [Loro](https://github.com/loro-dev/loro) or [Automerge](https://github.com/automerge/automerge) | Select one for optional collaborative columns. | Verify deterministic merge, pending dependencies, restart and export boundaries. Keep SQL receipts authoritative. |
| [escrow-crdt](https://docs.rs/escrow-crdt/) and [bcounter](https://github.com/kostja/bcounter) | Compare rights arithmetic against an independent reference model. | Audit overflow, allocation identity, membership change and restored writer behavior before reuse. |
| [OpenRaft](https://github.com/databendlabs/openraft) | Replicate P1 authority and decision groups on native hosts. | Verify durable vote, log and snapshot integration. Cross-group atomic commit remains application work. |
| [Wasmtime](https://github.com/bytecodealliance/wasmtime) and browser WebAssembly | Execute registered procedures using a common capability ABI. | Pin module version, deterministic host inputs and resource limits. Deny raw networking and storage imports. |
| [DataFusion Federation](https://github.com/datafusion-contrib/datafusion-federation) | Evaluate native query pushdown after P0. | Verify privacy-aware placement, snapshot propagation and projection limits. Keep a small browser plan executor. |
| [Turmoil](https://github.com/tokio-rs/turmoil) and [Loom](https://github.com/tokio-rs/loom) | Test distributed failures and local concurrency respectively. | Replay seeds in CI and compare to the independent state model. |
| [SliceFS](https://github.com/o2alexanderfedin/slicefs) | Optional immutable checkpoint and authorized snapshot transfer. | Pin live roots during GC. Verify restore and durability before considering a live database VFS. |

**Custom implementation scope.** Build the admission rules, grant lifecycle, transaction manifests, atomic SQL materialization, cross-mode conflict handling and cross-actor recovery. Use [Antidote SQL](https://github.com/AntidoteDB/antidote_aql), [Synql](https://github.com/coast-team/synql) and [Orleans transactions](https://dotnet.github.io/orleans/docs/implementation/transactions/) as design references. Audit any actual code port separately.

### 3.3 Public interface and versioning

Expose submit, explain, lookup, read-at-frontier, transfer-rights and inspect-peer operations. Accept the full stable home-bound token for submit and lookup; expose optional P1 delivery status and reconciliation separately from commit outcome. Explain describes expected admission without reserving anything. Revalidate at execution. Use canonical integers, explicit scale for decimal quantities, versioned collation and normalized key encodings. Keep protocol, schema, procedure and grant-policy versions separate.

For an incompatible migration, stop issuing affected grants, drain or explicitly account for outstanding rights, checkpoint the old frontier and install new rules through the appropriate authority. Retain historical decoders. An unknown record version is staged. Never discard a valid old commit because a newer schema exists.

## 4. Physical view

### 4.1 Standalone deployment

```mermaid
flowchart TB
    subgraph EdgeA[Browser device A]
        W[Worker and Rust WASM] --> O[SQLite on OPFS]
    end
    subgraph EdgeB[Native device B]
        R[Rust actor host] --> S[Local SQL and outbox]
    end
    W <-->|Authenticated peer stream| R
    W -.-> Relay[Optional connectivity relay]
    Relay -.-> R
    subgraph G[Optional P1 authority group]
        N1[Native replica 1] --- N2[Native replica 2]
        N2 --- N3[Native replica 3]
        N3 --- N1
    end
    R -->|Coordinated request| N1
    W -->|Reachable group member| N2
```

The two edge devices can complete P0 with independent local grants. The three replicas illustrate one P1 crash-fault group. Two of three must be available for majority progress. Other domains may use independent groups. Place voting replicas in independent failure domains. A sleeping browser can submit or host eligible offline work. Avoid making it an indispensable voter.

| Failure | Safe behavior | Recovery |
|---|---|---|
| Browser suspended or disk full | No acknowledgment before durable commit | Reopen store, inspect receipt and resume outbox |
| Local database erased | Sole-copy work can be lost and grants become uncertain | Restore verified replicas or quarantine. Never reissue from a stale snapshot. No recoverable evidence means UNKNOWN/recovery unavailable, not a definitive rejection. |
| Worker restart with intact storage | Existing committed receipt and spent balance survive qualified persistence | Reopen, verify storage identity and replay same request token. |
| Stale backup or cloned offline device | Cannot establish nonforking grant history from local state alone | Restore as nonauthoritative/read-only until independently verified frontier and authority; deny scarce offline authorization on unsupported hosts. |
| Relay or DHT unavailable | Existing direct connections and authorized local commands continue | Rediscover and verify current membership before routing |
| Decision quorum lost | Block conflicting prepared work | Reconstruct locks and query the decision when quorum returns |
| Malicious or cloned rights holder | Trust assumption violated. Signatures may reveal a fork after the fact. | Disable scarce offline rights for this class of device. Require a suitable trusted authority or online agreement. |

### 4.1.1 Native/browser recovery qualification

Select a pinned SQLite version and OPFS VFS, control profile and worker lifecycle explicitly, and record independent durable-copy count at acknowledgment. Use an isolated synthetic browser origin for destructive tests. Arm A restarts the worker with storage intact after committing a one-right sale and losing its reply: recover the original receipt and zero available rights. Arm B destroys only the isolated origin after commit but before external sync, then starts a fresh instance. A fresh database cannot know the previous effects; if a prior token/grant is presented, report unavailable recovery and refuse regrant/spend absent authoritative reconciliation. The device cannot safely self-enroll as a replacement authority. Browser persistent-storage permission is not a replica. A wholly restored or cloned offline profile can be indistinguishable from its old state without nonforking hardware or independent verification. Do not claim physical-loss recovery, rollback detection or Byzantine double-spend safety on that host. See [#28](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/28).

### 4.2 Optional sovereign deployment

```mermaid
flowchart LR
    subgraph OwnerA[Owner A]
        A[Private SQL] --> HA[Capability host A]
    end
    subgraph Joint[Leased verified room]
        J[Approved WASM] --> D[Output policy]
    end
    subgraph OwnerB[Owner B]
        B[Private SQL] --> HB[Capability host B]
    end
    HA -->|Granted minimum| J
    HB -->|Granted minimum| J
    D -->|Approved proposal A| HA
    D -->|Approved proposal B| HB
```

Only the permitted projections enter the room. Neither owner receives the other's raw input. The hosts retain their own authorized evidence and ordinary commit state. A browser WASM sandbox alone does not provide confidentiality from its host. A profile requiring attestation needs an approved independent verification mechanism. Evaluate [Confidential Containers guest components](https://github.com/confidential-containers/guest-components) and [Trustee](https://github.com/confidential-containers/trustee) for the initial TEE profile. Avoid a mandatory common key broker.

## 5. +1 view · Scenarios and verification

Use these traces as integration fixtures. The scenario IDs are stable across the PRD and this document.

| Scenario | Requirements | Execution and observable oracle |
|---|---|---|
| S1 · Offline sale | R01, R03, R04, R06 | A holds six rights and B holds four. Partition both. Execute the same registered WASM sale on browser and native hosts for five and four units respectively. Restart. Each order and receipt remains visible locally. No synchronous network call occurs. |
| S2 · Transfer under message loss | R02, R04, R05, R07 | B requests one more unit and gets deferred. A transfers its last unit. Drop the acknowledgment and replay the transfer. B retries the sale once. After sync there are three confirmed sales, ten spent, zero remaining and zero in transit. |
| S3 · Interrupted replay | R03, R05, R07 | Deliver B's last sale before its transfer. Stage it. Crash during materialization, then redeliver every record twice. Assert no visible partial order, one application per ID and matching frontiers. |
| S4 · Serializable conflict | R08, R09, R11 | Concurrently claim one normalized name and race a range insert against a protected absence check. Run the x/y skew example. Verify the serial history, including read results, or a precommit refusal. |
| S5 · Ambiguous reply | R01, R02, R03 | Terminate the origin after durable commit but before responding. Retry under the same ID and then under that ID with different arguments. Return the original receipt once logically and reject the altered request. |
| S6 · Manager failure | R08, R09, R11 | Kill the initiator and decision leader before prepare, after one vote, after all votes and after the decision. Read during recovery. No mixed outcome is visible. On recovery all participants follow one terminal record. |
| S7 · Old writer returns | R04, R07, R10 | Disconnect a holder with outstanding rights. Attempt reassignment and schema upgrade. Prevent unsafe reuse. Reconcile the valid delayed sale, surrender authority, compact and rejoin. No duplicated rights or receipt loss. |
| S8 · Joint private query | R12, R13 | First run the ordinary query with no plugin. Enable restrictions, refuse PRIVATE_LOCAL input, then authorize eligible projections. Expire a room before admission and again after decision. The first attempt requires fresh authorization. The second resolves by receipt with no room restart. |
| S9 · Cross-peer retry | R14 | A commits T, reply lost; B is disconnected with its own rights. Repeat T simultaneously and with altered target/arguments. Only home may decide; no second debit. Reconnect/lookup returns original receipt. [#29](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/29) |
| S10 · Origin loss and restore | R15 | One-right browser fixture: intact worker restart returns original receipt. Separately erase isolated synthetic origin before sync and reopen; mark unknown/unavailable, no regrant or stale-backup writes. [#28](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/28) |
| S11 · External effects | R16 | Fault-inject before commit, after commit and after fake receiver accepts before acknowledgment. Durable effect ID deduplicates qualified receiver; non-idempotent ambiguous delivery halts; commit untouched. [#26](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/26) |
| S12 · Fenced actor migration | R17 | Crash at every migration phase; attempt stale route and old writer; verify no overlapping authority, old decisions/dedup retained and delayed valid effects apply once. [#27](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/27) |

### Verification sequence

```mermaid
flowchart LR
    Model[Bounded state model] --> Sim[Seeded fault simulation]
    Sim --> Hosts[Native and browser fixtures]
    Hosts --> Network[Partition and recovery tests]
    Network --> Review[Release evidence]
```

Model check conservation, monotone decisions, single-use transfers, causal closure, cross-peer request-home uniqueness and nonoverlapping ownership. Test external delivery against an independent receiver ledger; distinguish unknown from a definitive refusal. For storage-loss tests, assert absence of new authority rather than impossible recovery of destroyed sole-copy evidence. Model network delay, duplicate delivery and restart independently. Test liveness only with eventual connectivity, available authorities and surviving storage. For serializable cases, capture invocation, response, predicate results and writes, then check for an admissible serial ordering. For convergence, compare normalized authorized projections and grants after delivery drains. A matching final checksum cannot reveal a transient fractured read, so assert invariants at every transition.

**Current executable-model evidence.** [Verification report](../reference-model/VERIFICATION.md) · [machine-readable results](../reference-model/evidence/verification.json) · [PR #31](https://github.com/o2alexanderfedin/decentralized-rdbms/pull/31).

| Evidence | Result |
|---|---:|
| Exhausted finite profiles (two peers, three rights) | 7 |
| Reachable states across profiles | 95,656 |
| Checked transitions | 1,046,411 |
| Constructive repair cuts | 11,957 |
| Correct-model safety violations | 0 |
| Detected negative controls | 9 / 9 |
| Directed regression tests | 14 / 14 |

The reference model independently checks conservation, atomic visibility, monotone receipts, causal closure, stable request-home uniqueness and fenced surrender on each edge. The S9 traces show why idempotent replication and conserved escrow do not establish request finality without exclusive home admission. The repair oracle is conditional on recovery and eventual delivery; it is not a proof of progress under permanent partition. A larger all-combinations graph was not completed. This evidence is restricted to the seven documented profiles and the tested single-writer home migration. Production storage, cryptography, native/browser faults, sole-copy loss, holder/quorum migration, external effects, arbitrary distributed SQL and the 10,000 seeded multi-peer schedules still require qualification. Reproduce locally with `sh reference-model/check.sh`.

Collect admission reason, request outcome, commit latency, durable copy scope, pending dependency count, oldest prepare, grant utilization and bytes per synchronized transaction. Keep sensitive identifiers out of public metrics. Attach seeds, dependency versions, host configuration, observed failures and benchmark distributions to each release review.

## 6. Evidence and unresolved risks

- [Highly Available Transactions](https://www.vldb.org/pvldb/vol7/p181-bailis.pdf) and [Coordination Avoidance](https://arxiv.org/abs/1402.2237) establish the limits behind the two contracts.
- [Indigo](https://www.dpss.inesc-id.pt/`rodrigo/indigo_eurosys15.pdf) and [bounded counters](https://arxiv.org/abs/1503.09052) motivate moving coordination to the allocation of rights.
- [RAMP](https://people.eecs.berkeley.edu/`alig/papers/ramp.pdf) informs atomic visibility. [Consensus on Transaction Commit](https://arxiv.org/abs/cs/0408036) informs durable decision recovery. The proposed integration still needs a proof and failure tests.
- The optional profile follows Alexander Fedin's *Digital White Room Protocol*, draft 0.1, and *O2 Vision Whitepaper*, section 8.2. It introduces no dependency on these documents for standalone operation.

Open decisions include the supported storage durability profiles, browser anti-rollback assumptions, maximum offline grant lifetime, multi-owner validation evidence and the cost of consistent snapshots. Establish these through the P0 experiments before allowing high-value offline grants. No adversarial offline double-spend guarantee is claimed.
