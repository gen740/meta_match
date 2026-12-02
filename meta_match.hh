// SPDX-License-Identifier: MIT
//
// Copyright (c) 2026 gen
//
// Permission is hereby granted, free of charge, to any person obtaining a copy
// of this software and associated documentation files (the "Software"), to deal
// in the Software without restriction, including without limitation the rights
// to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
// copies of the Software, and to permit persons to whom the Software is
// furnished to do so, subject to the following conditions:
//
// The above copyright notice and this permission notice shall be included in
// all copies or substantial portions of the Software.
//
// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
// IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
// FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
// AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
// LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
// OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
// SOFTWARE.

#pragma once

#include <algorithm>
#include <array>
#include <bit>
#include <cstddef>
#include <string_view>
#include <tuple>
#include <type_traits>
#include <utility>

#if defined(_MSC_VER)
#define META_MATCH_ALWAYS_INLINE __forceinline
#elif defined(__GNUC__) || defined(__clang__)
#define META_MATCH_ALWAYS_INLINE inline __attribute__((always_inline))
#else
#define META_MATCH_ALWAYS_INLINE inline
#endif

namespace meta_match {

// ============================================================================
// StringLiteral — compile-time string usable as a non-type template parameter
// ============================================================================

/**
 * @brief Compile-time string type usable as a non-type template parameter.
 *
 * C++20 allows class-type NTTPs provided the type satisfies structural
 * requirements.  `StringLiteral<N>` wraps a null-terminated character array so
 * that string names such as `"verbose"` can appear directly in template
 * argument lists.
 *
 * @tparam N Total storage size including the null terminator.
 */
template <std::size_t N>
struct StringLiteral {
  /** Raw character storage (null-terminated, size = N, length = N-1). */
  std::array<char, N> value{};

  // NOLINTNEXTLINE(cppcoreguidelines-avoid-c-arrays, modernize-avoid-c-arrays)
  consteval StringLiteral(const char (&str)[N]) noexcept {
    std::char_traits<char>::copy(value.data(), str, N);
  }

  /** String length excluding the null terminator (= N - 1). */
  [[nodiscard]] constexpr auto size() const noexcept -> std::size_t {
    return N - 1;
  }

  /** Pointer to the first character. */
  [[nodiscard]] constexpr auto data() const noexcept -> const char* {
    return value.data();
  }

  /** `std::string_view` over the stored characters (without '\0'). */
  [[nodiscard]] constexpr auto view() const noexcept -> std::string_view {
    return {value.data(), size()};
  }

  /**
   * @brief Character at index `i`, including the null terminator.
   *
   * Accessing `operator[](size())` returns the stored terminator. Dispatch
   * uses exact lengths, so this byte is never confused with an embedded NUL.
   */
  [[nodiscard]] constexpr auto operator[](std::size_t i) const noexcept -> char {
    return value[i];
  }

  consteval auto operator==(const StringLiteral&) const noexcept
      -> bool = default;
};

// Deduction guide: StringLiteral("hello") → StringLiteral<6>
template <std::size_t N>
// NOLINTNEXTLINE(cppcoreguidelines-avoid-c-arrays, modernize-avoid-c-arrays)
StringLiteral(const char (&)[N]) -> StringLiteral<N>;

// ============================================================================
// Handler<Key, Fn> — a key–callable pair usable as an element of match()
// ============================================================================

/**
 * @brief Associates a compile-time string key with a callable.
 *
 * `Handler` is the primary building block for meta_match.  Each instance
 * pairs a `StringLiteral` key (embedded in the template parameter) with an
 * arbitrary callable `Fn`.  The call operator forwards to `fn`.
 *
 * Prefer the `make_handler<Key>(fn)` factory over direct construction.
 *
 * @tparam Key  Compile-time string key.
 * @tparam Fn   Callable type (function, lambda, functor, ...).
 */
template <StringLiteral Key, class Fn>
struct Handler {
  /** The callable invoked on a successful match. */
  Fn fn;

  /** Returns the compile-time `StringLiteral` key. */
  [[nodiscard]] static constexpr auto literal() noexcept { return Key; }

  /** Returns a `std::string_view` of the key. */
  [[nodiscard]] static constexpr auto view() noexcept { return Key.view(); }

