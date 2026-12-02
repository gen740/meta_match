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
HEADERS = {"meta": "meta_match.hh", "glaze": "glaze_lookup.hh", "hosq": "hosq/meta_match.hh"}
MODES = ("hits", "hot", "mixed", "late", "longer")


def fixtures():
    rng = random.Random(27182)
    numbers = list(map(str, rng.sample(range(2**32), 128)))
    return {
        "words3": ["restart", "rebuild", "rebuilt"],
        "words5": ["restart", "rebuild", "rebuilt", "minimum", "maximum"],
        "ascii7_24": ["".join(rng.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=7)) for _ in range(24)],
        "json10": "id name email created_at updated_at deleted_at status type version metadata".split(),
        "prefix16": [f"config.transport.outbound.option.{i:02d}" for i in range(16)],
        "uint32_32": numbers[:32], "uint32_128": numbers,
        "uuid4_32": [str(uuid.UUID(int=rng.getrandbits(128), version=4)) for _ in range(32)],
    }


def driver(keys, strategy, baseline=False):
    source = '#include "keys.hh"\n'
    header = HEADERS[strategy]
    source += f'#include "{header}"\n'
    source += 'auto lookup(std::string_view key) -> std::size_t {\n'
    if baseline:
        return source + '  return key.size() + keys.size();\n}\n'
    if strategy == "glaze":
        return source + '  return lookup_glaze::lookup<keys>(key);\n}\n'
    namespace = "hosq::meta" if strategy == "hosq" else "meta_match"
    handlers = [f'    {namespace}::make_handler<{json.dumps(k)}>([&] {{ index = {i}; }})'
                for i, k in enumerate(keys)]
    return (source + '  auto index = keys.size();\n  auto handlers = std::tuple{\n' +
            ',\n'.join(handlers) + f'}};\n  {namespace}::match(key, handlers);\n  return index;\n}}\n')


def execute(command):
    return subprocess.run(command, check=True, text=True, stdout=subprocess.PIPE).stdout.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cxx", default=os.environ.get("CXX", "clang++"))
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--oracle", type=Path, help="verify plans against the pinned Glaze checkout")
    ap.add_argument("--hosq", type=Path, help="also measure the complete-view HOSQ matcher from this checkout")
    args = ap.parse_args()
    if args.runs < 1:
        ap.error("--runs must be positive")
    if args.oracle and execute(["git", "-C", args.oracle, "rev-parse", "HEAD"]) != PIN:
        ap.error("--oracle requires Glaze " + PIN)
    if args.out.exists():
        ap.error("--out must be a new directory")
    args.out.mkdir(parents=True)
    flags = [args.cxx, "-std=c++23", "-O3", "-DNDEBUG", "-fno-lto", "-I", str(ROOT), "-I", str(HERE)]
    paths = {"meta": ROOT / HEADERS["meta"], "glaze": HERE / HEADERS["glaze"]}
    if args.hosq:
        include = args.hosq.resolve() / "include"
        flags += ["-I", str(include)]
        paths["hosq"] = include / HEADERS["hosq"]
    datasets = fixtures()
    metadata = dict(compiler=execute([args.cxx, "--version"]), machine=platform.machine(),
                    platform=platform.platform(), flags=flags[1:5], runs=args.runs, glaze=PIN,
                    oracle=bool(args.oracle), fixtures=datasets,
                    header_sha256={k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in paths.items()},
                    hosq=execute(["git", "-C", args.hosq, "rev-parse", "HEAD"]) if args.hosq else None)
    (args.out / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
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
            if args.oracle:
                cmd.extend(["-DLOOKUP_ORACLE", "-I", args.oracle.resolve() / "include"])
            execute(cmd)
            plan = execute([folder / "plan"])
            plans.append((label, plan))
            execute([*flags, "-I", folder, "-c", HERE / "runtime.cc", "-o", folder / "runtime.o"])
            for name in paths:
                if name == "glaze" and plan == "invalid":
                    continue
                source = folder / (name + ".cc")
                source.write_text(driver(keys, name))
                base = folder / (name + "-base.cc")
                base.write_text(driver(keys, name, baseline=True))
                binary = folder / name
                execute([*flags, source, folder / "runtime.o", "-o", binary])
                for mode in MODES:
                    execute([binary, mode])  # warmup and correctness checks
                    timings.append((label, name, mode, binary))
                for phase in ("syntax", "object"):
                    opts = ["-fsyntax-only"] if phase == "syntax" else ["-c", "-o", folder / "measure.o"]
                    cmd = [*flags, "-include-pch", pch[name], *opts]
                    builds.append((label, name, phase, cmd, source, base))
                    execute([*cmd, source])
                    execute([*cmd, base])
        (args.out / "plans.csv").write_text("dataset,glaze_plan\n" +
                                            "".join(f"{k},{v}\n" for k, v in plans))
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
