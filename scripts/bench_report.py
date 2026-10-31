#!/usr/bin/env python3
"""Three-strategy reporting: untimed prepare/build, granted measure, offline report.

Runtime Google Benchmark times are per 30,600-query batch, not per lookup.
Only the measure stage starts timers. All generated files stay outside the repo.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
LOCK_FILE = Path('/tmp/meta-match-recovery/measurement.lock')
APPROACH_ORDER = ['meta_match', 'if_match', 'glaze']
APPROACH_LABELS = {x: x for x in APPROACH_ORDER}
APPROACH_COLORS = dict(zip(APPROACH_ORDER, ['#0f766e', '#2563eb', '#7c3aed']))
DATASETS = ('http_methods_10', 'json_fields_10', 'prefix_family_10',
            'first_byte_distinct_10', 'tail_distinct_10', 'http_headers_50',
            'hash_prefix_4byte_255')
MODE_LABELS = {0: 'hits_only_balanced_shuffled', 1: 'exact_50_percent_hits_shuffled',
               2: 'absent_first_byte_misses', 3: 'last_byte_mutated_nonkeys', 4: 'unsupported_length_misses'}
LOOKUPS = 30600
SOURCES = {a: s for a, s in zip(APPROACH_ORDER, ['_ct_meta.cc', '_ct_if.cc', '_ct_glaze.cc'])}
COMPILE_GROUPS = [('syntax', 'Whole compile cost: -fsyntax-only', ['-O3', '-fsyntax-only'], SOURCES),
                  ('object_o1', 'Whole compile cost: -c -O1', ['-O1', '-c'], SOURCES),
                  ('object_o3', 'Whole compile cost: -c -O3', ['-O3', '-c'], SOURCES)]
SNAPSHOT_FILES = ('benchmark.cc', 'meta_match.hh', 'ct_keys.hh', *SOURCES.values())
EXPECTED = {(d, a, m) for d in DATASETS for a in APPROACH_ORDER for m in MODE_LABELS}
NAME = re.compile(r'^bench_(.+)_(meta_match|if_match|glaze)/(\d+)'
                  r'(?:/(?:min_time:[^/]+|repeats:\d+|iterations:\d+|threads:\d+))*$')
UNITS = {'ns': 1.0, 'us': 1e3, 'ms': 1e6, 's': 1e9}


@dataclass
class CompileResult:
    approach: str
    mean_s: float
    stddev_s: float
    median_s: float
    min_s: float
    max_s: float
    samples_s: list[float]


@dataclass
class RuntimeResult:
    dataset: str
    approach: str
    mode: int
    cpu_ns: float  # median nanoseconds per lookup, never raw batch time
    min_ns: float
    max_ns: float
    samples_ns: list[float]


def number(value, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f'{field} must be numeric')
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f'{field} must be finite and nonnegative')
    return value


def integer(value, field: str, minimum=0) -> int:
    n = number(value, field)
    if not n.is_integer() or n < minimum:
        raise ValueError(f'{field} must be an integer >= {minimum}')
    return int(n)


def key_for_name(name: str):
    match = NAME.fullmatch(name)
    if not match:
        raise ValueError(f'unrecognized benchmark name: {name!r}')
    d, a, m = match.groups()
    key = (d, a, int(m))
    if key not in EXPECTED:
        raise ValueError(f'unexpected dataset/approach/mode: {name}')
    return key


def parse_runtime(payload: dict, repetitions: int = 3) -> list[RuntimeResult]:
    """Require all 105 cases and raw repeats; aggregates never replace samples."""
    integer(repetitions, 'repetitions', 1)
    rows = payload.get('benchmarks')
    if not isinstance(rows, list):
        raise ValueError('benchmarks must be a list')
    samples = {k: {} for k in EXPECTED}
    aggregates = {k: {} for k in EXPECTED}
    for row in rows:
        if row.get('error_occurred') or row.get('error_message'):
            raise ValueError(f"benchmark error: {row.get('name')}: {row.get('error_message')}")
        kind = row.get('run_type', 'iteration')
        name = row.get('name', '')
        if not isinstance(name, str):
            raise ValueError('benchmark name must be a string')
        if kind == 'aggregate':
            agg = row.get('aggregate_name')
            if agg not in ('mean', 'median', 'stddev', 'cv', 'min', 'max'):
                raise ValueError(f'unknown aggregate: {agg}')
            suffix = '_' + agg
            if not name.endswith(suffix):
                raise ValueError(f'aggregate name/suffix mismatch: {name}')
            base = name[:-len(suffix)]
        elif kind == 'iteration':
            base, agg = name, None
        else:
            raise ValueError(f'unknown run_type: {kind}')
        if row.get('run_name', base) != base:
            raise ValueError(f'run_name/name mismatch: {name}')
        key = key_for_name(base)
        if 'repetitions' in row and integer(row['repetitions'], 'repetitions', 1) != repetitions:
            raise ValueError(f'wrong repetition count: {name}')
        cpu = number(row.get('cpu_time'), 'cpu_time')
        real = number(row.get('real_time'), 'real_time')
        if agg == 'cv':  # Google CV is dimensionless, not a batch duration.
            if row.get('aggregate_unit', 'percentage') != 'percentage':
                raise ValueError(f'CV must be dimensionless: {name}')
            normalized = cpu
        else:
            if agg and row.get('aggregate_unit', 'time') != 'time':
                raise ValueError(f'duration aggregate must use time units: {name}')
            unit = row.get('time_unit')
            if unit not in UNITS:
                raise ValueError(f'unknown time_unit: {unit!r}')
            normalized = cpu * UNITS[unit] / LOOKUPS
            if not math.isfinite(normalized) or not math.isfinite(real * UNITS[unit]):
                raise ValueError(f'time conversion overflow: {name}')
        if agg:
            if agg in aggregates[key]:
                raise ValueError(f'duplicate aggregate: {name}')
            aggregates[key][agg] = normalized
            # Counts in stddev/CV aggregates are statistics, not actual counts.
            if agg in ('mean', 'median', 'min', 'max') and 'lookups_per_iteration' in row:
                if number(row['lookups_per_iteration'], 'lookups_per_iteration') != LOOKUPS:
                    raise ValueError(f'wrong aggregate batch size: {name}')
            continue
        batch = integer(row.get('lookups_per_iteration'), 'lookups_per_iteration', 1)
        if batch != LOOKUPS:
            raise ValueError(f'wrong batch size: {batch}; expected {LOOKUPS}')
        iterations = integer(row.get('iterations'), 'iterations', 1)
        calls = number(row.get('calls_total'), 'calls_total')
        hits = number(row.get('hits_total'), 'hits_total')
        fraction = number(row.get('hit_fraction'), 'hit_fraction')
        expected_fraction = 1.0 if key[2] == 0 else 0.5 if key[2] == 1 else 0.0
        if calls != float(iterations * batch) or hits != float(iterations * batch * expected_fraction):
            raise ValueError(f'counter mismatch: {name}')
        if fraction != expected_fraction:
            raise ValueError(f'hit_fraction mismatch: {name}')
        if cpu <= 0 or real <= 0:
            raise ValueError(f'nonpositive iteration time: {name}')
        rep = integer(row.get('repetition_index', 0 if repetitions == 1 else None), 'repetition_index')
        if rep >= repetitions or rep in samples[key]:
            raise ValueError(f'duplicate/out-of-range repetition: {name}: {rep}')
        samples[key][rep] = normalized
        if 'label' in row and row['label'] != MODE_LABELS[key[2]]:
            raise ValueError(f'mode label mismatch: {name}')
    incomplete = [k for k, vals in samples.items() if set(vals) != set(range(repetitions))]
    if incomplete:
        raise ValueError(f'incomplete 105-combination runtime matrix: {len(incomplete)} missing/incomplete cases; first: {sorted(incomplete)[0]}')
    results = []
    for key in sorted(EXPECTED):
        vals = [samples[key][i] for i in range(repetitions)]
        stats = {'mean': statistics.mean(vals), 'median': statistics.median(vals),
                 'min': min(vals), 'max': max(vals),
                 'stddev': statistics.stdev(vals) if len(vals) > 1 else 0.0}
        for agg, value in aggregates[key].items():
            if agg != 'cv' and not math.isclose(value, stats[agg], rel_tol=1e-6, abs_tol=1e-9):
                raise ValueError(f'{agg} aggregate disagrees with raw repeats: {key}')
        results.append(RuntimeResult(*key, stats['median'], stats['min'], stats['max'], vals))
    return results


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + '\n')


def environment(env_json: Path | None) -> dict[str, str]:
    env = dict(os.environ)
    if env_json:
        supplied = json.loads(env_json.read_text())
        if isinstance(supplied, dict) and 'cachedEnv' in supplied:
            supplied = supplied['cachedEnv']
        if not isinstance(supplied, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in supplied.items()):
            raise ValueError('env-json must be a string environment object (flat or under cachedEnv)')
        env.update(supplied)
    return env


def outside(path: Path) -> Path:
    path = path.absolute()  # Keep lexical /tmp for Nix on Darwin.
    if path.resolve() == ROOT or ROOT in path.resolve().parents:
        raise ValueError('outputs must stay outside the repository; historical artifacts are read-only')
    return path


def invoke(cmd, env, cwd, log: Path):
    print('+', shlex.join(cmd), flush=True)
    with log.with_suffix('.stdout').open('w') as stdout, log.with_suffix('.stderr').open('w') as stderr:
        subprocess.run(cmd, env=env, cwd=cwd, stdout=stdout, stderr=stderr, check=True)


def prepare(args):
    out = outside(args.out_dir)
    if out.exists() and any(out.iterdir()):
        raise ValueError('prepare requires a fresh empty versioned output directory')
    # No compiler invocation until the parent coordinates prepare/build.
    env = environment(args.env_json)
    requested = shlex.split(args.cxx or env.get('CXX', 'clang++'))
    compiler = shutil.which(requested[0], path=env.get('PATH')) if requested else None
    if not compiler:
        raise ValueError('compiler not found; supply --env-json or enter the development environment')
    benchmark_source = (ROOT / 'benchmark.cc').read_text()
    if any(f'"{label}"' not in benchmark_source for label in MODE_LABELS.values()):
        raise ValueError('benchmark.cc does not yet implement the five-mode interface')
    out.mkdir(parents=True, exist_ok=True)
    sources = out / 'sources'
    sources.mkdir()
    for name in SNAPSHOT_FILES:
        shutil.copyfile(ROOT / name, sources / name)
    # Keep compiler/linker temporaries under the external versioned output too.
    (out / 'tmp').mkdir()
    for name in ('TMPDIR', 'TMP', 'TEMP'):
        env[name] = str(out / 'tmp')
    env['NIX_BUILD_TOP'] = str(out / 'tmp')
    write_json(out / 'environment.json', env)
    cxx = [str(Path(compiler).absolute()), *requested[1:]]
    version = subprocess.run([*cxx, '--version'], env=env, check=True, capture_output=True, text=True).stdout
    common = ['-std=c++23', '-march=native', '-I.', *shlex.split(env.get('NIX_CFLAGS_COMPILE', '')), *args.extra_flag]
    libs = shlex.split(args.benchmark_libs or env.get('BENCH_LIBS', '-lbenchmark'))
    manifest = {'format_version': 2, 'compiler': cxx, 'compiler_version': version,
                'platform': ' '.join(os.uname()), 'machine': os.uname().machine,
                'flags': common, 'benchmark_libs': libs,
                'source_hashes': {name: sha(sources / name) for name in SNAPSHOT_FILES},
                'environment_sha256': sha(out / 'environment.json'),
                'reporter_sha256': sha(Path(__file__)), 'modes': MODE_LABELS,
                'lookups_per_iteration': LOOKUPS,
                'runtime_repetitions': args.runtime_repetitions, 'min_time': args.min_time,
                'compile_runs': args.compile_runs, 'compile_warmups': args.compile_warmups,
                'compile_order_seed': args.seed}
    write_json(out / 'manifest.json', manifest)
    print(f'Prepared snapshot: {out}; no timings collected. Coordinate build with parent.')


def load_manifest(out):
    m = json.loads((out / 'manifest.json').read_text())
    if m.get('format_version') != 2:
        raise ValueError('unsupported report format')
    for name, digest in m['source_hashes'].items():
        if sha(out / 'sources' / name) != digest:
            raise ValueError(f'snapshot changed: {name}; prepare a fresh version')
    if sha(out / 'environment.json') != m['environment_sha256']:
        raise ValueError('saved environment changed; prepare again')
    if sha(Path(__file__)) != m['reporter_sha256']:
        raise ValueError('reporter changed; prepare again')
    return m, json.loads((out / 'environment.json').read_text())


def compile_command(m, out, group, approach, target):
    flags = next(g[2] for g in COMPILE_GROUPS if g[0] == group)
    cmd = [*m['compiler'], *m['flags'], *flags, SOURCES[approach]]
    if group != 'syntax':
        cmd += ['-o', str(target)]
    return cmd


def build(args):
    out = outside(args.out_dir)
    m, env = load_manifest(out)
    work = out / 'sources'
    log = out / 'build-logs'
    log.mkdir(exist_ok=True)
    binary = out / 'benchmark'
    invoke([*m['compiler'], *m['flags'], '-O3', 'benchmark.cc', '-o', str(binary), *m['benchmark_libs']], env, work, log / 'runtime')
    # Registry check is untimed: no benchmark state loop is executed.
    invoke([str(binary), '--benchmark_list_tests=true'], env, work, log / 'registry')
    names = (log / 'registry.stdout').read_text().splitlines()
    keys = [key_for_name(name) for name in names if name.strip()]
    if len(keys) != len(EXPECTED) or set(keys) != EXPECTED:
        raise ValueError('built benchmark registry must contain exactly 105 combinations')
    # Probe optional flags before the grant, never discover them in a timed run.
    invoke([str(binary), '--help'], env, work, log / 'runtime-help')
    help_text = (log / 'runtime-help.stdout').read_text() + (log / 'runtime-help.stderr').read_text()
    random_interleaving = 'benchmark_enable_random_interleaving' in help_text
    for approach in APPROACH_ORDER:
        # Whole-program observable-work checks and assembly retained for review.
        exe = out / f'check_{approach}'
        invoke([*m['compiler'], *m['flags'], '-O3', SOURCES[approach], '-o', str(exe)], env, work, log / f'check-build-{approach}')
        invoke([str(exe)], env, work, log / f'check-run-{approach}')
        invoke([*m['compiler'], *m['flags'], '-O3', '-S', SOURCES[approach], '-o', str(out / f'{approach}.s')], env, work, log / f'assembly-{approach}')
        for group, _, _, _ in COMPILE_GROUPS:
            invoke(compile_command(m, out, group, approach, out / f'check_{approach}_{group}.o'), env, work, log / f'{group}-{approach}')
    write_json(out / 'build.json', {'manifest_sha256': sha(out / 'manifest.json'),
                                  'benchmark_sha256': sha(binary), 'registry_count': len(keys),
                                  'runtime_random_interleaving_supported': random_interleaving})
    print('BUILD READY: untimed registry/compile-driver checks passed. Parent workload/assembly review and measurement grant still required.')


def grant(args):
    if not args.grant_file or not args.slot:
        raise ValueError('measure requires parent-issued --grant-file and --slot')
    value = json.loads(args.grant_file.read_text())
    if value.get('approved') is not True or value.get('slot') != args.slot:
        raise ValueError('parent grant is not approved for the requested slot')
    return value


def measure(args):
    out = outside(args.out_dir)
    approval = grant(args)  # Refuse before starting timers or subprocesses.
    if args.lock_file.resolve() != LOCK_FILE.resolve():
        raise ValueError(f'all measurements must use the shared lock: {LOCK_FILE}')
    m, env = load_manifest(out)
    built = json.loads((out / 'build.json').read_text())
    if built['manifest_sha256'] != sha(out / 'manifest.json') or built['benchmark_sha256'] != sha(out / 'benchmark'):
        raise ValueError('build provenance changed; rebuild before measuring')
    if (out / 'measurements.json').exists() or (out / 'raw').exists():
        raise ValueError('measurements already attempted; use a fresh versioned path, never overwrite')
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_FILE.open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        approval = grant(args)
        raw = out / 'raw'
        raw.mkdir()
        record = {'completed': False, 'grant': approval, 'slot': args.slot,
                  'lock_path': str(LOCK_FILE), 'manifest_sha256': sha(out / 'manifest.json'),
                  'compile': {}, 'runtime_repetitions': m['runtime_repetitions'],
                  'min_time': m['min_time'], 'compile_runs': m['compile_runs'],
                  'compile_warmups': m['compile_warmups'],
                  'compile_order_seed': m['compile_order_seed'], 'compile_order': [], 'warmup_order': [],
                  'runtime_case_order': ('Google random interleaving enabled (library-selected random seed)'
                                         if built['runtime_random_interleaving_supported'] else
                                         'fixed registration order; installed Google help lacks random-interleaving flag')}
        jobs = [(g[0], a) for g in COMPILE_GROUPS for a in APPROACH_ORDER]
        record['compile'] = {g[0]: {a: [] for a in APPROACH_ORDER} for g in COMPILE_GROUPS}
        rng = random.Random(m['compile_order_seed'])
        write_json(out / 'measurements.json', record)
        for stage, runs in [('warmup', m['compile_warmups']), ('compile', m['compile_runs'])]:
            for i in range(runs):
                order = list(jobs)
                rng.shuffle(order)
                for group, approach in order:
                    grant(args)
                    cmd = compile_command(m, out, group, approach, raw / f'{group}_{approach}.o')
                    entry = {'group': group, 'approach': approach, 'repetition': i, 'command': cmd}
                    record['warmup_order' if stage == 'warmup' else 'compile_order'].append(entry)
                    if stage == 'compile':
                        start = time.perf_counter_ns()
                    invoke(cmd, env, out / 'sources', raw / f'{stage}-{group}-{approach}-{i}')
                    if stage == 'compile':
                        record['compile'][group][approach].append((time.perf_counter_ns() - start) / 1e9)
                    write_json(out / 'measurements.json', record)
        grant(args)
        runtime = raw / 'runtime_benchmark.json'
        cmd = [str(out / 'benchmark'), '--benchmark_format=json',
               f'--benchmark_out={runtime}', '--benchmark_out_format=json',
               f"--benchmark_repetitions={m['runtime_repetitions']}",
               f"--benchmark_min_time={m['min_time']}", '--benchmark_report_aggregates_only=false',
               '--benchmark_display_aggregates_only=false']
        if built['runtime_random_interleaving_supported']:
            cmd.append('--benchmark_enable_random_interleaving=true')
        record['runtime_command'] = cmd
        write_json(out / 'measurements.json', record)
        invoke(cmd, env, out / 'sources', raw / 'runtime')
        parse_runtime(json.loads(runtime.read_text()), m['runtime_repetitions'])
        grant(args)
        record['completed'] = True
        write_json(out / 'measurements.json', record)
    report(args)


def escape_xml(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def format_seconds(value: float) -> str:
    return f"{value:.3f} s"


def format_ns(value: float) -> str:
    return f"{value:.2f} ns"


def svg_root(width: int, height: int, body: Iterable[str]) -> str:
    joined = "\n".join(body)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="Helvetica, Arial, sans-serif">\n'
        f"{joined}\n"
        "</svg>\n"
    )


def render_compile_svg(results: dict[str, list[CompileResult]], out_path: Path) -> None:
    width = 1180
    panel_height = 240
    margin_left = 180
    margin_right = 250
    chart_width = width - margin_left - margin_right
    body: list[str] = [
        '<rect width="100%" height="100%" fill="#fffdf8"/>',
        '<text x="24" y="34" font-size="22" font-weight="700" fill="#111827">Compile-time</text>',
    ]

    panels = list(COMPILE_GROUPS)
    for panel_index, (group_key, title, _, _) in enumerate(panels):
        top = 60 + panel_index * panel_height
        chart_top = top + 30
        row_gap = 36
        bar_height = 18
        panel_results = results[group_key]
        max_value = max(r.mean_s + r.stddev_s for r in panel_results)

        body.append(
            f'<text x="24" y="{top}" font-size="16" font-weight="700" fill="#1f2937">{escape_xml(title)}</text>'
        )

        for tick in range(5):
            ratio = tick / 4 if max_value else 0.0
            value = max_value * ratio
            x = margin_left + chart_width * ratio
            body.append(
                f'<line x1="{x:.1f}" y1="{chart_top - 10}" x2="{x:.1f}" y2="{chart_top + row_gap * len(panel_results)}" '
                'stroke="#e5e7eb" stroke-width="1"/>'
            )
            body.append(
                f'<text x="{x:.1f}" y="{chart_top - 16}" font-size="11" text-anchor="middle" fill="#6b7280">{format_seconds(value)}</text>'
            )

        for row, result in enumerate(panel_results):
            y = chart_top + row * row_gap
            bar_width = 0.0 if max_value == 0 else chart_width * (result.mean_s / max_value)
            err = 0.0 if max_value == 0 else chart_width * (result.stddev_s / max_value)
            body.append(
                f'<text x="{margin_left - 12}" y="{y + 13}" font-size="13" text-anchor="end" fill="#111827">'
                f"{escape_xml(APPROACH_LABELS[result.approach])}</text>"
            )
            body.append(
                f'<rect x="{margin_left}" y="{y}" width="{bar_width:.1f}" height="{bar_height}" '
                f'fill="{APPROACH_COLORS[result.approach]}" rx="4"/>'
            )
            err_x0 = margin_left + max(bar_width - err, 0)
            err_x1 = margin_left + min(bar_width + err, chart_width)
            body.append(
                f'<line x1="{err_x0:.1f}" y1="{y + bar_height / 2:.1f}" x2="{err_x1:.1f}" y2="{y + bar_height / 2:.1f}" '
                'stroke="#111827" stroke-width="1.5"/>'
            )
            body.append(
                f'<line x1="{err_x0:.1f}" y1="{y + 4:.1f}" x2="{err_x0:.1f}" y2="{y + bar_height - 4:.1f}" '
                'stroke="#111827" stroke-width="1.5"/>'
            )
            body.append(
                f'<line x1="{err_x1:.1f}" y1="{y + 4:.1f}" x2="{err_x1:.1f}" y2="{y + bar_height - 4:.1f}" '
                'stroke="#111827" stroke-width="1.5"/>'
            )
            body.append(
                f'<text x="{margin_left + chart_width + 8}" y="{y + 13}" font-size="12" fill="#374151">'
                f"{format_seconds(result.mean_s)} ± {format_seconds(result.stddev_s)}</text>"
            )

    total_height = 60 + panel_height * len(panels)
    out_path.write_text(svg_root(width, total_height, body), encoding="utf-8")


def render_runtime_svg(results: list[RuntimeResult], out_path: Path) -> None:
    datasets = sorted({result.dataset for result in results})
    width = 1180
    panel_height = 392
    margin_left = 220
    margin_right = 60
    chart_width = width - margin_left - margin_right
    legend_gap = 34
    display_max_ns = max(result.max_ns for result in results) * 1.05
    body: list[str] = [
        '<rect width="100%" height="100%" fill="#fffdf8"/>',
        '<text x="24" y="34" font-size="22" font-weight="700" fill="#111827">Runtime CPU ns/lookup: median with observed min/max</text>',
    ]

    runtime_map = {
        (result.dataset, result.approach, result.mode): result for result in results
    }
    mode_keys = sorted(MODE_LABELS)
    total_height = 60 + panel_height * len(mode_keys)

    for panel_index, mode in enumerate(mode_keys):
        top = 60 + panel_index * panel_height
        chart_top = top + 44
        row_group = 42
        chart_bottom = chart_top + row_group * len(datasets)
        legend_y = chart_bottom + legend_gap
        body.append(
            f'<text x="24" y="{top}" font-size="16" font-weight="700" fill="#1f2937">{escape_xml(MODE_LABELS[mode])}</text>'
        )

        body.append(
            f'<line x1="{margin_left:.1f}" y1="{chart_top - 12}" x2="{margin_left + chart_width:.1f}" y2="{chart_top - 12}" '
            'stroke="#e5e7eb" stroke-width="1"/>'
        )
        for tick in range(5):
            ratio = tick / 4
            guide = display_max_ns * ratio
            x = margin_left + chart_width * ratio
            body.append(
                f'<line x1="{x:.1f}" y1="{chart_top - 12}" x2="{x:.1f}" y2="{chart_bottom}" '
                'stroke="#cbd5e1" stroke-width="1.5" stroke-dasharray="4 4"/>'
            )
            body.append(
                f'<text x="{x:.1f}" y="{chart_top - 18}" font-size="11" text-anchor="middle" fill="#475569">{guide:.2f} ns/lookup</text>'
            )

        for dataset_index, dataset in enumerate(datasets):
            group_y = chart_top + dataset_index * row_group
            body.append(
                f'<text x="{margin_left - 12}" y="{group_y + 18}" font-size="12" text-anchor="end" fill="#111827">{escape_xml(dataset)}</text>'
            )
            for approach_index, approach in enumerate(APPROACH_ORDER):
                result = runtime_map[(dataset, approach, mode)]
                value = result.cpu_ns
                y = group_y + approach_index * 8
                bar_height = 6
                visible_value = min(value, display_max_ns)
                bar_width = 0.0 if display_max_ns == 0 else chart_width * (visible_value / display_max_ns)
                body.append(
                    f'<rect x="{margin_left}" y="{y}" width="{bar_width:.1f}" height="{bar_height}" '
                    f'fill="{APPROACH_COLORS[approach]}" rx="3"/>'
                )
                lo = margin_left + chart_width * result.min_ns / display_max_ns
                hi = margin_left + chart_width * result.max_ns / display_max_ns
                body.append(f'<line x1="{lo:.1f}" x2="{hi:.1f}" y1="{y + 3}" y2="{y + 3}" stroke="#111827"/>')
                if value > display_max_ns:
                    body.append(
                        f'<text x="{margin_left + chart_width + 8:.1f}" y="{y + 5}" font-size="11" fill="#374151">{format_ns(value)}</text>'
                    )
        for index, approach in enumerate(APPROACH_ORDER):
            lx = 24 + index * 170
            ly = legend_y
            body.append(
                f'<rect x="{lx}" y="{ly - 10}" width="18" height="10" fill="{APPROACH_COLORS[approach]}" rx="2"/>'
            )
            body.append(
                f'<text x="{lx + 26}" y="{ly - 1}" font-size="12" fill="#374151">{escape_xml(APPROACH_LABELS[approach])}</text>'
            )

    out_path.write_text(svg_root(width, total_height, body), encoding="utf-8")


def write_summary(out_path, compile_results, runtime_results):
    lines = ['# Three-strategy Benchmark Report (format 2)', '',
             '## Methodology', '',
             'Runtime CPU times are median nanoseconds per lookup, normalized from Google Benchmark '
             'batch times by 30,600 lookups per iteration. Every full batch has uniform key coverage; '
             'mixed batches have exactly 50% hits. All 105 combinations and raw repetition counters '
             'are checked. Min/max describe observed variation, not confidence intervals.', '',
             'Whole compiler-process wall cost includes process startup, common headers, handlers, '
             'frontend analysis and (for object groups) optimization/code generation. The separate '
             '100-key compile fixture is not the runtime corpus; these are not isolated planner costs. '
             'Compiler warmups are untimed. OS/filesystem caches are not flushed. '
             'Python process/log setup overhead is included in compile wall times.', '',
             'See manifest.json for compiler, flags, source/environment hashes and settings; '
             'measurements.json for grant, slot, shared lock, repetitions, warmups and raw compile '
             'durations; raw/runtime_benchmark.json for Google context, batch times and counters. '
             'These host-specific warm-cache results are not universal speed or worst-case bounds. '
             'Legacy three-mode runtime distributions and former compile drivers are incomparable.', '',
             '## Whole compile cost', '']
    for group, title, _, _ in COMPILE_GROUPS:
        lines += [f'### {title}', '', '| Approach | Median [min, max] | Mean ± sample stddev | Runs |',
                  '| --- | ---: | ---: | ---: |']
        for r in compile_results[group]:
            lines.append(f'| {r.approach} | {r.median_s:.3f} [{r.min_s:.3f}, {r.max_s:.3f}] s | '
                         f'{r.mean_s:.3f} ± {r.stddev_s:.3f} s | {len(r.samples_s)} |')
        lines.append('')
    lines += ['![Whole compile cost: mean and sample stddev](compile_time.svg)', '', '## Runtime', '',
              '| Dataset | Mode | Approach | CPU ns/lookup median [min, max] | Repetitions |',
              '| --- | --- | --- | ---: | ---: |']
    for r in sorted(runtime_results, key=lambda r: (r.dataset, r.mode, APPROACH_ORDER.index(r.approach))):
        lines.append(f'| {r.dataset} | {MODE_LABELS[r.mode]} | {r.approach} | '
                     f'{r.cpu_ns:.3f} [{r.min_ns:.3f}, {r.max_ns:.3f}] | {len(r.samples_ns)} |')
    lines += ['', '![All five modes: CPU median and observed min/max](runtime_benchmark.svg)', '']
    out_path.write_text('\n'.join(lines))


def render_png(compile_results, runtime_results, out):
    # Optional convenience; never install dependencies to produce reports.
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('matplotlib unavailable; retained standard-library SVG plots only.')
        return
    fig, axes = plt.subplots(5, 1, figsize=(12, 20), constrained_layout=True)
    runtime_map = {(r.dataset, r.approach, r.mode): r for r in runtime_results}
    for mode, ax in enumerate(axes):
        for i, a in enumerate(APPROACH_ORDER):
            vals = [runtime_map[(d, a, mode)] for d in DATASETS]
            y = [j + (i - 1) * .22 for j in range(len(DATASETS))]
            ax.barh(y, [r.cpu_ns for r in vals], height=.2, color=APPROACH_COLORS[a], label=a,
                    xerr=[[r.cpu_ns - r.min_ns for r in vals], [r.max_ns - r.cpu_ns for r in vals]])
        ax.set_yticks(range(len(DATASETS)), DATASETS)
        ax.set_title(MODE_LABELS[mode])
        ax.set_xlabel('CPU ns/lookup: median, observed min/max')
        ax.legend()
    fig.savefig(out / 'runtime_benchmark.png', dpi=150)
    plt.close(fig)
    fig, axes = plt.subplots(3, 1, figsize=(10, 10), constrained_layout=True)
    for ax, (group, title, _, _) in zip(axes, COMPILE_GROUPS):
        vals = compile_results[group]
        ax.barh(APPROACH_ORDER, [r.mean_s for r in vals], xerr=[r.stddev_s for r in vals],
                color=[APPROACH_COLORS[a] for a in APPROACH_ORDER])
        ax.set_title(title)
        ax.set_xlabel('Whole compiler-process seconds: mean, sample stddev')
    fig.savefig(out / 'compile_time.png', dpi=150)
    plt.close(fig)


def report(args):
    out = outside(args.out_dir)
    m = json.loads((out / 'manifest.json').read_text())
    record = json.loads((out / 'measurements.json').read_text())
    if not record.get('completed') or record.get('manifest_sha256') != sha(out / 'manifest.json'):
        raise ValueError('measurements incomplete or manifest changed; no report produced')
    repetitions = integer(m.get('runtime_repetitions'), 'runtime_repetitions', 1)
    runtime_results = parse_runtime(json.loads((out / 'raw/runtime_benchmark.json').read_text()), repetitions)
    compile_results = {}
    if set(record.get('compile', {})) != {g[0] for g in COMPILE_GROUPS}:
        raise ValueError('missing/unexpected compile group')
    for group, _, _, _ in COMPILE_GROUPS:
        if set(record['compile'][group]) != set(APPROACH_ORDER):
            raise ValueError(f'missing/unexpected compile approach: {group}')
        vals = []
        for a in APPROACH_ORDER:
            values = [number(v, 'compile seconds') for v in record['compile'][group][a]]
            if len(values) != m['compile_runs'] or not values or min(values) <= 0:
                raise ValueError(f'incomplete/nonpositive compile samples: {group}/{a}')
            vals.append(CompileResult(a, statistics.mean(values), statistics.stdev(values) if len(values) > 1 else 0,
                                      statistics.median(values), min(values), max(values), values))
        compile_results[group] = vals
    write_json(out / 'compile_summary.json', {g: [asdict(r) for r in vals] for g, vals in compile_results.items()})
    write_json(out / 'runtime_summary.json', [dict(asdict(r), mode_label=MODE_LABELS[r.mode],
                                                time_unit='ns/lookup') for r in runtime_results])
    render_compile_svg(compile_results, out / 'compile_time.svg')
    render_runtime_svg(runtime_results, out / 'runtime_benchmark.svg')
    write_summary(out / 'summary.md', compile_results, runtime_results)
    with (out / 'summary.md').open('a') as summary:
        summary.write(f"\nCase ordering: {record.get('runtime_case_order', 'not recorded')}. "
                      f"Compile ordering seed: {record.get('compile_order_seed', 'not recorded')}.\n")
    if args.png:
        render_png(compile_results, runtime_results, out)
    print(f'Report: {out / "summary.md"}; 105 complete runtime combinations.')


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage', choices=('prepare', 'build', 'measure', 'report'))
    p.add_argument('--out-dir', '--output', required=True, type=Path,
                   help='fresh external versioned output path; repo outputs are forbidden')
    p.add_argument('--env-json', type=Path, help='flat environment or {"cachedEnv": {...}}; prepare only')
    p.add_argument('--cxx', help='compiler command; prepare only')
    p.add_argument('--extra-flag', action='append', default=[], help='additional compiler flag; prepare only')
    p.add_argument('--benchmark-libs', help='link flags; default BENCH_LIBS or -lbenchmark; prepare only')
    p.add_argument('--runtime-repetitions', '--repetitions', type=int, default=3, help='prepare only')
    p.add_argument('--min-time', default='0.1s', help='Google minimum time per case/repetition; prepare only')
    p.add_argument('--compile-runs', type=int, default=10, help='prepare only')
    p.add_argument('--compile-warmups', type=int, default=1, help='prepare only')
    p.add_argument('--seed', type=int, default=20261013, help='recorded compile ordering seed; prepare only')
    p.add_argument('--grant-file', type=Path, help='parent-issued JSON {"approved": true, "slot": "..."}')
    p.add_argument('--slot', help='must match the parent grant')
    p.add_argument('--lock-file', type=Path, default=LOCK_FILE, help='must be the one shared measurement.lock')
    p.add_argument('--png', action='store_true', help='also render PNG if matplotlib is already installed')
    return p


def main():
    args = parser().parse_args()
    if args.runtime_repetitions < 1 or args.compile_runs < 1 or args.compile_warmups < 0:
        raise ValueError('repetitions/runs must be positive and warmups nonnegative')
    if (not re.fullmatch(r'(?:\d+(?:\.\d*)?|\.\d+)s', args.min_time)
            or not math.isfinite(float(args.min_time[:-1])) or float(args.min_time[:-1]) <= 0):
        raise ValueError('--min-time must be a positive duration in seconds, e.g. 0.1s')
    globals()[args.stage](args)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f'error: {error}', file=sys.stderr)
        sys.exit(1)
