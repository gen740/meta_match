// Untimed public-parser check, compiled per valid fixture against pinned Glaze.
#include <glaze/json/read.hpp>

#include "keys.hh"
#include "object_meta.hh"

#include <algorithm>
#include <stdexcept>
#include <string>

auto field_lookup(std::string_view& tail) -> std::size_t;

auto check(const std::string& key) -> void {
   const auto index = static_cast<std::size_t>(std::find(keys.begin(), keys.end(), key) - keys.begin());
   const auto json = "{\"" + key + "\":1}";
   OracleObject object{};
   auto error = glz::read_json(object, json);
   if (index < keys.size()) {
      std::array<int, keys.size()> expected{};
      expected[index] = 1;
      if (error || object.values != expected) throw std::runtime_error("wrong public parser field");
   }
   else if (error.ec != glz::error_code::unknown_key) {
      throw std::runtime_error("expected unknown_key");
   }
   auto tail = std::string_view(json).substr(2);
   const auto expected_tail = index < keys.size() ? tail.substr(key.size() + 1) : tail;
   if (field_lookup(tail) != index || tail != expected_tail) throw std::runtime_error("wrong field lookup");
}

auto main() -> int {
   check("");
   for (auto key : keys) {
      check(std::string(key));
      check(std::string(key.substr(0, key.size() - 1)));
      check(std::string(key) + "~");
      auto late = std::string(key);
      late.back() = '~';
      check(late);
   }
}
