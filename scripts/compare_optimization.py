#!/usr/bin/env python3
"""Reproducible old/integrated-header comparison; Python standard library only.

See tests/performance/README.md. Builds/checks are explicitly untimed. The
measure command requires a parent grant and holds the shared exclusive lock.
"""
from __future__ import annotations

import argparse
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import shlex
import shutil
import statistics
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CORPORA = (
    "HTTP_METHODS_10", "JSON_FIELDS_10", "PREFIX_FAMILY_10",
    "FIRST_BYTE_DISTINCT_10", "TAIL_DISTINCT_10", "HTTP_HEADERS_50",
    "HASH_PREFIX_4byte_255",
)
MODES = ("hits", "exactmixed50", "firstbyte", "lastbyte", "lengthmiss")
FLAGS = ["-std=c++20", "-O3", "-DNDEBUG", "-march=native", "-fno-lto"]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def extract_corpora(text):
    result = {}
    for name in CORPORA:
        match = re.search(r"^#define " + name + r"\(X\)\s*\\\n((?:.*\\\n)*.*)", text, re.M)
        if not match:
            raise ValueError(f"missing corpus {name}")
        rows = re.findall(r'X\((\d+),\s*("(?:[^"\\]|\\.)*")\)', match[1])
        keys = [json.loads(literal) for _, literal in rows]
        expected = 255 if name.endswith("255") else 50 if name.endswith("50") else 10
        if len(keys) != expected or [int(i) for i, _ in rows] != list(range(expected)):
            raise ValueError(f"incomplete/noncontiguous corpus {name}")
        if len(set(keys)) != len(keys) or any(not k or not k.isascii() for k in keys):
            raise ValueError(f"unsupported keys in {name}")
        result[name] = keys
    return result


def core_source(keys):
    literals = ",\n  ".join(json.dumps(k) for k in keys)
    handlers = ",\n    ".join(
        f"meta_match::make_handler<{json.dumps(k)}>(CounterFn<Tag, {i}>{{counts}})"
        for i, k in enumerate(keys))
    return f'''inline constexpr std::array<std::string_view, {len(keys)}> keys{{{{
  {literals}
}}}};
template<int Tag, std::size_t KeyIndex> struct CounterFn {{
  std::uint64_t* counts;
  __attribute__((always_inline)) void operator()() const noexcept {{ ++counts[KeyIndex]; }}
}};
template<int Tag> __attribute__((always_inline)) inline auto make_handlers(std::uint64_t* counts) {{
  return std::tuple{{
    {handlers}
  }};
}}
'''


def compile_source(keys, reuse):
    text = '#include "meta_match.hh"\n#include <array>\n#include <cstdint>\n#include <string_view>\n#include <tuple>\n'
    text += core_source(keys)
    for tag in range(reuse):
        text += f'''extern "C" __attribute__((noinline)) bool dispatch_{tag}(
    const char* input, std::size_t size, std::uint64_t* counts) {{
  auto handlers = make_handlers<{tag}>(counts);
  return meta_match::match(std::string_view(input, size), handlers);
}}
'''
    return text


def environment(args):
    env = dict(os.environ)
    if args.env_json:
        supplied = json.loads(Path(args.env_json).read_text())
        if not isinstance(supplied, dict) or not all(isinstance(v, str) for v in supplied.values()):
            raise ValueError("env-json must contain a flat string environment")
        env.update(supplied)
    requested = shlex.split(args.cxx or env.get("CXX", "c++"))
    compiler = shutil.which(requested[0], path=env.get("PATH"))
    if not compiler:
        raise ValueError(f"compiler not found: {requested[0]}; enter Nix environment or supply --env-json")
    return env, [compiler, *requested[1:]]


def git(*args):
    return subprocess.check_output(["git", "-c", f"safe.directory={ROOT}", "-C", str(ROOT), *args])


