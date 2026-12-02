# JSON field lookup across 16 key sets

The Glaze columns use upstream Glaze headers at `bc55f19`. The Glaze comparison tables give **current meta_match / Glaze**. Runtime is ns per lookup, and compile time is incremental compiler wall time in ms above a paired precompiled-header control. Each value is the median of five sequential repetitions with Apple Clang 21.0.0 on arm64 macOS, C++23, `-O3`, no LTO. A dash marks an invalid Glaze hash plan.

## Effect of prefix-table lookup

Each pair below gives **previous / current meta_match**. The previous header is from [fb6fa96](https://github.com/gen740/meta_match/commit/fb6fa96b552d99f31e716b712e5c89dfe5e5b627). Both headers ran in the same randomized measurement session as Glaze. The current header indexes suitable prefix bytes in one table and checks the spellings in the resulting bucket. It also commits the matched key length once before invoking the selected handler. These measurements include both changes. The [plans](plans.csv) record which datasets use the table.

| Key set | Keys | meta_match path | Field syntax only (ms) | Field O3 object (ms) | Sliced O3 object (ms) | Field all hits (ns) | Field 50% hits (ns) |
|---|---:|---|---:|---:|---:|---:|---:|
| words3 | 3 | branches | 13.10 / 10.57 | 16.01 / 10.60 | 12.70 / 9.59 | 2.17 / 2.21 | 2.44 / 2.40 |
| words5 | 5 | branches | 12.60 / 9.51 | 15.37 / 18.97 | 20.17 / 17.11 | 2.46 / 2.47 | 2.98 / 2.92 |
| ascii7_24 | 24 | radix | 25.39 / 22.75 | 53.65 / 40.73 | 49.31 / 38.47 | 10.23 / 2.25 | 10.57 / 2.98 |
| json10 | 10 | radix | 15.01 / 18.63 | 27.42 / 24.02 | 30.19 / 23.02 | 9.08 / 8.00 | 9.99 / 7.35 |
| prefix16 | 16 | radix | 21.30 / 16.35 | 42.01 / 34.27 | 33.11 / 33.88 | 8.41 / 3.02 | 3.78 / 2.38 |
| first_byte16 | 16 | radix | 20.53 / 26.65 | 32.89 / 35.11 | 29.93 / 28.88 | 9.73 / 1.65 | 9.96 / 2.63 |
| middle_byte16 | 16 | radix | 17.36 / 23.99 | 33.97 / 33.51 | 38.10 / 33.03 | 10.32 / 1.68 | 10.60 / 2.53 |
| last_byte16 | 16 | radix | 18.26 / 17.24 | 41.22 / 33.84 | 32.72 / 27.64 | 9.59 / 1.68 | 4.59 / 3.93 |
| lengths16 | 16 | branches | 25.38 / 28.61 | 47.82 / 49.90 | 36.11 / 38.65 | 4.29 / 4.46 | 4.13 / 4.40 |
| clustered16 | 16 | radix | 22.81 / 18.10 | 36.34 / 29.00 | 39.96 / 28.15 | 3.91 / 2.00 | 3.73 / 5.02 |
| http_headers16 | 16 | branches | 19.93 / 20.48 | 40.04 / 40.73 | 43.83 / 46.48 | 3.49 / 3.60 | 4.19 / 3.97 |
| uint32_16 | 16 | radix | 18.85 / 20.27 | 33.68 / 33.77 | 39.95 / 31.36 | 3.44 / 3.03 | 4.03 / 3.13 |
| uint32_32 | 32 | radix | 32.43 / 30.20 | 74.29 / 54.01 | 71.16 / 53.57 | 4.15 / 3.01 | 4.59 / 3.57 |
| uint32_128 | 128 | radix | 149.22 / 133.18 | 431.42 / 238.06 | 369.41 / 233.78 | 5.52 / 3.94 | 5.78 / 3.49 |
| uuid4_16 | 16 | radix | 23.22 / 17.92 | 45.96 / 35.30 | 39.16 / 29.17 | 3.79 / 3.48 | 4.55 / 3.41 |
| uuid4_32 | 32 | radix | 34.25 / 37.00 | 85.55 / 53.83 | 68.98 / 50.98 | 10.53 / 3.44 | 11.43 / 3.63 |

Twelve fixtures use the radix table. For 128 decimal keys the first three bytes index 900 slots, with at most three candidates per slot. The buckets occupy 1,800 bytes on the measured target. Incremental O3 compile time fell from 431.42 to 238.06 ms, and mixed field lookup from 5.78 to 3.49 ns. The four-by-four clustered fixture shows the effect of the query mix: all-hit lookup improved from 3.91 to 2.00 ns, while 50% hits took 5.02 ns versus 3.73 ns previously.

## Reading a field from the JSON cursor

Both implementations start immediately after the opening quote, return the verified index, and advance the cursor past the closing quote on success. Glaze selects a candidate using its unsized `decode_hash` and verifies the key plus quote with its compile-time spelling comparator. This table supersedes the earlier `find` plus sized-hash adapter. The all-hit column models a stream of known fields. The mixed column measures independent probes with 50% same-length final-byte misses. Values, colons, member assignment and document-level error handling are outside the timer.

| Key set | Keys | Glaze plan | All hits (ns) | 50% hits (ns) | Syntax only (ms) | O3 object (ms) |
|---|---:|---|---:|---:|---:|---:|
| words3 | 3 | invalid | 2.21 / — | 2.40 / — | 10.57 / — | 10.60 / — |
| words5 | 5 | full_flat | 2.47 / 3.09 | 2.92 / 3.12 | 9.51 / 45.25 | 18.97 / 60.51 |
| ascii7_24 | 24 | front_hash | 2.25 / 12.33 | 2.98 / 13.59 | 22.75 / 58.43 | 40.73 / 77.92 |
| json10 | 10 | unique_index | 8.00 / 10.79 | 7.35 / 11.60 | 18.63 / 35.69 | 24.02 / 52.28 |
| prefix16 | 16 | full_flat | 3.02 / 18.86 | 2.38 / 13.82 | 16.35 / 126.04 | 34.27 / 147.68 |
| first_byte16 | 16 | unique_index | 1.65 / 11.20 | 2.63 / 11.27 | 26.65 / 52.38 | 35.11 / 59.10 |
| middle_byte16 | 16 | unique_index | 1.68 / 11.02 | 2.53 / 11.21 | 23.99 / 47.35 | 33.51 / 59.46 |
| last_byte16 | 16 | unique_index | 1.68 / 10.63 | 3.93 / 5.07 | 17.24 / 50.97 | 33.84 / 60.85 |
| lengths16 | 16 | unique_index | 4.46 / 9.66 | 4.40 / 9.06 | 28.61 / 46.25 | 49.90 / 62.91 |
| clustered16 | 16 | full_flat | 2.00 / 13.81 | 5.02 / 6.70 | 18.10 / 73.00 | 29.00 / 86.75 |
| http_headers16 | 16 | unique_per_length | 3.60 / 10.65 | 3.97 / 10.81 | 20.48 / 63.35 | 40.73 / 86.01 |
| uint32_16 | 16 | front_hash | 3.03 / 12.05 | 3.13 / 13.30 | 20.27 / 55.73 | 33.77 / 65.50 |
| uint32_32 | 32 | front_hash | 3.01 / 12.36 | 3.57 / 12.81 | 30.20 / 70.45 | 54.01 / 93.35 |
| uint32_128 | 128 | front_hash | 3.94 / 14.40 | 3.49 / 14.94 | 133.18 / 176.66 | 238.06 / 270.86 |
| uuid4_16 | 16 | front_hash | 3.48 / 13.81 | 3.41 / 13.86 | 17.92 / 83.88 | 35.30 / 98.54 |
| uuid4_32 | 32 | front_hash | 3.44 / 13.97 | 3.63 / 14.14 | 37.00 / 114.53 | 53.83 / 150.83 |

![All-hit and mixed field lookup and object-field compilation](lookup.svg)

## Looking up an already sliced key

Each implementation receives a complete string view. Glaze uses its sized decoder and verifies the candidate by exact string equality. The compile columns instantiate this entry point alone.

| Key set | Keys | Glaze plan | 50% hits (ns) | Syntax only (ms) | O3 object (ms) |
|---|---:|---|---:|---:|---:|
| words3 | 3 | invalid | 2.21 / — | 18.19 / — | 9.59 / — |
| words5 | 5 | full_flat | 3.01 / 2.89 | 11.34 / 47.32 | 17.11 / 50.74 |
| ascii7_24 | 24 | front_hash | 2.90 / 2.31 | 21.98 / 50.58 | 38.47 / 53.92 |
| json10 | 10 | unique_index | 5.90 / 5.59 | 15.80 / 39.74 | 23.02 / 42.61 |
| prefix16 | 16 | full_flat | 5.25 / 4.07 | 16.17 / 120.32 | 33.88 / 131.58 |
| first_byte16 | 16 | unique_index | 1.62 / 2.27 | 17.49 / 40.16 | 28.88 / 42.83 |
| middle_byte16 | 16 | unique_index | 1.71 / 2.29 | 17.66 / 42.55 | 33.03 / 45.46 |
| last_byte16 | 16 | unique_index | 2.02 / 2.12 | 18.23 / 49.87 | 27.64 / 57.95 |
| lengths16 | 16 | unique_index | 4.40 / 6.13 | 21.12 / 37.59 | 38.65 / 44.59 |
| clustered16 | 16 | full_flat | 2.03 / 5.89 | 19.15 / 62.47 | 28.15 / 71.13 |
| http_headers16 | 16 | unique_per_length | 3.61 / 5.49 | 18.90 / 60.81 | 46.48 / 62.96 |
| uint32_16 | 16 | front_hash | 2.89 / 5.73 | 16.92 / 51.14 | 31.36 / 54.99 |
| uint32_32 | 32 | front_hash | 3.44 / 5.96 | 26.14 / 55.94 | 53.57 / 62.99 |
| uint32_128 | 128 | front_hash | 3.01 / 7.05 | 143.89 / 135.12 | 233.78 / 148.41 |
| uuid4_16 | 16 | front_hash | 3.69 / 3.02 | 18.56 / 70.76 | 29.17 / 77.19 |
| uuid4_32 | 32 | front_hash | 3.92 / 3.14 | 30.67 / 114.47 | 50.98 / 112.62 |

[All seven runtime modes and observed ranges](summary.csv) · [Individual samples](samples.csv) · [Compiler, hashes and exact keys](manifest.json) · [Method and reproduction](../../bench/lookup/README.md)
