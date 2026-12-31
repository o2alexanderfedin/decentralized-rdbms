# Offline grants and permanent peer loss

These proposals supplement the [architecture](Decentralized-RDBMS-Architecture.md#231-actor-discovery-and-fenced-migration). The linked issues track decisions and implementation. The acceptance criteria below are a snapshot for review.

Original drafts by Hope (AI). Reviewed against [94b732e](https://github.com/o2alexanderfedin/slicesql/tree/94b732ecb7a44b5df2b81ea4173a8cfb323b1455).

## [#32 · Define an operator write-off for a permanently lost grant holder](https://github.com/o2alexanderfedin/slicesql/issues/32)

A robot takes 3 of 10 parts offline and disappears. The issuer can account for 7. It cannot tell whether the robot sold zero, one, two or all three. The [grant protocol](https://github.com/o2alexanderfedin/slicesql/blob/94b732ecb7a44b5df2b81ea4173a8cfb323b1455/docs/Decentralized-RDBMS-Architecture.md?plain=1#L184) allows stranded capacity. The [migration rules](https://github.com/o2alexanderfedin/slicesql/blob/94b732ecb7a44b5df2b81ea4173a8cfb323b1455/docs/Decentralized-RDBMS-Architecture.md?plain=1#L220-L224) constrain reassignment. How should an operator close the incident while preserving valid offline receipts?

**Proposed decision**

A write-off records unresolved exposure. It grants no spending authority. Separately define who can authorize recovery, what proves the old writer can no longer spend, and how to establish the final balance. A destroyed device alone cannot establish whether earlier sales survive elsewhere. Record any genuinely new stock as a separate inventory addition.

**Acceptance criteria**

- [ ] Persist an idempotent audit entry with operator, reason, evidence reference, grant ID, last verified frontier and unresolved quantity. Replaying the entry, expiring a timer or restarting adds zero rights.
- [ ] Show available rights, stranded exposure and written-off exposure separately. Count each unit once. Label unknown remote balances as estimates or upper bounds.
- [ ] With 3 of 10 written off, the issuer can spend at most 7. Deliver one earlier valid sale twice. Preserve the receipt, recognize one sale, reduce unresolved exposure to 2 and leave issuer availability unchanged.
- [ ] Require separate proof and authorization for recovery. Reject a second recovery using the same evidence. Document whether independent evidence is supported for sole holders and reconcile the wording with [#13](https://github.com/o2alexanderfedin/slicesql/issues/13).
- [ ] Inject an erroneous replacement followed by a conflicting valid sale as a negative test. Report the shortage and preserve the receipt and audit history. Never silently offset the deficit or retract the sale.

Related issues include [#5](https://github.com/o2alexanderfedin/slicesql/issues/5), [#10](https://github.com/o2alexanderfedin/slicesql/issues/10), [#13](https://github.com/o2alexanderfedin/slicesql/issues/13), [#27](https://github.com/o2alexanderfedin/slicesql/issues/27) and [#28](https://github.com/o2alexanderfedin/slicesql/issues/28).

## [#33 · Check survivor progress and stranded rights when one peer never returns](https://github.com/o2alexanderfedin/slicesql/issues/33)

The [repair continuation](https://github.com/o2alexanderfedin/slicesql/blob/94b732ecb7a44b5df2b81ea4173a8cfb323b1455/reference-model/verify.py#L72-L106) restores both peers and the link. Keep that check. Add a second continuation that answers which requests a surviving peer can resolve using only its durable state, as distinct from [eventual repair](https://github.com/o2alexanderfedin/slicesql/blob/94b732ecb7a44b5df2b81ea4173a8cfb323b1455/docs/Decentralized-RDBMS-Architecture.md?plain=1#L430).

**Acceptance criteria**

- [ ] From each distinct durable state and inbox across all seven profiles, run both loss directions independently. Keep the lost peer down and forbid new deliveries. Apply locally ready records to a fixed point. Allow successor activation only with the required evidence.
- [ ] Probe each configured lookup and submission independently from the resulting state. Separate terminal receipt replay from new decisions. Report committed, rejected, deferred, unknown and digest-mismatch outcomes. Verify retry identity and conservation.
- [ ] B may decide new home-B sales within its rights. When B is lost, A retains home-A authority only in phases 0 and 1. A fenced in phase 2 or later cannot resume. A surviving replica can still replay a matching terminal receipt without authority for new decisions.
- [ ] When A is lost, B cannot activate home-A in phases 0–2. In phase 3, require the durable certificate and complete applied frontier after processing the inbox. Phase 4 already has B active. Changing request-home authority does not move A’s grant balance.
- [ ] Account separately for survivor rights, inaccessible holder rights, pending transfers and spent units. A received transfer with missing dependencies stays blocked. Credit a locally applicable transfer once. Keep explorer-only totals separate from what an operator can know.
- [ ] Save replayable traces for loss of A in phases 0–4, including both blocked and inbox-assisted phase 3. Include loss of B after A fences and a receipt replay by a non-home peer.
- [ ] Include failing controls for premature activation and unauthorized credit. Keep the existing recovery check green.

**Exploratory results at 94b732e**

A temporary probe enumerated 11,957 distinct cuts summed across profiles, normalizing transient fault flags, and tested 23,914 loss cases. It applied queued records in append order, tried B activation where applicable and independently probed configured requests. With A lost in phase 3, B activated in 1,568 cases, including 670 that needed inbox records. The remaining 928 lacked frontier records. These are bounded state counts, not probabilities. The probe did not enumerate all future survivor schedules or produce the proposed regression fixtures.

Related issues include [#2](https://github.com/o2alexanderfedin/slicesql/issues/2), [#11](https://github.com/o2alexanderfedin/slicesql/issues/11), [#27](https://github.com/o2alexanderfedin/slicesql/issues/27) and [#29](https://github.com/o2alexanderfedin/slicesql/issues/29).

## [#34 · Specify offline grant expiry, clock trust and late receipt handling](https://github.com/o2alexanderfedin/slicesql/issues/34)

[Maximum offline grant lifetime](https://github.com/o2alexanderfedin/slicesql/blob/94b732ecb7a44b5df2b81ea4173a8cfb323b1455/docs/Decentralized-RDBMS-Architecture.md?plain=1#L441) remains open. [Reclamation by TTL](https://github.com/o2alexanderfedin/slicesql/blob/94b732ecb7a44b5df2b81ea4173a8cfb323b1455/docs/Decentralized-RDBMS-Architecture.md?plain=1#L224) is prohibited. Define what a deadline can enforce when the holder is offline and the issuer cannot observe commit time.

**Proposed decision**

Separate holder admission, issuer accounting and receipt verification. A local timestamp alone cannot prove that a disconnected sale preceded expiry. Specify which environments can enforce a hard deadline and which can only offer an advisory limit. Where a hard deadline is required, stop new spending whenever validity cannot be established.

**Acceptance criteria**

- [ ] Define the lifetime start, time source, drift and uncertainty bounds, exact deadline boundary, and atomic admission check. Cover a transaction that starts before expiry and commits afterward.
- [ ] Test slow clocks, rollback, suspend, reboot, clock reset and stale backup restoration. Document behavior when trusted time cannot be recovered. Require renewed evidence before resuming hard-deadline spending.
- [ ] Deliver a valid pre-expiry sale after expiry, then duplicate it. Preserve the original final receipt and apply its effect once. Keep lookup and replay available after new admissions stop.
- [ ] Compare two otherwise identical records with the same claimed timestamp, one actually committed late. Identify the evidence that distinguishes them or explicitly document the limit. Define how unverifiable records are flagged and reconciled without silently revoking acknowledged sales.
- [ ] Assert that holder expiry, issuer expiry and clock changes never increase issuer availability. Require separate reconciliation and safe retirement under [#13](https://github.com/o2alexanderfedin/slicesql/issues/13).

Related issues include [#5](https://github.com/o2alexanderfedin/slicesql/issues/5), [#13](https://github.com/o2alexanderfedin/slicesql/issues/13), [#27](https://github.com/o2alexanderfedin/slicesql/issues/27) and [#28](https://github.com/o2alexanderfedin/slicesql/issues/28).
