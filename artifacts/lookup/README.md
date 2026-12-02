# Compressed trie and Glaze key lookup

Apple Clang 21.0.0 on arm64 macOS, C++23, O3, no LTO. Each cell is the median of five repetitions. Both dispatchers are built from headers in this repository. The Glaze port tracks `bc55f19`. The [manifest](manifest.json) records the exact header hashes and keys.

![Known-length matching, terminated matching and incremental compilation](lookup.svg)

| Key set | Glaze plan | Known length, ns (trie / hash) | Closing quote, ns (trie / scan + hash) | O3 object, ms (trie / hash) |
|---|---|---:|---:|---:|
| words3 | invalid | 2.10 / — | 2.35 / — | 19.39 / — |
| words5 | full_flat | 2.55 / 2.82 | 2.77 / 8.26 | 22.95 / 53.75 |
| ascii7_24 | front_hash | 7.07 / 2.28 | 10.03 / 9.08 | 63.39 / 55.59 |
| json10 | unique_index | 6.79 / 5.42 | 9.18 / 8.55 | 28.96 / 45.03 |
| prefix16 | full_flat | 3.36 / 3.90 | 3.52 / 10.24 | 51.63 / 121.43 |
| uint32_32 | front_hash | 3.96 / 6.40 | 4.39 / 10.21 | 99.86 / 66.11 |
| uint32_128 | front_hash | 4.44 / 6.62 | 5.65 / 11.09 | 544.55 / 147.49 |
| uuid4_32 | front_hash | 10.44 / 3.19 | 10.92 / 9.45 | 103.95 / 120.13 |

The two runtime columns use the same shuffled 50% hit mix. For known lengths each strategy returns the verified index. In the closing-quote column the trie consumes an unescaped key with `match_terminated`; the hash adapter locates the quote with `string_view::find` before its sized lookup. Each hit advances the cursor past the quote and each miss leaves it untouched. This measures lookup and cursor advancement on plain keys, independent of JSON escape handling and value parsing. The compile column measures only the complete-view entry point using paired precompiled-header controls. A dash indicates that the Glaze planner could not construct a table.

[All modes and observed ranges](summary.csv) · [Individual samples](samples.csv) · [Plans](plans.csv) · [Reproduction and methodology](../../bench/lookup/README.md)
