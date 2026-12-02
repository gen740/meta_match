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

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string_view>
#include <tuple>
#include <type_traits>
#include <utility>

#if defined(_MSC_VER)
#define META_MATCH_ALWAYS_INLINE_ATTR
#define META_MATCH_ALWAYS_INLINE __forceinline
#elif defined(__GNUC__) || defined(__clang__)
#define META_MATCH_ALWAYS_INLINE_ATTR __attribute__((always_inline))
#define META_MATCH_ALWAYS_INLINE inline META_MATCH_ALWAYS_INLINE_ATTR
#else
#define META_MATCH_ALWAYS_INLINE_ATTR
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
    for (std::size_t i = 0; i < N; ++i) {
      value[i] = str[i];
    }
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
  META_MATCH_ALWAYS_INLINE auto operator()() noexcept(noexcept(fn())) -> void { fn(); }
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

struct no_commit {
  META_MATCH_ALWAYS_INLINE auto operator()(std::size_t) const noexcept -> void {}
};

template <StringLiteral Key, char Terminator>
struct terminated_key {
  static constexpr auto value = [] {
    constexpr auto k = Key.view();
    std::array<char, k.size() + 1> buf{};
    for (std::size_t i = 0; i < k.size(); ++i) buf[i] = k[i];
    buf[k.size()] = Terminator;
    return buf;
  }();
  static constexpr auto view() noexcept -> std::string_view {
    return {value.data(), value.size()};
  }
};

// Sort indices so large schemas also fit ordinary constexpr evaluation budgets.
template <std::size_t count>
consteval auto sorted_indices(const std::array<std::string_view, count>& views) {
  std::array<std::size_t, count> order{};
  std::array<std::size_t, count> scratch{};
  for (std::size_t i = 0; i < count; ++i) {
    order[i] = i;
  }
  for (std::size_t width = 1; width < count;) {
    for (std::size_t begin = 0; begin < count; begin += 2 * width) {
      const auto middle = begin + width < count ? begin + width : count;
      const auto end = begin + 2 * width < count ? begin + 2 * width : count;
      auto left = begin;
      auto right = middle;
      for (auto out = begin; out < end; ++out) {
        if (left < middle &&
            (right == end || views[order[left]] <= views[order[right]])) {
          scratch[out] = order[left++];
        } else {
          scratch[out] = order[right++];
        }
      }
    }
    order = scratch;
    if (width > count / 2) {
      break;
    }
    width *= 2;
  }
  return order;
}

template <std::size_t count>
consteval auto unique_views(const std::array<std::string_view, count>& views,
                            const std::array<std::size_t, count>& order) -> bool {
  for (std::size_t i = 1; i < count; ++i) {
    if (views[order[i - 1]] == views[order[i]]) {
      return false;
    }
  }
  return true;
}

// Children occupy consecutive slots in byte order. Each internal node separates
// at least two outcomes (including a possible terminal), so 2*N slots suffice.
struct trie_node {
  std::size_t split_pos{};
  std::size_t terminal = no_index;
  std::size_t first_child{};
  std::size_t child_count{};
  unsigned char byte{};
};

template <std::size_t count>
consteval auto make_trie(const std::array<std::string_view, count>& keys,
                         const std::array<std::size_t, count>& order) {
  constexpr auto capacity = count == 0 ? 1 : 2 * count;
  std::array<trie_node, capacity> nodes{};
  struct range { std::size_t begin, end; };
  std::array<range, capacity> ranges{};
  ranges[0] = {0, count};
  std::size_t used = 1;
  for (std::size_t i = 0; i < used; ++i) {
    auto [begin, end] = ranges[i];
    if (begin == end) continue;
    auto& node = nodes[i];
    const auto first = keys[order[begin]];
    const auto last = keys[order[end - 1]];
    if (end - begin == 1) {
      node.terminal = order[begin];
      continue;
    }
    // The endpoints of a sorted range give its common prefix.
    auto& pos = node.split_pos;
    while (pos < first.size() && first[pos] == last[pos]) ++pos;
    if (pos == first.size()) node.terminal = order[begin++];
    node.first_child = used;
    while (begin < end) {
      const auto start = begin;
      const auto ch = keys[order[begin++]][pos];
      while (begin < end && keys[order[begin]][pos] == ch) ++begin;
      ranges[used] = {start, begin};
      nodes[used].split_pos = pos + 1;
      nodes[used++].byte = static_cast<unsigned char>(ch);
    }
    node.child_count = used - node.first_child;
  }
  return nodes;
}

