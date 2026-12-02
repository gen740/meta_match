# Compiling JSON field dispatch with meta_match and Glaze

The two translation units start at the first byte after a field's opening quote, with the remaining buffer length. Each validates one unescaped field and invokes the corresponding counter on success. Each exposes either one or four externally callable functions, with a distinct callback type for every (pack, key) pair. In the four-pack translation unit each library can reuse computations for the same keys. Each compiled specialization was linked and checked on every fixture key and a near miss before publishing the timings.

The meta_match driver finds the closing quote and calls the public `match` function. The Glaze driver instantiates the [upstream JSON hash and verification path](https://github.com/stephenberry/glaze/blob/bc55f19d8d55a62b7d491eb3cb79e8de63970f5f/include/glaze/json/read.hpp#L447-L491) using `keys_wrapper`, `decode_hash<JSON>`, `visit` and a key literal including the closing quote. It calls the counter inside the visitor. Glaze receives the remaining buffer length and discovers the field boundary as its selected hash algorithm requires. Full document parsing, reflection over application members, and parsing member values are outside the measurement.

## Object compilation

Median wall time in seconds over three rounds of fresh compiler processes, including headers, template instantiation, optimization and object emission. Each round randomizes case order and library order within each pair. Apple Clang 21.0.0 (clang-2100.4.1.1), macOS arm64, `-std=c++23 -O3 -DNDEBUG -march=native -fno-lto` for both libraries. No PCH, compiler cache or link time. Glaze commit `bc55f19d8d55a62b7d491eb3cb79e8de63970f5f`, meta_match commit `9deaa1ee35f2f1170fcc35401d233ea6a8fee662`. Each case uses the [existing 16 key sets](../compare.py).

![Compile time by key set and pack count](compile.svg)

| Key set | Keys | meta_match 1 pack | Glaze 1 pack | meta_match 4 packs | Glaze 4 packs |
|---|---:|---:|---:|---:|---:|
| `HTTP_METHODS_10` | 10 | 0.174 | 0.646 | 0.217 | 0.666 |
| `JSON_FIELDS_10` | 10 | 0.179 | 0.624 | 0.255 | 0.670 |
| `PREFIX_FAMILY_10` | 10 | 0.176 | 0.625 | 0.223 | 0.670 |
| `FIRST_BYTE_DISTINCT_10` | 10 | 0.199 | 0.648 | 0.246 | 0.647 |
| `TAIL_DISTINCT_10` | 10 | 0.196 | 0.687 | 0.235 | 0.671 |
| `HTTP_HEADERS_50` | 50 | 0.300 | 0.731 | 0.604 | 0.893 |
| `HASH_PREFIX_4byte_255` | 255 | 1.106 | 1.025 | 3.034 | 1.809 |
| `words3` | 3 | 0.162 | invalid plan | 0.181 | invalid plan |
| `ascii7_24` | 24 | 0.216 | 0.657 | 0.323 | 0.742 |
| `lengths16` | 16 | 0.192 | 0.693 | 0.268 | 0.709 |
| `lengths70` | 70 | 0.419 | 0.705 | 0.886 | 0.956 |
| `clustered16` | 16 | 0.192 | 0.658 | 0.307 | 0.798 |
| `uint32_16` | 16 | 0.189 | 0.674 | 0.277 | 0.712 |
| `uint32_32` | 32 | 0.235 | 0.691 | 0.377 | 0.745 |
| `uint32_128` | 128 | 0.580 | 0.831 | 1.459 | 1.199 |
| `uuid4_32` | 32 | 0.233 | 0.713 | 0.414 | 0.831 |

With the same includes and no keys or dispatchers, the medians were 0.147 s for meta_match and 0.579 s for Glaze. Small-schema totals include that fixed cost. A build using a precompiled header or importing a module has a different cost profile. The invalid plan for `restart`, `rebuild`, `rebuilt` is reported as a compile-time diagnostic, with no successful object time.

## Why the shared search can cost runtime

The previous implementation called the handler at the matched leaf. The shared implementation returns the original index or a miss sentinel, then selects a handler. Clang can eliminate that intermediate result. In the 70-key fixture (`x` repeated 1 through 70 times), even the optimized byte comparison changes. For the 64-byte leaf, the previous AArch64 loop loads four register pairs, accumulates equality with `cmp` and seven `ccmp` instructions, and branches once on inequality. The shared loop loads eight separate words, reverses the byte order and tests each word with a separate conditional branch. Both still issue the same 69 static length-bit tests across the timed function. The extra byte-comparison branches explain a plausible cost for hits and late misses. Hardware counters were not collected.

In the C++20 complete-key workload the 70-key hit median moved from 3.64 to 4.03 ns, and the final-byte miss median from 3.55 to 3.91 ns. Each was slower in all 21 seed-paired trials. For 255 keys with four callback packs the O3 compile median over five trials went from 5.09 to 3.30 s, while the hit median over 15 trials went from 8.24 to 8.27 ns. These complete-key results use the repository's C++20 runtime driver; the table above measures C++23 object builds with quoted field input.

## Reproduce

Clone Glaze, check out the pinned revision above, and run from the meta_match checkout:

```sh
python3 -B artifacts/simplify-main/glaze-compile/measure.py /path/to/glaze /tmp/glaze-compile.csv
```

[Raw compiler timings](samples.csv) · [Compiler driver and verification](measure.py)
