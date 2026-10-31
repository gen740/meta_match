// Dependency-free C++20 contract tests. Checks remain active with NDEBUG.
#include "meta_match.hh"

#include <array>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

#if (defined(__unix__) || defined(__APPLE__)) && !defined(META_MATCH_NO_GUARD_PAGES)
#include <sys/mman.h>
#include <unistd.h>
#if defined(MAP_ANONYMOUS)
#define MM_TEST_GUARD_PAGES 1
#elif defined(MAP_ANON)
#define MM_TEST_GUARD_PAGES 1
#define MAP_ANONYMOUS MAP_ANON
#endif
#endif

namespace {
using meta_match::make_handler;
using meta_match::match;
std::size_t checks = 0;
void check(bool condition, const char* message) {
  ++checks;
  if (!condition) {
    std::cerr << "FAIL: " << message << " (check " << checks << ")\n";
    std::exit(1);
  }
}
struct Log {
  int id = -1;
  int calls = 0;
};
struct Hit {
  Log* log;
  int id;
  void operator()() { log->id = id; ++log->calls; }
};

template<class Tuple>
auto keys_of(Tuple& tuple) {
  return std::apply([](auto&... entries) {
    return std::array<std::string_view, sizeof...(entries)>{
        std::remove_cvref_t<decltype(entries)>::view()...};
  }, tuple);
}

template<class Tuple>
void oracle(std::string_view input, Tuple& tuple, Log& log) {
  // IDs are tuple indices, not hashes or sums: wrong dispatch cannot collide.
  const auto keys = keys_of(tuple);
  int expected = -1;
  for (std::size_t i = 0; i < keys.size(); ++i) {
    if (input == keys[i]) {
      check(expected == -1, "test fixture contains duplicate keys");
      expected = static_cast<int>(i);
    }
  }
  log = {};
  const bool found = match(input, tuple);
  check(found == (expected >= 0), "lookup disagrees with linear oracle");
  check(log.calls == (expected >= 0 ? 1 : 0), "wrong number of handler calls");
  check(log.id == expected, "wrong handler identity or side effect on miss");
}

// Stable PRNG with reproducible results on every standard library.
std::uint64_t random_state = 0xdad1beef93e71245ULL;
std::uint64_t random_word() {
  random_state ^= random_state << 13;
  random_state ^= random_state >> 7;
  random_state ^= random_state << 17;
  return random_state;
}

template<class Tuple>
void mutations(Tuple& tuple, Log& log, bool exhaustive_bytes = true) {
  oracle({}, tuple, log); // default string_view: nullptr, zero length
  for (const auto key : keys_of(tuple)) {
    oracle(key, tuple, log);
    // Every prefix (including empty), every suffix and an extra trailing byte.
    for (std::size_t i = 0; i <= key.size(); ++i) {
      oracle(key.substr(0, i), tuple, log);
      oracle(key.substr(i), tuple, log);
    }
    std::string input(key);
    for (unsigned int b : {0U, 1U, 127U, 128U, 255U}) {
      input.assign(key);
      input.push_back(static_cast<char>(b));
      oracle(input, tuple, log);
    }
    // All 256 substitutions at every position, not only the planner's byte.
    if (exhaustive_bytes) {
      input.assign(key);
      for (std::size_t i = 0; i < key.size(); ++i) {
        const char original = input[i];
        for (unsigned int b = 0; b < 256; ++b) {
          input[i] = static_cast<char>(b);
          oracle(input, tuple, log);
        }
        input[i] = original;
      }
    }
    for (std::size_t i = 0; i < key.size(); ++i) {
      input.assign(key);
      input.erase(i, 1);
      oracle(input, tuple, log);
      input.assign(key);
      input.insert(i, 1, static_cast<char>(random_word()));
      oracle(input, tuple, log);
    }
  }
  const auto keys = keys_of(tuple);
  for (unsigned int trial = 0; trial < 6000; ++trial) {
    std::string input;
    if constexpr (std::tuple_size_v<Tuple> != 0) {
      if ((trial % 2) == 0) {
        input.assign(keys[random_word() % keys.size()]);
        if (!input.empty())
          input[random_word() % input.size()] = static_cast<char>(random_word());
      } else {
        input.resize(random_word() % 180);
        for (auto& byte : input) byte = static_cast<char>(random_word());
      }
    } else {
      input.resize(random_word() % 30);
      for (auto& byte : input) byte = static_cast<char>(random_word());
    }
    oracle(input, tuple, log);
  }
}

constexpr char long_a[] =
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaA";
constexpr char long_b[] =
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaB";
constexpr char long_prefix[] =
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
static_assert(sizeof(long_a) - 1 > 64);

template<std::size_t Length>
consteval auto repeated_key() {
  char value[Length + 1]{};
  for (std::size_t i = 0; i < Length; ++i) value[i] = 'q';
  return meta_match::StringLiteral{value};
}

auto mixed_handlers(Log& log) {
  // Equal-length clusters distinguish late/early bytes, with prefixes and NULs.
  return std::tuple{
      make_handler<"">(Hit{&log, 0}),
      make_handler<"a">(Hit{&log, 1}),
      make_handler<"ab">(Hit{&log, 2}),
      make_handler<"abc">(Hit{&log, 3}),
      make_handler<"abcd">(Hit{&log, 4}),
      make_handler<"abce">(Hit{&log, 5}),
      make_handler<"abcf">(Hit{&log, 6}),
      make_handler<"xbcf">(Hit{&log, 7}),
      make_handler<"\0">(Hit{&log, 8}),
      make_handler<"\0a">(Hit{&log, 9}),
      make_handler<"a\0">(Hit{&log, 10}),
      make_handler<"a\0b">(Hit{&log, 11}),
      make_handler<"\x01\x1f\x7f\x80\xff">(Hit{&log, 12}),
      make_handler<long_a>(Hit{&log, 13}),
      make_handler<long_b>(Hit{&log, 14}),
      make_handler<long_prefix>(Hit{&log, 15}),
      make_handler<"01234567">(Hit{&log, 16}),
      make_handler<"01234568">(Hit{&log, 17}),
      make_handler<"01234569">(Hit{&log, 18}),
      make_handler<"01234570">(Hit{&log, 19}),
      make_handler<"same-middle-a">(Hit{&log, 20}),
      make_handler<"same-middle-b">(Hit{&log, 21}),
      make_handler<"same-middle-c">(Hit{&log, 22}),
      make_handler<repeated_key<63>()>(Hit{&log, 23}),
      make_handler<repeated_key<64>()>(Hit{&log, 24}),
      make_handler<repeated_key<65>()>(Hit{&log, 25})};
}

template<unsigned int Byte>
consteval auto byte_key() {
  const char value[] = {static_cast<char>(Byte), '\0'};
  return meta_match::StringLiteral{value};
}
consteval auto all_bytes_key() {
  char value[257]{};
  for (unsigned int i = 0; i < 256; ++i) value[i] = static_cast<char>(i);
  return meta_match::StringLiteral{value};
}

template<unsigned int Base, std::size_t... I>
void byte_group(std::index_sequence<I...>) {
  Log log;
  auto handlers = std::tuple{
      make_handler<byte_key<Base + I>()>(Hit{&log, static_cast<int>(I)})...};
  // Every possible byte against every group: hits and nearby misses.
  for (unsigned int b = 0; b < 256; ++b) {
    const char byte = static_cast<char>(b);
    oracle(std::string_view(&byte, 1), handlers, log);
    const char doubled[] = {byte, byte};
    oracle(std::string_view(doubled, 2), handlers, log);
  }
  oracle({}, handlers, log);
}

template<std::size_t... I>
void all_byte_groups(std::index_sequence<I...>) {
  // Sixteen small tuples avoid a very large std::tuple's compile-time overhead.
  (byte_group<16 * I>(std::make_index_sequence<16>{}), ...);
}

struct MoveOnly {
  std::unique_ptr<int> state = std::make_unique<int>(0);
  Log* log;
  explicit MoveOnly(Log& value) : log(&value) {}
  MoveOnly(MoveOnly&&) = default;
  MoveOnly(const MoveOnly&) = delete;
  void operator()() & { ++*state; log->id = *state; ++log->calls; }
};
struct CopyTracked {
  int* copies;
  int* calls;
  CopyTracked(int& copy_count, int& call_count) : copies(&copy_count), calls(&call_count) {}
  CopyTracked(const CopyTracked& other) : copies(other.copies), calls(other.calls) { ++*copies; }
  CopyTracked(CopyTracked&&) = default;
  void operator()() { ++*calls; }
};
struct Marker {};

// These generic entries deliberately do not use Handler. view() is the
// authoritative exact key, and the stored callable is usable through const refs.
template<meta_match::StringLiteral Literal, meta_match::StringLiteral View>
struct CustomEntry {
  Log* log;
  int id;
  static constexpr auto literal() { return Literal; }
  static constexpr auto view() { return View.view(); }
  void operator()() const { log->id = id; ++log->calls; }
};
template<meta_match::StringLiteral View>
struct ArrayEntry {
  Log* log;
  int id;
  static constexpr auto literal() {
    return std::array<char, 5>{'f', 'o', 'r', 'e', '\0'};
  }
  static constexpr auto view() { return View.view(); }
  void operator()() const { log->id = id; ++log->calls; }
};

template<class Tuple>
void legacy(Tuple& handlers, Log& log) {
  auto refs = std::apply([](auto&... entries) {
    return std::forward_as_tuple(entries...);
  }, handlers);
  // Unconditional calls: removing either legacy overload must fail compilation.
  log = {};
  check(match<0>("abc", refs), "legacy match<0> hit");
  check(log.id == 3 && log.calls == 1, "legacy handler identity");
  log = {};
  check(!match<0>("abc!", refs), "legacy match<0> exactness");
  check(log.id == -1 && log.calls == 0, "legacy miss side effects");
  check(match<2>("abc", refs) && log.id == 3 && log.calls == 1,
        "legacy nonzero depth exact hit");
  log = {};
  check(!match<2>("xbc", refs) && log.calls == 0,
        "legacy depth still checks earlier bytes");
  check(!match<2>("a", refs) && log.calls == 0,
        "legacy input shorter than depth safely misses");
  check(!match<2>({}, refs) && log.calls == 0,
        "legacy null empty input shorter than depth safely misses");
  check(!match<200>("abc", refs) && log.calls == 0,
        "legacy excessive depth safely misses");

  auto single = make_handler<"ab">(Hit{&log, 0});
  auto terminal = std::tie(single);
  check(!match<2>("xb", terminal) && log.calls == 0 && log.id == -1,
        "legacy singleton terminal rejects wrong unchecked prefix");
  check(match<2>("ab", terminal) && log.calls == 1 && log.id == 0,
        "legacy singleton terminal exact hit");
  std::cout << "legacy match<0>/match<N>: mandatory coverage\n";
}

void helper_tests() {
  using A = CustomEntry<"a", "a">;
  using Zero = CustomEntry<"a\0", "a\0">;
  using AB = CustomEntry<"ab", "ab">;
  using Empty = CustomEntry<"", "">;
  // Reference/cv normalization must work without class static-member failures.
  constexpr auto first = meta_match::get_matched_array<0, 'a', const A&, Zero&, const AB, Empty&>();
  constexpr auto zeros = meta_match::get_matched_array<1, '\0', const A&, Zero&, const AB, Empty&>();
  constexpr auto ended = meta_match::get_matched_array<2, '\0', const A&, Zero&, const AB, Empty&>();
  static_assert(first == std::array<std::size_t, 3>{0, 1, 2});
  static_assert(zeros == std::array<std::size_t, 1>{1});
  static_assert(ended.empty());
  constexpr auto foreign = meta_match::get_matched_array<0, 'f', const ArrayEntry<"fore">&>();
  static_assert(foreign == std::array<std::size_t, 1>{0});
  Log log;
  const A a{&log, 0};
  Zero zero{&log, 1};
  const AB ab{&log, 2};
  Empty empty{&log, 3};
  auto refs = std::tie(a, zero, ab, empty);
  auto selected = meta_match::get_next_candidates<zeros.size(), zeros>(refs);
  static_assert(std::is_same_v<decltype(selected), std::tuple<Zero&>>);
  check(&std::get<0>(selected) == &zero, "helper retains exact selected object");
  check(match(std::string_view("a\0", 2), selected) && log.id == 1 && log.calls == 1,
        "helper selected tuple invokes original callable");
  log = {};
  constexpr std::array<std::size_t, 2> reorder{2, 0};
  auto ordered = meta_match::get_next_candidates<reorder.size(), reorder>(refs);
  static_assert(std::is_same_v<decltype(ordered), std::tuple<const AB&, const A&>>);
  check(&std::get<0>(ordered) == &ab && &std::get<1>(ordered) == &a,
        "helper reordering preserves const references");
  check(match("ab", ordered) && log.id == 2 && log.calls == 1,
        "helper const-callable reference dispatch");
  auto none = meta_match::get_next_candidates<ended.size(), ended>(refs);
  static_assert(std::tuple_size_v<decltype(none)> == 0);
  check(!match({}, none), "helper empty selection safely misses");
  const ArrayEntry<"fore"> array{&log, 4};
  auto foreign_refs = std::tie(array);
  auto array_selected = meta_match::get_next_candidates<foreign.size(), foreign>(foreign_refs);
  log = {};
  check(&std::get<0>(array_selected) == &array && match("fore", array_selected)
        && log.id == 4 && log.calls == 1, "array-like literal helper compatibility");
}

void callable_tests() {
  Log log;
  auto handlers = std::tuple{make_handler<"move">(MoveOnly{log})};
  check(match("move", handlers), "move-only mutable tuple hit");
  check(match("move", handlers), "move-only state persists");
  check(*std::get<0>(handlers).fn.state == 2 && log.calls == 2, "stateful handler identity");
  check(!match("mov", handlers) && log.calls == 2, "move-only miss");
  auto refs = std::tie(std::get<0>(handlers));
  check(match("move", refs), "reference tuple lvalue hit");
  check(match("move", std::tie(std::get<0>(handlers))), "reference tuple temporary hit");
  check(match("move", std::move(handlers)), "rvalue value tuple hit");
  check(*std::get<0>(handlers).fn.state == 5, "no copies or moves during matching");
  Log temporary_log;
  check(match("move", std::tuple{make_handler<"move">(MoveOnly{temporary_log})}),
        "temporary move-only tuple hit");
  check(temporary_log.calls == 1, "temporary callable identity");

  int copies = 0, calls = 0;
  auto tracked = std::tuple{make_handler<"copy">(CopyTracked{copies, calls})};
  const int baseline = copies;
  check(match("copy", tracked), "copy-tracked hit");
  check(!match("other", tracked), "copy-tracked miss");
  check(copies == baseline && calls == 1, "dispatch does not copy handlers");

  auto mutable_lambda = std::tuple{make_handler<"state">([n = 0, &log]() mutable {
    log.id = ++n; ++log.calls;
  })};
  log = {};
  check(match("state", mutable_lambda), "mutable lambda first hit");
  check(match("state", mutable_lambda), "mutable lambda second hit");
  check(log.id == 2 && log.calls == 2, "mutable lambda state retained");

  int throws = 0;
  auto throwing = std::tuple{
      make_handler<"throw">([&]() { ++throws; throw Marker{}; }),
      make_handler<"safe">([&]() { ++calls; })};
  check(!match("thro", throwing) && throws == 0, "throwing callable not called on miss");
  bool caught = false;
  try { (void)match("throw", throwing); }
  catch (const Marker&) { caught = true; }
  check(caught && throws == 1, "callable exception propagates exactly once");
  check(match("safe", throwing) && calls == 2, "tuple still usable after exception");
}

#ifdef MM_TEST_GUARD_PAGES
class GuardBuffer {
  void* mapping_ = MAP_FAILED;
  std::size_t page_ = 0;
 public:
  GuardBuffer() {
    const long size = sysconf(_SC_PAGESIZE);
    check(size > 0, "guard page size");
    page_ = static_cast<std::size_t>(size);
    mapping_ = mmap(nullptr, 3 * page_, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    check(mapping_ != MAP_FAILED, "guard page allocation");
    check(mprotect(data(), page_, PROT_READ | PROT_WRITE) == 0, "guard page protection");
  }
  GuardBuffer(const GuardBuffer&) = delete;
  ~GuardBuffer() { if (mapping_ != MAP_FAILED) munmap(mapping_, 3 * page_); }
  char* data() { return static_cast<char*>(mapping_) + page_; }
  std::string_view place(std::string_view input, bool at_end) {
    check(input.size() <= page_, "guard fixture fits one page");
    char* start = data() + (at_end ? page_ - input.size() : 0);
    if (!input.empty()) std::memcpy(start, input.data(), input.size());
    return {start, input.size()}; // no NUL terminator or accessible tail at end
  }
};
#endif

template<class Tuple>
void guard_tests(Tuple& tuple, Log& log) {
#ifdef MM_TEST_GUARD_PAGES
  GuardBuffer buffer;
  for (const auto key : keys_of(tuple)) {
    for (std::size_t size = 0; size <= key.size(); ++size) {
      for (bool end : {false, true}) oracle(buffer.place(key.substr(0, size), end), tuple, log);
    }
    std::string changed(key);
    if (!changed.empty()) {
      changed.back() = static_cast<char>(static_cast<unsigned char>(changed.back()) ^ 0xffU);
      for (bool end : {false, true}) oracle(buffer.place(changed, end), tuple, log);
    }
  }
  // Empty views may point into an entirely inaccessible page.
  oracle(buffer.place({}, true), tuple, log);
  std::cout << "guard pages: covered (both ends, exact hits, prefixes, mutations, empty)\n";
#else
  (void)tuple;
  (void)log;
  std::cout << "guard pages: unavailable; portable functional checks still run\n";
#endif
}

void custom_entry_tests() {
  Log log;
  auto singleton = std::tuple{CustomEntry<"abc", "ab">{&log, 0}};
  check(match("ab", singleton) && log.id == 0 && log.calls == 1,
        "custom singleton uses view rather than literal length");
  log = {};
  check(!match("abc", singleton) && log.id == -1 && log.calls == 0,
        "custom singleton rejects literal spelling when view differs");
  mutations(singleton, log);
  guard_tests(singleton, log);
  auto mixed = std::tuple{
      CustomEntry<"abc", "ab">{&log, 0},
      CustomEntry<"xy", "xyz">{&log, 1},
      CustomEntry<"sentinel", "">{&log, 2},
      CustomEntry<"u\0suffix", "u\0">{&log, 3},
      ArrayEntry<"fore">{&log, 4},
      CustomEntry<"same", "same">{&log, 5},
      make_handler<"handler">(Hit{&log, 6})};
  mutations(mixed, log);
  guard_tests(mixed, log);
  for (const auto spelling : {"abc", "xy", "sentinel", "u"}) oracle(spelling, mixed, log);
  const CustomEntry<"abc", "ab"> shorter{&log, 0};
  const ArrayEntry<"fore"> foreign{&log, 1};
  const CustomEntry<"canon", "canon"> canonical{&log, 2};
  auto refs = std::tie(shorter, foreign, canonical);
  mutations(refs, log);
  guard_tests(refs, log);
  log = {};
  check(match("ab", std::tie(shorter)) && log.id == 0 && log.calls == 1,
        "temporary const-callable custom reference tuple");
  log = {};
  check(match<0>("ab", std::tie(shorter)) && log.id == 0 && log.calls == 1,
        "custom legacy match<0> honors view");
  log = {};
  check(match<2>("ab", std::tie(shorter)) && log.id == 0 && log.calls == 1,
        "custom legacy terminal honors view");
  log = {};
  check(!match<2>("xb", std::tie(shorter)) && log.calls == 0,
        "custom legacy terminal validates complete view");
  auto array_only = std::tuple{ArrayEntry<"fore">{&log, 0}};
  mutations(array_only, log);
  guard_tests(array_only, log);
  // A foreign literal has no StringLiteral::view() or StringLiteral NTTP type.
  // Even a longer authoritative view must be checked without literal indexing.
  auto longer_array = std::tuple{ArrayEntry<"forever">{&log, 0}};
  oracle("forever", longer_array, log);
  oracle("fore", longer_array, log);
  guard_tests(longer_array, log);
  std::cout << "custom view/foreign literal/const references: covered\n";
}

void exhaustive_small_inputs() {
  Log log;
  auto handlers = std::tuple{
      make_handler<"">(Hit{&log, 0}),
      make_handler<"\0">(Hit{&log, 1}),
      make_handler<"\xff">(Hit{&log, 2}),
      make_handler<"a\0">(Hit{&log, 3}),
      make_handler<"\0a">(Hit{&log, 4}),
      make_handler<"\x80\xff">(Hit{&log, 5}),
      make_handler<"aaa">(Hit{&log, 6})};
  constexpr std::array<unsigned int, 6> alphabet{0, 1, 'a', 127, 128, 255};
  // Every string of lengths 0..5 over the chosen binary/control alphabet.
  for (std::size_t length = 0, count = 1; length <= 5; ++length, count *= alphabet.size()) {
    for (std::size_t code = 0; code < count; ++code) {
      std::string input(length, '\0');
      auto value = code;
      for (char& byte : input) { byte = static_cast<char>(alphabet[value % alphabet.size()]); value /= alphabet.size(); }
      oracle(input, handlers, log);
    }
  }
}

// These implementation-specific assertions intentionally pin the final small
// cached PREFIX policy. Define META_MATCH_TEST_NO_PREFIX_DETAILS to run only
// public-contract tests against a header with different private internals.
#ifndef META_MATCH_TEST_NO_PREFIX_DETAILS
template<meta_match::StringLiteral... Keys>
using PrefixMetadata = meta_match::detail::key_metadata<Keys...>;

template<class... Entries>
consteval bool selected_prefix(const std::tuple<Entries...>*) {
  return PrefixMetadata<std::remove_cvref_t<Entries>::literal()...>::use_prefix;
}
template<class Tuple>
inline constexpr bool selected_prefix_v = selected_prefix(static_cast<Tuple*>(nullptr));

void prefix_policy_tests() {
  // Selection requires more than one first byte and strictly sparse density.
  static_assert(!PrefixMetadata<"", "a", "ab">::use_prefix);
  static_assert(!PrefixMetadata<"a", "b">::use_prefix);
  static_assert(!PrefixMetadata<"a", "e">::use_prefix); // 2*5 == span*2
  static_assert(PrefixMetadata<"a", "f">::use_prefix);  // just below density limit
  static_assert(!PrefixMetadata<"a0", "b0", "c0", "d0">::use_prefix);
  static_assert(PrefixMetadata<"a", "zabcdefghijklmno">::use_prefix); // 16 bytes
  static_assert(!PrefixMetadata<"a", "zabcdefghijklmnop">::use_prefix); // 17 bytes
  // LCP=3 is allowed, but any pair sharing four actual bytes is rejected,
  // even when the first-byte set is sparse and another group separates early.
  static_assert(PrefixMetadata<"abc", "abcX", "abcY", "z">::use_prefix);
  static_assert(!PrefixMetadata<"abcdX", "abcdY", "z">::use_prefix);
  static_assert(!PrefixMetadata<"\0abcX", "\0abcY", "z">::use_prefix);
  static_assert(!PrefixMetadata<"abcdefghX", "abcdefghY",
                               "zbcdefghX", "zbcdefghY">::use_prefix);
  using Sixteen = PrefixMetadata<"\x00", "\x10", "\x20", "\x30", "\x40", "\x50",
                                 "\x60", "\x70", "\x80", "\x90", "\xa0", "\xb0",
                                 "\xc0", "\xd0", "\xe0", "\xf0">;
  using Seventeen = PrefixMetadata<"\x00", "\x10", "\x20", "\x30", "\x40", "\x50",
                                   "\x60", "\x70", "\x80", "\x90", "\xa0", "\xb0",
                                   "\xc0", "\xd0", "\xe0", "\xf0", "x">;
  static_assert(Sixteen::key_count == 16 && Sixteen::use_prefix);
  static_assert(Seventeen::key_count == 17 && !Seventeen::use_prefix);

  // Cached children retain original (not sorted or subtuple-local) indices.
  // Ended keys must not count as actual NUL-byte candidates.
  using Binary = PrefixMetadata<"\xff\0", "\0x\0", "", "\x01z", "\0", "\xff",
                                "zaaa", "za", "\0x", "zaa", "\x80", "\x7f\0">;
  using Root = meta_match::detail::prefix_node<Binary, 0, Binary::prefix_indices>;
  static_assert(Binary::use_prefix && Root::terminal == 2);
  static_assert(Root::counts[0] == 3 && Root::counts[255] == 2);
  static_assert(Root::candidates<0> == std::array<std::size_t, 3>{1, 4, 8});
  static_assert(Root::candidates<255> == std::array<std::size_t, 2>{0, 5});
  using Zero = meta_match::detail::prefix_node<Binary, 1, Root::candidates<0>>;
  static_assert(Zero::terminal == 4 && Zero::counts[0] == 0 && Zero::counts['x'] == 2);
  using ZeroX = meta_match::detail::prefix_node<Binary, 2, Zero::candidates<'x'>>;
  static_assert(ZeroX::terminal == 8 && ZeroX::counts[0] == 1);
  static_assert(ZeroX::candidates<0> == std::array<std::size_t, 1>{1});
  using ASCII = PrefixMetadata<"z", "abcY", "", "abc", "abcX", "m-end">;
  using A = meta_match::detail::prefix_node<ASCII, 0, ASCII::prefix_indices>;
  using AB = meta_match::detail::prefix_node<ASCII, 1, A::candidates<'a'>>;
  using ABC = meta_match::detail::prefix_node<ASCII, 2, AB::candidates<'b'>>;
  using DepthThree = meta_match::detail::prefix_node<ASCII, 3, ABC::candidates<'c'>>;
  static_assert(DepthThree::terminal == 3 && DepthThree::counts['X'] == 1
                && DepthThree::counts['Y'] == 1);
  static_assert(DepthThree::candidates<'X'> == std::array<std::size_t, 1>{4});
  std::cout << "cached PREFIX policy/candidate/depth assertions: covered\n";
}
#else
void prefix_policy_tests() {
  std::cout << "cached PREFIX private assertions: explicitly disabled\n";
}
#endif

// Unlike the normal oracle, the legacy overload also imposes N as a lower
// length bound. Everything else must still compare the entire authoritative key.
template<std::size_t N, class Tuple>
void prefix_legacy_oracle(std::string_view input, Tuple& tuple, Log& log) {
  const auto keys = keys_of(tuple);
  int expected = -1;
  if (input.size() >= N) {
    for (std::size_t i = 0; i < keys.size(); ++i) {
      if (input == keys[i]) {
        check(expected == -1, "legacy PREFIX fixture contains duplicate keys");
        expected = static_cast<int>(i);
      }
    }
  }
  auto refs = std::apply([](auto&... entries) { return std::tie(entries...); }, tuple);
  log = {};
  const bool found = match<N>(input, refs);
  check(found == (expected >= 0), "legacy PREFIX disagrees with full-key oracle");
  check(log.calls == (expected >= 0 ? 1 : 0), "legacy PREFIX wrong call count");
  check(log.id == expected, "legacy PREFIX wrong identity or miss side effect");
}

template<class Tuple>
void prefix_legacy_tests(Tuple& tuple, Log& log) {
  auto exercise = [&](std::string_view input) {
    prefix_legacy_oracle<0>(input, tuple, log);
    prefix_legacy_oracle<2>(input, tuple, log);
    prefix_legacy_oracle<3>(input, tuple, log);
    prefix_legacy_oracle<4>(input, tuple, log);
    prefix_legacy_oracle<200>(input, tuple, log);
  };
  exercise({});
#ifdef MM_TEST_GUARD_PAGES
  GuardBuffer buffer;
#endif
  for (const auto key : keys_of(tuple)) {
    for (std::size_t size = 0; size <= key.size(); ++size) exercise(key.substr(0, size));
    // Includes unchecked bytes before N, terminal routes and singleton leaves.
    std::string changed(key);
    for (std::size_t i = 0; i < key.size(); ++i) {
      for (unsigned int byte = 0; byte < 256; ++byte) {
        changed[i] = static_cast<char>(byte);
        exercise(changed);
      }
      changed[i] = key[i];
    }
#ifdef MM_TEST_GUARD_PAGES
    for (std::size_t size = 0; size <= key.size(); ++size) {
      for (bool end : {false, true}) exercise(buffer.place(key.substr(0, size), end));
    }
    // Mutate each prefix byte while preserving the length of a real key.
    for (std::size_t i = 0; i < key.size(); ++i) {
      changed.assign(key);
      changed[i] = static_cast<char>(static_cast<unsigned char>(changed[i]) ^ 0xffU);
      for (bool end : {false, true}) exercise(buffer.place(changed, end));
    }
    exercise(buffer.place({}, true)); // inaccessible pointer, no byte load
#endif
  }
}

void prefix_callable_tests() {
  Log log;
  auto moving = std::tuple{make_handler<"abcY">(MoveOnly{log}),
                           make_handler<"abc">(MoveOnly{log}),
                           make_handler<"abcX">(MoveOnly{log}),
                           make_handler<"z">(MoveOnly{log})};
#ifndef META_MATCH_TEST_NO_PREFIX_DETAILS
  static_assert(selected_prefix_v<decltype(moving)>);
#endif
  const auto* terminal_state = std::get<1>(moving).fn.state.get();
  const auto* leaf_state = std::get<2>(moving).fn.state.get();
  check(match("abc", moving) && match("abcX", moving), "PREFIX move-only terminal/leaf hits");
  auto refs = std::apply([](auto&... entries) { return std::tie(entries...); }, moving);
  check(match<3>("abc", refs), "PREFIX move-only legacy terminal hit");
  check(match("abcX", std::tie(std::get<0>(moving), std::get<1>(moving),
                              std::get<2>(moving), std::get<3>(moving))),
        "PREFIX move-only temporary reference tuple");
  check(match("abc", std::move(moving)), "PREFIX move-only moved value tuple");
  check(!match("xbc", moving) && !match<3>("xbc", refs) && !match("abcX!", moving),
        "PREFIX move-only terminal/leaf misses");
  check(std::get<1>(moving).fn.state.get() == terminal_state && *terminal_state == 3
        && std::get<2>(moving).fn.state.get() == leaf_state && *leaf_state == 2
        && *std::get<0>(moving).fn.state == 0 && *std::get<3>(moving).fn.state == 0
        && log.calls == 5, "PREFIX invokes original move-only state without moving");
  Log temporary;
  check(match("z", std::tuple{make_handler<"a">(MoveOnly{temporary}),
                              make_handler<"z">(MoveOnly{temporary})})
        && temporary.calls == 1, "PREFIX temporary move-only value tuple");

  int copies = 0, calls = 0;
  auto tracked = std::tuple{make_handler<"abcY">(CopyTracked{copies, calls}),
                            make_handler<"abc">(CopyTracked{copies, calls}),
                            make_handler<"abcX">(CopyTracked{copies, calls}),
                            make_handler<"z">(CopyTracked{copies, calls})};
#ifndef META_MATCH_TEST_NO_PREFIX_DETAILS
  static_assert(selected_prefix_v<decltype(tracked)>);
#endif
  const int baseline = copies;
  auto tracked_refs = std::apply([](auto&... entries) { return std::tie(entries...); }, tracked);
  check(match("abc", tracked) && match("abcX", tracked_refs)
        && match<3>("abc", tracked_refs) && match("z", std::move(tracked)),
        "PREFIX copy-tracked terminal/leaf/reference/legacy/rvalue hits");
  check(!match("xbc", tracked) && !match<3>("xbc", tracked_refs)
        && !match("abcX!", tracked), "PREFIX copy-tracked misses");
  check(copies == baseline && calls == 4, "PREFIX matching never copies callable objects");
}

void cached_prefix_tests() {
  prefix_policy_tests();
  Log log;
  // Deliberately shuffled indices: byte sorting must not change handler IDs.
  // "abc" is a proof terminal at depth 3; "m-end" is an ordinary equality leaf.
  auto ascii = std::tuple{make_handler<"z">(Hit{&log, 0}),
                          make_handler<"abcY">(Hit{&log, 1}),
                          make_handler<"">(Hit{&log, 2}),
                          make_handler<"abc">(Hit{&log, 3}),
                          make_handler<"abcX">(Hit{&log, 4}),
                          make_handler<"m-end">(Hit{&log, 5})};
  auto binary = std::tuple{make_handler<"\xff\0">(Hit{&log, 0}),
                           make_handler<"\0x\0">(Hit{&log, 1}),
                           make_handler<"">(Hit{&log, 2}),
                           make_handler<"\x01z">(Hit{&log, 3}),
                           make_handler<"\0">(Hit{&log, 4}),
                           make_handler<"\xff">(Hit{&log, 5}),
                           make_handler<"zaaa">(Hit{&log, 6}),
                           make_handler<"za">(Hit{&log, 7}),
                           make_handler<"\0x">(Hit{&log, 8}),
                           make_handler<"zaa">(Hit{&log, 9}),
                           make_handler<"\x80">(Hit{&log, 10}),
                           make_handler<"\x7f\0">(Hit{&log, 11})};
#ifndef META_MATCH_TEST_NO_PREFIX_DETAILS
  static_assert(selected_prefix_v<decltype(ascii)> && selected_prefix_v<decltype(binary)>);
#endif
  mutations(ascii, log);
  mutations(binary, log);
  guard_tests(ascii, log);
  guard_tests(binary, log);
  prefix_legacy_tests(ascii, log);
  prefix_legacy_tests(binary, log);
  // No upfront length-membership filter: accepted first-byte paths must safely
  // reject arbitrary input lengths, including lengths beyond all policy keys.
#ifdef MM_TEST_GUARD_PAGES
  GuardBuffer buffer;
#endif
  for (const auto key : keys_of(binary)) {
    std::string extended(key);
    for (std::size_t size = key.size() + 1; size <= 40; ++size) {
      extended.push_back('\0');
      oracle(extended, binary, log);
#ifdef MM_TEST_GUARD_PAGES
      for (bool end : {false, true}) oracle(buffer.place(extended, end), binary, log);
#endif
    }
  }
  // Sparse first bytes alone are insufficient: both groups have an LCP of 8.
  auto deep = std::tuple{make_handler<"abcdefghX">(Hit{&log, 0}),
                         make_handler<"abcdefghY">(Hit{&log, 1}),
                         make_handler<"zbcdefghX">(Hit{&log, 2}),
                         make_handler<"zbcdefghY">(Hit{&log, 3})};
#ifndef META_MATCH_TEST_NO_PREFIX_DETAILS
  static_assert(!selected_prefix_v<decltype(deep)>);
#endif
  mutations(deep, log);
  guard_tests(deep, log);
  prefix_callable_tests();
  std::cout << "cached PREFIX: sparse ASCII/binary/terminals/bounds/legacy/callables covered\n";
}

} // namespace

int main() {
  Log log;
  std::tuple<> empty;
  mutations(empty, log);
  check(!match({}, std::tuple<>{}), "temporary empty tuple safely misses");
  guard_tests(empty, log);
  auto empty_key = std::tuple{make_handler<"">(Hit{&log, 0})};
  mutations(empty_key, log);
  guard_tests(empty_key, log);
  auto handlers = mixed_handlers(log);
  mutations(handlers, log);
  guard_tests(handlers, log);
  legacy(handlers, log);
  auto refs = std::apply([](auto&... entries) { return std::tie(entries...); }, handlers);
  for (const auto key : keys_of(handlers)) oracle(key, refs, log);
  auto binary = std::tuple{make_handler<all_bytes_key()>(Hit{&log, 0})};
  mutations(binary, log);
  guard_tests(binary, log);
  all_byte_groups(std::make_index_sequence<16>{});
  exhaustive_small_inputs();
  callable_tests();
  helper_tests();
  custom_entry_tests();
  cached_prefix_tests();
  std::cout << "PASS: " << checks << " active checks\n";
}