// Neither metadata nor candidate sets depend on callable types.
template <StringLiteral... Keys>
struct key_metadata {
  static constexpr std::array<std::string_view, sizeof...(Keys)> keys{
      Keys.view()...};
  template <char Terminator>
  static constexpr std::array<std::string_view, sizeof...(Keys)> terminated_keys{
      terminated_key<Keys, Terminator>::view()...};
  static constexpr auto order = sorted_indices(keys);
  static_assert(unique_views(keys, order), "duplicated meta::match key");
  static constexpr auto nodes = make_trie(keys, order);
};

// Full unsigned-byte source switches let the optimizer choose jump tables,
// bit tests or comparisons for wide nodes (> 16 distinct outgoing bytes).
// Absent branches never instantiate child traversal.
// Keep the generated label lists aligned; clang-format is not idempotent here.
// clang-format off
#define META_MATCH_DETAIL_16(F, B) \
  F(B) F(B + 1) F(B + 2) F(B + 3) F(B + 4) F(B + 5) F(B + 6) F(B + 7) \
  F(B + 8) F(B + 9) F(B + 10) F(B + 11) F(B + 12) F(B + 13) F(B + 14) F(B + 15)
#define META_MATCH_DETAIL_BYTES(F) \
  META_MATCH_DETAIL_16(F, 0x00) META_MATCH_DETAIL_16(F, 0x10) \
  META_MATCH_DETAIL_16(F, 0x20) META_MATCH_DETAIL_16(F, 0x30) \
  META_MATCH_DETAIL_16(F, 0x40) META_MATCH_DETAIL_16(F, 0x50) \
  META_MATCH_DETAIL_16(F, 0x60) META_MATCH_DETAIL_16(F, 0x70) \
  META_MATCH_DETAIL_16(F, 0x80) META_MATCH_DETAIL_16(F, 0x90) \
  META_MATCH_DETAIL_16(F, 0xa0) META_MATCH_DETAIL_16(F, 0xb0) \
  META_MATCH_DETAIL_16(F, 0xc0) META_MATCH_DETAIL_16(F, 0xd0) \
  META_MATCH_DETAIL_16(F, 0xe0) META_MATCH_DETAIL_16(F, 0xf0)
// clang-format on

// Terminator == -1 matches the complete view. Otherwise a successful match
// must be followed by that byte. Key-only lookup does not depend on handler
// or commit types, so one trie instantiation is shared across all callers.
template <int Terminator, class Metadata, std::size_t Index>
META_MATCH_ALWAYS_INLINE auto match_leaf_index(std::string_view input) noexcept
    -> std::size_t {
  if constexpr (Terminator < 0) {
    constexpr auto key = Metadata::keys[Index];
    if (input.size() != key.size()) return no_index;
    if constexpr (key.size() > 0) {
      if (std::memcmp(input.data(), key.data(), key.size()) != 0)
        return no_index;
    }
  } else {
    constexpr auto term =
        Metadata::template terminated_keys<static_cast<char>(Terminator)>[Index];
    if (input.size() < term.size() ||
        std::memcmp(input.data(), term.data(), term.size()) != 0) {
      return no_index;
    }
  }
  return Index;
}

