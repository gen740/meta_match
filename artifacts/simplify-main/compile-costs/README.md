# Compiler costs of sorting and inlining

[Before (cd21c92)](https://github.com/gen740/meta_match/blob/cd21c923e5190199cabf897272eb96820b9f7f5c/meta_match.hh) and [after (a7767cd)](https://github.com/gen740/meta_match/blob/a7767cd03b9fde8e3268ac64ced2079f2bc99b09/meta_match.hh) use the same bit-test dispatcher. The update passes sort and duplicate-check records by const reference, compares equal-length key bytes with `std::char_traits<char>::compare`, and copies literal storage with its C++20 constexpr `copy`. This retains unsigned byte ordering and embedded NULs.

## End-to-end compilation

Apple clang version 21.0.0 (clang-2100.4.1.1), arm64 macOS, C++20, `-O3 -DNDEBUG -march=native -fno-lto`. Each number is the median wall time of seven fresh compiler processes. Within each fixture/phase/repetition pair the two headers run consecutively in randomized order. Syntax-only includes parsing, tuple construction and template instantiation. Object time includes optimization and code generation. The long-prefix set has 128 keys of 205 bytes with a common 202-byte prefix. The four-pack unit uses four different callable types per key. [Raw paired observations](compile.csv).

| Key set | Callable packs | Syntax before (ms) | Syntax after (ms) | O3 object before (ms) | O3 object after (ms) |
|---|---:|---:|---:|---:|---:|
| JSON_FIELDS_10 | 1 | 217 | 218 | 233 | 234 |
| long_prefix128 | 1 | 572 | 542 | 2239 | 2189 |
| HASH_PREFIX_4byte_255 | 1 | 638 | 602 | 1469 | 1460 |
| HASH_PREFIX_4byte_255 | 4 | 1714 | 1712 | 4869 | 4918 |

For the 16 single-pack dispatch translation units in the [lookup comparison](../README.md), Clang emitted byte-for-byte identical assembly text before and after. [Assembly SHA-256 values](assembly.csv). The comparison covers the standalone dispatch drivers under the specified flags.

## Cost of the sort

A separate translation unit instantiates only the schema and asserts uniqueness for the 255 four-byte keys. Clang's `-ftime-trace` event `EvaluateAsInitializer` for `schema::entries` includes building and sorting the record array. Only the comparator changes in this four-way comparison. Medians of seven traces. [Trace observations](sort-trace.csv).

| Comparator parameters | Equal-length comparison | Array initializer (ms) |
|---|---:|---:|
| by value | string_view operator< | 39.46 |
| by reference | string_view operator< | 36.98 |
| by value | char_traits::compare | 24.10 |
| by reference | char_traits::compare | 20.81 |

A separate three-run screening test measured 41.50 ms with the original comparator and standard sort, and 51.26 ms with a hand-written Shell sort. In the 128-key long-prefix plan, switching the literal copy loop to `char_traits::copy` moved Clang's aggregate `EvaluateAsConstantExpr` time from 32.9 to 5.1 ms with the improved comparator held fixed. That category covers the compiler's constant-expression evaluations. [Literal trace observations](literal-trace.csv).

## Forced inlining

These variants all start at the **before** header and differ only in which `META_MATCH_ALWAYS_INLINE` annotations are replaced by ordinary `inline`. The recursive function is `dispatch_range`; the public overloads call `dispatch`. The benchmark handlers use identical attributes in all builds. Runtime cells are medians of nine runs. Compile cells are medians of five. Mixed inputs have 50% hits with equal numbers of initial-byte, last-byte and length misses. [Raw inline observations](inline.csv).

| Forced-inline sites | 255 O3 (ms) | 255 hits (ns) | 255 mixed (ns) | 128 decimal hits (ns) | 128 decimal mixed (ns) |
|---|---:|---:|---:|---:|---:|
| public overloads, dispatch and recursion | 1459 | 4.06 | 4.30 | 3.82 | 3.24 |
| recursion only | 1465 | 4.76 | 4.16 | 4.27 | 4.03 |
| public overloads and dispatch only | 1525 | 5.81 | 4.48 | 5.03 | 4.19 |
| none | 1510 | 5.16 | 4.24 | 5.32 | 4.15 |

The update keeps the previous inlining policy. Removing forced inlining did not consistently improve both build time and lookup time. As an exploratory alternative, we tried a key-only lookup returning a tuple index followed by a separate handler selection. It reduced object generation for four 255-key callback packs in the screening run but changed the assembly in five of the sixteen standalone dispatch drivers, so it is outside this compile-time-only change.

## Reproduce

From the repository root:

```sh
work=$(mktemp -d)
mkdir "$work/current" "$work/bulk"
git show cd21c923e5190199cabf897272eb96820b9f7f5c:meta_match.hh > "$work/current/meta_match.hh"
git show a7767cd03b9fde8e3268ac64ced2079f2bc99b09:meta_match.hh > "$work/bulk/meta_match.hh"
python3 artifacts/simplify-main/compile-costs/measure.py --out "$work/compile.csv" "$work/current" "$work/bulk"
```

For the sort trace, generate a TU that includes the header, binds `constexpr auto& keys = meta_match::detail::views<...>` to the ordered fixture literals from the [manifest](../manifest.json), and evaluates `static_assert(meta_match::detail::schema<keys, keys>::unique)`. Compile with `clang++ -std=c++20 -O0 -ftime-trace=plan.json -c`. For inlining, use the parent directory's `compare.py` with `--cases HASH_PREFIX_4byte_255 uint32_128 --modes hits exactmixed50 --runs 9 --compile-runs 5` followed by the four header directories.
