# Simplifying the main dispatcher

The final revision caches each split by key set and index range so different handler tuples can reuse it. All four revisions use the public `match(string_view, tuple)` overload. The input contains the complete key. Each stage descends from the preceding one.

| Revision | Header lines | Change |
|---|---:|---|
| [baseline (`e6104da`)](https://github.com/gen740/meta_match/blob/e6104da3791788abf8cf55c6410246adadecbff1/meta_match.hh) | 944 | Starting main revision |
| [single (`5f5d4d8`)](https://github.com/gen740/meta_match/blob/5f5d4d8870a1c593c0fc69c4714107b84b6ea591/meta_match.hh) | 798 | Remove the separate prefix route |
| [whole (`7d8c2ce`)](https://github.com/gen740/meta_match/blob/7d8c2ce881981dafa5b51d6bf5fd85daa114418e/meta_match.hh) | 342 | Share a length-ordered whole-key binary search, including foreign entries |
| [final (`518afe7`)](https://github.com/gen740/meta_match/blob/518afe7edd2912677748a7885cd934e486a66523/meta_match.hh) | 377 | Generate a binary decision tree using the first differing bit |

![Lookup and compile times across all key sets](comparison.svg)

The follow-up [compiler cost measurements](compile-costs/README.md) profile constant evaluation and forced inlining on this dispatcher.

The [shared lookup and Glaze compile comparison](glaze-compile/README.md) measures the subsequent handler-independent search on 16 key sets.

## Results

Each lookup number is the median of nine shuffled, seed-paired runs. The compile number is the median wall time of five fresh compiler processes generating an O3 object for one handler pack, including header parsing. Jobs within each phase run sequentially in shuffled order. The runtime driver checks every probe against linear search and verifies per-handler counts. The comparison also checks counts, misses, input hashes and call totals across all four binaries.

Apple Clang 21.0.0 on arm64 macOS, C++20, `-O3 -DNDEBUG -march=native -fno-lto`. Each runtime sample runs 128 passes over at least 4,080 balanced inputs. Mixed samples have 50% hits and equal numbers of initial-byte, last-byte and length misses. Input generation and validation are outside the timed loop.

| Key set | Main ns | Prefix removed ns | Whole key ns | Final ns | Main ms | Prefix removed ms | Whole key ms | Final ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| HTTP_METHODS_10 | 2.28 | 3.13 | 2.19 | 2.03 | 244 | 274 | 251 | 260 |
| JSON_FIELDS_10 | 3.26 | 3.13 | 2.11 | 2.34 | 266 | 254 | 235 | 267 |
| PREFIX_FAMILY_10 | 2.71 | 3.11 | 2.23 | 2.12 | 272 | 256 | 261 | 269 |
| FIRST_BYTE_DISTINCT_10 | 5.12 | 4.99 | 2.01 | 2.07 | 241 | 246 | 255 | 234 |
| TAIL_DISTINCT_10 | 3.91 | 3.49 | 2.31 | 1.76 | 251 | 251 | 263 | 249 |
| HTTP_HEADERS_50 | 5.88 | 5.90 | 3.43 | 3.02 | 365 | 362 | 374 | 388 |
| HASH_PREFIX_4byte_255 | 9.28 | 9.52 | 4.29 | 4.44 | 1350 | 1298 | 1342 | 1618 |
| words3 | 1.66 | 1.66 | 1.77 | 1.40 | 275 | 223 | 248 | 246 |
| ascii7_24 | 5.18 | 5.38 | 3.48 | 2.40 | 295 | 274 | 283 | 293 |
| lengths16 | 6.36 | 6.06 | 2.36 | 2.43 | 265 | 274 | 285 | 249 |
| lengths70 | 4.65 | 4.76 | 4.13 | 3.33 | 457 | 540 | 539 | 508 |
| clustered16 | 2.53 | 2.45 | 2.94 | 2.08 | 269 | 268 | 248 | 250 |
| uint32_16 | 3.56 | 3.59 | 2.67 | 2.28 | 270 | 253 | 257 | 265 |
| uint32_32 | 6.21 | 6.37 | 3.19 | 2.69 | 335 | 331 | 289 | 462 |
| uint32_128 | 7.61 | 7.88 | 4.48 | 3.42 | 636 | 651 | 654 | 780 |
| uuid4_32 | 7.36 | 7.21 | 4.06 | 3.40 | 318 | 325 | 329 | 327 |

Removing the prefix route alone changed the HTTP-method mixed median from 2.28
to 3.13 ns; the final bit search measured 2.03 ns. The earlier prefix-only
experiment with just last-byte mutations used a different miss distribution.

The whole-key revision is the smallest implementation in the comparison. On
128 decimal keys the additional 35 lines reduced mixed lookup from
4.48 to 3.42 ns. On 255 four-byte keys the whole-key and final revisions
measured 4.29 and 4.44 ns, respectively. Generating the final 255-key object
took 1,618 ms compared with 1,350 ms on main.

## Further reductions tried

- Linear equality dispatch avoids the search tree. In a separate exploratory
  run it took about 56 ns for the mixed 128-decimal-key workload.
- Omitting the initial-byte filter saved a load on some hits but delayed
  rejection of absent initial bytes. For 50 HTTP headers this miss took
  0.60 ns with the byte-presence array and 2.55 ns without it.
- Lexicographic binary search with no length ordering was slower on each of
  ten exploratory mixed workloads. The whole-key commit retains the shorter
  alternative that kept length ordering.
- Packed two-, four- and eight-byte discriminators, different source-switch
  widths, and expanded comparisons each won individual workloads. None was
  needed for the uniform binary split used in the final header.

The exploratory timings above come from separate runs. The four-column table
and figure use the same interleaved run.

## Remaining trade-offs

- `hits`: final was lower on 15/16 median measurements. The largest final/main ratio was 1.01 for `HTTP_METHODS_10` (2.04 to 2.05).
- `exactmixed50`: final was lower on 16/16 median measurements. The largest final/main ratio was 0.89 for `HTTP_METHODS_10` (2.28 to 2.03).
- `firstbyte`: final was lower on 13/16 median measurements. The largest final/main ratio was 1.02 for `HTTP_HEADERS_50` (0.60 to 0.61).
- `lastbyte`: final was lower on 14/16 median measurements. The largest final/main ratio was 1.87 for `TAIL_DISTINCT_10` (0.69 to 1.29).
- `lengthmiss`: final was lower on 14/16 median measurements. The largest final/main ratio was 1.60 for `HTTP_HEADERS_50` (0.89 to 1.42).
- `object_ms`: final was lower on 8/16 median measurements. The largest final/main ratio was 1.38 for `uint32_32` (334.70 to 461.74).

Counts compare observed medians without significance testing. [Raw samples](samples.csv) cover every input mode. [The manifest](manifest.json) records the compiler, keys, flags and exact header hashes.

## Reusing the keys with four handler tuples

Each translation unit instantiates the same key set with four distinct callable packs. The only source change between the two headers is caching each discriminator by key set and sorted range. Times are median wall-clock milliseconds from five shuffled, serial Clang processes per cell, with the same flags as above. Both syntax-only and O3 object generation use the repository’s `scripts.compare_optimization.compile_source(keys, 4)` driver. [Raw observations](reuse.csv).

| Key set | Phase | Before caching (`13ac084`) | Final (`518afe7`) |
|---|---|---:|---:|
| HTTP_HEADERS_50 | syntax | 477 | 427 |
| HTTP_HEADERS_50 | object | 780 | 882 |
| HASH_PREFIX_4byte_255 | syntax | 1775 | 1962 |
| HASH_PREFIX_4byte_255 | object | 5318 | 5241 |

## Reproduce

From the repository root, use a new results directory. The driver uses Python 3 and Clang.

```sh
work=$(mktemp -d)
mkdir "$work/baseline"
git show e6104da3791788abf8cf55c6410246adadecbff1:meta_match.hh > "$work/baseline/meta_match.hh"
mkdir "$work/single"
git show 5f5d4d8870a1c593c0fc69c4714107b84b6ea591:meta_match.hh > "$work/single/meta_match.hh"
mkdir "$work/whole"
git show 7d8c2ce881981dafa5b51d6bf5fd85daa114418e:meta_match.hh > "$work/whole/meta_match.hh"
mkdir "$work/final"
git show 518afe7edd2912677748a7885cd934e486a66523:meta_match.hh > "$work/final/meta_match.hh"
python3 artifacts/simplify-main/compare.py --out "$work/results" --runs 9 --compile-runs 5 "$work/baseline" "$work/single" "$work/whole" "$work/final"
```