  /** Invokes the stored callable. */
  auto operator()() noexcept(noexcept(fn())) -> void { fn(); }
};

/**
 * @brief Factory function for constructing a `Handler<Key, Fn>`.
 *
 * @tparam Key  Compile-time string literal, e.g. `"help"`.
 * @param  fn   Callable to invoke on a match.
 * @return `Handler<Key, std::decay_t<Fn>>` wrapping `fn`.
 *
 * @code
 * auto h = make_handler<"help">([] { std::puts("help!"); });
 * @endcode
 */
template <StringLiteral Key, class Fn>
[[nodiscard]] constexpr auto make_handler(Fn&& fn)
    -> Handler<Key, std::decay_t<Fn>> {
  return {std::forward<Fn>(fn)};
}

// ============================================================================
// Key-only planning. Callable types do not participate in this computation.
// ============================================================================

namespace detail {

inline constexpr std::size_t no_index = static_cast<std::size_t>(-1);

struct entry {
  std::string_view key;
  std::size_t index;
};

template <std::size_t N>
consteval auto sorted_entries(const std::array<std::string_view, N>& keys) {
  std::array<entry, N> entries{};
  for (std::size_t i = 0; i < N; ++i) entries[i] = {keys[i], i};
  std::sort(entries.begin(), entries.end(), [](const entry& a, const entry& b) {
    if (a.key.size() != b.key.size()) return a.key.size() < b.key.size();
    return std::char_traits<char>::compare(a.key.data(), b.key.data(), a.key.size()) < 0;
  });
  return entries;
}

// Foreign entries can expose more bytes in view() than in their routing
// literal. Copy only the bytes the original routing contract may inspect.
template <class Entry>
consteval auto literal_bound() -> std::size_t {
  using literal = std::remove_reference_t<decltype(Entry::literal())>;
  if constexpr (requires { Entry::literal().size(); }) return Entry::literal().size();
  else if constexpr (std::is_array_v<literal>) return std::extent_v<literal>;
  else return Entry::view().size();
}

template <class Entry, std::size_t N>
consteval auto has_literal_byte() -> bool {
  return N < Entry::view().size() && N < literal_bound<Entry>();
}

template <std::size_t N, class Bytes>
consteval auto copy_literal(Bytes&& bytes) {
  char text[N + 1]{};
  for (std::size_t i = 0; i < N; ++i) text[i] = static_cast<char>(std::forward<Bytes>(bytes)[i]);
  return StringLiteral{text};
}

template <class Entry>
struct spelling {
  static constexpr auto key = copy_literal<Entry::view().size()>(std::string_view{Entry::view()});
  static constexpr auto route =
      copy_literal<std::min(key.size(), literal_bound<Entry>())>(Entry::literal());
};

template <StringLiteral Key, class Fn>
struct spelling<Handler<Key, Fn>> {
  static constexpr auto key = Key;
  static constexpr auto route = Key;
};

template <StringLiteral... Keys>
inline constexpr std::array<std::string_view, sizeof...(Keys)> views{Keys.view()...};

template <auto& Keys, auto& Routes>
struct schema {
  static constexpr auto& keys = Keys;

  // At the first disagreement with its literal, a foreign key can match only
  // if an earlier byte already singled it out. A complete matching route
  // always reaches the exact view, including the empty key.
  static consteval auto reachable(std::size_t index) -> bool {
    if constexpr (&Keys == &Routes) return true;
    const auto key = keys[index];
    const auto route = Routes[index];
    std::size_t n = 0;
    while (n < key.size() && n < route.size() && key[n] == route[n]) ++n;
    if (n == key.size()) return true;
    if (n == 0) return false;
    for (std::size_t i = 0; i < Routes.size(); ++i)
      if (i != index && Routes[i].starts_with(key.substr(0, n))) return false;
    return true;
  }

  static constexpr auto first_bytes = [] {
    std::array<bool, 256> present{};
    for (auto key : keys)
      if (!key.empty()) present[static_cast<unsigned char>(key.front())] = true;
    return present;
  }();
  static constexpr auto entries = sorted_entries(keys);
  static constexpr bool unique = std::adjacent_find(entries.begin(), entries.end(),
      [](const entry& a, const entry& b) { return a.key == b.key; }) == entries.end();
};

// The first differing bit partitions sorted keys into two nonempty ranges.
// Length comes first so byte discriminators always have a known input bound.
struct split_point {
  std::size_t position = no_index;
  std::size_t bit{};
  std::size_t middle{};

