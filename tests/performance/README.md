# Header optimization comparison

This harness compares an actual baseline header with an actual integrated
header, without Google Benchmark or runtime dispatch prototypes. It extracts
all seven ordered key sets from `benchmark.cc`. It does not modify that file,
the headers, README or Makefile. Only Python's standard library is needed by
the runner. A C++20 GCC/Clang-style compiler is required (inline assembly and
noinline/always_inline attributes are used).

## Reproduce

From the repository, enter the Nix development environment, with `CXX` set,
or supply `--env-json /path/to/nix-environment.json` to `prepare`. The JSON
must be a flat environment-variable dictionary, e.g. one previously captured
inside the Nix environment. `--cxx /absolute/compiler/path` can override CXX.
No research-directory paths are embedded in the runner.

Preserve the baseline **before** concurrent header edits. Use a full immutable
Git commit/ref or an external saved header. Neither snapshot is checked in:

```sh
python3 -B scripts/compare_optimization.py prepare \
  --baseline-ref d91a6982235a49a093e47b3ff65293383f325e12 \
  --output /tmp/meta-match-comparison
python3 -B scripts/compare_optimization.py build \
  --output /tmp/meta-match-comparison
```

Alternatively use `--baseline-header /path/to/saved/meta_match.hh`. The output
must be outside this repository. `--header` selects another integrated header.
`prepare` captures the compiler, complete environment, source and header
hashes; `build` uses those pinned settings. Header/template/runner changes
require another `prepare` and `build`. Startup builds and correctness runs
are deliberately **untimed**, and must not be cited as performance evidence.

`build` emits a ready-to-measure notification after native correctness checks,
64/65-pass cancellation regression checks, optimized assembly generation and
clock-region structural inspection. It can run concurrently with development.
The checked runtime binaries retain noinline `timed_region` functions, with
inline real-header dispatch, both bounding steady-clock calls, and explicit
assembly markers. Inspect `runtime.s.timed-region.txt` and full `runtime.s`
to verify counter updates/dispatch remain inside the loop. Automated checks
are structural evidence, not a substitute for inspecting optimization quality.

## Parent-granted, exclusive measurements

Do **not** create your own approval in a coordinated run. Ask the parent for
an exclusive slot and its shared lock path. The parent writes a grant JSON:

```json
{"approved": true, "slot": "performance-exclusive", "note": "Other timed workers paused"}
```

Then run, using that exact slot and a lock shared by all timed workers:

```sh
python3 -B scripts/compare_optimization.py measure \
  --output /tmp/meta-match-comparison \
  --grant-file /path/to/parent-grant.json \
  --slot performance-exclusive --lock-file /path/to/shared-measurement.lock \
  --repetitions 7 --compile-repetitions 3 --inputs 30600 --passes 128
```

The runner waits for approval, acquires the exclusive POSIX advisory lock, then
rechecks approval before each timed job. It holds the lock for the entire
measurement phase. Independent tools that do not honor that lock still require
parent scheduling. Grant revocation stops the next job; it does not preempt a
currently running child. Existing pending work is not cleaned up on failure.
`--grant-timeout` controls approval wait (default 3600 seconds). No compiler or
runtime timing is started while waiting for approval or the lock.

The parent should finish header edits before this phase: changes to the
integrated source header invalidate the manifest. Default measurements cover
all seven corpora, five runtime modes and four compile cases (syntax/O3 object
for one and four callable packs), for each old/new header. Compile warmups and
all startup builds are excluded from measured evidence. Case/header process
order is seeded and randomized separately in every repetition. Runtime input
seed changes each repetition but is identical within an old/new pair.

