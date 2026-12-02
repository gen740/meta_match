# JSON field lookup across 16 key sets

The Glaze columns use upstream Glaze headers at `bc55f19`. Each cell is **meta_match / Glaze**. Runtime is ns per lookup, and compile time is incremental compiler wall time in ms above a paired precompiled-header control. Each value is the median of five sequential repetitions with Apple Clang 21.0.0 on arm64 macOS, C++23, `-O3`, no LTO. A dash marks an invalid Glaze hash plan.

## Reading a field from the JSON cursor

Both implementations start immediately after the opening quote, return the verified index, and advance the cursor past the closing quote on success. Glaze selects a candidate using its unsized `decode_hash` and verifies the key plus quote with its compile-time spelling comparator. This table supersedes the earlier `find` plus sized-hash adapter. The all-hit column models a stream of known fields. The mixed column measures independent probes with 50% same-length final-byte misses. Values, colons, member assignment and document-level error handling are outside the timer.

| Key set | Keys | Glaze plan | All hits (ns) | 50% hits (ns) | Syntax only (ms) | O3 object (ms) |
|---|---:|---|---:|---:|---:|---:|
| words3 | 3 | invalid | 2.23 / — | 2.43 / — | 15.17 / — | 17.07 / — |
| words5 | 5 | full_flat | 2.48 / 3.04 | 2.88 / 3.07 | 18.51 / 65.14 | 29.47 / 73.55 |
| ascii7_24 | 24 | front_hash | 9.75 / 12.45 | 10.13 / 13.21 | 43.77 / 76.10 | 72.84 / 101.23 |
| json10 | 10 | unique_index | 9.64 / 11.08 | 9.83 / 11.63 | 24.07 / 46.58 | 31.10 / 73.14 |
| prefix16 | 16 | full_flat | 8.47 / 19.25 | 3.88 / 13.66 | 32.28 / 142.50 | 52.49 / 169.46 |
| first_byte16 | 16 | unique_index | 9.80 / 10.93 | 10.33 / 11.28 | 28.63 / 55.68 | 43.67 / 85.58 |
| middle_byte16 | 16 | unique_index | 9.96 / 11.31 | 10.32 / 11.33 | 23.53 / 69.36 | 45.86 / 90.05 |
| last_byte16 | 16 | unique_index | 9.86 / 10.63 | 4.65 / 5.02 | 27.37 / 69.26 | 33.15 / 77.39 |
| lengths16 | 16 | unique_index | 4.42 / 9.02 | 4.44 / 8.87 | 48.91 / 64.73 | 83.97 / 88.48 |
| clustered16 | 16 | full_flat | 3.95 / 14.17 | 3.73 / 6.41 | 32.92 / 87.98 | 51.94 / 104.53 |
| http_headers16 | 16 | unique_per_length | 3.45 / 10.76 | 4.05 / 11.91 | 35.10 / 78.25 | 64.68 / 105.39 |
| uint32_16 | 16 | front_hash | 3.49 / 12.49 | 4.12 / 12.78 | 34.46 / 69.33 | 60.57 / 82.53 |
| uint32_32 | 32 | front_hash | 4.12 / 13.15 | 4.76 / 13.54 | 64.27 / 81.83 | 128.38 / 114.95 |
| uint32_128 | 128 | front_hash | 5.65 / 15.12 | 6.00 / 15.65 | 286.85 / 197.93 | 697.97 / 303.17 |
| uuid4_16 | 16 | front_hash | 4.18 / 13.49 | 4.56 / 13.73 | 31.23 / 95.64 | 62.00 / 122.79 |
| uuid4_32 | 32 | front_hash | 10.80 / 14.26 | 11.19 / 14.34 | 62.77 / 145.24 | 136.44 / 170.33 |

Across the 15 constructible Glaze plans the trie had the lower median field-lookup time in both hit mixes on this machine. The margin varied: with five English words and 50% hits the medians were 2.88 and 3.07 ns, while with 16 HTTP header names they were 4.05 and 11.91 ns. For 128 decimal keys, the trie's lower runtime came with a higher incremental object build cost (697.97 vs 303.17 ms).

![All-hit and mixed field lookup and object-field compilation](lookup.svg)

## Looking up an already sliced key

Each implementation receives a complete string view. Glaze uses its sized decoder and verifies the candidate by exact string equality. The compile columns instantiate this entry point alone.

| Key set | Keys | Glaze plan | 50% hits (ns) | Syntax only (ms) | O3 object (ms) |
|---|---:|---|---:|---:|---:|
| words3 | 3 | invalid | 2.27 / — | 12.14 / — | 20.79 / — |
| words5 | 5 | full_flat | 2.66 / 2.84 | 19.85 / 59.96 | 28.94 / 69.03 |
| ascii7_24 | 24 | front_hash | 7.72 / 2.25 | 42.76 / 52.39 | 64.46 / 72.90 |
| json10 | 10 | unique_index | 7.43 / 5.75 | 16.11 / 49.18 | 31.90 / 54.42 |
| prefix16 | 16 | full_flat | 3.46 / 4.12 | 32.46 / 137.68 | 52.62 / 149.64 |
| first_byte16 | 16 | unique_index | 7.66 / 2.40 | 28.23 / 50.44 | 39.73 / 65.15 |
| middle_byte16 | 16 | unique_index | 7.95 / 2.37 | 29.26 / 56.57 | 34.95 / 69.21 |
| last_byte16 | 16 | unique_index | 4.50 / 2.21 | 27.54 / 62.95 | 43.71 / 63.49 |
| lengths16 | 16 | unique_index | 4.41 / 6.20 | 41.00 / 59.05 | 72.37 / 60.84 |
| clustered16 | 16 | full_flat | 3.68 / 5.79 | 27.38 / 81.21 | 53.19 / 88.50 |
| http_headers16 | 16 | unique_per_length | 3.30 / 5.82 | 33.31 / 75.78 | 54.62 / 72.01 |
| uint32_16 | 16 | front_hash | 3.35 / 5.70 | 28.72 / 65.20 | 54.66 / 70.13 |
| uint32_32 | 32 | front_hash | 4.00 / 5.90 | 55.49 / 69.40 | 113.34 / 84.19 |
| uint32_128 | 128 | front_hash | 4.90 / 7.03 | 283.37 / 159.09 | 628.95 / 174.93 |
| uuid4_16 | 16 | front_hash | 3.92 / 2.92 | 34.44 / 95.63 | 57.65 / 99.25 |
| uuid4_32 | 32 | front_hash | 10.91 / 3.01 | 59.19 / 126.10 | 119.23 / 130.38 |

[All seven runtime modes and observed ranges](summary.csv) · [Individual samples](samples.csv) · [Compiler, hashes and exact keys](manifest.json) · [Method and reproduction](../../bench/lookup/README.md)