def prepare(args):
    out = args.output
    # Keep both header snapshots, executables and raw results out of the repository.
    if out.resolve() == ROOT or ROOT in out.resolve().parents:
        raise ValueError("--output must be outside the repository (baseline must not be checked in)")
    out.mkdir(parents=True, exist_ok=True)
    for version in ("old", "new"):
        (out / version).mkdir(exist_ok=True)
    if args.baseline_header:
        baseline = args.baseline_header.read_bytes()
        provenance = {"header": str(args.baseline_header), "sha256": sha(args.baseline_header)}
    elif args.baseline_ref:
        baseline = git("show", f"{args.baseline_ref}:meta_match.hh")
        provenance = {"ref": args.baseline_ref, "commit": git("rev-parse", args.baseline_ref).decode().strip()}
    else:
        raise ValueError("prepare requires --baseline-header or --baseline-ref")
    (out / "old/meta_match.hh").write_bytes(baseline)
    (out / "new/meta_match.hh").write_bytes(args.header.read_bytes())
    corpora = extract_corpora((ROOT / "benchmark.cc").read_text())
    sources = out / "sources"
    sources.mkdir(exist_ok=True)
    template = (ROOT / "tests/performance/runtime.cc.in").read_text()
    for name, keys in corpora.items():
        (sources / f"{name}.runtime.cc").write_text(template.replace("@CORE@", core_source(keys)))
        for count in (1, 4):
            (sources / f"{name}.reuse{count}.cc").write_text(compile_source(keys, count))
    env, cxx = environment(args)
    manifest = {
        "baseline": provenance, "integrated_source": str(args.header),
        "head": git("rev-parse", "HEAD").decode().strip(),
        "platform": platform.platform(), "machine": platform.machine(),
        "compiler": cxx, "compiler_version": subprocess.check_output([*cxx, "--version"], env=env).decode(),
        "flags": FLAGS + args.extra_flag,
        "corpora": corpora, "modes": MODES,
        "header_hashes": {v: sha(out / v / "meta_match.hh") for v in ("old", "new")},
        "source_hashes": {p.name: sha(p) for p in sorted(sources.glob("*.cc"))},
        "benchmark_sha256": sha(ROOT / "benchmark.cc"),
        "runner_sha256": sha(Path(__file__)),
        "template_sha256": sha(ROOT / "tests/performance/runtime.cc.in"),
        # Wrapper flags may materially affect native code: retain the complete environment.
        "environment": env,
    }
    save(out / "manifest.json", manifest)
    print(f"Prepared pinned headers and identical sources in {out}")


def load_manifest(args):
    manifest = json.loads((args.output / "manifest.json").read_text())
    if manifest["header_hashes"]["new"] != sha(Path(manifest["integrated_source"])):
        raise ValueError("integrated header changed; run prepare then build again before measuring")
    for version, digest in manifest["header_hashes"].items():
        if sha(args.output / version / "meta_match.hh") != digest:
            raise ValueError(f"{version} header snapshot changed")
    for name, digest in manifest["source_hashes"].items():
        if sha(args.output / "sources" / name) != digest:
            raise ValueError(f"generated source changed: {name}")
    if manifest["runner_sha256"] != sha(Path(__file__)) or manifest["template_sha256"] != sha(ROOT / "tests/performance/runtime.cc.in"):
        raise ValueError("runner/template changed; prepare and build again")
    return manifest


def command(manifest, out, version, source, kind, destination):
    cmd = [*manifest["compiler"], *manifest["flags"], "-I", str(out / version), str(source)]
    if kind == "syntax":
        return cmd + ["-fsyntax-only"]
    return cmd + (["-S"] if kind == "assembly" else ["-c"] if kind == "object" else []) + ["-o", str(destination)]


def invoke(cmd, env, log, timed=False):
    """Use per-child wait4 statistics, not cumulative RUSAGE_CHILDREN deltas.

    stdout/stderr go to files, avoiding pipe deadlock while wait4 owns reaping.
    No duration/resource values are collected for startup/development builds.
    """
    log = Path(log)
    with log.with_suffix(".stdout").open("wb") as stdout, log.with_suffix(".stderr").open("wb") as stderr:
        if timed:
            start = time.perf_counter_ns()
            proc = subprocess.Popen(cmd, env=env, stdout=stdout, stderr=stderr)
            _, status, usage = os.wait4(proc.pid, 0)
            elapsed = time.perf_counter_ns() - start
            proc.returncode = os.waitstatus_to_exitcode(status)
            result = {"wall_ns": elapsed, "user_s": usage.ru_utime, "system_s": usage.ru_stime,
                      "max_rss_bytes": int(usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)),
                      "rss_method": "per-child wait4 ru_maxrss; macOS bytes / Linux KiB converted to bytes"}
        else:
            proc = subprocess.run(cmd, env=env, stdout=stdout, stderr=stderr)
            result = {}
    if proc.returncode:
        raise RuntimeError(f"command failed ({proc.returncode}): {shlex.join(cmd)}; see {log.with_suffix('.stderr')}")
    return {"command": cmd, **result}


