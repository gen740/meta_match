# MetaMatch

`meta_match` is a header-only C++20 dispatcher for string keys known at compile
time. It emits length/byte `switch` branches and calls the selected nullary
handler directly, without a runtime hash table or indirect handler table.

For isolated compile and runtime costs across JSON, numeric, UUID and shared-prefix keys, see the [lookup comparison](bench/lookup/README.md).

## Quick Example

```cpp
#include "meta_match.hh"

using namespace meta_match;

auto handlers = std::tuple{
    make_handler<"help">([] { show_help(); }),
    make_handler<"quit">([] { do_quit(); }),
    make_handler<"version">([] { show_version(); }),
};

bool ok = match(input, handlers);
```

`match` returns `true` and invokes exactly one handler on full equality. A miss
returns `false` without invoking any handler. The tuple holds the callables;
dispatch does not copy or move them. Mutable, stateful and move-only callables
are supported, and handler exceptions propagate to the caller.

## Optimized Dispatch

For canonical entries, planning depends on the ordered **keys**, not callable
types. Entries made with `make_handler` are canonical; a custom entry can use
this route when its `literal()` is a `StringLiteral` and `view()` equals that
literal's view. Other custom entries use the compatibility path below.
Different callable tuples with the same ordered canonical keys reuse the
key-planning specialization, though handler code still needs code generation.

### General Length/Discriminator Route

The general key-only planner partitions keys by exact length and selects
discriminating byte positions within each partition. Selection favors more
distinct byte values, with partition balance breaking ties; it need not walk a
shared prefix one byte at a time. Plan construction is iterative, so a long
shared prefix does not itself cause recursive constexpr traversal.

Its runtime path is:

1. For nonempty input, reject a first byte absent from the nonempty keys.
2. Select an exact-length partition. Lengths 0 through 64 use a switch; longer
   key lengths use generated equality branches.
3. Switch on the planned discriminator bytes to narrow the candidates.
4. Verify the entire selected key with string equality, then invoke its stored
   handler directly with `std::get<index>(handlers)()`.

Metadata guides code generation; dispatch does not interpret a runtime trie or
scan a runtime candidate list. Discriminator bytes alone do not prove equality.
Compiler decisions about jump tables, bit tests, comparisons and inlining depend
on compiler, optimization flags and key set; source-level switches are not an
assembly-shape or latency guarantee.

### Bounded Cached-Prefix Route

A small sparse canonical schema instead selects cached sequential-prefix
routing when all of these conditions hold:

- At most 16 keys, each at most 16 actual bytes long.
- At least two distinct first bytes among nonempty keys, with their count
  strictly less than two fifths of the inclusive minimum-to-maximum byte span.
- No pair of keys at least four bytes long shares its first four actual bytes.

These are route-selection bounds, not public limits on key count or length.
Other canonical schemas use the general planner. Selection depends only on
keys, not corpus names or callable types; it is a heuristic, not a claim that
prefix routing is optimal for every selected schema.

Counts and child candidates are cached by keys, depth and original tuple
indices. Generated switches invoke the original stored handlers without making
candidate subtuples. The pairwise restriction bounds prefix-node depths to
zero through three; shared prefixes beyond that do not select this route.

This route starts at depth zero without an upfront length-membership guard.
Every node checks for exact terminal length before reading the next byte;
recursion advances only after a readable byte has matched. Ordinary leaves
compare the complete key. A terminal invokes only after all earlier actual
bytes have matched and exact length has been established. Empty input therefore
requires no byte load, and a proper prefix or extension cannot be accepted just
because some routing bytes match. Duplicate-key validation applies before
route selection.

### Custom Entries and Legacy Calls

Noncanonical custom entries retain sequential `literal()`-byte routing, with
bounded literal indexing and complete equality against the authoritative
`view()` before invocation, including at terminals. This compatibility path is
not the callable-independent canonical planner. Custom entries with differing
literal and view bytes must still satisfy the existing literal-routing contract;
arbitrary inconsistencies are not a supported alternative key representation.
Duplicate authoritative views are rejected globally for compatibility tuples.

The legacy reference-tuple `match<N>` overload treats `N` as a lower bound on
input length, not permission to trust an unchecked prefix. Shorter inputs miss;
accepted inputs must match the complete key, including bytes before `N`.
New code should use `match(input, handlers)`.

### Input and Key Safety

- Inputs are `std::string_view` values: no terminator or padding is required.
  As usual, a nonempty view must reference its stated number of readable bytes.
- All 256 byte values are supported, including embedded/trailing NUL, control
  bytes and high-bit bytes. Byte dispatch uses unsigned values.
