# Three-strategy Benchmark Report (format 2)

## Final run provenance

This is the parent-authorized final measurement of the corrected supported-length table, not the earlier per-query linear-scan adapter run. The `21080` intermediate comparison is not published or used here. Measured on arm64 macOS with Clang 22.1.5 and Google Benchmark 1.9.5, with C++23, `-march=native`, runtime `-O3`, and the exact Nix include/mapping flags retained in [manifest.json](manifest.json). The common flag list is combined with the recorded runtime/compile-group flags; the separate 100-key fixture has syntax/O1/O3 groups.

Benchmark source SHA-256: `8037dc4af185ebe57261c0b12f8ca0f4f2de466ff6e0289fedfaca3838bd4f23`. Production header: `f704839a39fa52ac7eb29793cb66d42c5cefcf1591eab38f28d4e72a53d62ddc`. Reporter: `2ebff647e5b9fe83f20a6b77d69885ba3defdb272d67aaa99ffac50443fa8b49`. All compile-fixture/driver hashes and the original manifest/binary/artifact hashes are retained in the curated manifest; only the environment hash, not its values, is published.

There are 315 raw runtime repetitions (105 combinations × 3), 420 Google aggregate rows, Google minimum time `0.1s`, and 27 measured compile samples (9 group/strategy cases × 3), with one untimed compiler warmup per case (nine warmups). Compiler order was shuffled each repetition with seed `20261013`; actual Google random interleaving was enabled with a library-selected seed. The parent ran the measurement exclusively under `/tmp/meta-match-recovery/measurement.lock`, slot `updated-google-benchmark-final-exclusive`.

Each Google state iteration is a full 30,600-query batch. Published CPU ns/lookup equals Google CPU batch time converted to ns, divided by 30,600. Full batches guarantee uniform key coverage and exactly 50% hits in the mixed mode. Runtime cost includes native loop/Boolean-return accumulation, `ClobberMemory` per query, and each hit's uint64 counter plus xorshift/add handler-state transition. Per-key counts and states are independently observed afterward. This is dispatch with observable handler work, not isolated dispatcher latency.

CPU affinity setting failed; these are not pinned-core results. Google-reported CPU frequency metadata is unreliable and is not used to infer hardware frequency.

## Input-specific observations

No strategy is fastest across all inputs. For `hash_prefix_4byte_255` hits, median CPU ns/lookup is 13.962 for meta_match, 21.787 for if_match and 10.334 for Glaze; mixed medians are 9.688, 24.359 and 5.960. On `first_byte_distinct_10` hits, if_match is lower (2.571) than meta_match (7.376) and Glaze (8.221). For headers' absent-first-byte misses, meta_match is lower (0.697) than if_match (7.427) and Glaze (1.886). Corrected hash-prefix unsupported-length medians are 0.965, 0.460 and 0.547, respectively; the intermediate scan-inflated result is excluded.

Whole-compile medians place meta_match between the linear and Glaze drivers in all three groups: syntax 0.430 / 0.266 / 1.311 s; O1 object 0.611 / 0.325 / 1.391 s; O3 object 0.614 / 0.327 / 1.383 s (meta_match / if_match / Glaze). The tables below retain all medians and observed ranges rather than treating selected examples as a universal result. Three host-specific repetitions and warm caches do not establish confidence intervals or worst-case bounds. The historical three-mode distribution and prior compile drivers are not comparable.

## Methodology

Runtime CPU times are median nanoseconds per lookup, normalized from Google Benchmark batch times by 30,600 lookups per iteration. Every full batch has uniform key coverage; mixed batches have exactly 50% hits. All 105 combinations and raw repetition counters are checked. Min/max describe observed variation, not confidence intervals.

Whole compiler-process wall cost includes process startup, common headers, handlers, frontend analysis and (for object groups) optimization/code generation. The separate 100-key compile fixture is not the runtime corpus; these are not isolated planner costs. Compiler warmups are untimed. OS/filesystem caches are not flushed. Python process/log setup overhead is included in compile wall times.