def object_sections(path):
    """Read Mach-O/ELF section sizes without platform-specific size tools."""
    data = Path(path).read_bytes()
    sections = []
    if data[:4] in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"):
        endian = "<" if data[:4] == b"\xcf\xfa\xed\xfe" else ">"
        ncmds = struct.unpack_from(endian + "I", data, 16)[0]
        pos = 32
        for _ in range(ncmds):
            cmd, size = struct.unpack_from(endian + "II", data, pos)
            if cmd == 0x19:  # LC_SEGMENT_64
                nsects = struct.unpack_from(endian + "I", data, pos + 64)[0]
                for j in range(nsects):
                    off = pos + 72 + j * 80
                    name = data[off:off + 16].split(b"\0")[0].decode()
                    segment = data[off + 16:off + 32].split(b"\0")[0].decode()
                    length = struct.unpack_from(endian + "Q", data, off + 40)[0]
                    flags = struct.unpack_from(endian + "I", data, off + 64)[0]
                    sections.append({"name": segment + "," + name, "bytes": length,
                                     "executable": bool(flags & (0x80000000 | 0x400))})
            pos += size
    elif data[:4] == b"\x7fELF":
        endian = "<" if data[5] == 1 else ">"
        wide = data[4] == 2
        shoff = struct.unpack_from(endian + ("Q" if wide else "I"), data, 40 if wide else 32)[0]
        entsize, count, strindex = struct.unpack_from(endian + "HHH", data, 58 if wide else 46)
        fmt = endian + ("IIQQQQIIQQ" if wide else "IIIIIIIIII")
        rows = [struct.unpack_from(fmt, data, shoff + i * entsize) for i in range(count)]
        strings = data[rows[strindex][4]:rows[strindex][4] + rows[strindex][5]]
        for row in rows:
            name = strings[row[0]:].split(b"\0")[0].decode()
            sections.append({"name": name, "bytes": row[5], "executable": bool(row[2] & 4)})
    else:
        return {"file_bytes": len(data), "text_bytes": None, "reason": "unsupported object format"}
    return {"file_bytes": len(data), "text_bytes": sum(s["bytes"] for s in sections if s["executable"]),
            "sections": sections}


def assembly_check(path):
    full_text = Path(path).read_text()
    function = re.search(r"^_?timed_region:.*?^\s*\.cfi_endproc", full_text, re.M | re.S)
    if not function:
        raise ValueError(f"cannot locate timed_region function body: {path}")
    text = function[0]
    begin, end = text.find("META_MATCH_TIMED_BEGIN"), text.find("META_MATCH_TIMED_END")
    if begin < 0 or end <= begin:
        raise ValueError(f"missing timed-region markers: {path}")
    region = text[begin:end]
    # Conservative structural evidence, not a claim that automated inspection
    # proves dispatch quality. Full assembly and the marked loop are retained.
    instructions = [line for line in region.splitlines() if re.match(r"\s+[a-z][a-z0-9.]*\s", line)]
    branches = [line for line in instructions if re.match(r"\s+(?:b(?:\.[a-z]+|[a-z]*)|j[a-z]+|cbnz|cbz|tbnz|tbz)\s", line)]
    clock_pattern = re.compile(r"^.*(?:call\w*|bl)\s+.*steady_clock.*$", re.M)
    clock_matches = list(clock_pattern.finditer(text))
    clocks = [match[0] for match in clock_matches]
    bounded = any(match.start() < begin for match in clock_matches) and any(match.start() > end for match in clock_matches)
    stores = [line for line in instructions if re.match(r"\s+(?:str\w*|stp)\s", line)
              or (re.match(r"\s+(?:mov\w*|add\w*|inc\w*)\s", line) and re.search(r",\s*[^,]*\([^)]*\)\s*(?:#.*)?$", line))
              or re.match(r"\s+inc\w*\s+[^#]*\([^)]*\)", line)]
    if len(instructions) < 15 or not branches or len(clocks) < 2 or not bounded or not stores:
        raise ValueError(f"loop, observable stores or bounding clock calls not found in timed_region: {path}")
    Path(str(path) + ".timed-region.txt").write_text(region + "\n")
    return {"marked_region_instruction_lines": len(instructions), "marked_region_branches": len(branches),
            "clock_call_lines": clocks, "observable_store_lines": stores,
            "assembly_bytes": Path(path).stat().st_size,
            "assembly_sha256": sha(path), "manual_review_required": True}


