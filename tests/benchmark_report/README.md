# Benchmark reporter regression checks

Run from the repository root:

```sh
python3 -B -m unittest discover -s tests/benchmark_report -v
```

These checks use Python's standard library and synthetic Google Benchmark JSON.
They do not compile sources, invoke benchmark binaries, collect timings, acquire
the real measurement lock, or require matplotlib. Prepare/build/scheduling tests
mock all process calls; the scheduling test also mocks clocks, grants and locking.

Coverage includes the complete seven-corpus × five-mode × three-strategy matrix,
configurable raw repetitions, aggregates, median/min/max, ns/us/ms/s batch-to-lookup
normalization, exact hit/call/fraction counters, errors, missing or duplicate
samples, unexpected names/modes, and invalid numeric values. Offline reports are
checked for 105 table rows and all five SVG panels. Other checks cover saved flat
and `cachedEnv` environments, external output/temporary-file placement, snapshot
hash validation, separate syntax/O1/O3 costs, optional Google interleaving support,
seeded compile ordering, approval/slot gates and rejection of alternate locks.

Fake numbers produced by these tests are not benchmark evidence. Actual compiler,
Google Benchmark JSON/version compatibility and workload/assembly checks still
require a parent-coordinated untimed build before any granted measurement.
