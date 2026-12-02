#!/usr/bin/env python3
"""Time matched C++20 compiler processes against standalone meta_match headers."""
import argparse
import csv
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_optimization as bench


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("headers", type=Path, nargs="+", help="distinctly named header directories")
    parser.add_argument("--out", type=Path, required=True, help="new CSV path")
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    if args.runs < 1 or len({path.name for path in args.headers}) != len(args.headers):
        parser.error("positive run count and distinct header directory names required")
    corpora = bench.extract_corpora((ROOT / "benchmark.cc").read_text())
    corpora["long_prefix128"] = ["field." + "shared." * 28 + f"{i:03d}" for i in range(128)]
    cases = [("JSON_FIELDS_10", 1), ("HASH_PREFIX_4byte_255", 1),
             ("HASH_PREFIX_4byte_255", 4), ("long_prefix128", 1)]
    rng = random.Random(3719)
    with tempfile.TemporaryDirectory() as tmp, args.out.open("x", newline="") as stream:
        folder = Path(tmp)
        jobs = []
        for name, packs in cases:
            source = folder / f"{name}-{packs}.cc"
            source.write_text(bench.compile_source(corpora[name], packs))
            for phase in ("syntax", "object"):
                jobs.append((name, packs, phase, source))
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["run", "fixture", "packs", "phase", "header", "ms"])
        for run in range(args.runs):
            rng.shuffle(jobs)
            for name, packs, phase, source in jobs:
                order = rng.sample(args.headers, len(args.headers))
                flags = ["-fsyntax-only"] if phase == "syntax" else ["-c", "-o", folder / "unit.o"]
                for header in order:
                    command = ["clang++", *bench.FLAGS, "-I", header, *flags, source]
                    start = time.perf_counter()
                    subprocess.run(command, check=True)
                    writer.writerow([run, name, packs, phase, header.name,
                                     (time.perf_counter() - start) * 1000])
            stream.flush()


if __name__ == "__main__":
    main()