def build(args):
    if not (args.output / "manifest.json").exists():
        prepare(args)
    m = load_manifest(args)
    out = args.output
    records = []
    for name in m["corpora"]:
        for version in ("old", "new"):
            folder = out / version / name
            folder.mkdir(exist_ok=True)
            source = out / "sources" / f"{name}.runtime.cc"
            binary = folder / "runtime"
            records.append(invoke(command(m, out, version, source, "binary", binary), m["environment"], folder / "build"))
            for mode in MODES:
                for passes in (1, 64, 65):
                    cmd = [str(binary), mode, str(passes), "3060", str(args.seed), "0"]
                    records.append(invoke(cmd, m["environment"], folder / f"check-{mode}-{passes}"))
            assembly = folder / "runtime.s"
            invoke(command(m, out, version, source, "assembly", assembly), m["environment"], folder / "assembly-build")
            checks = {"assembly": assembly_check(assembly), "runtime_sha256": sha(binary),
                      "runtime_executable_sections": object_sections(binary)}
            for reuse in (1, 4):
                src = out / "sources" / f"{name}.reuse{reuse}.cc"
                obj = folder / f"reuse{reuse}.o"
                for kind in ("syntax", "object", "assembly"):
                    dest = folder / f"reuse{reuse}.s" if kind == "assembly" else obj
                    invoke(command(m, out, version, src, kind, dest), m["environment"], folder / f"build-reuse{reuse}-{kind}")
                checks[f"reuse{reuse}"] = object_sections(obj)
                checks[f"reuse{reuse}"]["assembly_bytes"] = (folder / f"reuse{reuse}.s").stat().st_size
            save(folder / "checks.json", checks)
            print(f"Built/checked (untimed): {version} {name}", flush=True)
    # Check identical input streams and observables across versions, including
    # 64-pass and 65-pass cases that exposed the former cancelling checksum.
    for name in m["corpora"]:
        for mode in MODES:
            for passes in (1, 64, 65):
                logs = [json.loads((out / v / name / f"check-{mode}-{passes}.stdout").read_text()) for v in ("old", "new")]
                if logs[0] != logs[1]:
                    raise ValueError(f"old/new untimed oracle mismatch: {name} {mode} {passes}")
    static_report(out, m)
    save(out / "build.json", {"untimed": True, "commands": records,
                              "manifest_sha256": sha(out / "manifest.json")})
    print("READY TO MEASURE: correctness and assembly structure checked; explicit grant/exclusive slot still required.")


def static_report(out, manifest):
    folder = out / "assembly-diffs"
    folder.mkdir(exist_ok=True)
    lines = ["# Static assembly comparison (no timing claims)", "",
             f"Pinned header hashes: `{manifest['header_hashes']}`.",
             "Executable section sizes below are byte counts, not build durations. "
             "Runtime full-executable text includes the input generator/oracle and is not isolated dispatch text. "
             "Reuse sources are isolated observable dispatch entry points. Full and marked-loop unified "
             "assembly diffs are in `assembly-diffs/`; label changes can make them noisy.", "",
             "| Corpus | Reuse | old text bytes | new text bytes | new/old |",
             "|---|---:|---:|---:|---:|"]
    for name in manifest["corpora"]:
        checks = {v: json.loads((out / v / name / "checks.json").read_text()) for v in ("old", "new")}
        for reuse in (1, 4):
            old, new = (checks[v][f"reuse{reuse}"]["text_bytes"] for v in ("old", "new"))
            ratio = f"{new / old:.3f}" if old and new is not None else "unavailable"
            lines.append(f"| {name} | {reuse} | {old} | {new} | {ratio} |")
        for suffix in ("runtime.s", "runtime.s.timed-region.txt", "reuse1.s", "reuse4.s"):
            old, new = [(out / v / name / suffix).read_text().splitlines(keepends=True) for v in ("old", "new")]
            diff = difflib.unified_diff(old, new, fromfile=f"old/{name}/{suffix}", tofile=f"new/{name}/{suffix}")
            (folder / f"{name}.{suffix}.diff").write_text("".join(diff))
    lines += ["", "Read `old/<corpus>/checks.json` and `new/<corpus>/checks.json` for all sections, "
              "full-executable text/file bytes, assembly byte counts, clock calls and observable-store evidence. "
              "Build/check commands are deliberately untimed. No runtime/compile-cost regressions "
              "can be inferred from these static byte counts alone.", ""]
    (out / "static-comparison.md").write_text("\n".join(lines))


