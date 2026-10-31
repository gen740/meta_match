"""Standard-library-only fake-JSON and scheduling checks; never compile or time."""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('bench_report_under_test', ROOT / 'scripts/bench_report.py')
br = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = br
spec.loader.exec_module(br)


def payload(repetitions=3, unit='ns', aggregates=True, decorated=False):
    rows = []
    for d in br.DATASETS:
        for a in br.APPROACH_ORDER:
            for mode in br.MODE_LABELS:
                base = f'bench_{d}_{a}/{mode}' + ('/min_time:0.100/repeats:3' if decorated else '')
                samples = [float(i + 2) for i in range(repetitions)]
                fraction = 1 if mode == 0 else .5 if mode == 1 else 0
                for i, value in enumerate(samples):
                    rows.append({'name': base, 'run_name': base, 'run_type': 'iteration',
                                 'repetition_index': i, 'repetitions': repetitions,
                                 'iterations': 7 + i, 'cpu_time': value * br.LOOKUPS / br.UNITS[unit],
                                 'real_time': (value + 1) * br.LOOKUPS / br.UNITS[unit], 'time_unit': unit,
                                 'lookups_per_iteration': br.LOOKUPS, 'calls_total': (7 + i) * br.LOOKUPS,
                                 'hits_total': (7 + i) * br.LOOKUPS * fraction,
                                 'hit_fraction': fraction, 'label': br.MODE_LABELS[mode]})
                if aggregates and repetitions > 1:
                    stats = {'mean': statistics.mean(samples), 'median': statistics.median(samples),
                             'stddev': statistics.stdev(samples), 'cv': statistics.stdev(samples) / statistics.mean(samples),
                             'min': min(samples), 'max': max(samples)}
                    for agg, value in stats.items():
                        rows.append({'name': base + '_' + agg, 'run_name': base, 'run_type': 'aggregate',
                                     'aggregate_name': agg, 'aggregate_unit': 'percentage' if agg == 'cv' else 'time',
                                     'cpu_time': value if agg == 'cv' else value * br.LOOKUPS / br.UNITS[unit],
                                     'real_time': value if agg == 'cv' else value * br.LOOKUPS / br.UNITS[unit],
                                     'time_unit': unit, 'repetitions': repetitions,
                                     # Deliberately statistical counters in stddev/CV aggregates.
                                     'lookups_per_iteration': 0 if agg in ('stddev', 'cv') else br.LOOKUPS})
    return {'context': {'fake': True}, 'benchmarks': rows}