See [manifest.json](manifest.json) for curated compiler/flag/hash/settings and scheduling provenance, [runtime_summary.json](runtime_summary.json) and [compile_summary.json](compile_summary.json) for every normalized sample, and [raw/runtime_benchmark.json](raw/runtime_benchmark.json) for original Google context, batch times, aggregates and counters. Full environments, logs, sources, binaries and grant files remain external and are not published. These host-specific warm-cache results are not universal speed or worst-case bounds. Legacy three-mode runtime distributions and former compile drivers are incomparable.

## Whole compile cost

### Whole compile cost: -fsyntax-only

| Approach | Median [min, max] | Mean ± sample stddev | Runs |
| --- | ---: | ---: | ---: |
| meta_match | 0.430 [0.422, 0.433] s | 0.428 ± 0.005 s | 3 |
| if_match | 0.266 [0.257, 0.270] s | 0.264 ± 0.006 s | 3 |
| glaze | 1.311 [1.293, 1.325] s | 1.309 ± 0.016 s | 3 |

### Whole compile cost: -c -O1

| Approach | Median [min, max] | Mean ± sample stddev | Runs |
| --- | ---: | ---: | ---: |
| meta_match | 0.611 [0.610, 0.654] s | 0.625 ± 0.025 s | 3 |
| if_match | 0.325 [0.323, 0.328] s | 0.325 ± 0.003 s | 3 |
| glaze | 1.391 [1.371, 1.408] s | 1.390 ± 0.019 s | 3 |

### Whole compile cost: -c -O3

| Approach | Median [min, max] | Mean ± sample stddev | Runs |
| --- | ---: | ---: | ---: |
| meta_match | 0.614 [0.611, 0.622] s | 0.616 ± 0.006 s | 3 |
| if_match | 0.327 [0.327, 0.336] s | 0.330 ± 0.005 s | 3 |
| glaze | 1.383 [1.373, 1.571] s | 1.442 ± 0.111 s | 3 |

![Whole compile cost: mean and sample stddev](compile_time.svg)

## Runtime