- End-of-key is represented by exact length, not a reserved byte. A NUL byte
  inside a key is not its end marker. Prefix-related keys remain distinct.
- Empty keys are supported. Empty/default views do not cause an input-byte
  load. An empty handler tuple always misses.
- Duplicate keys are rejected at compile time when dispatch is instantiated,
  including empty and binary duplicates, regardless of the runtime query.
- The library requires C++20 and the standard library only. The Glaze comparison
  drivers use C++23 because the supplied Glaze dependency requires it.

This is a fixed-key dispatcher, not a dynamic registry. Neither its layout nor
its performance should be assumed best for every key set; a linear chain can
be effective for tiny sets, and static hashing is a useful alternative.

## Functional Verification

The dependency-free regression runner builds strict C++20 tests at `-O0` and
`-O3 -DNDEBUG`, checks duplicate-key compile failures with positive controls,
and probes ASan/UBSan availability. Checks remain active with `NDEBUG`.

```sh
python3 scripts/test.py
python3 scripts/test.py --sanitizers on
```

A compiler with its C++ standard library is sufficient; the supplied shell is
also usable:

```sh
nix develop --command python3 scripts/test.py
```

Coverage includes exact Boolean results and handler identity/call count,
empty/default views, prefixes and long shared prefixes, full-byte keys and
mutations, reference/temporary tuples, no-copy and move-only callables,
exception propagation, custom-entry and legacy helper compatibility, and
protected-page boundary checks on supported POSIX platforms. Selected sparse
ASCII/binary prefix fixtures cover terminal and full-equality leaf routes,
unsupported input lengths, original-handler identity, and nonzero legacy depths.
Private policy checks pin selection thresholds and key/byte/depth bounds;
rejected deep-prefix schemas also receive public-contract coverage. See
[tests/README.md](tests/README.md) for options, skips and details.

Final validation of the integrated header on Clang 22.1.5 arm64 macOS passed
1,254,723 active checks in each of `-O0`, `-O3 -DNDEBUG` and ASan+UBSan runs,
with guard pages and private policy assertions enabled. All six duplicate
fixtures were rejected with positive controls passing. Separate driver oracles
passed 131,593 cases per strategy. These are correctness checks, not timing
measurements; evidence locations are in the [optimization summary](artifacts/optimization/summary.md).

## Benchmark Comparisons

### Compile Drivers

`_ct_meta.cc`, `_ct_if.cc` and `_ct_glaze.cc` share the root fixture
[`ct_keys.hh`](ct_keys.hh): exactly 100 two-byte keys ordered `"00"` through
`"99"`, identical queries, and identical nullary `BenchFn<I>` work. Each hit
writes its unique one-based tag, increments a volatile call count, and adds the
tag to a volatile sink. Misses do none of that work.

The strategies remain different:

- **meta_match:** keyed handler tuple, key-only planning and direct dispatch.
- **if_match:** ordered short-circuit equality fold, invoking the matching
  tuple entry directly.
- **Glaze:** existing `keys_wrapper`/`hash_info`/`decode_hash_with_size` API,
  bounds and full-key verification, then an index switch invoking the handler.
  Views of other lengths are rejected before hash decoding, so the two-byte
  corpus does not expose a short view to a wider hash read.

Mutable input globals and noinline dispatch wrappers keep the queries runtime
inputs in the normal non-LTO build. Boolean results feed a volatile result
mask; handler state and that mask determine the exit status. With the default
queries `"03"`, `"26"` and `"0a"`, every driver must return success, record two
calls, finish with tag 27 and sink 31, and record result mask 3. Optimized
assembly should retain query loads, dispatch calls, input-dependent decisions
and the observable stores; check this again when changing compiler or flags.

Compile comparisons measure frontend-only work with `-fsyntax-only` and object
generation separately. They include the common fixture and each strategy's
required headers and handler representation; they are not pure planner timings.

### Runtime Corpus

The Google Benchmark driver compares `meta_match`, a linear matcher and Glaze
across seven corpora: `http_methods_10`, `json_fields_10`, `prefix_family_10`,
`first_byte_distinct_10`, `tail_distinct_10`, `http_headers_50` and
`hash_prefix_4byte_255`. Each corpus has five modes:

| Argument | Label | Distribution |
| --- | --- | --- |
| 0 | `hits_only_balanced_shuffled` | Uniform successful keys, shuffled |
| 1 | `exact_50_percent_hits_shuffled` | Exactly 50% hits, balanced and shuffled |
| 2 | `absent_first_byte_misses` | First-byte mutations that miss |
| 3 | `last_byte_mutated_nonkeys` | Last-byte mutations that miss |
| 4 | `unsupported_length_misses` | Unsupported-length queries |

