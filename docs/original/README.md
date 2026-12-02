# From a byte switch to a radix table

Start with [the original header](meta_match.hh#L225-L291). This is the first
`meta_match.hh` committed to this repository, preserved byte for byte from
[3964533](https://github.com/gen740/meta_match/blob/39645334b72d7a3c6cb8b0439b1173cb2367f75f/meta_match.hh).
The [demo](demo.cc) runs the same three handlers against either header.

## Follow one lookup

Try `cat`, `cut` and `cup`. The original `match<N>` switches on byte `N`.
All three handlers survive the first `c`. At the second byte, `a` leaves
only `cat`, so the generated branch checks the complete spelling and calls
that handler. With `u`, two candidates survive and a third-byte switch
separates `cut` from `cup`. Thus `car` reaches the `cat` candidate and
fails its equality check. A simplified equivalent decision for these three
equal-length inputs is:

```cpp
enum class word { cat, cut, cup, miss };

constexpr auto classify(std::string_view s) -> word {
  if (s.size() != 3 || s[0] != 'c') return word::miss;
  switch (s[1]) {
    case 'a': return s == "cat" ? word::cat : word::miss;
    case 'u':
      switch (s[2]) {
        case 't': return word::cut;
        case 'p': return word::cup;
      }
  }
  return word::miss;
}
```

In the original template, [get_matched_array](meta_match.hh#L186-L202)
computes surviving indices at compile time. [get_next_candidates](meta_match.hh#L204-L210)
forms a smaller tuple of references. Recursing on that tuple gives the compiler
a separate function specialization for each surviving group.

## What changed

| Revision | Change to the lookup | What it buys |
|---|---|---|
| [Original byte switch](meta_match.hh#L225-L291) | Generate cases for each depth and narrow the handler tuple. | A direct path from the input byte to the callable. Long common prefixes and different callable types cause more template work. |
| [Length and byte dispatch](https://github.com/gen740/meta_match/commit/fbc01a0c7639cd34e4664225c3c0c21aaf3d71c8) and [compact small nodes](https://github.com/gen740/meta_match/commit/e6104da3791788abf8cf55c6410246adadecbff1) | Group complete views by length, select distinguishing bytes, and record original indices. A first-byte mask can reject absent starting bytes. | Knowing the input length can remove many candidates before a spelling comparison. |
| [HOSQ compressed trie](https://github.com/gen740/meta_match/commit/f3d57c6a25cd171a37e9df067652a41ca30df0f0) | Skip common stretches, verify the full candidate, then invoke its original handler. For `match_terminated`, verify the delimiter too and commit the cursor before invoking the handler. | The same key set can dispatch a complete view or a field whose closing quote has yet to be found. |
| [Build once from sorted ranges](https://github.com/gen740/meta_match/commit/fb6fa96b552d99f31e716b712e5c89dfe5e5b627) | Sort declaration indices once. The first and last key of a range give its common prefix. Build all nodes in one constant evaluation. | Replaces repeated per-node candidate-array instantiations. For 128 decimal keys, incremental O3 field compilation fell from 598 to 436 ms in the [paired run](https://github.com/gen740/meta_match/blob/fb6fa96b552d99f31e716b712e5c89dfe5e5b627/artifacts/lookup/README.md). |
| [Bounded radix table](https://github.com/gen740/meta_match/commit/b6786c47a57f64d795353e50928be7b341c673d7) | Combine up to three branching bytes into a slot, then verify at most four candidates. Other sets keep the generated trie. | Reduces generated branch code. On the same 128-key fixture, the next [paired run](../../artifacts/lookup/README.md) measured 431 to 238 ms and 5.78 to 3.49 ns per mixed field lookup. |

The two paired runs measured each revision against its predecessor in the same
session. Their baseline timings vary between sessions. The existing tables
measure those later revisions; the original header accepts complete views only.

The three-word demo stays on generated branches in the current header.
For a set large enough to take the radix path, consider the 16 combinations
`field.[a-d].[w-z]`. The original checks `f`, `i`, `e`, `l`, `d`, `.` at
successive depths before reaching the first choice. The compressed trie jumps
to byte 6. The radix path checks the ranges at bytes 6 and 8 and computes
`(s[6] - 'a') * 4 + (s[8] - 'w')`. A full spelling comparison still rejects
`xxxxx.a.w`, which maps to the same slot as `field.a.w`.

## Run both versions

From the repository root with Clang:

```sh
clang++ -std=c++23 -O2 docs/original/demo.cc -o /tmp/meta-match-original
clang++ -std=c++20 -O2 -DUSE_CURRENT_META_MATCH docs/original/demo.cc -o /tmp/meta-match-current
/tmp/meta-match-original
/tmp/meta-match-current
```

The historical header uses global names, GNU inline attributes, C++23 lambda
syntax and a switch over NUL and printable ASCII (plus DEL). The demo uses
that shared ASCII domain. The current [public header](../../meta_match.hh)
and [regression suite](../../tests/README.md) cover bounded binary input and
terminated matching.