template <int Terminator, class Metadata, std::size_t Index = 0>
META_MATCH_ALWAYS_INLINE auto find_index(std::string_view input) noexcept -> std::size_t {
  constexpr auto node = Metadata::nodes[Index];
  if constexpr (node.child_count == 0) {
    if constexpr (node.terminal == no_index) return no_index;
    else return match_leaf_index<Terminator, Metadata, node.terminal>(input);
  } else {
    constexpr auto pos = node.split_pos;
    if constexpr (node.terminal != no_index) {
      if constexpr (Terminator < 0) {
        if (input.size() == pos)
          return match_leaf_index<Terminator, Metadata, node.terminal>(input);
      } else if (input.size() > pos && static_cast<unsigned char>(input[pos]) == Terminator) {
        return match_leaf_index<Terminator, Metadata, node.terminal>(input);
      }
    }
    if (pos >= input.size()) return no_index;
    const unsigned byte = static_cast<unsigned char>(input[pos]);
    if constexpr (node.child_count <= 16) {
      return [&]<std::size_t... I>(std::index_sequence<I...>) META_MATCH_ALWAYS_INLINE_ATTR {
        auto found = no_index;
        (void)((byte == Metadata::nodes[node.first_child + I].byte &&
                ((found = find_index<Terminator, Metadata, node.first_child + I>(input)), true)) || ...);
        return found;
      }(std::make_index_sequence<node.child_count>{});
    } else {
      // Padding only supplies distinct switch labels outside the byte domain.
      // Each populated label dispatches directly to its compile-time child.
#define META_MATCH_EDGE(I)                                                               \
  case ((I) < node.child_count ? unsigned(Metadata::nodes[node.first_child + (I)].byte)  \
                               : 256u + (I)):                                            \
    if constexpr ((I) < node.child_count)                                                \
      return find_index<Terminator, Metadata, node.first_child + (I)>(input);            \
    break;
      switch (byte) { META_MATCH_DETAIL_BYTES(META_MATCH_EDGE) }
#undef META_MATCH_EDGE
    }
    return no_index;
  }
}

// Use a bounded radix table when a short prefix partitions the key set into
// small buckets. All positions before the last digit are either indexed or
// common to the whole schema, hence each bucket is contiguous in sorted order.
struct radix_digit {
  std::size_t pos{};
  unsigned first{};
  unsigned width{};
};

template <class Metadata>
struct radix_prefix {
  static constexpr auto& keys = Metadata::keys;
  static constexpr auto count = keys.size();
  struct layout {
    std::array<radix_digit, 3> digits{};
    std::size_t used{};
    std::size_t slots{1};
  };

  static constexpr auto key_slot(const layout& plan, std::string_view key) noexcept -> std::size_t {
    std::size_t slot = 0;
    for (std::size_t d = 0; d < plan.used; ++d) {
      const auto digit = plan.digits[d];
      slot = slot * digit.width + (static_cast<unsigned char>(key[digit.pos]) - digit.first);
    }
    return slot;
  }
  static constexpr auto plan = [] {
    layout result{};
    // Keep small key sets on the generated branches. Bound both planner work
    // and the number of slots independent of key length and alphabet.
    if constexpr (count < 8) return result;
    auto limit = keys.front().size();
    for (auto key : keys) if (key.size() < limit) limit = key.size();
    const auto budget = count >= 512 ? 4096 : 8 * count;
    const auto start = Metadata::nodes[0].split_pos;
    for (auto pos = start; pos < limit && pos - start < 16 && result.used < result.digits.size(); ++pos) {
      unsigned lo = 255, hi = 0;
      for (auto key : keys) {
        const unsigned byte = static_cast<unsigned char>(key[pos]);
        if (byte < lo) lo = byte;
        if (byte > hi) hi = byte;
      }
      const auto width = hi - lo + 1;
      if (width == 1) continue;
      if (width > budget / result.slots) break;
      result.digits[result.used++] = {pos, lo, width};
      result.slots *= width;
      // Stop as soon as all prefixes differ. Sorted neighbors suffice.
      bool unique = true;
      auto previous = key_slot(result, keys[Metadata::order[0]]);
      for (std::size_t i = 1; i < count; ++i) {
        const auto current = key_slot(result, keys[Metadata::order[i]]);
        if (previous == current) {
          unique = false;
          break;
        }
        previous = current;
      }
      if (unique) break;
    }
    return result;
  }();
  using index_type = std::conditional_t<(count <= 255), std::uint8_t,
                     std::conditional_t<(count <= 65535), std::uint16_t, std::size_t>>;
  struct bucket { index_type first{}, size{}; };
  static constexpr auto buckets = [] {
    std::array<bucket, plan.slots> result{};
    if constexpr (plan.used > 0) {
      for (std::size_t i = 0; i < count; ++i) {
        const auto key = keys[Metadata::order[i]];
        auto& bucket = result[key_slot(plan, key)];
        if (!bucket.size) bucket.first = static_cast<index_type>(i);
        ++bucket.size;
      }
    }
    return result;
  }();
  static constexpr auto largest = [] {
    std::size_t result = 0;
    for (auto bucket : buckets) if (bucket.size > result) result = bucket.size;
    return result;
  }();
  static constexpr bool enabled = plan.used != 0 && largest <= 4;
};