One Google Benchmark state iteration processes the complete precomputed
30,600-query sequence in a native loop, with `ClobberMemory` per query. The
sequence balances key coverage and is shared by the three strategies. Timing
includes Boolean-return accumulation, each hit's uint64 counter and xorshift/add
handler-state transition, and memory-clobber/native-loop overhead. Per-key counts
and states are observed independently afterward; this is not isolated lookup
latency. See [`benchmark.cc`](benchmark.cc) for construction and checks.
The 100-key compile fixture is a separate workload.

**Google Benchmark console CPU/real times are per batch, not per lookup.** The
report converts the declared time unit to nanoseconds and divides by
`lookups_per_iteration` (required to equal 30,600). Every raw repetition must
have `calls_total == iterations * 30600`, exact `hits_total` (all, half or zero
calls by mode), and `hit_fraction` of 1, 0.5 or 0. Its CPU ns/lookup tables and
plots show medians and observed min/max across repetitions.

### Final Three-Strategy Results

The corrected final [report](artifacts/bench_report_v2/summary.md) measures
benchmark source `8037dc4a…`, production header `f704839…` and unchanged reporter
`2ebff647…` on arm64 macOS with Clang 22.1.5 and Google Benchmark 1.9.5.
It retains all 105 cases, 315 raw runtime repetitions and 27 measured compile
samples, with three repetitions/runs, minimum runtime `0.1s`, and one compile
warmup per case (nine warmups). Actual Google random interleaving was enabled;
compile order was shuffled with seed `20261013`. Exact flags, hashes, context
and scheduling are in the [curated manifest](artifacts/bench_report_v2/manifest.json).
CPU affinity setting failed: these are not pinned-core results. Google's CPU
frequency metadata is unreliable and is not used to infer hardware frequency.

Selected CPU medians in **ns/lookup**, including the observable work above:

| Corpus / input | meta_match | if_match | Glaze |
| --- | ---: | ---: | ---: |
| hash_prefix_4byte_255 / hits | 13.962 | 21.787 | 10.334 |
| hash_prefix_4byte_255 / exactly 50% hits | 9.688 | 24.359 | 5.960 |
| first_byte_distinct_10 / hits | 7.376 | 2.571 | 8.221 |
| http_headers_50 / absent-first-byte misses | 0.697 | 7.427 | 1.886 |
| hash_prefix_4byte_255 / unsupported-length misses | 0.965 | 0.460 | 0.547 |

The ranking depends on the input: meta_match beats the linear matcher on the
255-key hit/mixed rows but not Glaze; the linear matcher is lower on distinct
first-byte hits, while meta_match is lower on headers' first-byte misses.
There is no fastest-overall claim. Whole-compile O3 object medians are
0.614 / 0.327 / 1.383 s (meta_match / if_match / Glaze); syntax and O1 costs
also place meta_match between the linear and Glaze drivers. Full observed
min/max and samples, not confidence intervals, are retained in the linked data.

[Runtime graph](artifacts/bench_report_v2/runtime_benchmark.svg) ·
[Compile graph](artifacts/bench_report_v2/compile_time.svg) ·
[Runtime samples](artifacts/bench_report_v2/runtime_summary.json) ·
[Compile samples](artifacts/bench_report_v2/compile_summary.json) ·
[Google batch times/counters](artifacts/bench_report_v2/raw/runtime_benchmark.json).

The final Glaze adapter uses a bounded constexpr supported-length table. The
intermediate `21080` run with a per-query key scan is not published or used
for conclusions. These host-specific warm-cache measurements are neither
universal speed guarantees nor worst-case bounds. The unchanged
[historical three-mode report](artifacts/bench_report/summary.md) has a different
input distribution and older compile drivers; its timings are not comparable.

### Measured Integrated-Header Results

The completed [optimization summary](artifacts/optimization/summary.md) compares
the actual integrated header (SHA-256 starting `f704839`) with baseline revision
`d91a6982235a49a093e47b3ff65293383f325e12`, using identical generated sources.
It retains all seven corpora, five runtime modes, syntax/O3 object costs for
one/four callable packs, peak RSS, executable text, medians and observed min/max.
These are before/after header results, not a meta_match/Glaze comparison.

