// Verified-index adapters. The published run instantiates the upstream headers.
#pragma once
#ifdef LOOKUP_ORACLE
#include <glaze/core/opts.hpp>
#include <glaze/core/reflect.hpp>
#include <glaze/util/compare.hpp>
#else
#include "glaze_unsized.hh"
#endif

namespace glaze_bench {
#ifdef LOOKUP_ORACLE
namespace api = glz;
constexpr auto format = glz::JSON;
template <auto& Keys> using Schema = glz::keys_wrapper<Keys>;
#else
namespace api = lookup_glaze;
constexpr auto format = 0;
template <auto& Keys> using Schema = lookup_glaze::schema<Keys>;
#endif

template <auto& Keys>
auto sized(std::string_view key) -> std::size_t {
   using T = Schema<Keys>;
   constexpr auto& info = api::hash_info<T>;
   const char* it = key.empty() ? "" : key.data();
   const auto i = api::decode_hash_with_size<format, T, info, info.type>::op(it, it + key.size(), key.size());
   return i < Keys.size() && Keys[i] == key ? i : Keys.size();
}

// Mirrors the hash branch of json/read.hpp through decode_index's key check.
// Input starts just after the opening quote in an object field.
template <auto& Keys>
auto field(std::string_view& tail) -> std::size_t {
   using T = Schema<Keys>;
   constexpr auto n = Keys.size();
   if (tail.empty()) return n;
   const char* it = tail.data();
   std::size_t index = 0;
   if constexpr (n > 1) {
      constexpr auto& info = api::hash_info<T>;
      index = api::decode_hash<format, T, info, info.type>::op(it, it + tail.size());
      if (index >= n) [[unlikely]] return n;
   }
   auto verify = [&]<std::size_t I>() {
      static constexpr auto key = Keys[I];
#ifdef LOOKUP_ORACLE
      static constexpr auto spelling = glz::join_v<key, glz::chars<"\"">>;
#else
      static constexpr auto bytes = [] {
         std::array<char, key.size() + 1> result{};
         std::copy(key.begin(), key.end(), result.begin());
         result.back() = '"';
         return result;
      }();
      static constexpr std::string_view spelling{bytes.data(), bytes.size()};
#endif
      if (tail.size() > spelling.size() && api::comparitor<spelling>(it)) [[likely]] {
         tail.remove_prefix(spelling.size());
      }
      else index = n;
   };
   if constexpr (n == 2) {
      if (index == 0) verify.template operator()<0>();
      else verify.template operator()<1>();
   }
   else api::visit<n>(verify, index);
   return index;
}
} // namespace glaze_bench
