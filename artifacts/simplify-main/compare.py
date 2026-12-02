#!/usr/bin/env python3
"""Compare standalone meta_match headers using the repository's C++20 drivers."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_optimization as bench

FLAGS = ["clang++", *bench.FLAGS]
INPUTS = 4080
PASSES = 128
SEED = 27182


def key_sets():
    cases = bench.extract_corpora((ROOT / "benchmark.cc").read_text())
    rng = random.Random(SEED)
    numbers = list(map(str, rng.sample(range(2**32), 128)))
    cases.update(
        words3=["restart", "rebuild", "rebuilt"],
        ascii7_24=["".join(rng.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=7))
                   for _ in range(24)],
        lengths16=["x" * i for i in range(1, 17)],
        lengths70=["x" * i for i in range(1, 71)],
        clustered16=[f"field.{group}.{item}" for group in "abcd" for item in "wxyz"],
        uint32_16=numbers[:16], uint32_32=numbers[:32], uint32_128=numbers,
        uuid4_32=[str(uuid.UUID(int=rng.getrandbits(128), version=4)) for _ in range(32)],
    )
    return cases


def build(cases, modes, headers, output, template):
    runtime_jobs, compile_jobs = [], []
    for case, keys in cases.items():
        folder = output / case
        folder.mkdir()
        runtime_source = folder / "runtime.cc"
        runtime_source.write_text(template.replace("@CORE@", bench.core_source(keys)))
        compile_source = folder / "compile.cc"
        compile_source.write_text(bench.compile_source(keys, 1))
        for header in headers:
            flags = [*FLAGS, "-I", header]
            binary = folder / header.name
            subprocess.run([*flags, runtime_source, "-o", binary], check=True)
            runtime_jobs.extend((case, header.name, mode, binary) for mode in modes)
            compile_jobs.append((case, header.name,
                                 [*flags, "-c", compile_source, "-o", folder / "compile.o"]))
        print(f"Built {case}", flush=True)
    return runtime_jobs, compile_jobs


def measure(args, runtime_jobs, compile_jobs):
    rng = random.Random(17)
    with (args.out / "samples.csv").open("w", newline="") as stream:
        rows = csv.writer(stream, lineterminator="\n")
        rows.writerow(["run", "case", "header", "metric", "value"])
        for run in range(args.runs):
            rng.shuffle(runtime_jobs)
            controls = {}
            for case, name, mode, binary in runtime_jobs:
                cmd = [binary, mode, str(PASSES), str(INPUTS), str(SEED + run), "1"]
                record = json.loads(subprocess.check_output(cmd))
                evidence = tuple(record[key] for key in ("counts", "misses", "input_hash", "calls"))
                if evidence != controls.setdefault((case, mode), evidence):
                    raise RuntimeError(f"Drivers disagree on {case}/{mode}, run {run}")
                rows.writerow([run, case, name, mode, record["ns"] / record["calls"]])
            stream.flush()
        for run in range(args.compile_runs):
            rng.shuffle(compile_jobs)
            for case, name, command in compile_jobs:
                start = time.perf_counter()
                subprocess.run(command, check=True)
                rows.writerow([run, case, name, "object_ms", (time.perf_counter() - start) * 1000])
            stream.flush()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    corpora = key_sets()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("headers", nargs="+", type=Path, help="directories containing meta_match.hh")
    parser.add_argument("--out", required=True, type=Path, help="new results directory")
    parser.add_argument("--runs", type=int, default=9)
    parser.add_argument("--compile-runs", type=int, default=5)
    parser.add_argument("--cases", nargs="+", choices=corpora.keys(), default=list(corpora))
    parser.add_argument("--modes", nargs="+", choices=bench.MODES, default=bench.MODES)
    args = parser.parse_args()
    args.out = args.out.resolve()
    if args.runs < 1 or args.compile_runs < 0:
        parser.error("expected at least one runtime run and a nonnegative compile run count")
    if len({path.name for path in args.headers}) != len(args.headers):
        parser.error("each header directory needs a distinct name")
    args.out.mkdir(parents=True)
    cases = {name: corpora[name] for name in args.cases}
    template = ROOT / "tests/performance/runtime.cc.in"
    manifest = dict(compiler=subprocess.check_output([FLAGS[0], "--version"], text=True),
                    flags=FLAGS, headers={p.name: sha256(p / "meta_match.hh") for p in args.headers},
                    corpora=cases, template_hash=sha256(template), runs=args.runs,
                    compile_runs=args.compile_runs, modes=args.modes, inputs=INPUTS,
                    passes=PASSES, seed=SEED)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    jobs = build(cases, args.modes, args.headers, args.out, template.read_text())
    measure(args, *jobs)


if __name__ == "__main__":
    main()