Measurements used Clang 22.1.5 on arm64 macOS with
`-std=c++20 -O3 -DNDEBUG -march=native -fno-lto`, seven runtime and three compile
repetitions, and exclusive scheduling after correctness/assembly checks. They
include native loop and observable counter work, not isolated dispatch latency.
For the 255-key hash-prefix corpus with four callable packs, syntax wall time
fell from 9.092 to 3.253 s (about 64%) and O3 object time from 12.669 to 9.000 s
(about 29%); headers with four packs fell about 70% and 63%, respectively.
JSON hits/mixed medians improved about 40%/45%, headers hits 11%, and
tail-distinct last-byte misses 74%.

**Remaining regressions matter:** hash-prefix hits increased 4.8% with disjoint
observed ranges. JSON and headers first-byte misses increased 15.5% and 8.9%
(about 0.072 and 0.047 ns/call). Methods last-byte misses increased 17.2%,
3.571 [3.098,4.102] to 4.186 [3.142,4.432] ns/call; prefix-family hits
increased 13.3%, 5.220 [4.514,6.250] to 5.912 [3.992,6.220] ns/call.
The latter two have broad overlapping ranges. Methods hits have a final
new/old median ratio of 1.007, 3.315 [2.226,4.554] versus
3.337 [2.326,4.720] ns/call: the earlier exploratory hit-regression shape is
not reproduced, but reviewed baseline-identical kernel code is not a
zero-overhead guarantee. The full tables also include small regressions and
JSON text growth; not every scenario is faster or smaller.

Ranges describe observed variation, not confidence intervals. These warm-cache,
host-specific workloads establish neither a universal speedup nor a worst-case
bound. Prototype, intermediate-header and preliminary runtime-only numbers are
not used as final measurements. Reproduction details, exact hashes and retained
local evidence locations are in the summary.

The existing `artifacts/bench_report/` files are preserved **historical** data,
not measurements of the integrated implementation. Former compile drivers
differed in keys and observable work, and empty handlers/unused return values
allowed dead-code elimination; their compile results are not a same-work
comparison. The legacy runtime report has three modes, one sample per case,
and a different input distribution; its mixed mode was not exactly 50% hits.
It is not directly comparable to the five-mode balanced, shuffled format or
its batch-normalized timings. Previously quoted runtime nanoseconds likewise
do not establish this implementation's performance. Fresh runs require renewed correctness and
workload/assembly checks, no concurrent compilation or benchmark jobs, and
recorded compiler, flags, machine, input distribution and repetitions.

### Before/After Header Comparison

[`scripts/compare_optimization.py`](scripts/compare_optimization.py) compares
pinned old/new headers using identical generated C++20 sources, not substitute
dispatch prototypes. After the integrated header is stable, prepare snapshots
and perform untimed correctness/assembly checks:

```sh
python3 -B scripts/compare_optimization.py prepare \
  --baseline-ref d91a6982235a49a093e47b3ff65293383f325e12 \
  --output /tmp/meta-match-comparison
python3 -B scripts/compare_optimization.py build \
  --output /tmp/meta-match-comparison
```

Run these inside the compiler development environment. A saved environment can
instead be supplied with `--env-json` to `prepare`. The explicit revision above
is the pre-optimization baseline; `--baseline-header` also accepts an external
saved header. Outputs must stay outside the repository. Header, template or
runner changes require fresh preparation and builds.

The harness covers the seven runtime corpora, hits, exactly 50% mixed inputs,
and first-byte, last-byte and length misses. It validates handler identity and
per-key counters, retains optimized assembly, and compares frontend/object
costs for one versus four distinct callable packs sharing the same keys.
Counter and loop overhead are part of this workload, not isolated dispatch
latency.

The `measure` stage requires a parent-issued grant, matching slot and shared
exclusive lock; do not create your own approval in a coordinated run. See
[tests/performance/README.md](tests/performance/README.md) for the exact command,
scheduling contract, validation and limitations. Completed runs produce
`comparison.md`, raw `results.json` and provenance in `manifest.json`, alongside
sources, binaries and assembly. The completed integrated-header run is curated
in [artifacts/optimization/summary.md](artifacts/optimization/summary.md); raw
results and full environments remain outside the repository.

### Reproducing Three-Strategy Reports

The reporter has separate `prepare`, `build`, `measure` and offline `report`
stages. Coordinate even untimed compilation with the parent before preparing
or building. Use a fresh versioned directory **outside the repository**; no
stage overwrites root binaries, compile commands or historical artifacts.
Inside the development shell, or with a saved environment:

```sh
python3 -B scripts/bench_report.py prepare \
  --out-dir /tmp/meta-match-report-v2-run01 \
  --env-json /tmp/meta-match-recovery/env.json \
  --runtime-repetitions 3 --min-time 0.1s \
  --compile-runs 3 --compile-warmups 1 --seed 20261013
python3 -B scripts/bench_report.py build \
  --out-dir /tmp/meta-match-report-v2-run01
```

