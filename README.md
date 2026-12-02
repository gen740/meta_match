# MetaMatch

`meta_match` is a header-only C++20 dispatcher for string keys known at compile
time. It generates comparisons and calls the selected nullary
handler directly, without a runtime hash table or indirect handler table.

## Compile time against Glaze

**One handler set** is one function with one callback for each known key. For example, a decoder for ten JSON fields compiles ten handlers. **Four handler sets** use the same ten field names in four functions with distinct callback types, all in one translation unit. That compiles forty handlers and measures how much work the compiler can reuse. In both columns, the time is for **one object file**, in seconds.

<!-- compile-table -->

For one handler set, **10 JSON fields** compiled in **0.179 s** with meta_match and **0.624 s** with Glaze. For **255 shared-prefix keys**, the times were **1.106 s** and **1.025 s**, respectively.

| Key set | Keys | meta_match · 1 set | Glaze · 1 set | meta_match · 4 sets | Glaze · 4 sets |
|---|---:|---:|---:|---:|---:|
| `HTTP_METHODS_10` | 10 | 0.174 | 0.646 | 0.217 | 0.666 |
| `JSON_FIELDS_10` | 10 | 0.179 | 0.624 | 0.255 | 0.670 |
| `PREFIX_FAMILY_10` | 10 | 0.176 | 0.625 | 0.223 | 0.670 |
| `FIRST_BYTE_DISTINCT_10` | 10 | 0.199 | 0.648 | 0.246 | 0.647 |
| `TAIL_DISTINCT_10` | 10 | 0.196 | 0.687 | 0.235 | 0.671 |
| `HTTP_HEADERS_50` | 50 | 0.300 | 0.731 | 0.604 | 0.893 |
| `HASH_PREFIX_4byte_255` | 255 | 1.106 | 1.025 | 3.034 | 1.809 |
| `words3` | 3 | 0.162 | invalid plan | 0.181 | invalid plan |
| `ascii7_24` | 24 | 0.216 | 0.657 | 0.323 | 0.742 |
| `lengths16` | 16 | 0.192 | 0.693 | 0.268 | 0.709 |
| `lengths70` | 70 | 0.419 | 0.705 | 0.886 | 0.956 |
| `clustered16` | 16 | 0.192 | 0.658 | 0.307 | 0.798 |
| `uint32_16` | 16 | 0.189 | 0.674 | 0.277 | 0.712 |
| `uint32_32` | 32 | 0.235 | 0.691 | 0.377 | 0.745 |
| `uint32_128` | 128 | 0.580 | 0.831 | 1.459 | 1.199 |
| `uuid4_32` | 32 | 0.233 | 0.713 | 0.414 | 0.831 |

Headers alone took 0.147 s for meta_match and 0.579 s for Glaze.

<!-- /compile-table -->

![Compile time for one and four handler sets, in seconds](benchmarks/compile.svg)

Each number is the median of three fresh Apple Clang 21 compilations on arm64 macOS, including header parsing, template instantiation, optimization and object emission. Both libraries use C++23 with `-O3 -DNDEBUG -march=native -fno-lto`. All builds use ordinary headers and exclude linking. Glaze could not build a hash plan for `restart`, `rebuild`, `rebuilt` (the `words3` row).

Both drivers start just after the opening quote of an unescaped JSON field and call the matching handler. meta_match finds the closing quote before passing a view to `match`. Glaze uses its JSON object reader’s hash dispatch, visitor and quoted-key verification. This measures field dispatch in isolation. [Compiler samples](benchmarks/compile.csv) · [Benchmark source](scripts/compile_fields.py) · [Glaze source at the measured revision](https://github.com/stephenberry/glaze/blob/bc55f19d8d55a62b7d491eb3cb79e8de63970f5f/include/glaze/json/read.hpp#L447-L491)

### Runtime and the cost of reusing the search

The C++20 complete-key benchmark measured the change from calling the handler at the search leaf to returning a key index and selecting the handler afterwards. With 255 keys and four handler sets, median object compilation fell from **5.09 to 3.30 s** (five paired builds). The input here is a complete key; the table above uses a C++23 JSON field driver.

| Complete-key workload | Previous (ns/lookup) | Current (ns/lookup) |
|---|---:|---:|
| 255 keys, four handler sets, all hits | 8.24 | 8.27 |
| 70 keys of increasing length, all hits | 3.64 | 4.03 |
| Same 70 keys, last-byte misses | 3.55 | 3.91 |

For the 64-byte key in the 70-key fixture, Apple Clang emits a conditional branch after each eight-byte comparison in the current version. The previous version combined those comparisons before branching. The 70-key cases were slower in all 21 paired runs. [Paired runtime results](benchmarks/runtime.csv)

### Reproduce the compile benchmark

From the repository root with Python 3 and Clang, check out the pinned Glaze source and run:

```sh
git clone https://github.com/stephenberry/glaze.git /tmp/meta-match-glaze
git -C /tmp/meta-match-glaze checkout --detach bc55f19d8d55a62b7d491eb3cb79e8de63970f5f
python3 -B scripts/compile_fields.py /tmp/meta-match-glaze /tmp/meta-match-compile.csv
cp /tmp/meta-match-compile.csv benchmarks/compile.csv
python3 -B scripts/render_compile.py
```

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

## Dispatch

Sort keys by length, then by spelling. The first and last keys in a range
tell us which bit first differs: a length bit when lengths differ, otherwise
a bit in the first unequal byte. Every key with a zero at that bit precedes
every key with a one. The compiler builds both halves using that same rule.

Lookup rejects absent initial bytes, follows those bit tests, checks the
complete candidate and invokes its original tuple entry. A byte test first
establishes the input length. Empty strings and embedded NULs work without
sentinels. The search returns the original tuple index. Its template parameters depend only on the keys and routing spellings, so different handler types can reuse the search.

For `cat`, `cup` and `cut`, all lengths are three. Byte 1 separates `a`
from `u`; in the `u` half, byte 2 separates `p` from `t`. The final
comparison also checks the skipped `c`, so `bat` misses.

Custom entries keep their original literal-routing semantics. A foreign
`view()` that differs from its `literal()` can match if the matching routing
prefix already isolates the entry. The library checks this once at compile
time. Built-in handlers use their key literal for both.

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
protected-page boundary checks on supported POSIX platforms. See [test details](tests/README.md).
