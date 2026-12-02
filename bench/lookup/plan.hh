// Compiled once per fixture, outside timed regions.
#include "glaze_lookup.hh"
#include "meta_match.hh"
#include <iostream>
#include <string>
#ifdef LOOKUP_ORACLE
#include <glaze/core/opts.hpp>
#include <glaze/core/reflect.hpp>
#endif

#ifdef LOOKUP_ORACLE
template <auto& Keys>
auto agrees_with_upstream() -> bool {
  using original = glz::keys_wrapper<Keys>;
  static constexpr auto& info = glz::hash_info<original>;
  if constexpr (info.type != glz::hash_type::invalid) {
    auto check = [](std::string_view q) {
      const char* p = q.empty() ? "" : q.data();
      auto id = glz::decode_hash_with_size<glz::JSON, original, info, info.type>::op(
          p, p + q.size(), q.size());
      if (id >= Keys.size() || Keys[id] != q) id = Keys.size();
      return id == lookup_glaze::lookup<Keys>(q);
    };
    if (!check({})) return false;
    for (auto key : Keys) {
      if (!check(key)) return false;
      for (std::size_t n = 0; n <= key.size(); ++n) {
        if (!check(key.substr(0, n))) return false;
        auto mutant = std::string(key);
        mutant.insert(n, 1, '\0');
        if (!check(mutant)) return false;
        if (n < key.size()) {
          mutant = key;
          for (unsigned c = 0; c < 256; ++c) {
            mutant[n] = static_cast<char>(c);
            if (!check(mutant)) return false;
          }
        }
      }
    }
  }
  return true;
}
#endif

int main() {
  using port = lookup_glaze::schema<keys>;
  constexpr auto& info = lookup_glaze::hash_info<port>;
  constexpr auto& plan = lookup_glaze::keys_info<port>;
#ifdef LOOKUP_ORACLE
  using original = glz::keys_wrapper<keys>;
  constexpr auto& ref = glz::keys_info<original>;
  static_assert(static_cast<int>(ref.type) == static_cast<int>(plan.type));
  static_assert(ref.seed == plan.seed && ref.unique_index == plan.unique_index &&
                ref.sized_hash == plan.sized_hash && ref.front_hash_bytes == plan.front_hash_bytes &&
                ref.min_length == plan.min_length && ref.max_length == plan.max_length);
  static_assert(glz::hash_info<original>.table == info.table);
  if (!agrees_with_upstream<keys>()) return 1;
#endif
  using enum lookup_glaze::hash_type;
  switch (plan.type) {
#define LOOKUP_PLAN(x) case x: std::cout << #x; break
    LOOKUP_PLAN(invalid); LOOKUP_PLAN(single_element); LOOKUP_PLAN(mod4);
    LOOKUP_PLAN(xor_mod4); LOOKUP_PLAN(minus_mod4); LOOKUP_PLAN(unique_index);
    LOOKUP_PLAN(three_element_unique_index); LOOKUP_PLAN(unique_per_length);
    LOOKUP_PLAN(front_hash); LOOKUP_PLAN(full_flat);
#undef LOOKUP_PLAN
  }
  using prefix = meta_match::detail::radix_prefix<fixture_metadata>;
  if constexpr (prefix::enabled) {
    std::cout << ",radix," << prefix::plan.slots << ',' << prefix::largest << ',';
    for (std::size_t i = 0; i < prefix::plan.used; ++i) {
      if (i) std::cout << ' ';
      std::cout << prefix::plan.digits[i].pos;
    }
  } else {
    std::cout << ",branches,0,0,";
  }
}
