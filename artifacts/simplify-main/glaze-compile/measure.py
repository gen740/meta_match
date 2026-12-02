"""Compile the same unescaped JSON field dispatch with two header-only libraries."""
import argparse
import csv
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import compare

GLAZE_REVISION = "bc55f19d8d55a62b7d491eb3cb79e8de63970f5f"
GLAZE_HEADERS = """#include <glaze/core/opts.hpp>
#include <glaze/core/reflect.hpp>
#include <glaze/util/compare.hpp>
"""
GLAZE_DISPATCH = r"""
template<int Tag>
bool field(std::string_view tail, std::uint64_t* counts) {
  using T = glz::keys_wrapper<keys>;
  constexpr auto& plan = glz::hash_info<T>;
  static_assert(bool(plan.type), "invalid hash algorithm");
  if (tail.empty()) return false;
  const char* it = tail.data();
  auto index = glz::decode_hash<glz::JSON, T, plan, plan.type>::op(it, it + tail.size());
  if (index >= keys.size()) return false;
  bool matched = false;
  glz::visit<keys.size()>([&]<std::size_t I> {
    static constexpr auto key = keys[I];
    static constexpr auto spelling = glz::join_v<key, glz::chars<"\"">>;
    if (tail.size() > spelling.size() && glz::comparitor<spelling>(it)) {
      CounterFn<Tag, I>{counts}();
      matched = true;
    }
  }, index);
  return matched;
}
"""
META_DISPATCH = r"""
template<int Tag>
bool field(std::string_view tail, std::uint64_t* counts) {
  const auto end = tail.find('"');
  if (end == tail.npos || tail.size() - end <= 1) return false;
  auto handlers = make_handlers<Tag>(counts);
  return meta_match::match(tail.substr(0, end), handlers);
}
"""


def driver(keys, packs, library):
    source = (GLAZE_HEADERS if library == "glaze" else '#include "meta_match.hh"\n')
    source += "#include <array>\n#include <cstdint>\n#include <string_view>\n#include <tuple>\n"
    if not packs:
        return source
    common = compare.bench.core_source(keys)
    source += (common.partition("template<int Tag>")[0] + GLAZE_DISPATCH
               if library == "glaze" else common + META_DISPATCH)
    for tag in range(packs):
        source += f'extern "C" __attribute__((noinline)) bool dispatch_{tag}(std::string_view v, std::uint64_t* c) {{ return field<{tag}>(v, c); }}\n'
    return source


def verifier(keys, packs):
    literals = ", ".join(map(json.dumps, keys))
    source = '#include <string_view>\n#include <string>\n#include <array>\n#include <cstdint>\n'
    for i in range(packs):
        source += f'extern "C" bool dispatch_{i}(std::string_view, std::uint64_t*);\n'
    calls = ", ".join(f"dispatch_{i}" for i in range(packs))
    return source + f"""
int main() {{
  constexpr std::array<std::string_view, {len(keys)}> keys{{{literals}}};
  for (auto call : {{{calls}}}) {{
    for (std::size_t i = 0; i < keys.size(); ++i) {{
      std::array<std::uint64_t, keys.size()> counts{{}};
      if (!call(std::string(keys[i]) + "\\":0,", counts.data())) return 1;
      if (call(std::string(keys[i]) + "!\\":0,", counts.data())) return 2;
      for (std::size_t j = 0; j < keys.size(); ++j)
        if (counts[j] != (i == j)) return 3;
    }}
  }}
}}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glaze", type=Path, help="upstream Glaze checkout")
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--cxx", default="clang++")
    args = parser.parse_args()
    rev = subprocess.check_output(["git", "-C", args.glaze, "rev-parse", "HEAD"], text=True).strip()
    if rev != GLAZE_REVISION:
        parser.error(f"expected Glaze {GLAZE_REVISION}, got {rev}")
    flags = [args.cxx, "-std=c++23", "-O3", "-DNDEBUG", "-march=native", "-fno-lto",
             "-I", str(compare.ROOT), "-I", str(args.glaze.resolve() / "include")]
    rng = random.Random(43798)
    cases = compare.key_sets()
    jobs = [(name, p) for name in cases for p in (1, 4)] + [("headers", 0)]
    invalid = set()
    with tempfile.TemporaryDirectory() as tmp, args.output.open("w", newline="") as f:
        folder = Path(tmp)
        src, obj = folder / "field.cc", folder / "field.o"
        check, binary = folder / "check.cc", folder / "check"
        rows = csv.writer(f, lineterminator="\n")
        rows.writerow(["round", "case", "packs", "library", "status", "seconds"])
        for rep in range(args.runs):
            rng.shuffle(jobs)
            for case, packs in jobs:
                for lib in rng.sample(["meta_match", "glaze"], 2):
                    if (case, lib) in invalid:
                        continue
                    keys = cases.get(case, [])
                    src.write_text(driver(keys, packs, lib))
                    start = time.perf_counter()
                    proc = subprocess.run([*flags, "-c", src, "-o", obj], capture_output=True, text=True)
                    elapsed = time.perf_counter() - start
                    if proc.returncode:
                        if lib != "glaze" or "failed due to requirement" not in proc.stderr or "invalid hash algorithm" not in proc.stderr:
                            raise RuntimeError(proc.stderr)
                        invalid.add((case, lib))
                        for p in (1, 4):
                            rows.writerow([rep, case, p, lib, "invalid plan", ""])
                    else:
                        rows.writerow([rep, case, packs, lib, "ok", elapsed])
                        if rep == 0 and packs:
                            check.write_text(verifier(keys, packs))
                            subprocess.run([*flags, check, obj, "-o", binary], check=True)
                            subprocess.run([binary], check=True)
                    f.flush()


if __name__ == "__main__":
    main()
