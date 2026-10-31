# Final integrated-header optimization results

This is the completed actual-header before/after comparison for the integrated
`meta_match.hh`, not a dispatch prototype, frozen intermediate header, or
runtime-only gate. All seven corpora and five runtime modes are retained below,
along with syntax/O3 object compilation for one and four callable packs, peak
RSS and executable-section sizes. The separate 100-key three-strategy fixture
is not this workload, and these results do not compare meta_match with Glaze.

## Implementation and correctness

Canonical entries reuse planning based on ordered keys rather than callable
types. The general route partitions by exact length and switches on selected
discriminating bytes before complete equality. A bounded small sparse schema
can instead select key-only cached sequential-prefix routing. Selection requires
at most 16 keys and 16 actual bytes per key, at least two distinct first bytes
with strict density below two fifths of their inclusive byte span, and no pair
of keys of length at least four sharing four initial actual bytes. These are
route restrictions, not public key-size limits or an optimality guarantee.

Cached-prefix traversal starts at zero, checks termination before byte loads,
and preserves original tuple indices. Its generated node depths are zero
through three. It has no root length-membership guard: ordinary leaves compare
the whole key, while terminals require exact length and already matched actual
bytes. Noncanonical custom entries retain literal-byte compatibility routing,
bounded literal indexing and full equality against authoritative `view()`.
Legacy `match<N>` imposes a lower-length bound, never trusts an unchecked prefix,
and dispatches from zero. See [README](../../README.md#optimized-dispatch) for
contracts and limitations.

Retained final validation on Clang 22.1.5 arm64 macOS records **1,254,723 active
checks in each of three passing runs**: strict C++20 `-O0`, `-O3 -DNDEBUG`, and
`-O1` ASan+UBSan. Guard pages and private cached-prefix policy assertions were
enabled. All six duplicate fixtures failed with the required diagnostic and
all six distinct-key controls compiled. The three-strategy driver verification
records **131,593 oracle cases per strategy**, including 65,794 protected-page
cases per strategy, passing default driver observables and exact example output.
These checks are untimed correctness evidence, not timing samples or a GCC,
other-platform or universal warning-clean certification. See
[functional tests](../../tests/README.md) and
[comparison harness](../../tests/performance/README.md).

## Measurement provenance

- Baseline revision: `d91a6982235a49a093e47b3ff65293383f325e12`. Its Git header
  independently matches the saved baseline hash below.
- Integrated input: default repository `meta_match.hh`, byte-identical to the
  measured new snapshot; this is an uncommitted working-tree integration, not
  a claim of a separate final commit.
- Compiler: Clang 22.1.5, target `arm64-apple-darwin`.
- Platform: `macOS-27.0.1-arm64-arm-64bit-Mach-O`; machine `arm64`.
- Common flags: `-std=c++20 -O3 -DNDEBUG -march=native -fno-lto`.
  Syntax adds `-fsyntax-only`; object compilation adds `-c`.
- Runtime: seven repetitions per corpus/mode/header; 30,600 pregenerated inputs
  and 128 passes (3,916,800 calls) per timed job. Compile: three repetitions
  per corpus/reuse/kind/header. Totals: 490 runtime and 168 compile records.
- Initial seed: `20261013`. Each runtime repetition uses paired old/new inputs;
  case/header order is randomized. The completed run used a parent-granted
  exclusive measurement slot with other builds/tests/timings paused.

Uniform hit-only inputs, exactly 50% mixed inputs and separate first-byte,
last-byte and unsupported-length misses are synthetic distributions, not a
production traffic model. Inputs, sources and observable per-key counter work
are identical across headers. Input generation, oracle validation and warmup
are outside clocks; native loop and counter updates remain inside clocks.
Exact paired identities, per-key counts, miss counts and input hashes were
validated. There is one untimed compiler warmup per case. These are warm-cache
host measurements; caches were not flushed. Startup/development builds are
excluded from measured evidence.

Ratios are new/old medians: below one is faster/smaller, above one a regression.
Medians and extrema are rounded for display; ratios use unrounded values.
Observed min/max ranges are **not confidence intervals**. This workload does
not isolate dispatch latency or planner compilation and does not establish a
worst-case bound, statistical significance or an architecture-independent speedup.

## Interpretation, including remaining regressions

Compile-cost reductions are substantial on the larger corpora. For the 255-key
hash-prefix corpus with four callable packs, syntax drops from 9.092 to 3.253 s
(about 64%), and O3 object generation from 12.669 to 9.000 s (about 29%). The
50-header corpus with four packs drops about 70% in syntax and 63% in object
wall time. Callable-independent metadata reuse does not promise a fixed scaling
factor or machine-code merging. JSON with one pack instead has small syntax
and object median increases (ratios 1.009 and 1.011).

Runtime medians improve for JSON hits by about 40% and mixed inputs by 45%,
headers hits by 11%, and tail-distinct last-byte misses by 74%. Unsupported
length misses benefit strongly in several general-route corpora. These examples
are not an all-scenario speedup: the complete table includes unchanged and
slower modes.

Remaining regressions include:

- Hash-prefix hits: **+4.8%**, 13.160 [13.155,13.170] to
  13.792 [13.752,13.843] ns/call. The observed ranges are disjoint; this is a
  clear regression within this run, not a cross-machine or statistical claim.
- JSON first-byte misses: **+15.5%**, 0.460 [0.459,0.498] to
  0.532 [0.531,0.545] ns/call, about **0.072 ns** additional median cost.
- Headers first-byte misses: **+8.9%**, 0.536 [0.534,0.541] to
  0.583 [0.578,0.592] ns/call, about **0.047 ns** additional median cost.
- Methods last-byte misses: **+17.2%**, 3.571 [3.098,4.102] to
  4.186 [3.142,4.432] ns/call, with broad overlapping observed ranges.
- Prefix-family hits: **+13.3%**, 5.220 [4.514,6.250] to
  5.912 [3.992,6.220] ns/call, also with broad overlapping ranges.

Methods hits are 3.315 [2.226,4.554] versus 3.337 [2.326,4.720] ns/call,
a final median ratio of **1.007**. The earlier exploratory Methods hit-regression
shape is not reproduced here; no exploratory percentage is used as a final
result. Independent review found baseline-identical Methods kernel code, but
assembly identity is **not a zero-overhead guarantee** or a reason to discard
measured variation. First-byte-distinct hits and tail-distinct first-byte misses
also have small increases (both ratios 1.002). JSON executable text grows by
11.6% even while several of its runtime modes improve. Overall, neither the
heuristic nor these observations justify a universal performance claim.

## Runtime

Units: nanoseconds per call, median [observed minimum,maximum]. `exactmixed50`
is exactly 50% hits; `firstbyte`, `lastbyte` and `lengthmiss` are all-miss modes.

| Corpus | Mode | old ns/call median [min,max] | new ns/call median [min,max] | new/old |
|---|---|---:|---:|---:|
| FIRST_BYTE_DISTINCT_10 | hits | 7.272 [7.247,7.284] | 7.284 [7.270,7.333] | 1.002 |
| FIRST_BYTE_DISTINCT_10 | exactmixed50 | 6.650 [6.524,6.726] | 5.653 [5.355,5.722] | 0.850 |
| FIRST_BYTE_DISTINCT_10 | firstbyte | 0.462 [0.459,0.465] | 0.461 [0.459,0.464] | 0.996 |
| FIRST_BYTE_DISTINCT_10 | lastbyte | 7.309 [7.304,7.336] | 7.303 [7.293,7.315] | 0.999 |
| FIRST_BYTE_DISTINCT_10 | lengthmiss | 7.281 [7.252,7.291] | 0.461 [0.459,0.471] | 0.063 |
| HASH_PREFIX_4byte_255 | hits | 13.160 [13.155,13.170] | 13.792 [13.752,13.843] | 1.048 |
| HASH_PREFIX_4byte_255 | exactmixed50 | 11.754 [11.586,11.795] | 9.739 [9.692,9.758] | 0.829 |
| HASH_PREFIX_4byte_255 | firstbyte | 0.531 [0.530,0.538] | 0.531 [0.530,0.541] | 0.999 |
| HASH_PREFIX_4byte_255 | lastbyte | 13.050 [13.018,13.468] | 12.298 [12.275,12.313] | 0.942 |
| HASH_PREFIX_4byte_255 | lengthmiss | 13.058 [12.326,13.075] | 0.669 [0.665,0.676] | 0.051 |
| HTTP_HEADERS_50 | hits | 9.510 [9.263,10.291] | 8.453 [8.407,8.463] | 0.889 |
| HTTP_HEADERS_50 | exactmixed50 | 9.354 [9.061,9.873] | 8.553 [8.529,8.577] | 0.914 |
| HTTP_HEADERS_50 | firstbyte | 0.536 [0.534,0.541] | 0.583 [0.578,0.592] | 1.089 |
| HTTP_HEADERS_50 | lastbyte | 9.241 [9.223,9.260] | 8.411 [8.320,8.439] | 0.910 |
| HTTP_HEADERS_50 | lengthmiss | 9.097 [8.990,9.229] | 0.967 [0.964,0.985] | 0.106 |
| HTTP_METHODS_10 | hits | 3.315 [2.226,4.554] | 3.337 [2.326,4.720] | 1.007 |
| HTTP_METHODS_10 | exactmixed50 | 4.861 [3.490,6.183] | 4.883 [3.475,6.052] | 1.004 |
| HTTP_METHODS_10 | firstbyte | 0.796 [0.795,0.838] | 0.795 [0.794,0.808] | 0.999 |
| HTTP_METHODS_10 | lastbyte | 3.571 [3.098,4.102] | 4.186 [3.142,4.432] | 1.172 |
| HTTP_METHODS_10 | lengthmiss | 3.355 [2.869,3.829] | 3.183 [2.400,4.226] | 0.949 |
| JSON_FIELDS_10 | hits | 7.431 [7.383,7.445] | 4.426 [3.383,4.571] | 0.596 |
| JSON_FIELDS_10 | exactmixed50 | 6.617 [6.482,6.736] | 3.624 [3.209,4.109] | 0.548 |
| JSON_FIELDS_10 | firstbyte | 0.460 [0.459,0.498] | 0.532 [0.531,0.545] | 1.155 |
| JSON_FIELDS_10 | lastbyte | 7.363 [7.264,7.391] | 3.461 [3.012,4.397] | 0.470 |
| JSON_FIELDS_10 | lengthmiss | 7.291 [7.252,7.368] | 1.638 [1.616,1.653] | 0.225 |
| PREFIX_FAMILY_10 | hits | 5.220 [4.514,6.250] | 5.912 [3.992,6.220] | 1.133 |
| PREFIX_FAMILY_10 | exactmixed50 | 5.375 [4.580,5.506] | 5.348 [4.539,6.495] | 0.995 |
| PREFIX_FAMILY_10 | firstbyte | 0.542 [0.531,0.586] | 0.533 [0.532,0.543] | 0.983 |
| PREFIX_FAMILY_10 | lastbyte | 4.184 [3.729,4.723] | 3.815 [3.539,4.970] | 0.912 |
| PREFIX_FAMILY_10 | lengthmiss | 5.131 [4.394,6.160] | 5.049 [4.059,6.189] | 0.984 |
| TAIL_DISTINCT_10 | hits | 8.513 [8.489,8.554] | 7.427 [7.378,7.438] | 0.872 |
| TAIL_DISTINCT_10 | exactmixed50 | 6.389 [6.356,6.402] | 5.224 [5.209,5.265] | 0.818 |
| TAIL_DISTINCT_10 | firstbyte | 0.531 [0.531,0.533] | 0.532 [0.531,0.545] | 1.002 |
| TAIL_DISTINCT_10 | lastbyte | 3.050 [3.046,3.077] | 0.795 [0.795,0.796] | 0.261 |
| TAIL_DISTINCT_10 | lengthmiss | 8.188 [8.179,8.205] | 0.530 [0.529,0.538] | 0.065 |

## Compile wall time

`reuse4` uses four distinct callable type packs with identical ordered keys;
`reuse1` uses one. These are whole-source frontend-only syntax and O3 object
costs in separate compiler processes, not isolated planner timings. Wall time
includes compiler-wrapper/startup overhead. Units: seconds, median [min,max].

| Corpus | Reuse | Kind | old seconds median [min,max] | new seconds median [min,max] | new/old |
|---|---:|---|---:|---:|---:|
| FIRST_BYTE_DISTINCT_10 | 1 | syntax | 0.314 [0.311,0.314] | 0.310 [0.309,0.311] | 0.987 |
| FIRST_BYTE_DISTINCT_10 | 1 | object | 0.331 [0.331,0.332] | 0.329 [0.329,0.330] | 0.992 |
| FIRST_BYTE_DISTINCT_10 | 4 | syntax | 0.385 [0.384,0.392] | 0.358 [0.357,0.365] | 0.931 |
| FIRST_BYTE_DISTINCT_10 | 4 | object | 0.448 [0.446,0.454] | 0.413 [0.413,0.413] | 0.922 |
| HASH_PREFIX_4byte_255 | 1 | syntax | 2.420 [2.396,2.422] | 1.098 [1.092,1.146] | 0.454 |
| HASH_PREFIX_4byte_255 | 1 | object | 3.316 [3.308,3.332] | 2.538 [2.531,2.552] | 0.765 |
| HASH_PREFIX_4byte_255 | 4 | syntax | 9.092 [9.075,9.129] | 3.253 [3.237,3.272] | 0.358 |
| HASH_PREFIX_4byte_255 | 4 | object | 12.669 [12.650,12.708] | 9.000 [8.998,9.089] | 0.710 |
| HTTP_HEADERS_50 | 1 | syntax | 0.792 [0.786,0.795] | 0.409 [0.408,0.409] | 0.516 |
| HTTP_HEADERS_50 | 1 | object | 0.970 [0.968,0.972] | 0.522 [0.517,0.523] | 0.538 |
| HTTP_HEADERS_50 | 4 | syntax | 2.322 [2.321,2.327] | 0.690 [0.688,0.695] | 0.297 |
| HTTP_HEADERS_50 | 4 | object | 3.028 [3.017,3.058] | 1.116 [1.112,1.116] | 0.368 |
| HTTP_METHODS_10 | 1 | syntax | 0.321 [0.319,0.338] | 0.308 [0.308,0.308] | 0.960 |
| HTTP_METHODS_10 | 1 | object | 0.343 [0.342,0.344] | 0.325 [0.325,0.335] | 0.949 |
| HTTP_METHODS_10 | 4 | syntax | 0.420 [0.415,0.421] | 0.338 [0.336,0.342] | 0.806 |
| HTTP_METHODS_10 | 4 | object | 0.491 [0.490,0.492] | 0.383 [0.383,0.385] | 0.781 |
| JSON_FIELDS_10 | 1 | syntax | 0.313 [0.312,0.318] | 0.315 [0.314,0.320] | 1.009 |
| JSON_FIELDS_10 | 1 | object | 0.335 [0.333,0.337] | 0.338 [0.338,0.340] | 1.011 |
| JSON_FIELDS_10 | 4 | syntax | 0.392 [0.390,0.394] | 0.373 [0.372,0.377] | 0.952 |
| JSON_FIELDS_10 | 4 | object | 0.455 [0.450,0.460] | 0.446 [0.444,0.448] | 0.979 |
| PREFIX_FAMILY_10 | 1 | syntax | 0.348 [0.346,0.350] | 0.315 [0.314,0.319] | 0.904 |
| PREFIX_FAMILY_10 | 1 | object | 0.380 [0.377,0.383] | 0.333 [0.330,0.341] | 0.876 |
| PREFIX_FAMILY_10 | 4 | syntax | 0.533 [0.533,0.535] | 0.350 [0.350,0.364] | 0.658 |
| PREFIX_FAMILY_10 | 4 | object | 0.632 [0.629,0.635] | 0.403 [0.399,0.433] | 0.637 |
| TAIL_DISTINCT_10 | 1 | syntax | 0.394 [0.384,0.435] | 0.313 [0.311,0.315] | 0.794 |
| TAIL_DISTINCT_10 | 1 | object | 0.411 [0.410,0.427] | 0.330 [0.329,0.332] | 0.803 |
| TAIL_DISTINCT_10 | 4 | syntax | 0.677 [0.669,0.680] | 0.359 [0.356,0.363] | 0.531 |
| TAIL_DISTINCT_10 | 4 | object | 0.771 [0.767,0.772] | 0.418 [0.416,0.420] | 0.542 |

## Compile peak RSS

Units: MiB (2^20 bytes), median [min,max]. RSS is each compiler-wrapper child
process's `wait4` `ru_maxrss`, normalized from macOS bytes (Linux reports KiB).
It is not summed RSS, a simultaneous process-tree peak, cumulative
`RUSAGE_CHILDREN`, or a difference between maximum-RSS readings.

| Corpus | Reuse | Kind | old MiB median [min,max] | new MiB median [min,max] | new/old |
|---|---:|---|---:|---:|---:|
| FIRST_BYTE_DISTINCT_10 | 1 | syntax | 98.4 [98.4,98.4] | 97.5 [97.4,97.7] | 0.990 |
| FIRST_BYTE_DISTINCT_10 | 1 | object | 115.3 [115.3,115.3] | 114.4 [114.3,114.5] | 0.992 |
| FIRST_BYTE_DISTINCT_10 | 4 | syntax | 114.8 [114.4,114.8] | 105.9 [105.9,106.1] | 0.923 |
| FIRST_BYTE_DISTINCT_10 | 4 | object | 134.0 [133.8,134.0] | 127.3 [127.2,127.4] | 0.950 |
| HASH_PREFIX_4byte_255 | 1 | syntax | 553.7 [553.3,555.6] | 300.8 [300.7,300.9] | 0.543 |
| HASH_PREFIX_4byte_255 | 1 | object | 639.7 [636.5,640.1] | 407.6 [402.9,408.8] | 0.637 |
| HASH_PREFIX_4byte_255 | 4 | syntax | 1908.1 [1906.7,1908.5] | 883.9 [883.7,884.6] | 0.463 |
| HASH_PREFIX_4byte_255 | 4 | object | 2115.3 [2113.6,2120.9] | 1167.3 [1167.2,1174.8] | 0.552 |
| HTTP_HEADERS_50 | 1 | syntax | 160.2 [160.2,160.3] | 115.7 [115.6,115.8] | 0.722 |
| HTTP_HEADERS_50 | 1 | object | 194.2 [193.6,194.5] | 143.6 [143.5,144.4] | 0.739 |
| HTTP_HEADERS_50 | 4 | syntax | 348.0 [346.8,350.7] | 175.2 [175.1,175.2] | 0.503 |
| HTTP_HEADERS_50 | 4 | object | 433.5 [432.1,434.0] | 237.4 [236.1,237.4] | 0.548 |
| HTTP_METHODS_10 | 1 | syntax | 99.7 [99.6,99.7] | 96.6 [96.6,97.0] | 0.969 |
| HTTP_METHODS_10 | 1 | object | 116.6 [116.6,117.0] | 113.0 [112.8,113.0] | 0.969 |
| HTTP_METHODS_10 | 4 | syntax | 117.3 [117.2,117.4] | 103.4 [103.4,103.5] | 0.881 |
| HTTP_METHODS_10 | 4 | object | 138.6 [138.5,138.8] | 121.9 [121.8,121.9] | 0.879 |
| JSON_FIELDS_10 | 1 | syntax | 98.9 [98.9,99.1] | 97.8 [96.4,97.9] | 0.989 |
| JSON_FIELDS_10 | 1 | object | 115.7 [115.6,115.9] | 115.5 [115.4,115.6] | 0.999 |
| JSON_FIELDS_10 | 4 | syntax | 114.8 [114.7,116.0] | 107.5 [107.5,107.6] | 0.937 |
| JSON_FIELDS_10 | 4 | object | 134.1 [134.0,134.2] | 131.2 [131.1,131.4] | 0.978 |
| PREFIX_FAMILY_10 | 1 | syntax | 102.3 [102.3,102.5] | 97.1 [96.9,99.8] | 0.949 |
| PREFIX_FAMILY_10 | 1 | object | 120.5 [120.5,120.5] | 113.7 [113.7,113.8] | 0.943 |
| PREFIX_FAMILY_10 | 4 | syntax | 128.5 [128.5,128.7] | 104.2 [104.2,104.3] | 0.811 |
| PREFIX_FAMILY_10 | 4 | object | 153.0 [153.0,153.4] | 123.3 [123.1,123.4] | 0.806 |
| TAIL_DISTINCT_10 | 1 | syntax | 102.2 [102.2,102.3] | 97.5 [97.3,97.5] | 0.954 |
| TAIL_DISTINCT_10 | 1 | object | 120.4 [120.3,120.4] | 114.3 [114.3,114.6] | 0.950 |
| TAIL_DISTINCT_10 | 4 | syntax | 124.9 [124.8,124.9] | 105.9 [105.9,106.0] | 0.848 |
| TAIL_DISTINCT_10 | 4 | object | 151.6 [151.5,151.8] | 127.7 [127.6,127.8] | 0.842 |

## Assembly and executable text

Object text is the sum of executable Mach-O/ELF sections, not assembly-file
bytes or total file size. Sizes below are for generated compile objects.
Full assembly and native clock-region extracts are retained outside the
repository. Structural checks of clock calls, branches and counter stores do
not prove optimal code generation.

| Corpus | Reuse | old/new executable bytes | new/old | old/new assembly file bytes |
|---|---:|---:|---:|---:|
| FIRST_BYTE_DISTINCT_10 | 1 | 576/516 | 0.896 | 8541/8320 |
| FIRST_BYTE_DISTINCT_10 | 4 | 2304/2064 | 0.896 | 20364/19480 |
| HASH_PREFIX_4byte_255 | 1 | 20900/16092 | 0.770 | 253454/243629 |
| HASH_PREFIX_4byte_255 | 4 | 83600/64368 | 0.770 | 669410/630182 |
| HTTP_HEADERS_50 | 1 | 5064/3888 | 0.768 | 63489/69016 |
| HTTP_HEADERS_50 | 4 | 20256/15552 | 0.768 | 156372/177012 |
| HTTP_METHODS_10 | 1 | 728/728 | 1.000 | 9308/9308 |
| HTTP_METHODS_10 | 4 | 2912/2912 | 1.000 | 22850/22850 |
| JSON_FIELDS_10 | 1 | 656/732 | 1.116 | 10272/10213 |
| JSON_FIELDS_10 | 4 | 2624/2928 | 1.116 | 25014/24553 |
| PREFIX_FAMILY_10 | 1 | 756/756 | 1.000 | 8773/8773 |
| PREFIX_FAMILY_10 | 4 | 3024/3024 | 1.000 | 22567/22567 |
| TAIL_DISTINCT_10 | 1 | 1028/736 | 0.716 | 13256/12993 |
| TAIL_DISTINCT_10 | 4 | 4112/2944 | 0.716 | 34538/33486 |

## Retained evidence and hashes

Detailed evidence remains in `/tmp/meta-match-final-comparison`: `comparison.md`,
`results.json`, `manifest.json`, `build.json`, `sources/`, `old/`, `new/`, `raw/`,
`static-comparison.md` and `assembly-diffs/`. Functional evidence is under
`/tmp/meta-match-recovery/final-tests/validation` (`summary.json`, `result.json`
and command logs); driver evidence is under
`/tmp/meta-match-recovery/drivers-final` (`verification.json`, `source-hashes.json`,
retention records and oracle logs). These are local retained outputs, not
portable repository attachments. Full environments, grants and giant raw files
are deliberately not copied here.

SHA-256 pins for the measured inputs and validation sources:

| Input | SHA-256 |
|---|---|
| `baseline meta_match.hh` | `fcb22f537b14a2700be650eab81fc555bd3aba6c0dbf5e32c72fba4d2d4de591` |
| `integrated meta_match.hh` | `f704839a39fa52ac7eb29793cb66d42c5cefcf1591eab38f28d4e72a53d62ddc` |
| `benchmark.cc` | `11e2cfa1ad26ac8025e10f9b8fb7d5c51feee1fae6439aecd46b310ae91fac58` |
| `scripts/compare_optimization.py` | `f7b99dd78e44880425493717cfe369a67459f69b7349bbaecb6879147ab4e9ab` |
| `tests/performance/runtime.cc.in` | `abffb51382c9bc426e196498d87a536a152128590c779e7b2c8dc2b2b4109ef7` |
| `scripts/test.py` | `9c6f9c7d5bb93e4b3d8088e2a61f004c4cfe7961564905ba7a0bfc4808f75190` |
| `tests/functional.cc` | `7e8836681b3168e22162400c1e893d432b388f5ac5251fbb3c3092117563e3b2` |
| `ct_keys.hh` | `087a2feca57fa5a6dfa203efb4ebb1a2db275b9d33730d51535bb19f538d7eb2` |
| `_ct_meta.cc` | `db30a57129fea20797c897e76999c201ed982bc6f6afc0df76947badb4e73de7` |
| `_ct_if.cc` | `9997e15ceddc8e43c2e01d926004a5365d19466ae6d444aff3892d43e531c327` |
| `_ct_glaze.cc` | `f30b73251532b2dbdfdf67e5bcf431f7a6b56fb628946e2f0d07fbfa3b48711d` |
| `example.cc` | `856986d74825a7f48e2c94c5b56d2b5de411a945c21fefb78714835c7c721212` |

Generated sources shared between old/new headers:

| Source | SHA-256 |
|---|---|
| `FIRST_BYTE_DISTINCT_10.reuse1.cc` | `d3972738166370fcc72ceb1e019a2c38835b6890e12381eee9d4c5b7671de706` |
| `FIRST_BYTE_DISTINCT_10.reuse4.cc` | `76d8584b663b607e3bf1e479358ba3abcf23aad77345a78a11216214ce484ea4` |
| `FIRST_BYTE_DISTINCT_10.runtime.cc` | `bdba12057e50378cb158c9ca12c540ca670d976da3d5333b2d1b4a5d1b5c4a8c` |
| `HASH_PREFIX_4byte_255.reuse1.cc` | `3cd51431c58f8ce57ae2f040f6f660f7ee494721a30bb76fc92290e9a73101ef` |
| `HASH_PREFIX_4byte_255.reuse4.cc` | `44df32c7e27cc6a60e95f779f0b11f5c3fd7ba96c12bcfb98e8dba59309d95f8` |
| `HASH_PREFIX_4byte_255.runtime.cc` | `e7ba5b1b7237e8ae8932ce4926c4003fe5a96de53246fc94c0ed24546b845ccb` |
| `HTTP_HEADERS_50.reuse1.cc` | `31916e1feb41ceb3ecf7c110317bc66f5624dcc9dd86261f4b7706d95b17ef26` |
| `HTTP_HEADERS_50.reuse4.cc` | `55de94eb8ce9263a8fd7bfde9fba3bc2ce544b5aaec486a3b20d029af482f781` |
| `HTTP_HEADERS_50.runtime.cc` | `b4d485fd7fab954670f6c63816f25876c430c6599eb3143d816998e35bbacc94` |
| `HTTP_METHODS_10.reuse1.cc` | `7cf5605f9f3bbd97e72ff9e83a833c8028f6d190263daea1323d1e33673b67b0` |
| `HTTP_METHODS_10.reuse4.cc` | `5fd2edea997fee70a8cf6e566822f81ca30dfe583b3e454d8ad1836a35ce7c2c` |
| `HTTP_METHODS_10.runtime.cc` | `9d26b11153ef391c49f032e48f30acc66c743266762712e7378505c9eabde340` |
| `JSON_FIELDS_10.reuse1.cc` | `7bd4a881904d1166d3ac4c12d01c0e71a0ca5650aa090025dfc887871a6438d9` |
| `JSON_FIELDS_10.reuse4.cc` | `00d9649c6dc2563bf100ad1a3abb59a1a96e11edd93e7e7cce68878696854935` |
| `JSON_FIELDS_10.runtime.cc` | `0d1159fe1b5b80dda64af6d6bf74f0da192e141f0c2d1a3b1feb1ffff5623960` |
| `PREFIX_FAMILY_10.reuse1.cc` | `0dcc5c0d50dc13c546a4702617ee68d64826085db55bb9a98687500bb5da8eb6` |
| `PREFIX_FAMILY_10.reuse4.cc` | `e445feaf457fc711b204e044df02d8d24aa933033a12a9563da35e6d41486daf` |
| `PREFIX_FAMILY_10.runtime.cc` | `9c025791866ab1abaca8478442657da8cca64d1b4e4506e1ca7dcbbf9fbd125a` |
| `TAIL_DISTINCT_10.reuse1.cc` | `a1a8c5ca717c3cbe940c5b496559067e577d3d87e7473ffb4b2b9c11e420aa92` |
| `TAIL_DISTINCT_10.reuse4.cc` | `a997075fbe3fda28ea916fc506c6096ee3adeef9331705ac6ff017813e67d436` |
| `TAIL_DISTINCT_10.runtime.cc` | `c6cdb53bc29423d13cd1e3e817efe2d85ecfe9e3149074ceb38a2f21082f4c66` |

Completed evidence files:

| Evidence | SHA-256 |
|---|---|
| `comparison.md` | `950fb4a631bc9cf13774154f32416eb0f359abc1c3d9ec49825ee4601bc38239` |
| `results.json` | `53fd9af70f155b7c1628f2ca315e7304d141a8580cc2bbb84a2e3252658e8e6f` |
| `manifest.json` | `239b032348c11b530c8a6fc7601479fa06f8abd4bd7652e65e136795f2826b38` |
| `build.json` | `cbe79d372b891635a0e71836217377c22a2716cc6d83eee028d17957d3d91150` |

## Reproduction and historical data

From the compiler development environment, with Clang 22.1.5 selected:

```sh
python3 -B scripts/compare_optimization.py prepare \
  --baseline-ref d91a6982235a49a093e47b3ff65293383f325e12 \
  --output /tmp/meta-match-comparison
python3 -B scripts/compare_optimization.py build \
  --output /tmp/meta-match-comparison
```

The default common flags are those recorded above. Verify the header, runner,
template and generated-source pins; changes require fresh preparation and
untimed builds. Obtain a real parent-issued exclusive grant and shared lock
before measurement; do not create an approval yourself:

```sh
python3 -B scripts/compare_optimization.py measure \
  --output /tmp/meta-match-comparison \
  --grant-file /path/to/parent-grant.json \
  --slot performance-exclusive --lock-file /path/to/shared-measurement.lock \
  --repetitions 7 --compile-repetitions 3 --inputs 30600 --passes 128
```

Use the parent's actual slot/paths, not the illustrative placeholders. Do not
add `--runtime-only` when reproducing full compile-cost evidence. See
[performance instructions](../../tests/performance/README.md) for settings,
validation and limitations and [README](../../README.md#benchmark-comparisons)
for the separate three-strategy workflow.

Existing `artifacts/bench_report/` files are preserved historical data. Earlier
compile drivers differed in keys/work and allowed dead-code elimination;
those compile results are not a same-work comparison, and their runtime
numbers do not establish this implementation's performance. Neither prototype
nor intermediate-header nor runtime-only-gate results are substituted for any
final table cell above.