// A Cartesian product of byte choices can be checked against one common
// spelling: radix digits select the index, and all other positions are fixed.
template <class Metadata>
struct common_spelling {
  using prefix = radix_prefix<Metadata>;
  static constexpr auto plan = prefix::plan;
  static constexpr auto key = [] {
    if constexpr (prefix::count == 0) return std::string_view{};
    else return Metadata::keys.front();
  }();
  static constexpr bool enabled = [] {
    if (!prefix::enabled || prefix::largest != 1 || plan.slots != prefix::count || key.size() > 64)
      return false;
    for (auto candidate : Metadata::keys) {
      if (candidate.size() != key.size()) return false;
      std::size_t digit = 0;
      for (std::size_t p = 0; p < key.size(); ++p) {
        if (digit < plan.used && p == plan.digits[digit].pos) ++digit;
        else if (candidate[p] != key[p]) return false;
      }
    }
    return true;
  }();
  static constexpr bool ordered = [] {
    for (std::size_t i = 0; i < prefix::count; ++i)
      if (Metadata::order[i] != i) return false;
    return true;
  }();

  template <std::size_t I>
  static auto same_run(std::string_view input) noexcept -> bool {
    constexpr auto begin = I == 0 ? 0 : plan.digits[I - 1].pos + 1;
    constexpr auto end = I == plan.used ? key.size() : plan.digits[I].pos;
    if constexpr (begin == end) return true;
    else return std::memcmp(input.data() + begin, key.data() + begin, end - begin) == 0;
  }

  template <int Terminator, std::size_t... I>
  static META_MATCH_ALWAYS_INLINE auto lookup(std::string_view input, std::index_sequence<I...>) noexcept -> std::size_t {
    if constexpr (Terminator < 0) {
      if (input.size() != key.size()) return no_index;
    } else if (input.size() <= key.size()) return no_index;
    bool valid = (same_run<I>(input) & ...);
    if constexpr (Terminator >= 0) valid &= static_cast<unsigned char>(input[key.size()]) == Terminator;
    std::size_t slot = 0;
    for (std::size_t i = 0; i < plan.used; ++i) {
      const auto digit = plan.digits[i];
      const unsigned value = static_cast<unsigned char>(input[digit.pos]) - digit.first;
      valid &= value < digit.width;
      slot = slot * digit.width + value;
    }
    if (!valid) return no_index;
    if constexpr (ordered) return slot;
    else return Metadata::order[slot];
  }
};

template <int Terminator, class Metadata>
META_MATCH_ALWAYS_INLINE auto radix_index(std::string_view input) noexcept -> std::size_t {
  using prefix = radix_prefix<Metadata>;
  constexpr auto plan = prefix::plan;
  if constexpr (!prefix::enabled) {
    return find_index<Terminator, Metadata>(input);
  } else if constexpr (common_spelling<Metadata>::enabled) {
    return common_spelling<Metadata>::template lookup<Terminator>(input, std::make_index_sequence<plan.used + 1>{});
  } else {
    if (input.size() <= plan.digits[plan.used - 1].pos) return no_index;
    std::size_t slot = 0;
    for (std::size_t d = 0; d < plan.used; ++d) {
      const auto digit = plan.digits[d];
      const unsigned value = static_cast<unsigned char>(input[digit.pos]) - digit.first;
      if (value >= digit.width) return no_index;
      slot = slot * digit.width + value;
    }
    const auto bucket = prefix::buckets[slot];
    constexpr auto& spellings = []() -> const auto& {
      if constexpr (Terminator < 0) return Metadata::keys;
      else return Metadata::template terminated_keys<static_cast<char>(Terminator)>;
    }();
    constexpr auto bounds = [&] {
      auto lo = spellings.front().size(), hi = lo;
      for (auto key : spellings) {
        if (lo > key.size()) lo = key.size();
        if (hi < key.size()) hi = key.size();
      }
      return std::pair{lo, hi};
    }();
    for (std::size_t i = 0; i < bucket.size; ++i) {
      const auto index = Metadata::order[bucket.first + i];
      const auto key = spellings[index];
      const auto length = bounds.first == bounds.second ? bounds.first : key.size();
      if (Terminator < 0 ? input.size() != length : input.size() < length) continue;
      // Two bounded eight-byte loads cover every byte of an 8..16 byte key,
      // even when the exact length is only known after reading the bucket.
      constexpr std::size_t chunk = 8;
      if constexpr (bounds.first != bounds.second && bounds.first >= chunk && bounds.second <= 2 * chunk) {
        if (std::memcmp(input.data(), key.data(), chunk) == 0 &&
            std::memcmp(input.data() + (length - chunk), key.data() + (length - chunk), chunk) == 0) return index;
      } else if (std::memcmp(input.data(), key.data(), length) == 0) return index;
    }
    return no_index;
  }
}