class RuntimeParsing(unittest.TestCase):
    def test_exact_core_mode_labels(self):
        self.assertEqual(br.MODE_LABELS, {
            0: 'hits_only_balanced_shuffled',
            1: 'exact_50_percent_hits_shuffled',
            2: 'absent_first_byte_misses',
            3: 'last_byte_mutated_nonkeys',
            4: 'unsupported_length_misses',
        })

    def test_all_five_modes_and_105_combinations(self):
        result = br.parse_runtime(payload())
        self.assertEqual(len(result), 105)
        self.assertEqual({r.mode for r in result}, set(range(5)))
        self.assertEqual({r.dataset for r in result}, set(br.DATASETS))
        for r in result:
            self.assertEqual((r.cpu_ns, r.min_ns, r.max_ns, r.samples_ns), (3, 2, 4, [2, 3, 4]))

    def test_all_time_units_and_batch_normalization(self):
        for unit in br.UNITS:
            with self.subTest(unit=unit):
                result = br.parse_runtime(payload(unit=unit))
                self.assertAlmostEqual(result[0].cpu_ns, 3)
                self.assertAlmostEqual(result[0].min_ns, 2)
                self.assertAlmostEqual(result[0].max_ns, 4)

    def test_decorated_names_and_unordered_repetitions(self):
        p = payload(decorated=True)
        p['benchmarks'].reverse()
        self.assertEqual(len(br.parse_runtime(p)), 105)

    def test_aggregate_units_can_differ_from_raw(self):
        p = payload()
        for row in p['benchmarks']:
            if row['run_type'] == 'aggregate' and row['aggregate_name'] != 'cv':
                row['cpu_time'] /= 1e3
                row['real_time'] /= 1e3
                row['time_unit'] = 'us'
        self.assertEqual(br.parse_runtime(p)[0].cpu_ns, 3)

    def test_raw_only_and_configurable_repetitions(self):
        for reps in (1, 2, 3, 5):
            with self.subTest(repetitions=reps):
                result = br.parse_runtime(payload(repetitions=reps, aggregates=False), reps)
                self.assertEqual(len(result[0].samples_ns), reps)
                self.assertEqual(result[0].cpu_ns, statistics.median(range(2, reps + 2)))

    def test_errors_and_invalid_raw_fields(self):
        cases = [('error_occurred', True), ('error_message', 'counter oracle failed'),
                 ('time_unit', 'ticks'), ('lookups_per_iteration', 0), ('lookups_per_iteration', 1024),
                 ('lookups_per_iteration', 30600.5), ('calls_total', 1), ('hits_total', 1),
                 ('hit_fraction', .9), ('iterations', 0), ('iterations', 1.5),
                 ('cpu_time', -1), ('cpu_time', 0), ('cpu_time', float('nan')),
                 ('real_time', float('inf')), ('real_time', 0), ('cpu_time', True),
                 ('cpu_time', '123'), ('repetitions', 1), ('repetition_index', 3),
                 ('label', 'hit_miss_randomized'), ('run_type', 'unknown')]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                p = payload()
                p['benchmarks'][0][field] = value
                with self.assertRaises(ValueError):
                    br.parse_runtime(p)

    def test_missing_required_fields(self):
        for field in ('cpu_time', 'real_time', 'iterations', 'repetition_index',
                      'lookups_per_iteration', 'calls_total', 'hits_total', 'hit_fraction', 'time_unit'):
            with self.subTest(field=field):
                p = payload()
                del p['benchmarks'][0][field]
                with self.assertRaises(ValueError):
                    br.parse_runtime(p)

    def test_exact_half_and_zero_hit_counters(self):
        for mode in range(5):
            for field, bad in [('hits_total', 13), ('hit_fraction', .33)]:
                with self.subTest(mode=mode, field=field):
                    p = payload()
                    row = next(r for r in p['benchmarks'] if r['run_type'] == 'iteration' and r['name'].endswith('/' + str(mode)))
                    row[field] = bad
                    with self.assertRaises(ValueError):
                        br.parse_runtime(p)

    def test_missing_case_or_repetition(self):
        for whole_case in (False, True):
            p = payload()
            name = p['benchmarks'][0]['name']
            if whole_case:
                p['benchmarks'] = [r for r in p['benchmarks'] if r['run_name'] != name]
            else:
                p['benchmarks'].pop(0)
            with self.assertRaisesRegex(ValueError, 'incomplete 105-combination'):
                br.parse_runtime(p)

    def test_aggregates_cannot_replace_repetitions(self):
        p = payload()
        p['benchmarks'] = [r for r in p['benchmarks'] if r['run_type'] == 'aggregate']
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            br.parse_runtime(p)

    def test_no_silently_skipped_names(self):
        for name in ('bench_http_methods_10_meta_match/5', 'bench_new_dataset_glaze/0',
                     'unrelated/0', 'bench_http_methods_10_fourth_strategy/0'):
            with self.subTest(name=name):
                p = payload()
                extra = copy.deepcopy(p['benchmarks'][0])
                extra['name'] = extra['run_name'] = name
                p['benchmarks'].append(extra)
                with self.assertRaises(ValueError):
                    br.parse_runtime(p)

    def test_duplicate_raw_and_aggregate(self):
        for index in (0, 3):
            p = payload()
            p['benchmarks'].append(copy.deepcopy(p['benchmarks'][index]))
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                br.parse_runtime(p)

    def test_bad_aggregate_values_or_names(self):
        for agg in ('mean', 'median', 'stddev', 'min', 'max'):
            with self.subTest(aggregate=agg):
                p = payload()
                row = next(r for r in p['benchmarks'] if r.get('aggregate_name') == agg)
                row['cpu_time'] += br.LOOKUPS
                with self.assertRaisesRegex(ValueError, 'disagrees'):
                    br.parse_runtime(p)
        p = payload()
        p['benchmarks'][3]['aggregate_name'] = 'unknown'
        with self.assertRaises(ValueError):
            br.parse_runtime(p)

    def test_invalid_aggregate_counter_and_error(self):
        for field, value in [('lookups_per_iteration', 1), ('error_occurred', True),
                             ('cpu_time', float('nan')), ('aggregate_unit', 'percentage')]:
            p = payload()
            p['benchmarks'][3][field] = value
            with self.assertRaises(ValueError):
                br.parse_runtime(p)

    def test_invalid_payload_or_repetition_count(self):
        for p in ({}, {'benchmarks': []}, {'benchmarks': {}}):
            with self.assertRaises(ValueError):
                br.parse_runtime(p)
        with self.assertRaises(ValueError):
            br.parse_runtime(payload(), 0)


