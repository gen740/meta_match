"""Compare verified key-to-index lookup with Clang. All timed jobs run sequentially."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PIN = "bc55f19d8d55a62b7d491eb3cb79e8de63970f5f"
HEADERS = {"meta": "meta_match.hh", "glaze": "glaze_bench.hh", "previous": "previous_meta_match.hh", "reference": "reference_meta_match.hh"}
MODES = ("hits", "hot", "mixed", "late", "longer", "quoted_mixed", "quoted_hits")


def fixtures():
    rng = random.Random(27182)
    numbers = list(map(str, rng.sample(range(2**32), 128)))
    ascii7 = ["".join(rng.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=7)) for _ in range(24)]
    uuids = [str(uuid.UUID(int=rng.getrandbits(128), version=4)) for _ in range(32)]
    alphabet = "abcdefghijklmnop"
    return {
        "words3": ["restart", "rebuild", "rebuilt"],
        "words5": ["restart", "rebuild", "rebuilt", "minimum", "maximum"],
        "ascii7_24": ascii7,
        "json10": "id name email created_at updated_at deleted_at status type version metadata".split(),
        "prefix16": [f"config.transport.outbound.option.{i:02d}" for i in range(16)],
        "first_byte16": [ch + "xxxxxxxx" for ch in alphabet],
        "middle_byte16": ["xxxx" + ch + "xxxx" for ch in alphabet],
        "last_byte16": ["xxxxxxxx" + ch for ch in alphabet],
        "lengths16": ["x" * length for length in range(1, 17)],
        "clustered16": [f"field.{group}.{item}" for group in "abcd" for item in "wxyz"],
        "http_headers16": (
            "accept accept-encoding accept-language authorization cache-control connection "
            "content-encoding content-length content-type date etag host location server user-agent vary"
        ).split(),
        "uint32_16": numbers[:16], "uint32_32": numbers[:32], "uint32_128": numbers,
        "uuid4_16": uuids[:16], "uuid4_32": uuids,
    }


def driver(keys, strategy, baseline=False, quoted=False):
    source = '#include "keys.hh"\n'
    header = HEADERS[strategy]
    source += f'#include "{header}"\n'
    if quoted:
        source += 'auto field_lookup(std::string_view& key) -> std::size_t {\n'
    else:
        source += 'auto lookup(std::string_view key) -> std::size_t {\n'
    if baseline:
        return source + '  return key.size() + keys.size();\n}\n'
    if strategy == "glaze" and quoted:
        return source + '  return glaze_bench::field<keys>(key);\n}\n'
    if strategy == "glaze":
        return source + '  return glaze_bench::sized<keys>(key);\n}\n'
    match = ("meta_match::match(key, handlers);" if not quoted else
             """meta_match::match_terminated<'"'>(key, handlers, [&](std::size_t n) { key.remove_prefix(n + 1); });""")
    handlers = [f'    meta_match::make_handler<{json.dumps(k)}>([&] {{ index = {i}; }})'
                for i, k in enumerate(keys)]
    return (source + '  auto index = keys.size();\n  auto handlers = std::tuple{\n' +
            ',\n'.join(handlers) + f'}};\n  {match}\n  return index;\n}}\n')


def execute(command):
    return subprocess.run(command, check=True, text=True, stdout=subprocess.PIPE).stdout.strip()


def check_public_parser(keys, flags, folder, quoted):
    # Each name maps to its own integer slot so read_json reveals the selected member.
    members = [f'keys[{i}], [](OracleObject& o) -> int& {{ return o.values[{i}]; }}'
               for i in range(len(keys))]
    (folder / "object_meta.hh").write_text(
        'struct OracleObject { std::array<int, keys.size()> values{}; };\n'
        'template <> struct glz::meta<OracleObject> {\n'
        '  static constexpr auto value = glz::object(' + ',\n'.join(members) + ');\n};\n')
    # Link the standalone field adapter here. Timed oracle runs use the upstream adapter.
    execute([*flags, "-ULOOKUP_ORACLE", "-I", folder, HERE / "parser_oracle.cc",
             quoted, "-o", folder / "parser_oracle"])
    execute([folder / "parser_oracle"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cxx", default=os.environ.get("CXX", "clang++"))
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--oracle", type=Path, help="verify plans and time the actual pinned Glaze headers")
    ap.add_argument("--previous-header", type=Path, help="also measure an earlier standalone meta_match header")
    ap.add_argument("--reference-header", type=Path, help="also measure a second standalone meta_match header")
    args = ap.parse_args()
    references = {name: header for name, header in
                  (("previous", args.previous_header), ("reference", args.reference_header)) if header}
    for name, header in references.items():
        if not header.is_file():
            ap.error(f"--{name}-header must name a file")
    if args.runs < 1:
        ap.error("--runs must be positive")
    if args.oracle and execute(["git", "-C", args.oracle, "rev-parse", "HEAD"]) != PIN:
        ap.error("--oracle requires Glaze " + PIN)
    if args.out.exists():
        ap.error("--out must be a new directory")
    args.out.mkdir(parents=True)
    flags = [args.cxx, "-std=c++23", "-O3", "-DNDEBUG", "-fno-lto", "-I", str(ROOT), "-I", str(HERE)]
    paths = {"meta": ROOT / HEADERS["meta"], "glaze": HERE / HEADERS["glaze"]}
    paths.update(references)
    if args.oracle:
        flags.extend(["-DLOOKUP_ORACLE", "-I", str(args.oracle.resolve() / "include")])
    datasets = fixtures()
    metadata = dict(compiler=execute([args.cxx, "--version"]), machine=platform.machine(),
                    platform=platform.platform(), flags=flags[1:5], runs=args.runs, glaze=PIN,
                    oracle=bool(args.oracle), glaze_backend="upstream" if args.oracle else "standalone", fixtures=datasets,
                    header_sha256={k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in {
                        **paths, "glaze_sized_port": HERE / "glaze_lookup.hh",
                        "glaze_unsized_port": HERE / "glaze_unsized.hh"}.items()})
    (args.out / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name, source in references.items():
            snapshot = work / HEADERS[name]
            snapshot.write_bytes(source.read_bytes())
            paths[name] = snapshot
        if references:
            flags.extend(["-I", str(work)])
        builds, timings, plans = [], [], []
        pch = {}
        for name, header in paths.items():
            path = work / (name + ".pch")
            execute([*flags, "-x", "c++-header", header,
                     "-o", path])
            pch[name] = path
        for label, keys in datasets.items():
            folder = work / label
            folder.mkdir()
            literals = ", ".join(map(json.dumps, keys))
            (folder / "keys.hh").write_text(
                '#pragma once\n#include <array>\n#include <string_view>\n'
                f'inline constexpr std::array<std::string_view, {len(keys)}> keys = {{{literals}}};\n'
                f'inline constexpr std::size_t max_length = {max(map(len, keys))};\n')
            probe = folder / "plan.cc"
            probe.write_text('#include "keys.hh"\n#include "plan.hh"\n')
            cmd = [*flags, probe, "-o", folder / "plan"]
            execute(cmd)
            plan, *details = execute([folder / "plan"]).split(",")
            plans.append((label, plan, *details))
            execute([*flags, "-I", folder, "-c", HERE / "runtime.cc", "-o", folder / "runtime.o"])
            for name in paths:
                if name == "glaze" and plan == "invalid":
                    continue
                source = folder / (name + ".cc")
                source.write_text(driver(keys, name))
                base = folder / (name + "-base.cc")
                base.write_text(driver(keys, name, baseline=True))
                binary = folder / name
                quoted = folder / (name + "-quoted.cc")
                quoted.write_text(driver(keys, name, quoted=True))
                if name == "glaze" and args.oracle:
                    check_public_parser(keys, flags, folder, quoted)
                execute([*flags, source, quoted, folder / "runtime.o", "-o", binary])
                for mode in MODES:
                    execute([binary, mode])  # warmup and correctness checks
                    timings.append((label, name, mode, binary))
                quoted_base = folder / (name + "-quoted-base.cc")
                quoted_base.write_text(driver(keys, name, baseline=True, quoted=True))
                for phase in ("syntax", "object"):
                    opts = ["-fsyntax-only"] if phase == "syntax" else ["-c", "-o", folder / "measure.o"]
                    cmd = [*flags, "-include-pch", pch[name], *opts]
                    for prefix, unit, control in (("", source, base), ("quoted_", quoted, quoted_base)):
                        builds.append((label, name, prefix + phase, cmd, unit, control))
                        execute([*cmd, unit])
                        execute([*cmd, control])
        with (args.out / "plans.csv").open("w", newline="") as stream:
            out = csv.writer(stream, lineterminator="\n")
            out.writerow(["dataset", "glaze_plan", "meta_plan", "radix_slots", "max_candidates", "byte_positions"])
            out.writerows(plans)
        rng = random.Random(20261202)
        with (args.out / "samples.csv").open("w", newline="") as out:
            rows = csv.writer(out, lineterminator="\n")
            rows.writerow(["run", "dataset", "strategy", "metric", "mode", "value"])
            for rep in range(args.runs):
                rng.shuffle(builds)
                for label, name, phase, cmd, source, base in builds:
                    pair = [("instantiated", source), ("baseline", base)]
                    rng.shuffle(pair)
                    samples = {}
                    for kind, unit in pair:
                        start = time.perf_counter()
                        execute([*cmd, unit])
                        samples[kind] = (time.perf_counter()-start)*1000
                        rows.writerow([rep, label, name, phase + "_ms", kind, samples[kind]])
                    rows.writerow([rep, label, name, phase + "_ms", "incremental",
                                   samples["instantiated"]-samples["baseline"]])
                rng.shuffle(timings)
                for label, name, mode, binary in timings:
                    rows.writerow([rep, label, name, "ns_per_lookup", mode, execute([binary, mode])])
                out.flush()
                print(f"completed repetition {rep+1}/{args.runs}", file=sys.stderr, flush=True)
    with (args.out / "samples.csv").open() as stream:
        groups = {}
        for row in csv.DictReader(stream):
            key = tuple(row[k] for k in ("dataset", "strategy", "metric", "mode"))
            groups.setdefault(key, []).append(float(row["value"]))
    with (args.out / "summary.csv").open("w", newline="") as out:
        rows = csv.writer(out, lineterminator="\n")
        rows.writerow(["dataset", "strategy", "metric", "mode", "median", "min", "max"])
        for key, values in sorted(groups.items()):
            rows.writerow([*key, statistics.median(values), min(values), max(values)])


if __name__ == "__main__":
    main()
