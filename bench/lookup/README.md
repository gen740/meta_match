# Isolated key lookup

Compare the cost of mapping an unescaped JSON object field to its declaration index (or N on a miss). A second workload takes a string view already sliced to the key bytes. The standalone dispatcher calls its public match function with a handler that records its index in a local variable. The Glaze adapter decodes a candidate index and checks the spelling. The timed boundary ends at the verified index. On a field hit it also advances the cursor past the closing quote. Value parsing and object assignment fall outside the timed region.

## Which implementations are these?

- [meta_match.hh](../../meta_match.hh) implements the compressed sequential trie used by HOSQ. It skips common prefixes, branches on the next distinguishing byte and verifies the leaf. Both the complete-view and terminated APIs are in the standalone header. The lookup and handler-selection code is adapted from [HOSQ at 7f58f17](https://github.com/CLI20-dev/hosq/blob/7f58f176a5efc3dcae98b8d8568ae6453ccea7a0/include/hosq/meta_match.hh). The experimental branch expands the children in the compressed trie for every canonical fixture. Its `uniform_branches` plan has no radix slots. Large handler packs use bounded folds.
- [glaze_lookup.hh](glaze_lookup.hh) is a benchmark-only, standalone C++23 port of Glaze's current sized-key dispatch as of the pinned revision. It retains the production planner, seed order, reserved bucket, table builder, length guards and specialized lookup paths. A fixed array replaces the reflection schema. It includes the upstream MIT notice in [LICENSE.glaze](LICENSE.glaze). The measured domain is 1–255 distinct fields. An invalid plan has no lookup time. [Upstream source](https://github.com/stephenberry/glaze/blob/bc55f19d8d55a62b7d491eb3cb79e8de63970f5f/include/glaze/core/reflect.hpp)

The published radix comparison calls the pinned Glaze headers directly for both workloads. The field adapter follows the default JSON object hash branch: `decode_hash<JSON, ...>` selects a candidate, `visit` dispatches to its compile-time index, and `comparitor` checks the literal with its closing quote. The bounded adapter rejects an empty input before dispatch. Candidate verification requires room for a byte after the closing quote, as in Glaze's `decode_index`. A single distinguishing byte or a prefix hash can identify the candidate immediately. Length-dependent plans use Glaze's bounded quote search where needed. The standalone build includes the same unsized dispatch, visitor and comparison primitives in [glaze_unsized.hh](glaze_unsized.hh). [Object reader](https://github.com/stephenberry/glaze/blob/bc55f19d8d55a62b7d491eb3cb79e8de63970f5f/include/glaze/json/read.hpp#L315-L345) · [Hash dispatch](https://github.com/stephenberry/glaze/blob/bc55f19d8d55a62b7d491eb3cb79e8de63970f5f/include/glaze/core/reflect.hpp#L2540-L2787)

## Run

The default comparison requires Clang with a C++23 library and Python 3.8+. It builds in a temporary directory and writes samples to a new output directory. The library itself still requires only C++20.

```sh
python3 bench/lookup/compare.py --cxx clang++ --runs 5 --out /tmp/lookup-results
```

To reproduce the published run using upstream headers, supply a checkout at the pinned revision:

```sh
git clone https://github.com/stephenberry/glaze /tmp/glaze-lookup
git -C /tmp/glaze-lookup checkout bc55f19d8d55a62b7d491eb3cb79e8de63970f5f
git show fb6fa96b552d99f31e716b712e5c89dfe5e5b627:meta_match.hh > /tmp/previous_meta_match.hh
python3 bench/lookup/compare.py --oracle /tmp/glaze-lookup --previous-header /tmp/previous_meta_match.hh --runs 5 --out /tmp/lookup-upstream
```

Pass `--previous-header` to measure an earlier single header alongside the current one with the same generated drivers, matched PCH controls and shuffled job order. Add `--reference-header` for a third meta_match implementation. The manifest records each header hash.

With `--oracle`, the runner also checks the standalone plan, seed, offsets, candidate tables and sized lookup against upstream. A separate untimed test reads complete one-field objects through `glz::read_json`, verifies the assigned member or `unknown_key`, and checks the standalone field adapter's index and cursor for the same inputs. It exercises hits, prefixes, overlong keys and final-byte misses. Each timed strategy also checks its queries against linear equality before timing.

## What the numbers mean

- **Compile time.** Each strategy gets a precompiled header. For each dataset the runner alternates in randomized order between a TU that instantiates lookup and a control TU with identical keys, header and function signature. It reports elapsed compiler-process time for both, and the paired difference in milliseconds. Syntax-only captures semantic analysis and instantiation; the O3 object measurement also includes optimization and code generation. Header precompilation, linking and the query driver are outside both measurements. The Glaze key wrapper also leaves reflected object construction and value-type parser instantiation outside this benchmark. PCH loading, OS scheduling and timer noise can still affect the difference, particularly for small schemas. Small negative differences are retained.
- **Runtime.** Each process shuffles 4,096 owned query strings with a fixed seed and repeats that batch 128 times. Five complete-view modes cover balanced hits, a hot first key (90% explicitly routed there, the rest drawn evenly), alternating hits and misses before shuffling, same-length final-byte misses, and overlong misses. All strategies receive the same corpus for each mode. An out-of-line lookup, no LTO, and a checked accumulated index keep the work observable. The metric is elapsed ns/lookup in a warm batch, including the loop and call. The seeds, actual fixture spellings, compiler and input header hashes are recorded in the manifest.
- **JSON object field.** Both strategies start immediately after the opening quote with the same unescaped key and trailing `":0,`. `quoted_hits` uses 100% known fields, and `quoted_mixed` uses 50% same-length final-byte misses. These are independent field probes. A default Glaze document read would stop at the first unknown key. On a hit, both adapters consume the closing quote. On a miss, both return N and preserve the cursor. The harness verifies both outputs. The trie uses `match_terminated`. The Glaze adapter uses the object reader primitives above. Syntax-only and O3 compile metrics are collected separately for the sliced-key and object-field functions.
- **Coverage.** The 16 datasets include English words, JSON field names, HTTP header names, predictable key shapes and fixed-seed identifiers. Glaze selects a plan for each set before timing. The manifest preserves declaration order and the CSV records each chosen plan.

The three position datasets each contain 16 nine-byte strings. One position ranges from `a` to `p` and the other eight bytes are `x`. The varying position is the first, middle or last byte. Mixed-mode misses always replace the final byte, so moving the distinguishing position also changes where a miss can be rejected. In `lengths16`, each key extends the previous key by one `x`. In `clustered16`, four groups share `field.` and each group has four leaves. Decimal uint32 and UUIDv4 sets of increasing size use prefixes of the same respective key lists.

To regenerate the figure from the measured CSVs, run `python3 bench/lookup/plot.py /tmp/lookup-results` with gnuplot on your path.

[Measured results, figure and raw samples](../../artifacts/lookup/README.md)
