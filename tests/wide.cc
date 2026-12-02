// Cross both the former 255-key benchmark and Clang's default fold depth.
#include "meta_match.hh"

template <std::size_t I>
consteval auto key() {
  auto value = meta_match::StringLiteral("000");
  value.value[0] += I / 100;
  value.value[1] += I / 10 % 10;
  value.value[2] += I % 10;
  return value;
}

template <std::size_t... I>
auto verify(std::index_sequence<I...>) -> bool {
  std::size_t selected = sizeof...(I);
  auto handlers = std::tuple{meta_match::make_handler<key<I>()>([&] { selected = I; })...};
  for (auto i : {0u, 127u, 128u, 255u, 256u}) {
    const char spelling[]{static_cast<char>('0' + i / 100),
                          static_cast<char>('0' + (i / 10) % 10),
                          static_cast<char>('0' + i % 10)};
    if (!meta_match::match({spelling, 3}, handlers) || selected != i) return false;
  }
  return !meta_match::match("999", handlers);
}

auto main() -> int { return verify(std::make_index_sequence<257>{}) ? 0 : 1; }