`--env-json` accepts a flat string environment or one under `cachedEnv`.
Preparation records the resolved compiler/version, platform, exact flags,
source hashes and environment hash. `--cxx`, `--extra-flag` and
`--benchmark-libs` can override preparation inputs. Building uses the saved
source/environment snapshot, checks all 105 registered cases, runs the
100-key compile-driver observables, and retains optimized assembly for parent
review. Neither stage collects timings. All binaries, objects, logs and
compiler temporary files stay under the external directory; `TMPDIR`, `TMP`,
`TEMP` and `NIX_BUILD_TOP` point at its existing `tmp/` directory. Changed
sources, flags, settings or reporter require a fresh preparation/build.

Only after parent correctness/workload/assembly review and exclusive scheduling:

```sh
python3 -B scripts/bench_report.py measure \
  --out-dir /tmp/meta-match-report-v2-run01 \
  --grant-file /path/to/parent-issued-grant.json --slot parent-assigned-slot \
  --lock-file /tmp/meta-match-recovery/measurement.lock
python3 -B scripts/bench_report.py report \
  --out-dir /tmp/meta-match-report-v2-run01 --png
```

Do not issue your own grant. It must contain `approved: true` and the matching
`slot`. All timings and compiler warmups hold the one shared exclusive lock
above; a busy lock or missing approval refuses measurement. Reusing an
attempted measurement directory is rejected, including partial runs. Other
workers must honor the same lock and the parent's exclusive schedule.

Google Benchmark keeps raw repetitions and aggregates. The parser requires all
seven corpora × five modes × three approaches, rejects errors, bad counters,
unknown cases, duplicate/missing repetitions and inconsistent timing aggregates,
and computes medians/min/max from raw samples. The untimed build probes Google
`--help` and enables `--benchmark_enable_random_interleaving=true` when supported;
otherwise measurements explicitly record fixed registration order. Compiler
jobs are shuffled across approaches/groups each repetition using the recorded
seed. Runtime interleaving uses Google's own random selection. Settings are
fixed at preparation, not silently overridden at measurement.

Compile timings use Python standard-library wall clocks around whole compiler
processes, with configurable untimed warmups and measured runs. Separate
`-fsyntax-only` (with `-O3`), `-c -O1` and `-c -O3` groups include process startup,
shared headers, strategy representation and handler work; they are not pure
planner timings. Python process/log setup overhead is included. Compile tables
retain median/min/max, mean and sample standard deviation; compile plots show
mean ± standard deviation. Caches are not flushed, and observed ranges are not
confidence intervals.

Completed reports write `compile_summary.json`, `runtime_summary.json`,
`compile_time.svg`, `runtime_benchmark.svg` and `summary.md`. SVG generation and
verification need only Python's standard library. `--png` adds PNG images only
if matplotlib is already installed. Raw repetitions, Google machine context,
compile durations/order/commands, grant/lock provenance, source snapshots and
build evidence remain in the external directory. **Never publish
`environment.json`**: it can contain private environment values; publish only
its hash. The authorized corrected final summary/JSON/SVG outputs and curated
provenance are published in [artifacts/bench_report_v2/](artifacts/bench_report_v2/summary.md).
Only the selected Google JSON is copied from `raw/`; environments, logs,
source copies and binaries stay external. Future runs need fresh external paths
and renewed parent authorization. Preserve `artifacts/bench_report/` unchanged.

Fake-JSON regression checks require no compiler, Google Benchmark or plotting
package and perform no timing runs:

```sh
python3 -B -m unittest discover -s tests/benchmark_report -v
```

After parent coordination, untimed runtime oracle/O3/sanitizer/guard-page checks
can be reproduced separately (this invokes compilers, not timing runs):

```sh
python3 -B tests/benchmark/verify.py \
  --env-json /tmp/meta-match-recovery/env.json \
  --output /tmp/meta-match-runtime-verify-new
```

`make bench-report BENCH_REPORT_FLAGS="--out-dir /tmp/meta-match-report-v2-run01"`
is an offline report shortcut. Select `BENCH_REPORT_STAGE=prepare`, `build` or
`measure` explicitly and supply the appropriate flags for those stages.
Legacy `make bench` and Hyperfine `make compile-time` remain manual timing
commands, not coordinated/granted reporting; do not run them alongside other
workers. Make's object-cost caption now correctly says `-O3`. Neither reporting
path is a functional regression runner or a before/after header comparison.
