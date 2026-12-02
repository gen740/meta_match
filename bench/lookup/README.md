# Isolated key lookup

Compare the cost of mapping a complete, bounded string view to its declaration index (or N on a miss). The standalone dispatcher and the optional HOSQ adapter call their public match functions with a handler that returns its index through a local variable. The Glaze adapter decodes a candidate index and checks the spelling. The timed boundary ends at the verified index. It includes no JSON parsing, object reflection, allocations for input generation, or application callback work.

## Which implementations are these?

- The primary owning-tuple API in [meta_match.hh](../../meta_match.hh) partitions keys by length. Within a length group it picks the position with the most distinct byte values, breaking ties by bucket balance. It verifies the spelling at the leaf.
- HOSQ uses a compressed sequential trie. It skips common prefixes, chooses the next differing position (or terminal), then checks the leaf. Its separate `match_terminated` entry point can match a key followed by a terminator and commit the consumed bytes. This benchmark uses HOSQ's complete-view `match` entry point. [HOSQ source at the measured revision](https://github.com/CLI20-dev/hosq/blob/7f58f176a5efc3dcae98b8d8568ae6453ccea7a0/include/hosq/meta_match.hh)
- [glaze_lookup.hh](glaze_lookup.hh) is a benchmark-only, standalone C++23 port of Glaze's current sized-key dispatch as of the pinned revision. It retains the production planner, seed order, reserved bucket, table builder, length guards and specialized lookup paths. A fixed array replaces the reflection schema. It includes the upstream MIT notice in [LICENSE.glaze](LICENSE.glaze). The measured domain is 1–255 distinct fields. An invalid plan has no lookup time. [Upstream source](https://github.com/stephenberry/glaze/blob/bc55f19d8d55a62b7d491eb3cb79e8de63970f5f/include/glaze/core/reflect.hpp)

## Run

The default comparison requires Clang with a C++23 library and Python 3.8+. It builds in a temporary directory and writes samples to a new output directory. The library itself still requires only C++20.

```sh
python3 bench/lookup/compare.py --cxx clang++ --runs 5 --out /tmp/lookup-results
```

To reproduce the three-way run with differential checks, check out Glaze at `bc55f19d8d55a62b7d491eb3cb79e8de63970f5f` and HOSQ at `7f58f176a5efc3dcae98b8d8568ae6453ccea7a0`, then add `--oracle /path/to/glaze --hosq /path/to/hosq` to that command. The oracle checks plan selection, seed, offsets, candidate tables, and complete lookups against real upstream headers. It exercises every key, prefixes, embedded NUL insertions and single-byte substitutions outside the timing loop. All timed strategies also check each query against linear equality before timing.

## What the numbers mean

- **Compile time.** Each strategy gets a precompiled header. For each dataset the runner alternates in randomized order between a TU that instantiates lookup and a control TU with identical keys, header and function signature. It reports elapsed compiler-process time for both, and the paired difference in milliseconds. Syntax-only captures semantic analysis and instantiation; the O3 object measurement also includes optimization and code generation. Header precompilation, linking and the query driver are outside both measurements. PCH loading, OS scheduling and timer noise can still affect the difference, particularly for small schemas. Small negative differences are retained.
- **Runtime.** Each process shuffles 4,096 owned query strings with a fixed seed and repeats that batch 128 times. Five independently timed modes cover balanced hits, a hot first key (90% explicitly routed there, the rest drawn evenly), alternating hits and misses before shuffling, same-length final-byte misses, and overlong misses. All strategies receive the same corpus for each mode. An out-of-line lookup, no LTO, and a checked accumulated index keep the work observable. The metric is elapsed ns/lookup in a warm batch, including the loop and call. The seeds, actual fixture spellings, compiler and input header hashes are recorded in the manifest.
- **Coverage.** The datasets include the three-word construction failure and five-word successful superset, random seven-character alphanumeric keys, JSON fields, long shared prefixes, unpadded decimal uint32 strings at two sizes, and lowercase UUIDv4. Glaze's planner runs before timing; skipped cells are recorded in `plans.csv`. The historical root benchmark continues to measure full dispatch with stateful callbacks.

[Measured results, figure and raw samples](../../artifacts/lookup/README.md)
