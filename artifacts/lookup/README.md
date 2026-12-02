# JSON field lookup across 16 key sets

The Glaze columns use upstream Glaze headers at `bc55f19`. The Glaze comparison tables give **current meta_match / Glaze**. Runtime is ns per lookup, and compile time is incremental compiler wall time in ms above a paired precompiled-header control. Each value is the median of five sequential repetitions with Apple Clang 21.0.0 on arm64 macOS, C++23, `-O3`, no LTO. A dash marks an invalid Glaze hash plan.

## Effect of changing the trie planner

Each pair below gives **previous / current meta_match**. The previous header is from [c2cccc2](https://github.com/gen740/meta_match/commit/c2cccc23d4567b62563c82be67baeb0496ddf9c6). Both headers ran in the same randomized measurement session as Glaze. The current planner reuses the declaration indices sorted for duplicate detection, computes each split from the endpoints of a sorted range, and records the children in one compile-time array.

| Key set | Keys | Glaze plan | Field syntax only (ms) | Field O3 object (ms) | Sliced O3 object (ms) | Field all hits (ns) | Field 50% hits (ns) |
|---|---:|---|---:|---:|---:|---:|---:|
| words3 | 3 | invalid | 12.50 / 11.09 | 16.14 / 16.42 | 18.40 / 9.25 | 2.17 / 2.19 | 2.46 / 2.42 |
| words5 | 5 | full_flat | 15.60 / 5.90 | 24.76 / 19.46 | 24.41 / 18.54 | 2.39 / 2.50 | 2.86 / 2.78 |
| ascii7_24 | 24 | front_hash | 32.78 / 26.75 | 68.63 / 55.01 | 60.10 / 48.15 | 9.41 / 9.76 | 10.06 / 10.40 |
| json10 | 10 | unique_index | 17.67 / 20.04 | 28.09 / 32.11 | 29.17 / 22.52 | 9.08 / 9.46 | 9.74 / 9.49 |
| prefix16 | 16 | full_flat | 29.47 / 18.53 | 48.28 / 40.83 | 46.04 / 33.41 | 8.18 / 8.32 | 3.72 / 3.71 |
| first_byte16 | 16 | unique_index | 24.90 / 21.03 | 36.32 / 33.54 | 35.35 / 35.02 | 9.91 / 9.62 | 9.73 / 10.12 |
| middle_byte16 | 16 | unique_index | 23.78 / 20.91 | 38.90 / 43.95 | 36.00 / 35.38 | 10.01 / 10.13 | 9.81 / 10.23 |
| last_byte16 | 16 | unique_index | 26.68 / 16.08 | 38.64 / 28.70 | 36.40 / 33.54 | 9.46 / 9.46 | 4.50 / 4.28 |
| lengths16 | 16 | unique_index | 38.22 / 27.18 | 68.27 / 46.84 | 59.56 / 36.46 | 4.33 / 4.39 | 4.46 / 4.39 |
| clustered16 | 16 | full_flat | 29.69 / 16.92 | 47.77 / 27.41 | 47.77 / 37.15 | 3.99 / 3.66 | 3.72 / 3.73 |
| http_headers16 | 16 | unique_per_length | 29.92 / 20.62 | 55.67 / 39.77 | 42.78 / 40.92 | 3.32 / 3.57 | 4.11 / 4.11 |
| uint32_16 | 16 | front_hash | 27.58 / 18.98 | 45.20 / 43.06 | 49.00 / 34.61 | 3.54 / 3.66 | 4.14 / 4.08 |
| uint32_32 | 32 | front_hash | 56.89 / 36.22 | 101.47 / 75.49 | 96.08 / 71.53 | 4.06 / 3.95 | 4.78 / 4.70 |
| uint32_128 | 128 | front_hash | 233.04 / 148.06 | 597.86 / 435.55 | 534.86 / 363.72 | 5.75 / 5.82 | 5.85 / 5.94 |
| uuid4_16 | 16 | front_hash | 23.45 / 18.87 | 48.72 / 43.40 | 52.11 / 44.21 | 3.98 / 3.96 | 4.31 / 4.70 |
| uuid4_32 | 32 | front_hash | 46.30 / 37.87 | 110.82 / 90.38 | 103.14 / 78.56 | 11.17 / 10.43 | 11.12 / 11.01 |

For 128 decimal keys, field syntax checking fell from 233.04 to 148.06 ms and incremental O3 compilation fell from 597.86 to 435.55 ms. Field O3 compilation was lower in 13 of the 16 cases. The ten JSON field names took 32.11 ms versus 28.09 ms previously. Mixed field lookup for 128 decimal keys took 5.94 ns versus 5.85 ns previously. The [sample ranges](summary.csv) show the variation across the five repetitions.

## Reading a field from the JSON cursor

Both implementations start immediately after the opening quote, return the verified index, and advance the cursor past the closing quote on success. Glaze selects a candidate using its unsized `decode_hash` and verifies the key plus quote with its compile-time spelling comparator. This table supersedes the earlier `find` plus sized-hash adapter. The all-hit column models a stream of known fields. The mixed column measures independent probes with 50% same-length final-byte misses. Values, colons, member assignment and document-level error handling are outside the timer.

| Key set | Keys | Glaze plan | All hits (ns) | 50% hits (ns) | Syntax only (ms) | O3 object (ms) |
|---|---:|---|---:|---:|---:|---:|
| words3 | 3 | invalid | 2.19 / — | 2.42 / — | 11.09 / — | 16.42 / — |
| words5 | 5 | full_flat | 2.50 / 3.08 | 2.78 / 2.99 | 5.90 / 49.24 | 19.46 / 53.99 |
| ascii7_24 | 24 | front_hash | 9.76 / 11.96 | 10.40 / 12.91 | 26.75 / 54.69 | 55.01 / 78.88 |
| json10 | 10 | unique_index | 9.46 / 10.84 | 9.49 / 11.44 | 20.04 / 37.08 | 32.11 / 46.81 |
| prefix16 | 16 | full_flat | 8.32 / 18.87 | 3.71 / 13.49 | 18.53 / 124.91 | 40.83 / 146.33 |
| first_byte16 | 16 | unique_index | 9.62 / 10.83 | 10.12 / 11.40 | 21.03 / 48.96 | 33.54 / 64.04 |
| middle_byte16 | 16 | unique_index | 10.13 / 10.94 | 10.23 / 11.27 | 20.91 / 48.68 | 43.95 / 65.87 |
| last_byte16 | 16 | unique_index | 9.46 / 10.45 | 4.28 / 4.86 | 16.08 / 51.38 | 28.70 / 67.11 |
| lengths16 | 16 | unique_index | 4.39 / 9.44 | 4.39 / 8.67 | 27.18 / 46.51 | 46.84 / 64.75 |
| clustered16 | 16 | full_flat | 3.66 / 14.06 | 3.73 / 6.37 | 16.92 / 69.22 | 27.41 / 78.83 |
| http_headers16 | 16 | unique_per_length | 3.57 / 10.75 | 4.11 / 10.93 | 20.62 / 65.54 | 39.77 / 80.40 |
| uint32_16 | 16 | front_hash | 3.66 / 12.03 | 4.08 / 12.66 | 18.98 / 54.47 | 43.06 / 69.52 |
| uint32_32 | 32 | front_hash | 3.95 / 12.68 | 4.70 / 12.84 | 36.22 / 70.80 | 75.49 / 88.12 |
| uint32_128 | 128 | front_hash | 5.82 / 14.93 | 5.94 / 15.18 | 148.06 / 171.22 | 435.55 / 261.92 |
| uuid4_16 | 16 | front_hash | 3.96 / 13.34 | 4.70 / 13.42 | 18.87 / 81.07 | 43.40 / 90.23 |
| uuid4_32 | 32 | front_hash | 10.43 / 14.26 | 11.01 / 14.28 | 37.87 / 113.07 | 90.38 / 148.01 |

![All-hit and mixed field lookup and object-field compilation](lookup.svg)

## Looking up an already sliced key

Each implementation receives a complete string view. Glaze uses its sized decoder and verifies the candidate by exact string equality. The compile columns instantiate this entry point alone.

| Key set | Keys | Glaze plan | 50% hits (ns) | Syntax only (ms) | O3 object (ms) |
|---|---:|---|---:|---:|---:|
| words3 | 3 | invalid | 2.25 / — | 6.70 / — | 9.25 / — |
| words5 | 5 | full_flat | 2.88 / 2.79 | 13.27 / 39.74 | 18.54 / 45.51 |
| ascii7_24 | 24 | front_hash | 7.76 / 2.20 | 28.56 / 50.82 | 48.15 / 58.04 |
| json10 | 10 | unique_index | 7.45 / 5.41 | 11.84 / 39.08 | 22.52 / 41.68 |
| prefix16 | 16 | full_flat | 3.39 / 4.28 | 18.37 / 121.90 | 33.41 / 118.83 |
| first_byte16 | 16 | unique_index | 7.61 / 2.17 | 20.10 / 44.56 | 35.02 / 46.07 |
| middle_byte16 | 16 | unique_index | 7.66 / 2.23 | 20.62 / 43.93 | 35.38 / 49.96 |
| last_byte16 | 16 | unique_index | 4.11 / 2.08 | 18.18 / 48.75 | 33.54 / 50.66 |
| lengths16 | 16 | unique_index | 4.25 / 6.07 | 24.34 / 42.83 | 36.46 / 46.74 |
| clustered16 | 16 | full_flat | 3.73 / 5.72 | 18.98 / 61.29 | 37.15 / 69.19 |
| http_headers16 | 16 | unique_per_length | 3.53 / 5.74 | 21.89 / 53.09 | 40.92 / 55.24 |
| uint32_16 | 16 | front_hash | 3.73 / 5.57 | 14.44 / 47.54 | 34.61 / 56.14 |
| uint32_32 | 32 | front_hash | 4.61 / 6.12 | 32.44 / 53.83 | 71.53 / 66.01 |
| uint32_128 | 128 | front_hash | 5.36 / 6.29 | 149.85 / 138.51 | 363.72 / 151.45 |
| uuid4_16 | 16 | front_hash | 4.21 / 3.28 | 19.53 / 76.49 | 44.21 / 81.11 |
| uuid4_32 | 32 | front_hash | 10.93 / 2.86 | 34.57 / 104.54 | 78.56 / 106.00 |

[All seven runtime modes and observed ranges](summary.csv) · [Individual samples](samples.csv) · [Compiler, hashes and exact keys](manifest.json) · [Method and reproduction](../../bench/lookup/README.md)
