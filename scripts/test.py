#!/usr/bin/env python3
"""Dependency-free C++20 regression runner; all build outputs live in a temp dir."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


class Failure(RuntimeError):
    pass


def command(argv, env, *, expect_success=True):
    print("+ " + shlex.join(map(str, argv)), flush=True)
    try:
        result = subprocess.run(
            list(map(str, argv)), cwd=ROOT, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failure(str(exc)) from exc
    if expect_success and result.returncode != 0:
        raise Failure(f"command failed ({result.returncode}):\n{result.stdout}")
    if expect_success and result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n", flush=True)
    return result


def compiler_for(args, env):
    explicit = args.cxx or env.get("CXX")
    if explicit:
        compiler = shlex.split(explicit)
        if not compiler:
            raise Failure("CXX must not be empty")
        return compiler
    for name in ("clang++", "g++", "c++"):
        path = shutil.which(name, path=env.get("PATH"))
        if path:
            return [path]
    raise Failure("no C++ compiler found; set CXX or enter the provided Nix dev shell")


def run_suite(args, env, output):
    compiler = compiler_for(args, env)
    # User flags come first: the contract is always tested as strict C++20.
    flags = shlex.split(env.get("CPPFLAGS", "")) + shlex.split(env.get("CXXFLAGS", ""))
    # cwd is ROOT; a relative include also survives Nix purity filtering.
    flags += ["-std=c++20", "-pedantic-errors", "-Wall", "-Wextra", "-I."]
    if args.no_guard_pages:
        flags += ["-DMETA_MATCH_NO_GUARD_PAGES=1"]
    link_flags = shlex.split(env.get("LDFLAGS", ""))
    print("Compiler: " + shlex.join(compiler), flush=True)

    for optimization in ("-O0", "-O3"):
        executable = output / ("functional-" + optimization[1:])
        mode_flags = [optimization] + (["-DNDEBUG"] if optimization == "-O3" else [])
        command(compiler + flags + mode_flags + [str(ROOT / "tests/functional.cc"),
                "-o", str(executable)] + link_flags, env)
        command([executable], env)

    wide = output / "wide"
    command(compiler + flags + ["-O1", str(ROOT / "tests/wide.cc"), "-o", str(wide)] + link_flags, env)
    command([wide], env)

    # A positive control for every negative fixture prevents missing includes,
    # unsupported syntax, etc. from masquerading as successful rejection.
    fixtures = sorted((ROOT / "tests").glob("duplicate_*.cc"))
    if not fixtures:
        raise Failure("no duplicate-key fixtures found")
    for fixture in fixtures:
        syntax = compiler + flags + ["-O0", "-DNDEBUG", "-fsyntax-only", str(fixture)]
        command(syntax + ["-DMM_TEST_DISTINCT=1"], env)
        rejected = command(syntax, env, expect_success=False)
        if rejected.returncode == 0:
            raise Failure(f"duplicate fixture unexpectedly compiled: {fixture.name}")
        if rejected.returncode < 0:
            raise Failure(f"compiler crashed on {fixture.name}:\n{rejected.stdout}")
        # Restrict the match to an actual diagnostic, not a duplicate_*.cc path.
        if not re.search(r"(?:error:|static assertion)[^\n]*(?:duplicat|unique)",
                         rejected.stdout, re.IGNORECASE):
            raise Failure(f"rejection lacked a duplicate/uniqueness diagnostic: {fixture.name}\n"
                          + rejected.stdout)
        print(f"PASS: rejected {fixture.name} with duplicate-key diagnostic", flush=True)

    if args.sanitizers != "off":
        sanitizer_flags = ["-O1", "-g", "-fno-omit-frame-pointer",
                           "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        probe = output / "sanitizer-probe.cc"
        probe.write_text("int main() { return 0; }\n", encoding="utf-8")
        probe_executable = output / "sanitizer-probe"
        supported = command(compiler + flags + sanitizer_flags + [str(probe), "-o",
                            str(probe_executable)] + link_flags, env, expect_success=False)
        if supported.returncode == 0:
            supported = command([probe_executable], env, expect_success=False)
        if supported.returncode != 0:
            message = "ASan/UBSan compiler/runtime probe failed:\n" + supported.stdout
            if args.sanitizers == "on":
                raise Failure(message)
            print("SKIP: " + message, flush=True)
        else:
            executable = output / "functional-sanitized"
            command(compiler + flags + sanitizer_flags + [str(ROOT / "tests/functional.cc"),
                    "-o", str(executable)] + link_flags, env)
            # After a successful probe, real sanitizer failures are never skipped.
            command([executable], env)
    else:
        print("SKIP: sanitizers disabled by request", flush=True)
    print("PASS: C++20 -O0/-O3 functional tests and all duplicate-key fixtures", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", help="compiler command (otherwise CXX or PATH)")
    parser.add_argument("--env-json", type=Path,
                        help="load a saved flat string-to-string compiler environment")
    parser.add_argument("--sanitizers", choices=("auto", "on", "off"), default="auto",
                        help="ASan+UBSan availability probe (default: auto)")
    parser.add_argument("--no-guard-pages", action="store_true",
                        help="exercise the portable fallback even on POSIX")
    parser.add_argument("--keep-temp", action="store_true", help="keep own build directory for diagnosis")
    args = parser.parse_args()
    env = os.environ.copy()
    try:
        if args.env_json:
            saved = json.loads(args.env_json.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or not all(isinstance(k, str) and isinstance(v, str)
                                                      for k, v in saved.items()):
                raise Failure("--env-json must contain a flat string-to-string JSON object")
            env.update(saved)
        # Keep sanitizer configuration supplied by the caller, but fail fast by default.
        env.setdefault("ASAN_OPTIONS", "halt_on_error=1")
        env.setdefault("UBSAN_OPTIONS", "halt_on_error=1:print_stacktrace=1")
        if args.keep_temp:
            output = Path(tempfile.mkdtemp(prefix="meta-match-tests-"))
            print(f"Retained build directory: {output}", flush=True)
            run_suite(args, env, output)
        else:
            with tempfile.TemporaryDirectory(prefix="meta-match-tests-") as temporary:
                run_suite(args, env, Path(temporary))
    except (Failure, ValueError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
