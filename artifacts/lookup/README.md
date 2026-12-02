# Compressed trie and Glaze key lookup across 16 key sets

Each cell lists **meta_match / Glaze port**. Runtime is nanoseconds per verified lookup in a shuffled mix of 50% hits and 50% same-length misses. Compile time is the additional wall time in milliseconds to instantiate the known-length lookup with the keys and headers already available. Smaller values are faster. A dash marks a key set for which the pinned Glaze planner returned `invalid`.

Both strategies ran sequentially on arm64 macOS with Apple Clang 21.0.0, C++23, `-O3` and no LTO. Values are medians of five repetitions. The runner checked the standalone port against upstream Glaze at `bc55f19` for all 16 sets. The [manifest](manifest.json) records the header hashes and every key.

| Key set | Keys | Glaze plan | Known length (ns) | Closing quote (ns) | Syntax only (ms) | O3 object (ms) |
|---|---:|---|---:|---:|---:|---:|
| words3 | 3 | invalid | 2.16 / — | 2.31 / — | 11.52 / — | 20.03 / — |
| words5 | 5 | full_flat | 2.53 / 2.86 | 2.80 / 8.51 | 14.17 / 45.66 | 22.41 / 51.92 |
| ascii7_24 | 24 | front_hash | 7.06 / 2.30 | 9.68 / 9.20 | 36.75 / 47.85 | 62.97 / 57.65 |
| json10 | 10 | unique_index | 7.04 / 5.39 | 9.31 / 7.24 | 18.27 / 40.00 | 26.53 / 44.04 |
| prefix16 | 16 | full_flat | 3.43 / 4.07 | 3.46 / 10.53 | 27.48 / 115.38 | 49.10 / 125.48 |
| first_byte16 | 16 | unique_index | 7.38 / 2.13 | 9.84 / 8.21 | 21.85 / 42.16 | 36.52 / 47.97 |
| middle_byte16 | 16 | unique_index | 7.60 / 2.19 | 9.80 / 7.87 | 23.43 / 43.90 | 38.51 / 53.57 |
| last_byte16 | 16 | unique_index | 4.23 / 2.03 | 4.26 / 5.95 | 21.94 / 45.91 | 38.53 / 52.55 |
| lengths16 | 16 | unique_index | 4.20 / 5.87 | 4.23 / 7.87 | 40.64 / 42.15 | 64.37 / 48.24 |
| clustered16 | 16 | full_flat | 3.47 / 5.59 | 3.41 / 7.03 | 29.55 / 60.53 | 44.46 / 70.41 |
| http_headers16 | 16 | unique_per_length | 3.18 / 5.53 | 3.92 / 9.12 | 29.30 / 56.43 | 53.00 / 61.08 |
| uint32_16 | 16 | front_hash | 3.34 / 5.50 | 4.05 / 10.20 | 26.76 / 46.27 | 48.92 / 52.66 |
| uint32_32 | 32 | front_hash | 3.87 / 6.07 | 4.58 / 10.29 | 56.43 / 60.46 | 99.78 / 66.42 |
| uint32_128 | 128 | front_hash | 4.64 / 7.09 | 5.70 / 10.98 | 235.22 / 144.34 | 549.94 / 144.12 |
| uuid4_16 | 16 | front_hash | 3.82 / 2.74 | 4.45 / 9.27 | 31.03 / 74.97 | 51.99 / 77.27 |
| uuid4_32 | 32 | front_hash | 10.61 / 2.91 | 10.90 / 9.42 | 47.55 / 110.42 | 103.43 / 116.54 |

**Known length** takes a complete string view. **Closing quote** starts after an opening quote with the length unknown. On a hit, the trie consumes the unescaped field with `match_terminated`. The Glaze adapter scans for the quote and then uses the sized lookup. Glaze's full JSON parser has a separate unsized path. **Syntax only** covers the compiler front end. **O3 object** also includes optimization and code generation. Each compile sample subtracts a paired control compilation using the same precompiled header.

![Known-length matching, terminated matching and incremental object compilation across all 16 key sets](lookup.svg)

## Reading the comparison

- **Position of the distinguishing byte.** In the three nine-byte fixtures, Glaze selects `unique_index` and takes 2.03–2.19 ns for known-length input. The trie takes 7.38 ns with a varying first byte and 4.23 ns with a varying final byte. Half the queries replace the final byte with the same missing character. In the last-byte fixture those misses therefore all follow the same path.
- **Growth of a decimal key set.** The 16-, 32- and 128-key uint32 fixtures use the same unpadded decimal sequence, truncated to each size. At 128 keys the trie takes 4.64 ns per known-length lookup versus 7.09 ns for Glaze. Its incremental object compilation takes 549.94 ms versus 144.12 ms.
- **Effect of knowing the length.** With 16 UUIDs the Glaze port leads for complete views (2.74 vs 3.82 ns). When the caller also needs to locate and consume the closing quote, the trie leads (4.45 vs 9.27 ns). With the 32-UUID fixture the port leads in both columns. These are measurements of one fixed sample at each size.

[All six runtime modes and observed ranges](summary.csv) · [Individual samples](samples.csv) · [Plans](plans.csv) · [Reproduction and methodology](../../bench/lookup/README.md)
