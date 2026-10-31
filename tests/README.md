# Regression verification

This suite uses only C++20, the C++ standard library, and Python's standard
library. It does not use the old benchmark-like `test.cc`, glaze, Google
Benchmark, hyperfine, or third-party test frameworks.

Run from any directory:

```sh
python3 scripts/test.py
python3 scripts/test.py --cxx clang++ --sanitizers on
python3 scripts/test.py --sanitizers off --no-guard-pages
```

The paths above assume the repository is the current directory; the runner
itself resolves source/include paths relative to its own location. Compiler
selection uses `--cxx`, then `CXX`, then an available `clang++`, `g++`, or `c++`.
`CPPFLAGS`, `CXXFLAGS`, and `LDFLAGS` are honored, but strict C++20 and the tested
optimization levels are enforced after user compilation flags. A normal
compiler installation with its C++ standard library is sufficient. The provided
Nix shell can also supply the compiler:

```sh
nix develop --command python3 scripts/test.py
```

For a previously saved flat JSON environment (e.g. a scratch `env.json`), use
`--env-json /path/to/env.json`. The runner neither enters a shell nor downloads
dependencies automatically.

`make test` calls the same runner, honoring Make's `CXX` and optional
`TEST_FLAGS="--sanitizers on"`; it has no benchmark dependency prerequisites.
When command-launch restrictions apply, invoke Make through Python:

```sh
python3 -c 'import subprocess; subprocess.run(["make", "test"], check=True)'
```

## Coverage

- Exact boolean results, exactly one invocation, and distinct handler identity,
  using a linear oracle rather than checksums or colliding IDs.
- Empty tuples, default/null empty views, empty keys, proper prefixes, different
  lengths, 63/64/65-byte boundaries, long shared-prefix keys of 128/129 bytes,
  and early/late byte splits.
- Embedded/trailing NUL, control bytes, signed/high-bit bytes, all 256 one-byte
  keys, and a 256-byte key containing every possible byte.
- Every single-byte substitution in the mixed and all-byte keys; every prefix,
  suffix, deletion, and selected insertions/extensions; deterministic random
  full-byte inputs and key mutations; exhaustive strings of length 0..5 over a
  six-byte alphabet containing NUL/control/high bytes.
- Mutable, temporary, moved value tuples and lvalue/temporary reference tuples;
  mandatory `match<0>`/nonzero-depth compatibility (including short-input,
  full-key, and singleton terminal checks); mutable/stateful/move-only/lvalue-only
  callables, no-copy dispatch, and exception propagation.
- Custom entries with authoritative `view()` keys differing from their literal
  lengths, foreign array-like literals, and const-callable reference tuples.
  Singleton `literal="abc"`/`view="ab"` must hit only `"ab"`. Mixed lengths,
  embedded NUL, empty views, mutations, guard pages, and legacy calls are checked.
- Mandatory `get_matched_array`/`get_next_candidates` helper compatibility,
  including cv/ref-qualified custom entries, ended-key versus actual-NUL byte
  handling, array-like literals, reordered const references, empty selections,
  and original-object/callable identity.
- Final small cached PREFIX fixtures: deliberately shuffled sparse ASCII and
  binary keys (empty, NUL, control, DEL, `0x80`, `0xff`), depth-three proof
  terminals and ordinary full-equality leaves. The same exact-identity oracle,
  exhaustive byte substitutions, mutations, random inputs, and protected pages
  apply to these selected schemas. Deterministic accepted-prefix extensions
  exercise unsupported lengths through 40 without assuming a root length guard.
  Legacy depths 0/2/3/4/200 use a full-key/lower-length-bound oracle, including
  substitutions before the requested depth and protected-page short/empty views.
  Selected move-only and copy-tracked terminal/leaf routes cover value/reference,
  temporary and moved tuples, retained original state, and miss side effects.
- Implementation-specific cached PREFIX assertions pin sparse-density selection
  (including its strict threshold), 16/17-key and 16/17-byte boundaries, the
  pairwise LCP=3/4 depth safeguard (including NUL), and rejection of sparse
  groups sharing eight bytes. Cached counts, original-index children, and
  terminal-versus-actual-NUL handling are checked directly. The rejected deep
  schema also receives runtime oracle/mutation/protected-page coverage.
- POSIX protected pages before and after inputs (including nonterminated exact
  keys, short prefixes, wrong final bytes, and inaccessible-pointer empty views).
  Unsupported platforms report a skip and still run all portable tests.
  `--no-guard-pages` explicitly exercises the portable fallback.
- Six duplicate-key compile-fail cases: ASCII, empty, embedded/trailing NUL,
  high bytes, controls, and mixed NUL/high bytes. Each has a compiling
  distinct-key control and must emit a duplicate/uniqueness diagnostic even
  when its runtime lookup is unrelated to the duplicate.

### Private policy assertions

The cached PREFIX assertions intentionally reference `meta_match::detail` and
are enabled by default for the final small cached PREFIX implementation. They
ensure these fixtures really select that route rather than silently testing a
fallback. They are regression checks for this policy, not additional public API
requirements or performance measurements. Public results alone cannot prove
that a root length-membership guard is absent.

When checking a historical header or a deliberately different implementation,
explicitly disable only these private assertions; all new public-contract tests
still run:

```sh
CPPFLAGS="-DMETA_MATCH_TEST_NO_PREFIX_DETAILS" python3 scripts/test.py
```

Do not use this opt-out to certify preservation of the final cached PREFIX
policy. The runner reports when the private assertions have been disabled.

The runner builds and executes `-O0` and `-O3 -DNDEBUG` with
`-std=c++20 -pedantic-errors`. Checks do not use `assert` and remain active under
`NDEBUG`. ASan+UBSan run by default if a minimal compiler/runtime probe succeeds;
`--sanitizers on` makes unavailable sanitizers an error, and `off` disables them.
A real suite failure after a successful probe is never downgraded to a skip.

All binaries and probes go in a unique system temporary directory, removed when
the runner finishes. `--keep-temp` retains that directory for diagnosis. Compiler
commands, active-check counts, coverage skips, and failures appear on stdout or
stderr. No benchmarks or timing measurements are performed.