template <class Metadata, std::size_t Begin = 0, class Commit, class Tuple, std::size_t... I>
META_MATCH_ALWAYS_INLINE auto invoke_index(std::size_t idx, Tuple& handlers,
                                     Commit& commit, std::index_sequence<I...>)
    -> bool {
  if (idx == no_index) return false;
  if constexpr (sizeof...(I) > 256) {
    // Keep large handler packs within the compiler's fold-expression limit.
    constexpr auto half = sizeof...(I) / 2;
    if (idx < Begin + half)
      return invoke_index<Metadata, Begin>(idx, handlers, commit, std::make_index_sequence<half>{});
    return invoke_index<Metadata, Begin + half>(
        idx, handlers, commit, std::make_index_sequence<sizeof...(I) - half>{});
  } else {
    if constexpr (!std::is_same_v<Commit, no_commit>) {
      if constexpr (common_spelling<Metadata>::enabled)
        commit(common_spelling<Metadata>::key.size());
      else commit(Metadata::keys[idx].size());
    }
    (void)((idx == Begin + I && (std::get<Begin + I>(handlers)(), true)) || ...);
    return true;
  }
}


// The documented Handler invariant needs no view comparison per callable type.
// Other entries can use the fast planner only when their literal and view agree.
template <class T>
struct is_string_literal : std::false_type {};
template <std::size_t N>
struct is_string_literal<StringLiteral<N>> : std::true_type {};

template <class Entry>
struct canonical_entry : std::bool_constant<[]() {
  if constexpr (is_string_literal<
                    std::remove_cvref_t<decltype(Entry::literal())>>::value) {
    return Entry::view() == Entry::literal().view();
  } else {
    return false;
  }
}()> {};

template <StringLiteral Key, class Fn>
struct canonical_entry<Handler<Key, Fn>> : std::true_type {};

// Foreign literals need not be StringLiteral NTTPs. Use their declared storage
// bound when available; unsized indexable literals retain the old view-sized
// contract. All literal indexing below is forced into constant evaluation.
template <class Entry>
consteval auto literal_bound() -> std::size_t {
  using literal_type = std::remove_reference_t<decltype(Entry::literal())>;
  if constexpr (requires { Entry::literal().size(); }) {
    return Entry::literal().size();
  } else if constexpr (std::is_array_v<literal_type>) {
    return std::extent_v<literal_type>;
  } else {
    return Entry::view().size();
  }
}

template <class Entry, std::size_t N>
consteval auto has_literal_byte() -> bool {
  return N < Entry::view().size() && N < literal_bound<Entry>();
}

template <class... Entries>
consteval auto compatibility_unique() -> bool {
  constexpr std::array<std::string_view, sizeof...(Entries)> views{std::remove_cvref_t<Entries>::view()...};
  return unique_views(views, sorted_indices(views));
}

template <class Tuple, std::size_t Index>
using compatibility_entry =
    std::remove_cvref_t<std::tuple_element_t<Index, Tuple>>;

template <std::size_t Index, class Tuple>
META_MATCH_ALWAYS_INLINE auto compatibility_leaf(std::string_view c, Tuple& a)
    -> bool {
  constexpr auto expected = compatibility_entry<Tuple, Index>::view();
  if (c != expected) {
    return false;
  }
  std::get<Index>(a)();
  return true;
}

template <class Tuple, std::size_t N, auto Indices>
struct compatibility_node {
  static constexpr auto counts = []() {
    std::array<std::size_t, 256> result{};
    [&]<std::size_t... J>(std::index_sequence<J...>) {
      ([&]() {
        using entry = compatibility_entry<Tuple, Indices[J]>;
        if constexpr (has_literal_byte<entry, N>()) {
          ++result[static_cast<unsigned char>(entry::literal()[N])];
        }
      }(), ...);
    }(std::make_index_sequence<Indices.size()>{});
    return result;
  }();

