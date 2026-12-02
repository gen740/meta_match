# Known-length dispatch on arm64 macOS

Apple Clang 21.0.0, C++23, O3, no LTO, five repetitions per successful case. The standalone header is from `e6104da`, HOSQ from `7f58f17`, and the isolated Glaze port from `bc55f19`. Every query returns a verified field index. Glaze plan and lookup parity were checked against the pinned upstream checkout before timing.

![Shuffled 50% hits and incremental O3 compile time](lookup.svg)

## Medians by dataset

Runtime is elapsed nanoseconds per lookup on the mixed 50% hit corpus. Compile time is the difference in milliseconds between paired O3 object compilations with precompiled headers. A dash marks an invalid plan.

| Dataset | Glaze plan | meta_match ns | HOSQ ns | Glaze ns | meta_match ms | HOSQ ms | Glaze ms |
|---|---|---:|---:|---:|---:|---:|---:|
| words3 | invalid | 2.69 | 2.11 | — | 16.53 | 17.13 | — |
| words5 | full_flat | 3.01 | 2.65 | 2.89 | 21.50 | 23.22 | 57.20 |
| ascii7_24 | front_hash | 7.96 | 7.18 | 2.27 | 56.12 | 64.16 | 55.22 |
| json10 | unique_index | 2.71 | 6.71 | 5.52 | 26.72 | 30.00 | 45.36 |
| prefix16 | full_flat | 5.66 | 3.58 | 4.06 | 48.51 | 50.81 | 127.58 |
| uint32_32 | front_hash | 6.63 | 3.82 | 5.76 | 72.15 | 103.83 | 63.17 |
| uint32_128 | front_hash | 8.40 | 4.74 | 6.36 | 369.28 | 614.95 | 146.83 |
| uuid4_32 | front_hash | 10.78 | 10.46 | 2.73 | 95.77 | 103.74 | 114.12 |

On ten JSON field names, standalone meta_match took 2.71 ns per mixed lookup and the Glaze port took 5.52 ns. The ordering reversed on 32 UUIDv4 keys (10.78 and 2.73 ns). For 16 long keys with a shared prefix, matches alone favored Glaze (3.90 vs 10.02 ns); misses in the last byte favored meta_match (1.70 vs 3.79 ns). On 128 unpadded decimal names the HOSQ matcher had the lowest mixed runtime and the highest incremental compile cost.

The three-word schema rejected by the Glaze planner illustrates a potential fallback use. These complete-view measurements alone do not quantify a fallback inside a JSON reader, where discovering the key length can add work. Each result describes one key list and one machine. Warm caches and five runs do not establish universal rankings.

[All medians and observed ranges](summary.csv) · [Individual measurements](samples.csv) · [Plan selection](plans.csv) · [Exact keys and measurement environment](manifest.json) · [Method and reproduction commands](../../bench/lookup/README.md)