def grant(args):
    value = json.loads(args.grant_file.read_text())
    if value.get("approved") is not True or value.get("slot") != args.slot:
        raise ValueError("grant is not approved for the requested slot")
    return value


def measure(args):
    if not args.grant_file or not args.lock_file or not args.slot:
        raise ValueError("measure requires --grant-file, --slot and a parent-shared --lock-file")
    m = load_manifest(args)
    out = args.output
    built = json.loads((out / "build.json").read_text())
    if built["manifest_sha256"] != sha(out / "manifest.json"):
        raise ValueError("manifest changed since build; rebuild before measuring")
    for name in m["corpora"]:
        for version in ("old", "new"):
            checks = json.loads((out / version / name / "checks.json").read_text())
            if checks["runtime_sha256"] != sha(out / version / name / "runtime"):
                raise ValueError("runtime binary changed since verified build")
    print("Waiting for parent grant and exclusive shared slot; no timers started.", flush=True)
    deadline = time.monotonic() + args.grant_timeout
    while True:
        try:
            approval = grant(args)
            break
        except (OSError, ValueError):
            if time.monotonic() >= deadline:
                raise ValueError("parent grant wait expired; no measurements performed")
            time.sleep(1)
    args.lock_file.parent.mkdir(parents=True, exist_ok=True)
    with args.lock_file.open("a+") as lock:
        # No runtime/compile timing occurs outside this lock. All other workers
        # must use this same lock or honor the parent's exclusive scheduling.
        fcntl.flock(lock, fcntl.LOCK_EX)
        approval = grant(args)
        record = {"grant": approval, "grant_path": str(args.grant_file), "slot": args.slot,
                  "lock_path": str(args.lock_file), "manifest_sha256": sha(out / "manifest.json"),
                  "seed": args.seed, "runtime_repetitions": args.repetitions,
                  "compile_repetitions": 0 if args.runtime_only else args.compile_repetitions,
                  "inputs_requested": args.inputs, "passes": args.passes,
                  "cache_policy": ("warm: runtime binary checks/warmup before each timed region; compile not collected"
                                   if args.runtime_only else
                                   "warm: one untimed compiler warmup per case; runtime binary checks/warmup before each timed region"),
                  "runtime": [], "compile": []}
        if args.runtime_only:
            record["runtime_only"] = True
        raw = out / "raw"
        raw.mkdir(exist_ok=True)
        save(out / "results.json", record)
        compile_jobs = [] if args.runtime_only else [(name, version, reuse, kind) for name in m["corpora"]
                        for version in ("old", "new") for reuse in (1, 4) for kind in ("syntax", "object")]
        # Explicit warmups are not evidence and collect neither timings nor RSS.
        for i, (name, version, reuse, kind) in enumerate(compile_jobs):
            src = out / "sources" / f"{name}.reuse{reuse}.cc"
            cmd = command(m, out, version, src, kind, raw / "compile.o")
            invoke(cmd, m["environment"], raw / f"warmup-{i}")
        rng = random.Random(args.seed)
        for repetition in range(record["compile_repetitions"]):
            jobs = list(compile_jobs)
            rng.shuffle(jobs)
            for name, version, reuse, kind in jobs:
                grant(args)
                src = out / "sources" / f"{name}.reuse{reuse}.cc"
                cmd = command(m, out, version, src, kind, raw / "compile.o")
                label = f"compile-{repetition}-{name}-{version}-{reuse}-{kind}"
                row = invoke(cmd, m["environment"], raw / label, timed=True)
                row.update(corpus=name, version=version, reuse=reuse, kind=kind, repetition=repetition,
                           order=len(record["compile"]))
                record["compile"].append(row)
                save(out / "results.json", record)
        runtime_jobs = [(name, mode, version) for name in m["corpora"] for mode in MODES for version in ("old", "new")]
        for repetition in range(args.repetitions):
            jobs = list(runtime_jobs)
            rng.shuffle(jobs)
            # Seeds differ across repetitions, never across an old/new pair.
            input_seed = args.seed + repetition
            for name, mode, version in jobs:
                grant(args)
                binary = out / version / name / "runtime"
                cmd = [str(binary), mode, str(args.passes), str(args.inputs), str(input_seed), "1"]
                label = f"runtime-{repetition}-{name}-{mode}-{version}"
                invoke(cmd, m["environment"], raw / label)
                row = json.loads((raw / f"{label}.stdout").read_text())
                if row["ns"] <= 0:
                    raise ValueError("nonpositive native clock-region duration")
                row.update(corpus=name, mode=mode, version=version, repetition=repetition,
                           order=len(record["runtime"]), input_seed=input_seed, command=cmd)
                record["runtime"].append(row)
                save(out / "results.json", record)
        # Exact cross-version observables; checksum is not the sole oracle.
        pairs = {}
        for row in record["runtime"]:
            key = (row["corpus"], row["mode"], row["repetition"])
            obs = {k: row[k] for k in ("counts", "misses", "digest", "input_hash", "inputs", "passes", "calls")}
            if key in pairs and pairs[key] != obs:
                raise ValueError(f"measured old/new observables differ: {key}")
            pairs[key] = obs
        record["completed"] = True
        save(out / "results.json", record)
        report(args)