  template <unsigned char Byte>
  static consteval auto candidates() {
    std::array<std::size_t, counts[Byte]> result{};
    std::size_t out = 0;
    [&]<std::size_t... J>(std::index_sequence<J...>) {
      ([&]() {
        using entry = compatibility_entry<Tuple, Indices[J]>;
        if constexpr (has_literal_byte<entry, N>()) {
          if constexpr (static_cast<unsigned char>(entry::literal()[N]) == Byte) {
            result[out++] = Indices[J];
          }
        }
      }(), ...);
    }(std::make_index_sequence<Indices.size()>{});
    return result;
  }
};

template <std::size_t N, auto Indices, class Tuple>
META_MATCH_ALWAYS_INLINE auto dispatch_compatibility(std::string_view c, Tuple& a)
    -> bool {
  if (c.size() == N) {
    // The old terminal length test alone could accept an unchecked prefix.
    // A terminal must also pass complete equality against Entry::view().
    return [&]<std::size_t... J>(std::index_sequence<J...>) {
      return ([&]() -> bool {
        using entry = compatibility_entry<Tuple, Indices[J]>;
        if constexpr (entry::view().size() == N) {
          return compatibility_leaf<Indices[J]>(c, a);
        }
        return false;
      }() || ... || false);
    }(std::make_index_sequence<Indices.size()>{});
  }
  if (c.size() < N) {
    return false;
  }
  using node = compatibility_node<Tuple, N, Indices>;
#define META_MATCH_DETAIL_COMPAT(C)                                     \
  case C: {                                                            \
    if constexpr (node::counts[C] != 0) {                              \
      constexpr auto next = node::template candidates<C>();            \
      if constexpr (next.size() == 1) {                                \
        return compatibility_leaf<next[0]>(c, a);                      \
      } else {                                                         \
        return dispatch_compatibility<N + 1, next>(c, a);              \
      }                                                                \
    } else {                                                           \
      return false;                                                    \
    }                                                                  \
  }
  // Sequential literal routing preserves the old custom-entry semantics;
  // neither view lengths nor view bytes are substituted as routing keys.
  switch (static_cast<unsigned char>(c[N])) {
    META_MATCH_DETAIL_BYTES(META_MATCH_DETAIL_COMPAT)
  }
#undef META_MATCH_DETAIL_COMPAT
  return false;
}

template <class... Entries>
META_MATCH_ALWAYS_INLINE auto dispatch_canonical(std::string_view input,
                                                 std::tuple<Entries...>& handlers) -> bool {
  using metadata = key_metadata<std::remove_cvref_t<Entries>::literal()...>;
  no_commit commit;
  const auto index = radix_index<-1, metadata>(input);
  return invoke_index<metadata>(index, handlers, commit, std::index_sequence_for<Entries...>{});
}

template <class... Entries>
META_MATCH_ALWAYS_INLINE auto dispatch(std::string_view c, std::tuple<Entries...>& a)
    -> bool {
  if constexpr (std::conjunction_v<canonical_entry<std::remove_cvref_t<Entries>>...>) {
    return dispatch_canonical(c, a);
  } else {
    static_assert(compatibility_unique<Entries...>(), "duplicated meta::match key");
    constexpr auto indices = []() {
      std::array<std::size_t, sizeof...(Entries)> result{};
      for (std::size_t i = 0; i < result.size(); ++i) {
        result[i] = i;
      }
      return result;
    }();
    return dispatch_compatibility<0, indices>(c, a);
  }
}

#undef META_MATCH_DETAIL_BYTES
#undef META_MATCH_DETAIL_16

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

// Match a delimited key at the start of input. Commit receives the key length
// (excluding the terminator) immediately before the handler is invoked.
template <char Terminator, class Commit, StringLiteral... Keys, class... Fns>
META_MATCH_ALWAYS_INLINE auto match_terminated(
    std::string_view input, std::tuple<Handler<Keys, Fns>...>& handlers,
    Commit commit) -> bool {
  using metadata = detail::key_metadata<Keys...>;
  const std::size_t idx =
      detail::radix_index<static_cast<unsigned char>(Terminator), metadata>(input);
  return detail::invoke_index<metadata>(
      idx, handlers, commit, std::make_index_sequence<sizeof...(Keys)>{});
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