For a quick runtime gate before a full compile-cost measurement, add
`--runtime-only` to the `measure` command above. It skips **all compiler warmups
and timed compiles**, but still requires a current `prepare`/`build`, header/source/
runner hashes, verified binaries, parent grant and exclusive lock. Paired input
seeds, exact observables and native runtime oracle/warmup are unchanged.
`results.json` records `runtime_only: true`, zero compile repetitions and an empty
compile array; `comparison.md` explicitly reports compile cost as **not collected**,
while retaining runtime and static reports. This is not compile-cost evidence;
omit the flag for the unchanged full measurement. The `report` stage reads the
saved mode, so the flag need not be repeated. Runner changes require a fresh
`prepare` and `build`, coordinated by the parent before measurement.

## Workload and oracle

- Every six-key-frequency block gives each key exactly six occurrences in
  `hits`, or three hits plus three misses in `exactmixed50`. The latter is
  exactly 50% hits, with equal first-byte/last-byte/length-miss counts.
- All-miss modes mutate each source key uniformly. A first-byte miss uses a
  byte absent from every first byte in the corpus; a last-byte miss changes
  only the final byte to produce an absent key; a length miss has a length
  absent from the complete key set. Their distribution is reproducible and
  intentionally synthetic, not a claim about production traffic.
- Inputs round up to a multiple of `6 * key_count`. A `std::mt19937_64` engine,
  specified rejection sampler and Fisher-Yates shuffle pregenerate inputs;
  generation, ownership, string oracle and warmup are outside clocks.
- Handlers increment independent uint64 per-key counters. Miss flags increment
  a separate counter. Every input is checked individually before timing, with
  an independent linear string oracle and handler-identity check. After timing,
  every counter must equal its exact expected count times passes. Old/new
  observable counters, miss counts, input hashes and nonlinear digest must
  agree. Unlike rotate/XOR, these counters cannot cancel every 64 passes.
- Observable counter increments and native input-loop overhead are identical
  between headers. They impose a floor and may mask small improvements; do not
  interpret timings as the isolated cost of dispatch alone.
- Compile source contains externally visible dispatch functions with identical
  observable per-key counters. `reuse4` instantiates the same keys using four
  distinct `CounterFn<Tag, KeyIndex>` callable type packs. It tests key-metadata
  reuse across callable types; the compiler may merge identical machine code.

## Artifacts and measurement validity

`manifest.json` captures source/header hashes, flags (`-std=c++20 -O3 -DNDEBUG
-march=native -fno-lto` by default), compiler version, complete Nix environment,
platform and literal corpus keys. Native code is host-specific. Additional
compiler flags can be supplied to `prepare` using `--extra-flag=-flag`.

`results.json` retains raw wall times, per-child user/system CPU time and RSS
for compile jobs, native clock-region durations for runtime jobs, order,
commands, seeds and exact observable counters. Compile elapsed time includes
wrapper/startup overhead. Per-child `wait4` reports the wrapper/child's
`ru_maxrss`, converted to bytes on macOS/Linux. It is **not** cumulative
`RUSAGE_CHILDREN`, summed process-tree memory, or the difference between two
previous maximum-RSS readings. On a wrapper that forks several child processes
it is not necessarily a simultaneous whole-tree peak. Measurements are warm
cache; caches are not flushed. Compiler warmups are not recorded as timing.

`raw/` contains all measured-job compiler logs and runtime JSON. `old/` and
`new/` contain executable/object files, untimed correctness logs, full assembly,
marked native timed-region extracts and object section sizes. `sources/` holds
identical generated translation units shared by both headers. Executable text
bytes are read directly from Mach-O/ELF sections, distinguished from assembly
file bytes and total file size.

`comparison.md` summarizes medians, observed min/max ranges and new/old ratios.
Raw results should be examined before drawing conclusions. A ratio above 1 is
a regression, below 1 is an improvement; variability is not a statistical
confidence interval. A report is generated only after a complete validated
measurement phase and can be regenerated with the `report` stage. Failed or
interrupted runs retain partial results but are not summarized as complete.

Runner unit tests:

```sh
python3 -B tests/performance/test_runner.py
```