  constexpr auto upper(std::string_view key) const noexcept -> bool {
    const auto value = position == no_index ? key.size() : static_cast<unsigned char>(key[position]);
    return (value & bit) != 0;
  }
};

template <class Schema, std::size_t Begin, std::size_t End>
inline constexpr auto discriminant = []() consteval {
  const auto first = Schema::entries[Begin].key;
  const auto last = Schema::entries[End - 1].key;
  split_point split;
  auto difference = first.size() ^ last.size();
  if (difference == 0) {
    split.position = 0;
    while (first[split.position] == last[split.position]) ++split.position;
    difference = static_cast<unsigned char>(first[split.position]) ^
                 static_cast<unsigned char>(last[split.position]);
  }
  split.bit = std::bit_floor(difference);
  // The endpoints differ here. All zero bits precede all one bits in this range.
  split.middle = Begin + 1;
  while (!split.upper(Schema::entries[split.middle].key)) ++split.middle;
  return split;
}();

template <class Schema, std::size_t Begin, std::size_t End>
META_MATCH_ALWAYS_INLINE auto lookup(std::string_view input) -> std::size_t {
  if constexpr (End == Begin) {
    return no_index;
  } else if constexpr (End == Begin + 1) {
    constexpr auto leaf = Schema::entries[Begin];
    if constexpr (!Schema::reachable(leaf.index)) return no_index;
    if (input != leaf.key) return no_index;
    return leaf.index;
  } else {
    constexpr auto split = discriminant<Schema, Begin, End>;
    if constexpr (split.position != no_index) {
      if (input.size() != Schema::entries[Begin].key.size()) return no_index;
    }
    if (!split.upper(input))
      return lookup<Schema, Begin, split.middle>(input);
    return lookup<Schema, split.middle, End>(input);
  }
}

// Split very wide tuples to stay within the compiler's fold-expression depth.
template <std::size_t Base = 0, class Tuple, std::size_t... I>
META_MATCH_ALWAYS_INLINE auto invoke(std::size_t index, Tuple& handlers, std::index_sequence<I...>) -> bool {
  if constexpr (sizeof...(I) > 256) {
    constexpr auto half = sizeof...(I) / 2;
    if (index < Base + half)
      return invoke<Base>(index, handlers, std::make_index_sequence<half>{});
    return invoke<Base + half>(index, handlers, std::make_index_sequence<sizeof...(I) - half>{});
  } else {
    return ((index == Base + I && (static_cast<void>(std::get<Base + I>(handlers)()), true)) || ...);
  }
}

template <class... Entries>
META_MATCH_ALWAYS_INLINE auto dispatch(std::string_view input, std::tuple<Entries...>& handlers) -> bool {
  using keys = schema<views<spelling<std::remove_cvref_t<Entries>>::key...>,
                      views<spelling<std::remove_cvref_t<Entries>>::route...>>;
  if constexpr (keys::unique) {
    if (!input.empty() && !keys::first_bytes[static_cast<unsigned char>(input.front())]) return false;
    const auto index = lookup<keys, 0, sizeof...(Entries)>(input);
    return invoke(index, handlers, std::index_sequence_for<Entries...>{});
  } else {
    static_assert(keys::unique, "duplicated meta::match key");
    return false;
  }
}

}  // namespace detail

// ============================================================================
// match() — public entry points and legacy ref-tuple helpers
// ============================================================================

/**
 * Dispatches a complete string against compile-time keys; calls exactly one
 * stored handler on equality and returns true, or returns false on a miss.
 * The original tuple is traversed by reference: handlers are never copied or
 * moved, and exceptions from a handler propagate unchanged.
 */
template <class... Entries>
META_MATCH_ALWAYS_INLINE auto match(std::string_view c, std::tuple<Entries...>& a)
    -> bool {
  return detail::dispatch(c, a);
}

template <class... Entries>
META_MATCH_ALWAYS_INLINE auto match(std::string_view c, std::tuple<Entries...>&& a)
    -> bool {
  // As in the lvalue overload, invoke the stored handler as an lvalue.
  return detail::dispatch(c, a);
}

/**
 * Legacy ref-tuple/depth entry point. N remains a lower bound on input length
 * (the old traversal's starting offset), not permission to trust an unchecked
 * prefix. All accepted inputs must equal a complete key, including bytes <N.
 * Inputs shorter than N safely miss. New code should use match(c, tuple).
 */
template <std::size_t N, class... Entries>
META_MATCH_ALWAYS_INLINE auto match(std::string_view c, std::tuple<Entries&...> a)
    -> bool {
  if (c.size() < N) {
    return false;
  }
  return detail::dispatch(c, a);
}

// Retained for source compatibility; production traversal does not make
// candidate subtuples. Ended keys are not actual byte-zero candidates.
template <std::size_t N, char C, class... Entries>
consteval auto get_matched_array() {
  constexpr std::size_t matched_count =
      ((detail::has_literal_byte<std::remove_cvref_t<Entries>, N>() &&
        (std::remove_cvref_t<Entries>::literal()[N] == C)) + ... + 0);
  std::array<std::size_t, matched_count> result{};
  std::size_t index = 0;
  [&]<std::size_t... I>(std::index_sequence<I...>) {
    (((detail::has_literal_byte<std::remove_cvref_t<Entries>, N>() &&
       std::remove_cvref_t<Entries>::literal()[N] == C)
          ? (result[index++] = I, void())
          : void()), ...);
  }(std::index_sequence_for<Entries...>{});
  return result;
}

template <std::size_t Count, std::array<std::size_t, Count> Indices,
          class... Entries>
constexpr auto get_next_candidates(std::tuple<Entries&...> a) {
  return [&]<std::size_t... I>(std::index_sequence<I...>) {
    return std::forward_as_tuple(std::get<Indices[I]>(a)...);
  }(std::make_index_sequence<Count>{});
}

}  // namespace meta_match