def report(args):
    out = args.output
    r = json.loads((out / "results.json").read_text())
    if not r.get("completed"):
        raise ValueError("measurements incomplete; raw partial results retained, no conclusions")
    m = json.loads((out / "manifest.json").read_text())
    lines = ["# Old vs integrated-header comparison", "",
             f"Baseline: `{m['baseline']}`. Header SHA-256: `{m['header_hashes']}`.",
             f"Compiler: `{m['compiler_version'].splitlines()[0]}`; flags: `{shlex.join(m['flags'])}`.",
             f"Platform: {m['platform']} ({m['machine']}).",
             f"Grant: `{r['grant']}`; exclusive lock: `{r['lock_path']}`.",
             "", "Runtime uses native inline dispatch and per-key observable counter increments. "
             "Uniform pregenerated keys, independently validated identities and exact per-key/miss counters "
             "prevent the previous 64-pass cancelling checksum. Inputs, PRNG/shuffle, handlers and source "
             "are identical across headers. Input construction, oracle and warmup are outside clocks.",
             "", "Repetitions use randomized case/header order. Ratios are new/old medians; below 1 is "
             "faster/smaller. Ranges describe observed variability, not confidence intervals. "
             "These are warm-cache host measurements, not cold-cache or independent-machine trials. "
             "Counter side effects impose overhead and may mask small dispatch improvements.",
             "", "## Runtime", "", "| Corpus | Mode | old ns/call median [min,max] | new ns/call median [min,max] | new/old |",
             "|---|---|---:|---:|---:|"]
    def stats(values):
        return f"{statistics.median(values):.3f} [{min(values):.3f},{max(values):.3f}]"
    for name in m["corpora"]:
        for mode in MODES:
            vals = {v: [x["ns"] / x["calls"] for x in r["runtime"] if x["corpus"] == name and x["mode"] == mode and x["version"] == v]
                    for v in ("old", "new")}
            ratio = statistics.median(vals["new"]) / statistics.median(vals["old"])
            lines.append(f"| {name} | {mode} | {stats(vals['old'])} | {stats(vals['new'])} | {ratio:.3f} |")
    if r.get("runtime_only"):
        lines += ["", "## Compile cost", "",
                  "Not collected (--runtime-only): compiler warmups and timed compiles were skipped. "
                  "Untimed build verification and static artifacts are retained."]
    else:
        lines += ["", "## Compile cost", "", "Same observable key source; reuse4 instantiates the same keys with four distinct callable type packs. "
                  "Syntax and O3 object costs are separate compiler processes. Startup/development builds are excluded. "
                  "RSS is each compiler-wrapper child process's wait4 ru_maxrss (platform units normalized); "
                  "it is not summed RSS, whole process-tree peak, nor a cumulative RUSAGE_CHILDREN delta. "
                  "Wrapper overhead is included in wall time. OS/filesystem caches were not flushed.", "",
                  "| Corpus | Reuse | Kind | old seconds median [min,max] | new seconds median [min,max] | time ratio | old/new RSS MiB median |",
                  "|---|---:|---|---:|---:|---:|---:|"]
        for name in m["corpora"]:
            for reuse in (1, 4):
                for kind in ("syntax", "object"):
                    rows = {v: [x for x in r["compile"] if x["corpus"] == name and x["reuse"] == reuse and x["kind"] == kind and x["version"] == v]
                            for v in ("old", "new")}
                    seconds = {v: [x["wall_ns"] / 1e9 for x in rows[v]] for v in rows}
                    rss = {v: statistics.median(x["max_rss_bytes"] / 2**20 for x in rows[v]) for v in rows}
                    ratio = statistics.median(seconds["new"]) / statistics.median(seconds["old"])
                    lines.append(f"| {name} | {reuse} | {kind} | {stats(seconds['old'])} | {stats(seconds['new'])} | {ratio:.3f} | {rss['old']:.1f}/{rss['new']:.1f} |")
    lines += ["", "## Assembly and text sizes", "", "Object text is the sum of executable sections read from Mach-O/ELF, "
              "not assembly-file bytes or full binary size. Full `.s` and marked native clock-region extracts "
              "are retained for review. Structural checks locate both clock calls, dispatch-region instructions "
              "and branches; they are not by themselves a proof of optimal code generation.", "",
              "| Corpus | Reuse | old/new executable bytes | new/old | old/new assembly file bytes |",
              "|---|---:|---:|---:|---:|"]
    for name in m["corpora"]:
        checks = {v: json.loads((out / v / name / "checks.json").read_text()) for v in ("old", "new")}
        for reuse in (1, 4):
            old, new = (checks[v][f"reuse{reuse}"] for v in ("old", "new"))
            ratio = f"{new['text_bytes'] / old['text_bytes']:.3f}" if old["text_bytes"] and new["text_bytes"] is not None else "unavailable"
            lines.append(f"| {name} | {reuse} | {old['text_bytes']}/{new['text_bytes']} | {ratio} | {old['assembly_bytes']}/{new['assembly_bytes']} |")
    lines += ["", "## Artifacts", "", "`manifest.json` records compiler/environment, exact flags, source/header hashes and corpus keys. "
              "`results.json` retains all durations, RSS, seeds, randomized order, commands and observable counters. "
              "`raw/` retains compiler stdout/stderr and runtime JSON. `old/` and `new/` contain binaries, "
              "object sections, full assembly, clock-region extracts and untimed checks. "
              "`sources/` contains identical generated runtime and compile translation units. "
              "`static-comparison.md` and `assembly-diffs/` retain static section-size and unified assembly comparisons.", ""]
    (out / "comparison.md").write_text("\n".join(lines))
    print(f"Comparison: {out / 'comparison.md'}")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("prepare", "build", "measure", "report"))
    # Preserve lexical /tmp paths: Nix's purity wrapper can reject the Darwin
    # /private/tmp spelling even though it resolves to the same directory.
    p.add_argument("--output", required=True, type=lambda x: Path(x).absolute())
    b = p.add_mutually_exclusive_group()
    b.add_argument("--baseline-header", type=lambda x: Path(x).resolve())
    b.add_argument("--baseline-ref")
    p.add_argument("--header", type=lambda x: Path(x).resolve(), default=ROOT / "meta_match.hh")
    p.add_argument("--env-json", type=Path)
    p.add_argument("--cxx")
    p.add_argument("--extra-flag", action="append", default=[])
    p.add_argument("--seed", type=int, default=20261013)
    p.add_argument("--inputs", type=int, default=30600)
    p.add_argument("--passes", type=int, default=128)
    p.add_argument("--repetitions", type=int, default=7)
    p.add_argument("--compile-repetitions", type=int, default=3)
    p.add_argument("--runtime-only", action="store_true",
                   help="measure runtime only; skip all compiler warmups and timed compiles")
    p.add_argument("--grant-file", type=lambda x: Path(x).resolve())
    p.add_argument("--slot")
    p.add_argument("--lock-file", type=lambda x: Path(x).resolve())
    p.add_argument("--grant-timeout", type=float, default=3600)
    return p


def main():
    args = parser().parse_args()
    if min(args.inputs, args.passes, args.repetitions, args.compile_repetitions) < 1:
        raise ValueError("workloads and repetitions must be positive")
    if args.seed < 0 or args.seed + args.repetitions >= 2**64:
        raise ValueError("seed must fit uint64 including all repetitions")
    globals()[args.stage](args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
