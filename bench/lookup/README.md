# Isolated key lookup

Compare the cost of mapping a complete, bounded string view to its declaration index (or N on a miss). The standalone dispatcher calls its public match function with a handler that records its index in a local variable. The Glaze adapter decodes a candidate index and checks the spelling. The timed boundary ends at the verified index. It includes no JSON parsing, object reflection, allocations for input generation, or application callback work.

## Which implementations are these?

- [meta_match.hh](../../meta_match.hh) implements the compressed sequential trie used by HOSQ. It skips common prefixes, branches on the next distinguishing byte and verifies the leaf. Both the complete-view and terminated APIs are in the standalone header. The lookup and handler-selection code is adapted from [HOSQ at 7f58f17](https://github.com/CLI20-dev/hosq/blob/7f58f176a5efc3dcae98b8d8568ae6453ccea7a0/include/hosq/meta_match.hh). Large packs use sorted duplicate validation and bounded handler folds.
- [glaze_lookup.hh](glaze_lookup.hh) is a benchmark-only, standalone C++23 port of Glaze's current sized-key dispatch as of the pinned revision. It retains the production planner, seed order, reserved bucket, table builder, length guards and specialized lookup paths. A fixed array replaces the reflection schema. It includes the upstream MIT notice in [LICENSE.glaze](LICENSE.glaze). The measured domain is 1–255 distinct fields. An invalid plan has no lookup time. [Upstream source](https://github.com/stephenberry/glaze/blob/bc55f19d8d55a62b7d491eb3cb79e8de63970f5f/include/glaze/core/reflect.hpp)

## Run

The default comparison requires Clang with a C++23 library and Python 3.8+. It builds in a temporary directory and writes samples to a new output directory. The library itself still requires only C++20.

```sh
python3 bench/lookup/compare.py --cxx clang++ --runs 5 --out /tmp/lookup-results
```

The published run also enabled the optional upstream check. To reproduce that check,
point `--oracle` at a Glaze checkout at `bc55f19d8d55a62b7d491eb3cb79e8de63970f5f`. The oracle checks plan selection, seed, offsets, candidate tables, and complete lookups against real upstream headers. It exercises every key, prefixes, embedded NUL insertions and single-byte substitutions outside the timing loop. All timed strategies also check each query against linear equality before timing.

## What the numbers mean

- **Compile time.** Each strategy gets a precompiled header. For each dataset the runner alternates in randomized order between a TU that instantiates lookup and a control TU with identical keys, header and function signature. It reports elapsed compiler-process time for both, and the paired difference in milliseconds. Syntax-only captures semantic analysis and instantiation; the O3 object measurement also includes optimization and code generation. Header precompilation, linking and the query driver are outside both measurements. PCH loading, OS scheduling and timer noise can still affect the difference, particularly for small schemas. Small negative differences are retained.
- **Runtime.** Each process shuffles 4,096 owned query strings with a fixed seed and repeats that batch 128 times. Five complete-view modes cover balanced hits, a hot first key (90% explicitly routed there, the rest drawn evenly), alternating hits and misses before shuffling, same-length final-byte misses, and overlong misses. All strategies receive the same corpus for each mode. An out-of-line lookup, no LTO, and a checked accumulated index keep the work observable. The metric is elapsed ns/lookup in a warm batch, including the loop and call. The seeds, actual fixture spellings, compiler and input header hashes are recorded in the manifest.
- **Unresolved closing quote.** A sixth runtime mode, `quoted_mixed`, starts immediately after the opening quote with the key length unknown. Both adapters see the same unescaped key and trailing `":0,`, consume the closing quote on a hit, and leave the cursor unchanged on a miss. The trie uses `match_terminated`. The benchmark hash adapter uses `string_view::find` to locate the closing quote and then dispatches through its sized lookup. This measures these two reader strategies; Glaze’s JSON parser has its own unsized-key path. The harness checks both returned index and remaining input. The compiler timings cover only the complete-view entry point.
- **Coverage.** The 16 datasets include English words, JSON field names, HTTP header names, predictable key shapes and fixed-seed identifiers. Glaze selects a plan for each set before timing. The manifest preserves declaration order and the CSV records each chosen plan.

The three position datasets each contain 16 nine-byte strings. One position ranges from `a` to `p` and the other eight bytes are `x`. The varying position is the first, middle or last byte. Mixed-mode misses always replace the final byte, so moving the distinguishing position also changes where a miss can be rejected. In `lengths16`, each key extends the previous key by one `x`. In `clustered16`, four groups share `field.` and each group has four leaves. Decimal uint32 and UUIDv4 sets of increasing size use prefixes of the same respective key lists.

To regenerate the figure from the measured CSVs, run `python3 bench/lookup/plot.py /tmp/lookup-results` with gnuplot on your path.

[Measured results, figure and raw samples](../../artifacts/lookup/README.md)