class OfflineAndScheduling(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='meta-match-report-test-')
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)

    def test_environment_flat_and_cached(self):
        for p in ({'NIX_CFLAGS_COMPILE': '-I/fake'}, {'cachedEnv': {'NIX_CFLAGS_COMPILE': '-I/fake'}}):
            path = self.out / 'env.json'
            br.write_json(path, p)
            self.assertEqual(br.environment(path)['NIX_CFLAGS_COMPILE'], '-I/fake')
        br.write_json(path, {'cachedEnv': {'bad': 17}})
        with self.assertRaises(ValueError):
            br.environment(path)

    def test_repo_and_legacy_outputs_forbidden(self):
        for path in (ROOT, ROOT / 'artifacts/bench_report', ROOT / 'artifacts/bench_report-v2'):
            with self.assertRaisesRegex(ValueError, 'outside'):
                br.outside(path)
        self.assertEqual(br.outside(self.out), self.out.absolute())

    def test_symlink_back_into_repo_forbidden(self):
        link = self.out / 'link'
        link.symlink_to(ROOT, target_is_directory=True)
        with self.assertRaises(ValueError):
            br.outside(link / 'artifacts/bench_report')

    def test_grant_required_and_slot_matched(self):
        args = argparse.Namespace(grant_file=None, slot=None)
        with self.assertRaises(ValueError):
            br.grant(args)
        args.grant_file = self.out / 'grant.json'
        args.slot = 'parent-slot'
        for p in ({'approved': False, 'slot': args.slot}, {'approved': True, 'slot': 'other'}):
            br.write_json(args.grant_file, p)
            with self.assertRaises(ValueError):
                br.grant(args)
        br.write_json(args.grant_file, {'approved': True, 'slot': args.slot})
        self.assertTrue(br.grant(args)['approved'])

    def test_measure_without_grant_cannot_invoke_or_start_timer(self):
        args = argparse.Namespace(out_dir=self.out, grant_file=None, slot=None)
        with patch.object(br, 'invoke') as invoke, patch.object(br.time, 'perf_counter_ns') as timer:
            with self.assertRaises(ValueError):
                br.measure(args)
            invoke.assert_not_called()
            timer.assert_not_called()

    def test_wrong_lock_cannot_invoke(self):
        args = argparse.Namespace(out_dir=self.out, grant_file=self.out / 'grant.json', slot='parent',
                                  lock_file=self.out / 'private.lock')
        br.write_json(args.grant_file, {'approved': True, 'slot': 'parent'})
        with patch.object(br, 'invoke') as invoke, patch.object(br.time, 'perf_counter_ns') as timer:
            with self.assertRaisesRegex(ValueError, 'shared lock'):
                br.measure(args)
            invoke.assert_not_called()
            timer.assert_not_called()

    def fake_completed(self):
        br.write_json(self.out / 'manifest.json', {'runtime_repetitions': 3, 'compile_runs': 3})
        br.write_json(self.out / 'measurements.json', {
            'completed': True, 'manifest_sha256': br.sha(self.out / 'manifest.json'),
            'compile': {g[0]: {a: [1, 2, 3] for a in br.APPROACH_ORDER} for g in br.COMPILE_GROUPS}})
        (self.out / 'raw').mkdir()
        br.write_json(self.out / 'raw/runtime_benchmark.json', payload())
        return argparse.Namespace(out_dir=self.out, png=False)

    def test_offline_report_complete_tables_and_five_panel_graph(self):
        args = self.fake_completed()
        with patch.object(br, 'invoke') as invoke, patch.object(br.time, 'perf_counter_ns') as timer:
            br.report(args)
            invoke.assert_not_called()
            timer.assert_not_called()
        summary = (self.out / 'summary.md').read_text()
        self.assertEqual(sum(line.startswith('| ') and line.split('|')[1].strip() in br.DATASETS
                             for line in summary.splitlines()), 105)
        for label in br.MODE_LABELS.values():
            self.assertIn(label, summary)
        self.assertEqual(len(json.loads((self.out / 'runtime_summary.json').read_text())), 105)
        svg = ET.parse(self.out / 'runtime_benchmark.svg')
        text = ' '.join(t.text or '' for t in svg.iter() if t.tag.endswith('text'))
        for label in br.MODE_LABELS.values():
            self.assertIn(label, text)
        ET.parse(self.out / 'compile_time.svg')
        self.assertIn('ns/lookup', summary)
        self.assertIn('30,600', summary)

    def test_offline_incomplete_refuses_conclusions(self):
        args = self.fake_completed()
        path = self.out / 'measurements.json'
        p = json.loads(path.read_text())
        p['completed'] = False
        br.write_json(path, p)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            br.report(args)
        self.assertFalse((self.out / 'summary.md').exists())

    def test_missing_compile_group_or_run_refused(self):
        args = self.fake_completed()
        path = self.out / 'measurements.json'
        p = json.loads(path.read_text())
        p['compile']['syntax']['meta_match'].pop()
        br.write_json(path, p)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            br.report(args)
        del p['compile']['syntax']
        br.write_json(path, p)
        with self.assertRaisesRegex(ValueError, 'compile group'):
            br.report(args)

    def test_compile_groups_separate_and_shared_fixture(self):
        m = {'compiler': ['/fake/cxx'], 'flags': ['-std=c++23', '-I.']}
        commands = [br.compile_command(m, self.out, g[0], 'meta_match', self.out / 'test.o')
                    for g in br.COMPILE_GROUPS]
        self.assertIn('-fsyntax-only', commands[0])
        self.assertNotIn('-o', commands[0])
        self.assertIn('-O1', commands[1])
        self.assertIn('-O3', commands[2])
        self.assertIn('ct_keys.hh', br.SNAPSHOT_FILES)
        for c in commands:
            self.assertIn('_ct_meta.cc', c)

    def mock_prepare(self, target):
        source_root = self.out / 'fake-repo'
        source_root.mkdir(exist_ok=True)
        for name in br.SNAPSHOT_FILES:
            (source_root / name).write_text(' '.join('"' + label + '"' for label in br.MODE_LABELS.values()))
        args = br.parser().parse_args(['prepare', '--out-dir', str(target)])
        with patch.object(br, 'ROOT', source_root), patch.object(br.shutil, 'which', return_value='/fake/absolute/cxx'), \
             patch.object(br.subprocess, 'run', return_value=argparse.Namespace(stdout='Fake compiler version')) as run:
            br.prepare(args)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0], ['/fake/absolute/cxx', '--version'])
        return args

    def test_prepare_all_outputs_and_temp_environment_external(self):
        target = self.out / 'prepared'
        self.mock_prepare(target)
        env = json.loads((target / 'environment.json').read_text())
        for name in ('TMPDIR', 'TMP', 'TEMP', 'NIX_BUILD_TOP'):
            self.assertEqual(env[name], str(target / 'tmp'))
            self.assertTrue(Path(env[name]).is_dir())
        m, _ = br.load_manifest(target)
        self.assertEqual(m['compiler'], ['/fake/absolute/cxx'])
        self.assertEqual(set(m['source_hashes']), set(br.SNAPSHOT_FILES))
        self.assertEqual(m['compile_order_seed'], 20261013)
        self.assertIn('environment_sha256', m)
        # Full private environment is not embedded in the publishable manifest.
        self.assertNotIn('environment', m)
        (target / 'sources/ct_keys.hh').write_text('changed fixture')
        with self.assertRaisesRegex(ValueError, 'snapshot changed'):
            br.load_manifest(target)

    def test_build_optional_flag_probe_and_no_root_outputs(self):
        for supported in (True, False):
            with self.subTest(supported=supported):
                target = self.out / ('build-' + str(supported))
                args = self.mock_prepare(target)
                calls = []
                def fake_invoke(cmd, env, cwd, log):
                    calls.append(cmd)
                    self.assertEqual(cwd, target / 'sources')
                    self.assertTrue(log.is_relative_to(target))
                    stdout = ''
                    if '--benchmark_list_tests=true' in cmd:
                        stdout = '\n'.join(f'bench_{d}_{a}/{m}' for d, a, m in sorted(br.EXPECTED))
                    elif '--help' in cmd and supported:
                        stdout = '--benchmark_enable_random_interleaving={true|false}'
                    if '-o' in cmd:
                        output = Path(cmd[cmd.index('-o') + 1])
                        self.assertTrue(output.is_relative_to(target))
                        output.write_bytes(b'fake-build-output')
                    log.with_suffix('.stdout').write_text(stdout)
                    log.with_suffix('.stderr').write_text('')
                with patch.object(br, 'invoke', side_effect=fake_invoke), patch.object(br.time, 'perf_counter_ns') as timer:
                    br.build(args)
                    timer.assert_not_called()
                result = json.loads((target / 'build.json').read_text())
                self.assertEqual(result['runtime_random_interleaving_supported'], supported)
                self.assertEqual(result['registry_count'], 105)
                self.assertTrue(any('--help' in cmd for cmd in calls))
                self.assertFalse(any(any(arg.startswith('--benchmark_min_time') for arg in cmd) for cmd in calls))

    def test_measure_schedule_with_only_mock_processes_clocks_and_lock(self):
        # Exercise scheduling without any real grant, shared lock, subprocess or clock.
        target = self.out / 'simulated-measure'
        self.mock_prepare(target)
        (target / 'benchmark').write_bytes(b'fake-binary')
        br.write_json(target / 'build.json', {
            'manifest_sha256': br.sha(target / 'manifest.json'),
            'benchmark_sha256': br.sha(target / 'benchmark'),
            'runtime_random_interleaving_supported': True})
        args = br.parser().parse_args(['measure', '--out-dir', str(target)])
        fake_lock = self.out / 'simulated.lock'
        args.lock_file = fake_lock
        clock_values = iter(range(0, 1000000000000, 1000000000))
        calls = []
        def fake_invoke(cmd, env, cwd, log):
            calls.append(cmd)
            if cmd[0] == str(target / 'benchmark'):
                br.write_json(target / 'raw/runtime_benchmark.json', payload())
        with patch.object(br, 'LOCK_FILE', fake_lock), patch.object(br.fcntl, 'flock') as flock, \
             patch.object(br, 'grant', return_value={'approved': True, 'slot': 'mock-only'}), \
             patch.object(br, 'invoke', side_effect=fake_invoke), \
             patch.object(br.time, 'perf_counter_ns', side_effect=lambda: next(clock_values)) as timer, \
             patch.object(br, 'report') as report:
            br.measure(args)
            self.assertEqual(flock.call_count, 1)
            self.assertEqual(timer.call_count, 10 * 9 * 2)
            report.assert_called_once()
        record = json.loads((target / 'measurements.json').read_text())
        self.assertTrue(record['completed'])
        self.assertEqual(record['compile_order_seed'], 20261013)
        self.assertEqual(len(record['warmup_order']), 9)
        self.assertEqual(len(record['compile_order']), 90)
        canonical = [(g[0], a) for g in br.COMPILE_GROUPS for a in br.APPROACH_ORDER]
        orders = []
        for rep in range(10):
            order = [(e['group'], e['approach']) for e in record['compile_order'] if e['repetition'] == rep]
            self.assertEqual(set(order), set(canonical))
            orders.append(order)
        self.assertGreater(len({tuple(order) for order in orders}), 1)
        self.assertNotEqual(orders[0], canonical)
        self.assertIn('--benchmark_enable_random_interleaving=true', calls[-1])
        self.assertIn('random interleaving enabled', record['runtime_case_order'])
        self.assertIn('library-selected', record['runtime_case_order'])

    def test_cli_defaults(self):
        args = br.parser().parse_args(['prepare', '--out-dir', str(self.out)])
        self.assertEqual((args.runtime_repetitions, args.min_time, args.compile_runs, args.compile_warmups),
                         (3, '0.1s', 10, 1))
        self.assertEqual(args.lock_file, Path('/tmp/meta-match-recovery/measurement.lock'))


if __name__ == '__main__':
    unittest.main()
