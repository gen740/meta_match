"""Render the runtime and compile-time medians in a comparison output directory."""
import csv
import json
from pathlib import Path
import subprocess
import sys


def main(folder):
    with (folder / "summary.csv").open() as source:
        rows = list(csv.DictReader(source))
    strategies = [s for s in ("meta", "glaze", "previous") if any(r["strategy"] == s for r in rows)]
    manifest = json.loads((folder / "manifest.json").read_text())
    backend = "Glaze upstream" if manifest.get("glaze_backend") == "upstream" else "Glaze port"
    labels = {"meta": "meta_match", "glaze": backend, "previous": "meta_match (previous)"}
    datasets = manifest["fixtures"]
    commands = [
        "set terminal svg size 1440,1200 font 'sans,13' noenhanced",
        "set output 'lookup.svg'",
        "set multiplot layout 3,1 margins 0.10,0.98,0.08,0.96 spacing 0.06,0.11",
        "set style data histograms", "set style histogram clustered gap 1",
        "set style fill solid border -1", "set boxwidth 0.9",
        "set xtics rotate by -35", "set key top left horizontal",
        "set grid ytics back lc rgb '#dddddd'", "set border 3",
        "set linetype 1 lc rgb '#236b8e'", "set linetype 2 lc rgb '#e69f00'",
        "set linetype 3 lc rgb '#537f52'",
    ]
    if any(r["mode"] == "quoted_hits" for r in rows):
        panels = [
            ("ns_per_lookup", "quoted_hits", "Object field lookup, shuffled 100% hits", "ns / lookup"),
            ("ns_per_lookup", "quoted_mixed", "Object field lookup, shuffled 50% hits", "ns / lookup"),
            ("quoted_object_ms", "incremental", "Object field lookup compilation, O3, paired PCH difference", "milliseconds"),
        ]
    else:
        panels = [
            ("ns_per_lookup", "mixed", "Sliced-key lookup, shuffled 50% hits", "ns / lookup"),
            ("ns_per_lookup", "quoted_mixed", "Field lookup with scan + sized hash, shuffled 50% hits", "ns / lookup"),
            ("object_ms", "incremental", "Sliced-key compilation, O3, paired PCH difference", "milliseconds"),
        ]
    for panel, (metric, mode, title, unit) in enumerate(panels):
        values = {(r["dataset"], r["strategy"]): r["median"] for r in rows
                  if r["metric"] == metric and r["mode"] == mode}
        name = f"$data{panel}"
        commands.append(f"{name} << END")
        for ds in datasets:
            commands.append(" ".join([ds] + [values.get((ds, s), "NaN") for s in strategies]))
        commands.extend(["END", f"set title '{title}'", f"set ylabel '{unit}'"])
        commands.append("plot " + ", ".join(
            f"{name} using {i+2}:xtic(1) title '{labels[s]}' lt {i+1}" for i, s in enumerate(strategies)))
    commands.extend(["unset multiplot", "unset output"])
    subprocess.run(["gnuplot"], cwd=folder, input="\n".join(commands)+"\n", text=True, check=True)
    svg = folder / "lookup.svg"
    svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines()).rstrip() + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
