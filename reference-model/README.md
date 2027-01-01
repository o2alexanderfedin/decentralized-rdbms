# Executable reference model

Independent executable specification for [#2](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/2), extended by [#29](https://github.com/o2alexanderfedin/decentralized-rdbms/issues/29). It deliberately does not import a production counter, storage engine or transport.

**Requirements:** Python 3.11+ and a POSIX shell for the combined check. No packages, network, random seeds or production database needed.

From the repository root:

```sh
sh reference-model/check.sh
```

This exhausts all seven finite transition graphs, checks recovery and both permanent-loss directions at each durable cut, requires each negative control to fail its specified invariant, regenerates the JSON evidence in a temporary directory, compares it byte-for-byte to the checked-in evidence, and runs the directed regression tests. Exit status is nonzero on a safety violation, missed negative control, incomplete exploration, mismatched evidence or failing test.

To inspect or regenerate separately:

```sh
cd reference-model
python3 verify.py --output /tmp/rdbms-verification
python3 -m unittest -v
# Optional fast, *partial* run; use a separate output directory.
python3 verify.py --profile core --output /tmp/rdbms-core
# Optional resource guard; hitting the cap is failure, never success.
python3 verify.py --limit 1000 --output /tmp/rdbms-incomplete
```

- [Verification report](VERIFICATION.md) — design, scope, measured counts, oracles and remaining qualifications.
- [Machine-readable results](evidence/verification.json).
- [Exact S9 successful trace](evidence/s9-lost-reply.json) and [negative duplicate-effect trace](evidence/s9-duplicate-negative.json).
- `model.py` — immutable transition state, local admission, replication, authority migration and independent invariants.
- `verify.py` — exact breadth-first search, conditional repair and replayable traces.
- `survivor.py` and `test_survivor.py` — [permanent peer loss](https://github.com/o2alexanderfedin/slicesql/issues/33), local progress, finality and stranded rights. See the [measured results and traces](VERIFICATION.md#permanent-peer-loss-33).
- `test_model.py` — directed scenario and complete saved-trace replay tests.

The model is a bounded design check, **not** a proof of the Rust/SQL/native/browser implementation.
