# <img src="docs/assets/slicesql-logo.svg" alt="SliceSQL — Decentralized RDBMS" width="480">

Design and implementation backlog for a peer-to-peer relational database in Rust. The database engine is in the design phase.

[Product requirements](docs/Decentralized-RDBMS-PRD.md) · [4+1 architecture and scenarios](docs/Decentralized-RDBMS-Architecture.md) · [Implementation backlog](https://github.com/o2alexanderfedin/decentralized-rdbms/issues)

## Executable verification

[Independent reference model and reproducible verification report](reference-model/README.md) for escrow rights, stable-home retries, causal replay and fenced handoff.

## What can commit offline?

A disconnected shop can sell stock covered by its local grant. The sale, inventory change, receipt and outgoing record commit together. Once the grant is exhausted, another sale must wait for more rights. Reconnection delivers committed sales without revoking receipts.

Actors admit offline writes under exclusive authority, conserved rights or a proven merge rule. Authorized replicas converge after exchanging complete histories. Operations such as competing claims on the same unique name require coordination before success. Global serializability across arbitrary disconnected writes is outside the contract.

## Delivery plan

| Milestone | Demonstration |
| --- | --- |
| [P0 — Offline vertical slice](https://github.com/o2alexanderfedin/decentralized-rdbms/milestone/1) | Run an approved WASM sale at the data owner, disconnect peers, transfer rights and replay after crashes. |
| [P1 — Coordinated release](https://github.com/o2alexanderfedin/decentralized-rdbms/milestone/2) | Protect relational constraints across actors and recover a single decision after the initiator fails. |
| [P2 — Optional integrations](https://github.com/o2alexanderfedin/decentralized-rdbms/milestone/3) | Verify O2, sovereign processing policies, Digital White Room execution and SliceFS checkpoints independently. |

Standalone deployments require no O2 classification scheme. Each issue links to the relevant requirements and acceptance scenarios.
