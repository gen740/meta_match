#ifdef USE_CURRENT_META_MATCH
#include "../../meta_match.hh"
using meta_match::make_handler;
using meta_match::match;
#else
#include "meta_match.hh"
#endif

#include <iostream>
#include <string_view>
#include <tuple>

auto main() -> int {
  std::string_view selected;
  auto handlers = std::tuple{
      make_handler<"cat">([&] { selected = "cat"; }),
      make_handler<"cut">([&] { selected = "cut"; }),
      make_handler<"cup">([&] { selected = "cup"; })};

  for (std::string_view input : {"cat", "cut", "cup", "car", "cu", "cups", ""}) {
    selected = {};
    const bool hit = match(input, handlers);
    const bool expected = input == "cat" || input == "cut" || input == "cup";
    if (hit != expected || selected != (expected ? input : std::string_view{})) return 1;
    std::cout << '"' << input << "\" -> " << (hit ? selected : "miss") << '\n';
  }
}
