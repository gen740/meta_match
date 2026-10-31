// Shared compile-driver corpus and observable handler work. Not a public API.
#pragma once

#include <array>
#include <cstddef>
#include <string_view>
#include <tuple>
#include <utility>

// Keep order, spelling, and handler tags identical in every strategy.
#define CT_KEYS(X) \
  X("00", 0) \
  X("01", 1) \
  X("02", 2) \
  X("03", 3) \
  X("04", 4) \
  X("05", 5) \
  X("06", 6) \
  X("07", 7) \
  X("08", 8) \
  X("09", 9) \
  X("10", 10) \
  X("11", 11) \
  X("12", 12) \
  X("13", 13) \
  X("14", 14) \
  X("15", 15) \
  X("16", 16) \
  X("17", 17) \
  X("18", 18) \
  X("19", 19) \
  X("20", 20) \
  X("21", 21) \
  X("22", 22) \
  X("23", 23) \
  X("24", 24) \
  X("25", 25) \
  X("26", 26) \
  X("27", 27) \
  X("28", 28) \
  X("29", 29) \
  X("30", 30) \
  X("31", 31) \
  X("32", 32) \
  X("33", 33) \
  X("34", 34) \
  X("35", 35) \
  X("36", 36) \
  X("37", 37) \
  X("38", 38) \
  X("39", 39) \
  X("40", 40) \
  X("41", 41) \
  X("42", 42) \
  X("43", 43) \
  X("44", 44) \
  X("45", 45) \
  X("46", 46) \
  X("47", 47) \
  X("48", 48) \
  X("49", 49) \
  X("50", 50) \
  X("51", 51) \
  X("52", 52) \
  X("53", 53) \
  X("54", 54) \
  X("55", 55) \
  X("56", 56) \
  X("57", 57) \
  X("58", 58) \
  X("59", 59) \
  X("60", 60) \
  X("61", 61) \
  X("62", 62) \
  X("63", 63) \
  X("64", 64) \
  X("65", 65) \
  X("66", 66) \
  X("67", 67) \
  X("68", 68) \
  X("69", 69) \
  X("70", 70) \
  X("71", 71) \
  X("72", 72) \
  X("73", 73) \
  X("74", 74) \
  X("75", 75) \
  X("76", 76) \
  X("77", 77) \
  X("78", 78) \
  X("79", 79) \
  X("80", 80) \
  X("81", 81) \
  X("82", 82) \
  X("83", 83) \
  X("84", 84) \
  X("85", 85) \
  X("86", 86) \
  X("87", 87) \
  X("88", 88) \
  X("89", 89) \
  X("90", 90) \
  X("91", 91) \
  X("92", 92) \
  X("93", 93) \
  X("94", 94) \
  X("95", 95) \
  X("96", 96) \
  X("97", 97) \
  X("98", 98) \
  X("99", 99)

#if defined(_MSC_VER)
#define CT_NOINLINE __declspec(noinline)
#elif defined(__GNUC__) || defined(__clang__)
#define CT_NOINLINE __attribute__((noinline))
#else
#define CT_NOINLINE
#endif

namespace ct_fixture {
#define CT_KEY_VIEW(key, index) std::string_view{key},
inline constexpr std::array<std::string_view, 100> kKeys{
    CT_KEYS(CT_KEY_VIEW)
};
#undef CT_KEY_VIEW

inline volatile std::size_t g_tag = 0;
inline volatile std::size_t g_calls = 0;
inline volatile std::size_t g_sink = 0;
inline volatile unsigned g_matches = 0;

template <std::size_t I> struct BenchFn {
  void operator()() const noexcept {
    g_tag = I + 1;
    g_calls = g_calls + 1;
    g_sink = g_sink + I + 1;
  }
};

template <std::size_t... I>
auto make_commands_impl(std::index_sequence<I...>) {
  return std::tuple{BenchFn<I>{}...};
}
using commands_t = decltype(make_commands_impl(
    std::make_index_sequence<kKeys.size()>{}));
inline auto make_commands() -> commands_t {
  return make_commands_impl(std::make_index_sequence<kKeys.size()>{});
}

// Mutable externally visible inputs; noinline dispatch wrappers prevent main
// from replacing lookup with the result for these initial values (without LTO).
inline std::string_view kHit0 = "03";
inline std::string_view kHit1 = "26";
inline std::string_view kMiss = "0a";

template <class Dispatch>
int run_queries(Dispatch dispatch) {
  const bool hit0 = dispatch(kHit0);
  const bool hit1 = dispatch(kHit1);
  const bool miss = dispatch(kMiss);
  g_matches = unsigned(hit0) | (unsigned(hit1) << 1) | (unsigned(miss) << 2);
  // Exit status and volatile stores retain both bool and handler observables.
  return g_matches == 3 && g_tag == 27 && g_calls == 2 && g_sink == 31 ? 0 : 1;
}
} // namespace ct_fixture
