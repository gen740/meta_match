"""Update the README table and chart from the current compiler samples."""
import csv
from pathlib import Path
from statistics import median
from xml.etree import ElementTree as ET

from compare_headers import ROOT, key_sets


def compile_times(path):
    cases = key_sets()
    samples = {}
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["case"], int(row["packs"]), row["library"]
            values = samples.setdefault(key, [])
            if row["status"] == "ok":
                values.append(float(row["seconds"]))
            elif row["status"] != "invalid plan":
                raise ValueError(f"Unexpected result for {key}: {row['status']}")
    rounds = len(samples["headers", 0, "meta_match"])
    if not rounds:
        raise ValueError("Missing compiler timings")
    table = []
    for case in ["headers", *cases]:
        times = []
        for count in ((0,) if case == "headers" else (1, 4)):
            for library in ("meta_match", "glaze"):
                values = samples[case, count, library]
                if values and len(values) != rounds:
                    raise ValueError(f"Incomplete timings for {case}, {count}, {library}")
                times.append(median(values) if values else None)
        table.append((case, len(cases.get(case, [])), times))
    return table


def table_markdown(rows):
    (meta_header, glaze_header) = rows[0][2]
    examples = {case: times for case, _, times in rows}
    json_meta, json_glaze = examples["JSON_FIELDS_10"][:2]
    large_meta, large_glaze = examples["HASH_PREFIX_4byte_255"][:2]
    lines = [
        f"For one handler set, **10 JSON fields** compiled in **{json_meta:.3f} s** with meta_match "
        f"and **{json_glaze:.3f} s** with Glaze. For **255 shared-prefix keys**, the times were "
        f"**{large_meta:.3f} s** and **{large_glaze:.3f} s**, respectively.",
        "",
        "| Key set | Keys | meta_match · 1 set | Glaze · 1 set | meta_match · 4 sets | Glaze · 4 sets |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for case, size, times in rows[1:]:
        cells = ["invalid plan" if t is None else f"{t:.3f}" for t in times]
        lines.append(f"| `{case}` | {size} | " + " | ".join(cells) + " |")
    lines.append(f"\nHeaders alone took {meta_header:.3f} s for meta_match and {glaze_header:.3f} s for Glaze.")
    return "\n".join(lines)


def chart(rows):
    width, height = 940, 118 + 30 * len(rows)
    plot_width = 280
    scale = max(t for _, _, times in rows for t in times if t is not None)
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 {width} {height}",
                     width=str(width), height=str(height), role="img")
    ET.SubElement(svg, "title").text = "Object compilation time in seconds"
    ET.SubElement(svg, "rect", width="100%", height="100%", fill="white")
    group = ET.SubElement(svg, "g", {"font-family": "system-ui, sans-serif", "fill": "#182938"})

    def label(x, y, text, size=13):
        ET.SubElement(group, "text", x=str(x), y=str(y), **{"font-size": str(size)}).text = text

    label(12, 27, "Compile time in seconds", 20)
    colors = ("#167589", "#ac4e2a")
    for i, name in enumerate(("meta_match", "Glaze")):
        x = 645 + i * 145
        ET.SubElement(group, "rect", x=str(x), y="15", width="14", height="12", fill=colors[i])
        label(x + 20, 26, name)
    for i, x in enumerate((205, 588)):
        label(x, 56, ("1 handler set", "4 handler sets")[i], 16)
        for second in range(int(scale) + 1):
            pos = x + second * plot_width / scale
            ET.SubElement(group, "line", x1=str(pos), x2=str(pos), y1="69", y2=str(height-35), stroke="#d6e0e3")
            label(pos, height-15, str(second))
    for i, (name, _, times) in enumerate(rows):
        y = 80 + i * 30
        label(12, y + 11, name, 12)
        for j, seconds in enumerate(times):
            x = (205, 588)[j // 2]
            top = y + j % 2 * 9
            if seconds is None:
                label(x + 2, top + 8, "invalid plan", 10)
            else:
                bar = ET.SubElement(group, "rect", x=str(x), y=str(top), width=f"{seconds * plot_width / scale:.2f}",
                                    height="7", fill=colors[j % 2])
                ET.SubElement(bar, "title").text = f"{seconds:.3f} s"
    return ET.tostring(svg, encoding="unicode") + "\n"


def main():
    rows = compile_times(ROOT / "benchmarks/compile.csv")
    readme = ROOT / "README.md"
    start = "<!-- compile-table -->"
    end = "<!-- /compile-table -->"
    head, content = readme.read_text().split(start)
    _, tail = content.split(end)
    readme.write_text(head + start + "\n\n" + table_markdown(rows) + "\n\n" + end + tail)
    (ROOT / "benchmarks/compile.svg").write_text(chart(rows[1:]))


if __name__ == "__main__":
    main()
