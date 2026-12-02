# One branching rule for every key set

The three values in each cell are **radix / direct walk / expanded edges**, in that order.

| Header | How it dispatches a byte |
|---|---|
| [Radix](https://github.com/gen740/meta_match/blob/12fea36375e7a84494a8e36c01bbab3f2d6d0cf8/meta_match.hh) | Picks a bounded radix lookup when eligible and falls back to generated trie dispatch. |
| [Direct walk](https://github.com/gen740/meta_match/blob/819675404411f98620791714042c3362b7f98e75/meta_match.hh) | Binary-searches the current node's children at runtime. |
| [Expanded edges](../../meta_match.hh) | Generates one comparison per existing child. Every node uses the same rule. |

## Field lookup across 16 key sets

The reader supplies a bounded buffer starting after an opening quote. The closing quote and payload are still in the buffer, and the key length is unknown. On a hit, the reader advances past the closing quote. This times field selection only. Each mixed input set contains 50% valid keys and 50% final-byte mutations. Each compiler invocation uses Apple Clang 21.0.0 on arm64 macOS with C++23, O3 and LTO disabled. Compilation measures the generated field lookup translation unit, subtracting a matched precompiled-header control. The cells report medians of five repetitions in shuffled order.

| Key set | Field O3 (ms) | Field all hits (ns) | Field 50% hits (ns) |
|---|---:|---:|---:|
| words3 | 18.03 / 17.57 / 16.35 | 2.22 / 12.52 / 3.20 | 2.40 / 10.82 / 3.67 |
| words5 | 20.42 / 30.06 / 23.26 | 2.48 / 17.44 / 3.15 | 2.90 / 18.46 / 4.18 |
| ascii7_24 | 44.62 / 45.57 / 61.68 | 2.47 / 17.95 / 13.32 | 3.14 / 14.33 / 13.56 |
| json10 | 25.46 / 28.91 / 29.08 | 7.09 / 12.71 / 11.73 | 7.77 / 9.88 / 12.54 |
| prefix16 | 36.11 / 38.02 / 46.84 | 3.02 / 17.68 / 11.90 | 2.34 / 12.38 / 7.99 |
| first_byte16 | 34.97 / 36.31 / 40.60 | 1.63 / 8.50 / 12.38 | 2.60 / 11.56 / 13.38 |
| middle_byte16 | 34.86 / 29.91 / 39.18 | 1.66 / 8.22 / 12.63 | 2.57 / 10.73 / 13.55 |
| last_byte16 | 33.23 / 37.20 / 45.10 | 1.66 / 8.54 / 12.44 | 3.97 / 10.19 / 6.91 |
| lengths16 | 50.28 / 43.78 / 52.22 | 4.33 / 27.86 / 5.54 | 4.33 / 23.98 / 5.45 |
| clustered16 | 29.93 / 36.99 / 31.54 | 1.86 / 17.31 / 6.83 | 5.24 / 9.82 / 6.38 |
| http_headers16 | 44.97 / 40.64 / 48.33 | 3.41 / 17.66 / 5.18 | 3.96 / 17.55 / 5.94 |
| uint32_16 | 33.60 / 33.98 / 47.65 | 3.05 / 16.95 / 6.10 | 3.09 / 15.81 / 6.90 |
| uint32_32 | 48.26 / 49.85 / 91.82 | 2.83 / 22.29 / 6.86 | 3.37 / 17.24 / 8.00 |
| uint32_128 | 271.11 / 263.13 / 416.09 | 4.20 / 28.79 / 12.00 | 3.24 / 26.22 / 12.66 |
| uuid4_16 | 38.56 / 32.26 / 41.23 | 3.34 / 13.83 / 5.97 | 3.29 / 11.54 / 6.80 |
| uuid4_32 | 60.85 / 62.26 / 95.85 | 3.47 / 15.70 / 14.43 | 3.59 / 16.94 / 15.45 |

Expanded edges beat the direct walk in 13 of 16 mixed cases. The exceptions were `json10`, `first_byte16` and `middle_byte16`. The radix header led all 16 mixed cases. For 128 decimal keys, expansion reduced mixed lookup from 26.22 to 12.66 ns while increasing incremental O3 compilation from 263.13 to 416.09 ms. The radix header measured 3.24 ns and 271.11 ms.

The [raw samples](samples.csv) also include sliced-view lookup, frontend times, controls and all five repetitions. The [manifest](manifest.json) records the compiler, input keys and hashes. The CSV labels are `reference` for radix, `previous` for direct walk and `meta` for expanded edges.

## Generated code

In the `first_byte16` field driver, the first byte selects one of sixteen keys ranging from `axxxxxxxx` through `pxxxxxxxx`. Apple Clang 21 emits an unsigned range check on the byte minus 97, a jump-table load and an indirect branch (`br x10`). The targets check the candidate and closing quote. Other compilers and input sets can produce different instructions.

## Reproduction

```sh
git show 12fea36375e7a84494a8e36c01bbab3f2d6d0cf8:meta_match.hh > /tmp/radix_meta_match.hh
git show 819675404411f98620791714042c3362b7f98e75:meta_match.hh > /tmp/walk_meta_match.hh
python3 bench/lookup/compare.py --previous-header /tmp/walk_meta_match.hh --reference-header /tmp/radix_meta_match.hh --runs 5 --out /tmp/uniform-trie-results
```
