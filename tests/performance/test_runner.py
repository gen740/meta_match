"""Run with: python3 -B tests/performance/test_runner.py"""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("compare", ROOT / "scripts/compare_optimization.py")
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


class RunnerTests(unittest.TestCase):
    def test_all_corpus_keys_exact(self):
        corpora = compare.extract_corpora((ROOT / "benchmark.cc").read_text())
        self.assertEqual(set(corpora), set(compare.CORPORA))
        self.assertEqual([len(corpora[k]) for k in compare.CORPORA], [10, 10, 10, 10, 10, 50, 255])
        self.assertEqual(corpora["HTTP_METHODS_10"][0], "GET")
        self.assertEqual(corpora["HASH_PREFIX_4byte_255"][-1], "97AA")

    def test_reject_incomplete_corpus(self):
        text = (ROOT / "benchmark.cc").read_text().replace('X(9, "PRI")', 'X(19, "PRI")')
        with self.assertRaises(ValueError):
            compare.extract_corpora(text)

    def test_distinct_callable_reuse(self):
        source = compare.compile_source(["a", "b"], 4)
        self.assertEqual(source.count('extern "C"'), 4)
        for tag in range(4):
            self.assertIn(f"make_handlers<{tag}>(counts)", source)
        self.assertIn("++counts[KeyIndex]", source)
        self.assertNotIn("volatile", source)

    def test_macho_section_sizes(self):
        with tempfile.TemporaryDirectory() as folder:
            # Minimal 64-bit Mach-O object with one executable section.
            header = struct.pack("<8I", 0xfeedfacf, 0x100000c, 0, 1, 1, 152, 0, 0)
            segment = struct.pack("<II16sQQQQIIII", 0x19, 152, b"__TEXT", 0, 16, 0, 16, 7, 5, 1, 0)
            section = struct.pack("<16s16sQQIIIIIIII", b"__text", b"__TEXT", 0, 16, 184, 2, 0, 0, 0x80000400, 0, 0, 0)
            path = Path(folder) / "test.o"
            path.write_bytes(header + segment + section + b"\0" * 16)
            sizes = compare.object_sections(path)
            self.assertEqual(sizes["text_bytes"], 16)
            self.assertEqual(sizes["sections"][0]["name"], "__TEXT,__text")

    def test_missing_loop_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.s"
            path.write_text("# META_MATCH_TIMED_BEGIN\n# META_MATCH_TIMED_END\n")
            with self.assertRaises(ValueError):
                compare.assembly_check(path)

    def test_grant_requires_approval_and_slot(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "grant.json"
            args = type("Args", (), {"grant_file": path, "slot": "parent-exclusive"})()
            for value in ({}, {"approved": False, "slot": args.slot}, {"approved": True, "slot": "other"}):
                path.write_text(json.dumps(value))
                with self.assertRaises(ValueError):
                    compare.grant(args)
            value = {"approved": True, "slot": args.slot}
            path.write_text(json.dumps(value))
            self.assertEqual(compare.grant(args), value)


class MeasurementTests(unittest.TestCase):
    """Pinned fake artifacts/commands; no compilers or real timing measurements."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)
        self.args = compare.parser().parse_args([
            "measure", "--output", str(self.out), "--runtime-only",
            "--grant-file", str(self.out / "grant.json"), "--slot", "test-exclusive",
            "--lock-file", str(self.out / "exclusive.lock"), "--grant-timeout", "0",
            "--seed", "41", "--repetitions", "2", "--inputs", "10", "--passes", "2",
        ])
        self.args.grant_file.write_text(json.dumps({"approved": True, "slot": self.args.slot}))
        self.name = compare.CORPORA[0]
        header = self.out / "integrated.hh"
        header.write_text("fake integrated header\n")
        source = self.out / "sources" / f"{self.name}.runtime.cc"
        source.parent.mkdir()
        source.write_text("fake identical source\n")
        for version in ("old", "new"):
            folder = self.out / version / self.name
            folder.mkdir(parents=True)
            (folder.parent / "meta_match.hh").write_text(
                header.read_text() if version == "new" else "fake old header\n")
            (folder / "runtime").write_text(f"fake verified {version} binary\n")
            compare.save(folder / "checks.json", {
                "runtime_sha256": compare.sha(folder / "runtime"),
                "reuse1": {"text_bytes": 16, "assembly_bytes": 32},
                "reuse4": {"text_bytes": 64, "assembly_bytes": 128},
            })
        compare.save(self.out / "manifest.json", {
            "integrated_source": str(header),
            "header_hashes": {v: compare.sha(self.out / v / "meta_match.hh") for v in ("old", "new")},
            "source_hashes": {source.name: compare.sha(source)},
            "runner_sha256": compare.sha(compare.__file__),
            "template_sha256": compare.sha(compare.ROOT / "tests/performance/runtime.cc.in"),
            "corpora": {self.name: ["fake-key"]}, "compiler": ["fake-compiler"],
            "environment": {}, "flags": [], "baseline": "fake baseline",
            "compiler_version": "fake compiler", "platform": "fake platform", "machine": "fake machine",
        })
        compare.save(self.out / "build.json", {
            "untimed": True, "manifest_sha256": compare.sha(self.out / "manifest.json"),
        })
        self.mismatch = False

    def fake_invoke(self, cmd, env, log, timed=False):
        # Every fake command must run under the actual exclusive lock.
        with self.args.lock_file.open("a+") as other:
            with self.assertRaises(BlockingIOError):
                compare.fcntl.flock(other, compare.fcntl.LOCK_EX | compare.fcntl.LOCK_NB)
        if cmd[0] == "fake-compiler":
            self.assertFalse(self.args.runtime_only, "runtime-only invoked a compiler")
            return {"command": cmd, **({"wall_ns": 1000000000, "max_rss_bytes": 2**20,
                                      "user_s": 0.5, "system_s": 0.1} if timed else {})}
        self.assertFalse(timed, "runtime uses native clocks, not invoke timing")
        self.assertEqual(cmd[-1], "1", "native oracle/warmup/timing path must be retained")
        version = Path(cmd[0]).parent.parent.name
        compare.save(Path(log).with_suffix(".stdout"), {
            "ns": 100 if version == "old" else 80,
            "counts": [21 if self.mismatch and version == "new" else 20],
            "misses": 0, "digest": "same digest", "input_hash": f"seed-{cmd[4]}",
            "inputs": int(cmd[3]), "passes": int(cmd[2]), "calls": int(cmd[3]) * int(cmd[2]),
        })
        return {"command": cmd}

    def run_measure(self):
        with mock.patch.object(compare, "invoke", side_effect=self.fake_invoke) as invoke, \
             mock.patch.object(compare, "grant", wraps=compare.grant) as grant, \
             mock.patch.object(compare.time, "monotonic", return_value=0), \
             mock.patch.object(compare.time, "perf_counter_ns", side_effect=AssertionError("no real timers")), \
             redirect_stdout(io.StringIO()):
            compare.measure(self.args)
        return invoke, grant

    def test_runtime_only_skips_all_compilers_and_reports_not_collected(self):
        with mock.patch.object(compare, "command", side_effect=AssertionError("no compiler commands")):
            invoke, grant = self.run_measure()
        r = json.loads((self.out / "results.json").read_text())
        self.assertTrue(r["completed"])
        self.assertTrue(r["runtime_only"])
        self.assertEqual(r["compile"], [])
        self.assertEqual(r["compile_repetitions"], 0)
        self.assertIn("compile not collected", r["cache_policy"])
        self.assertEqual(invoke.call_count, 2 * len(compare.MODES) * 2)
        self.assertEqual(grant.call_count, invoke.call_count + 2)
        self.assertEqual([x["order"] for x in r["runtime"]], list(range(invoke.call_count)))
        for repetition in range(2):
            for mode in compare.MODES:
                pair = [x for x in r["runtime"] if x["mode"] == mode and x["repetition"] == repetition]
                self.assertEqual({x["version"] for x in pair}, {"old", "new"})
                self.assertEqual({x["input_seed"] for x in pair}, {41 + repetition})
                self.assertEqual({x["input_hash"] for x in pair}, {f"seed-{41 + repetition}"})
        report = (self.out / "comparison.md").read_text()
        self.assertIn("Not collected (--runtime-only)", report)
        self.assertNotIn("old seconds median", report)
        self.assertIn("## Runtime", report)
        self.assertIn("## Assembly and text sizes", report)
        # Standalone report must read the saved mode, not the CLI flag.
        self.args.runtime_only = False
        with redirect_stdout(io.StringIO()):
            compare.report(self.args)
        self.assertEqual((self.out / "comparison.md").read_text(), report)

    def test_default_full_mode_keeps_warmups_and_compile_statistics(self):
        self.assertFalse(compare.parser().parse_args(["measure", "--output", str(self.out)]).runtime_only)
        self.args.runtime_only = False
        invoke, grant = self.run_measure()
        r = json.loads((self.out / "results.json").read_text())
        self.assertNotIn("runtime_only", r)  # Legacy full-mode results remain readable.
        self.assertEqual(r["compile_repetitions"], 3)
        self.assertEqual(len(r["compile"]), 24)
        compiler_calls = [call for call in invoke.call_args_list if call.args[0][0] == "fake-compiler"]
        self.assertEqual(len(compiler_calls), 32)
        self.assertEqual(sum(call.kwargs.get("timed", False) for call in compiler_calls), 24)
        self.assertTrue(all(not call.kwargs.get("timed", False) for call in compiler_calls[:8]))
        self.assertEqual(grant.call_count, 2 + 24 + len(r["runtime"]))
        self.assertIn("one untimed compiler warmup per case", r["cache_policy"])
        report = (self.out / "comparison.md").read_text()
        self.assertIn("old seconds median", report)
        self.assertNotIn("Not collected", report)

    def test_verification_rejects_stale_artifacts_before_any_command(self):
        paths = [self.out / "integrated.hh", self.out / "old/meta_match.hh",
                 self.out / "new/meta_match.hh", self.out / "sources" / f"{self.name}.runtime.cc",
                 self.out / "manifest.json", self.out / "old" / self.name / "runtime",
                 self.out / "new" / self.name / "runtime"]
        for path in paths:
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b" \n")
                with mock.patch.object(compare, "invoke") as invoke:
                    with self.assertRaises(ValueError):
                        compare.measure(self.args)
                    invoke.assert_not_called()
                path.write_bytes(original)
        for key in ("runner_sha256", "template_sha256"):
            with self.subTest(key=key):
                path = self.out / "manifest.json"
                original = path.read_text()
                m = json.loads(original)
                m[key] = "stale"
                compare.save(path, m)
                with mock.patch.object(compare, "invoke") as invoke:
                    with self.assertRaisesRegex(ValueError, "runner/template changed"):
                        compare.measure(self.args)
                    invoke.assert_not_called()
                path.write_text(original)

    def test_grant_and_lock_are_required_and_rechecked(self):
        for field in ("grant_file", "slot", "lock_file"):
            original = getattr(self.args, field)
            setattr(self.args, field, None)
            with self.subTest(field=field), mock.patch.object(compare, "invoke") as invoke:
                with self.assertRaisesRegex(ValueError, "measure requires"):
                    compare.measure(self.args)
                invoke.assert_not_called()
            setattr(self.args, field, original)
        for approvals in ([ValueError("denied")], [{"approved": True}, ValueError("revoked")]):
            with mock.patch.object(compare, "grant", side_effect=approvals), \
                 mock.patch.object(compare.time, "monotonic", return_value=0), \
                 mock.patch.object(compare, "invoke") as invoke, redirect_stdout(io.StringIO()):
                with self.assertRaises(ValueError):
                    compare.measure(self.args)
                invoke.assert_not_called()

    def test_exact_observables_still_reject_mismatch(self):
        self.mismatch = True  # Same digest and input hash; differing per-key counters.
        with self.assertRaisesRegex(ValueError, "observables differ"):
            self.run_measure()
        r = json.loads((self.out / "results.json").read_text())
        self.assertFalse(r.get("completed", False))
        self.assertFalse((self.out / "comparison.md").exists())


if __name__ == "__main__":
    unittest.main()
