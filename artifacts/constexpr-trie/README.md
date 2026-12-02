# Traversing the compile-time trie directly

Each cell is **previous / direct walk**. The previous header is the optimized dispatcher from [12fea36](https://github.com/gen740/meta_match/tree/12fea36375e7a84494a8e36c01bbab3f2d6d0cf8). The experimental dispatcher runs one loop over the nodes produced by `make_trie`, binary-searches each group of children, and verifies the candidate.

Apple Clang 21 on arm64 macOS, C++23, O3, no LTO. Values are medians of five repetitions interleaved across implementations. Compile times subtract a paired precompiled-header control. Field lookup starts after the opening quote and commits past the closing quote on a hit. The sliced-key entry point accepts a complete string view. The [samples](samples.csv) contain the two meta_match strategies; the [manifest](manifest.json) identifies the inputs and compiler.

| Key set | Field O3 (ms) | Sliced O3 (ms) | Field all hits (ns) | Field 50% hits (ns) |
|---|---:|---:|---:|---:|
| words3 | 18.10 / 20.66 | 15.19 / 19.07 | 2.19 / 12.57 | 2.39 / 10.52 |
| words5 | 20.63 / 19.94 | 22.06 / 23.25 | 2.44 / 17.69 | 2.93 / 18.37 |
| ascii7_24 | 47.24 / 40.27 | 47.37 / 49.24 | 2.36 / 18.02 | 2.93 / 15.14 |
| json10 | 27.18 / 33.67 | 27.74 / 26.33 | 7.49 / 12.65 | 7.83 / 11.22 |
| prefix16 | 35.84 / 39.96 | 37.87 / 40.87 | 3.05 / 17.81 | 2.41 / 12.40 |
| first_byte16 | 37.09 / 37.78 | 33.20 / 32.61 | 1.66 / 8.59 | 2.76 / 10.71 |
| middle_byte16 | 34.14 / 30.97 | 28.95 / 42.13 | 1.66 / 8.54 | 2.70 / 10.76 |
| last_byte16 | 34.21 / 34.70 | 30.82 / 33.10 | 1.66 / 8.55 | 3.74 / 10.32 |
| lengths16 | 51.37 / 42.27 | 46.89 / 39.84 | 4.45 / 27.84 | 4.43 / 23.77 |
| clustered16 | 31.68 / 37.89 | 29.09 / 39.88 | 1.96 / 17.29 | 5.15 / 11.01 |
| http_headers16 | 47.13 / 39.59 | 45.82 / 39.21 | 3.48 / 16.98 | 4.13 / 16.19 |
| uint32_16 | 34.09 / 29.77 | 35.33 / 34.29 | 3.12 / 17.14 | 3.03 / 14.83 |
| uint32_32 | 62.19 / 56.93 | 57.08 / 59.15 | 2.77 / 23.65 | 3.45 / 18.49 |
| uint32_128 | 260.12 / 252.94 | 263.15 / 267.84 | 3.91 / 31.82 | 3.37 / 25.49 |
| uuid4_16 | 39.10 / 39.08 | 37.87 / 42.60 | 3.27 / 14.94 | 3.44 / 11.68 |
| uuid4_32 | 57.18 / 64.55 | 55.54 / 67.25 | 3.47 / 16.06 | 3.62 / 16.54 |

To reproduce the run from this branch:

```sh
git show 12fea36375e7a84494a8e36c01bbab3f2d6d0cf8:meta_match.hh > /tmp/previous_meta_match.hh
python3 bench/lookup/compare.py --previous-header /tmp/previous_meta_match.hh --runs 5 --out /tmp/trie-walk-results
```