| Dataset | Mode | Approach | CPU ns/lookup median [min, max] | Repetitions |
| --- | --- | --- | ---: | ---: |
| first_byte_distinct_10 | hits_only_balanced_shuffled | meta_match | 7.376 [7.368, 7.581] | 3 |
| first_byte_distinct_10 | hits_only_balanced_shuffled | if_match | 2.571 [2.314, 2.605] | 3 |
| first_byte_distinct_10 | hits_only_balanced_shuffled | glaze | 8.221 [8.197, 8.314] | 3 |
| first_byte_distinct_10 | exact_50_percent_hits_shuffled | meta_match | 5.278 [5.276, 5.435] | 3 |
| first_byte_distinct_10 | exact_50_percent_hits_shuffled | if_match | 2.122 [2.057, 2.131] | 3 |
| first_byte_distinct_10 | exact_50_percent_hits_shuffled | glaze | 4.783 [4.758, 5.275] | 3 |
| first_byte_distinct_10 | absent_first_byte_misses | meta_match | 0.550 [0.547, 0.553] | 3 |
| first_byte_distinct_10 | absent_first_byte_misses | if_match | 1.799 [1.796, 1.810] | 3 |
| first_byte_distinct_10 | absent_first_byte_misses | glaze | 0.832 [0.831, 0.835] | 3 |
| first_byte_distinct_10 | last_byte_mutated_nonkeys | meta_match | 6.583 [6.563, 6.591] | 3 |
| first_byte_distinct_10 | last_byte_mutated_nonkeys | if_match | 1.810 [1.806, 1.828] | 3 |
| first_byte_distinct_10 | last_byte_mutated_nonkeys | glaze | 0.974 [0.973, 0.978] | 3 |
| first_byte_distinct_10 | unsupported_length_misses | meta_match | 0.548 [0.548, 0.552] | 3 |
| first_byte_distinct_10 | unsupported_length_misses | if_match | 0.460 [0.458, 0.461] | 3 |
| first_byte_distinct_10 | unsupported_length_misses | glaze | 0.461 [0.461, 0.469] | 3 |
| hash_prefix_4byte_255 | hits_only_balanced_shuffled | meta_match | 13.962 [13.864, 13.982] | 3 |
| hash_prefix_4byte_255 | hits_only_balanced_shuffled | if_match | 21.787 [21.489, 22.187] | 3 |
| hash_prefix_4byte_255 | hits_only_balanced_shuffled | glaze | 10.334 [10.169, 10.352] | 3 |
| hash_prefix_4byte_255 | exact_50_percent_hits_shuffled | meta_match | 9.688 [9.679, 10.015] | 3 |
| hash_prefix_4byte_255 | exact_50_percent_hits_shuffled | if_match | 24.359 [24.320, 28.100] | 3 |
| hash_prefix_4byte_255 | exact_50_percent_hits_shuffled | glaze | 5.960 [5.953, 5.978] | 3 |
| hash_prefix_4byte_255 | absent_first_byte_misses | meta_match | 0.691 [0.685, 0.707] | 3 |
| hash_prefix_4byte_255 | absent_first_byte_misses | if_match | 40.064 [40.028, 40.733] | 3 |
| hash_prefix_4byte_255 | absent_first_byte_misses | glaze | 0.711 [0.709, 0.714] | 3 |
| hash_prefix_4byte_255 | last_byte_mutated_nonkeys | meta_match | 11.919 [11.883, 12.137] | 3 |
| hash_prefix_4byte_255 | last_byte_mutated_nonkeys | if_match | 39.808 [39.808, 40.643] | 3 |
| hash_prefix_4byte_255 | last_byte_mutated_nonkeys | glaze | 0.812 [0.801, 0.862] | 3 |
| hash_prefix_4byte_255 | unsupported_length_misses | meta_match | 0.965 [0.959, 0.990] | 3 |
| hash_prefix_4byte_255 | unsupported_length_misses | if_match | 0.460 [0.458, 0.527] | 3 |
| hash_prefix_4byte_255 | unsupported_length_misses | glaze | 0.547 [0.544, 0.549] | 3 |
| http_headers_50 | hits_only_balanced_shuffled | meta_match | 9.714 [9.342, 9.717] | 3 |
| http_headers_50 | hits_only_balanced_shuffled | if_match | 8.153 [8.138, 8.219] | 3 |
| http_headers_50 | hits_only_balanced_shuffled | glaze | 12.512 [12.282, 12.792] | 3 |
| http_headers_50 | exact_50_percent_hits_shuffled | meta_match | 9.119 [9.053, 9.150] | 3 |
| http_headers_50 | exact_50_percent_hits_shuffled | if_match | 8.022 [7.980, 8.157] | 3 |
| http_headers_50 | exact_50_percent_hits_shuffled | glaze | 8.358 [7.986, 8.741] | 3 |
| http_headers_50 | absent_first_byte_misses | meta_match | 0.697 [0.691, 0.701] | 3 |
| http_headers_50 | absent_first_byte_misses | if_match | 7.427 [7.309, 7.430] | 3 |
| http_headers_50 | absent_first_byte_misses | glaze | 1.886 [1.774, 1.944] | 3 |
| http_headers_50 | last_byte_mutated_nonkeys | meta_match | 8.921 [8.885, 9.159] | 3 |
| http_headers_50 | last_byte_mutated_nonkeys | if_match | 7.310 [7.255, 7.403] | 3 |
| http_headers_50 | last_byte_mutated_nonkeys | glaze | 5.484 [5.378, 5.732] | 3 |
| http_headers_50 | unsupported_length_misses | meta_match | 1.072 [1.059, 1.072] | 3 |
| http_headers_50 | unsupported_length_misses | if_match | 0.664 [0.658, 0.669] | 3 |
| http_headers_50 | unsupported_length_misses | glaze | 0.708 [0.705, 0.716] | 3 |
| http_methods_10 | hits_only_balanced_shuffled | meta_match | 3.778 [3.614, 3.813] | 3 |
| http_methods_10 | hits_only_balanced_shuffled | if_match | 4.029 [3.877, 4.108] | 3 |
| http_methods_10 | hits_only_balanced_shuffled | glaze | 9.822 [9.608, 10.119] | 3 |
| http_methods_10 | exact_50_percent_hits_shuffled | meta_match | 4.522 [4.418, 4.579] | 3 |
| http_methods_10 | exact_50_percent_hits_shuffled | if_match | 4.307 [4.231, 4.432] | 3 |
| http_methods_10 | exact_50_percent_hits_shuffled | glaze | 6.838 [6.487, 6.943] | 3 |
| http_methods_10 | absent_first_byte_misses | meta_match | 0.976 [0.969, 0.989] | 3 |
| http_methods_10 | absent_first_byte_misses | if_match | 3.227 [3.065, 3.436] | 3 |
| http_methods_10 | absent_first_byte_misses | glaze | 1.550 [1.520, 1.555] | 3 |
| http_methods_10 | last_byte_mutated_nonkeys | meta_match | 3.242 [3.161, 3.262] | 3 |
| http_methods_10 | last_byte_mutated_nonkeys | if_match | 3.280 [3.153, 3.435] | 3 |
| http_methods_10 | last_byte_mutated_nonkeys | glaze | 6.366 [6.350, 6.446] | 3 |
| http_methods_10 | unsupported_length_misses | meta_match | 3.179 [3.097, 3.388] | 3 |
| http_methods_10 | unsupported_length_misses | if_match | 0.830 [0.823, 0.878] | 3 |
| http_methods_10 | unsupported_length_misses | glaze | 0.558 [0.553, 0.560] | 3 |
| json_fields_10 | hits_only_balanced_shuffled | meta_match | 3.593 [3.580, 4.091] | 3 |
| json_fields_10 | hits_only_balanced_shuffled | if_match | 3.639 [3.626, 3.708] | 3 |
| json_fields_10 | hits_only_balanced_shuffled | glaze | 9.425 [9.373, 9.517] | 3 |
| json_fields_10 | exact_50_percent_hits_shuffled | meta_match | 3.177 [3.101, 3.289] | 3 |
| json_fields_10 | exact_50_percent_hits_shuffled | if_match | 3.165 [3.145, 3.230] | 3 |
| json_fields_10 | exact_50_percent_hits_shuffled | glaze | 6.429 [6.390, 6.466] | 3 |
| json_fields_10 | absent_first_byte_misses | meta_match | 0.688 [0.687, 0.693] | 3 |
| json_fields_10 | absent_first_byte_misses | if_match | 2.194 [2.153, 2.378] | 3 |
| json_fields_10 | absent_first_byte_misses | glaze | 0.698 [0.692, 0.699] | 3 |
| json_fields_10 | last_byte_mutated_nonkeys | meta_match | 2.695 [2.603, 2.855] | 3 |
| json_fields_10 | last_byte_mutated_nonkeys | if_match | 2.219 [1.940, 2.405] | 3 |
| json_fields_10 | last_byte_mutated_nonkeys | glaze | 6.031 [5.984, 6.270] | 3 |
| json_fields_10 | unsupported_length_misses | meta_match | 1.597 [1.583, 1.607] | 3 |
| json_fields_10 | unsupported_length_misses | if_match | 0.947 [0.947, 0.962] | 3 |
| json_fields_10 | unsupported_length_misses | glaze | 2.060 [2.045, 2.082] | 3 |
| prefix_family_10 | hits_only_balanced_shuffled | meta_match | 4.139 [4.069, 4.504] | 3 |
| prefix_family_10 | hits_only_balanced_shuffled | if_match | 3.811 [3.733, 3.875] | 3 |
| prefix_family_10 | hits_only_balanced_shuffled | glaze | 10.647 [10.351, 10.677] | 3 |
| prefix_family_10 | exact_50_percent_hits_shuffled | meta_match | 4.250 [4.119, 4.284] | 3 |
| prefix_family_10 | exact_50_percent_hits_shuffled | if_match | 3.533 [3.511, 3.844] | 3 |
| prefix_family_10 | exact_50_percent_hits_shuffled | glaze | 6.726 [6.460, 6.772] | 3 |
| prefix_family_10 | absent_first_byte_misses | meta_match | 0.695 [0.695, 0.702] | 3 |
| prefix_family_10 | absent_first_byte_misses | if_match | 1.611 [1.501, 1.642] | 3 |
| prefix_family_10 | absent_first_byte_misses | glaze | 1.690 [1.619, 1.722] | 3 |
| prefix_family_10 | last_byte_mutated_nonkeys | meta_match | 3.376 [3.376, 3.519] | 3 |
| prefix_family_10 | last_byte_mutated_nonkeys | if_match | 1.564 [1.535, 1.611] | 3 |
| prefix_family_10 | last_byte_mutated_nonkeys | glaze | 1.789 [1.726, 1.831] | 3 |
| prefix_family_10 | unsupported_length_misses | meta_match | 3.706 [3.476, 3.914] | 3 |
| prefix_family_10 | unsupported_length_misses | if_match | 0.694 [0.685, 0.708] | 3 |
| prefix_family_10 | unsupported_length_misses | glaze | 2.395 [2.382, 2.422] | 3 |
| tail_distinct_10 | hits_only_balanced_shuffled | meta_match | 6.758 [6.675, 6.774] | 3 |
| tail_distinct_10 | hits_only_balanced_shuffled | if_match | 2.727 [2.585, 2.780] | 3 |
| tail_distinct_10 | hits_only_balanced_shuffled | glaze | 8.157 [8.156, 8.226] | 3 |
| tail_distinct_10 | exact_50_percent_hits_shuffled | meta_match | 4.765 [4.750, 4.784] | 3 |
| tail_distinct_10 | exact_50_percent_hits_shuffled | if_match | 2.209 [2.181, 2.215] | 3 |
| tail_distinct_10 | exact_50_percent_hits_shuffled | glaze | 4.917 [4.866, 5.014] | 3 |
| tail_distinct_10 | absent_first_byte_misses | meta_match | 0.692 [0.682, 0.700] | 3 |
| tail_distinct_10 | absent_first_byte_misses | if_match | 2.474 [2.442, 2.475] | 3 |
| tail_distinct_10 | absent_first_byte_misses | glaze | 0.894 [0.884, 0.895] | 3 |
| tail_distinct_10 | last_byte_mutated_nonkeys | meta_match | 0.967 [0.961, 0.981] | 3 |
| tail_distinct_10 | last_byte_mutated_nonkeys | if_match | 2.503 [2.430, 2.540] | 3 |
| tail_distinct_10 | last_byte_mutated_nonkeys | glaze | 0.826 [0.821, 0.835] | 3 |
| tail_distinct_10 | unsupported_length_misses | meta_match | 0.554 [0.549, 0.556] | 3 |
| tail_distinct_10 | unsupported_length_misses | if_match | 0.461 [0.457, 0.469] | 3 |
| tail_distinct_10 | unsupported_length_misses | glaze | 0.462 [0.459, 0.472] | 3 |

![All five modes: CPU median and observed min/max](runtime_benchmark.svg)

Case ordering: Google random interleaving enabled (library-selected random seed). Compile ordering seed: 20261013.
