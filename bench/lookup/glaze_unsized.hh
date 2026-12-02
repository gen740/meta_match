// Extracted from Glaze bc55f19. See LICENSE.glaze.
// reflect.hpp (unsized JSON decoder), bit.hpp, compare.hpp and for_each.hpp.
#pragma once
#include "glaze_lookup.hh"

#include <cassert>
#include <type_traits>
#include <utility>

namespace lookup_glaze {
   consteval uint64_t repeat_byte8(const uint8_t repeat) { return 0x0101010101010101ull * repeat; }

   // Byte-granular tests over a word, the SWAR technique from Mycroft's bit twiddling notes: a
   // byte that matches becomes zero after the xor, and a zero byte is the only one that borrows
   // into its own high bit. The result marks the low bit group of every match, so the first match
   // is the lowest set bit however many bytes matched.
   [[gnu::always_inline]] inline constexpr uint64_t has_zero(const uint64_t chunk) noexcept
   {
      return (((chunk - 0x0101010101010101ull) & ~chunk) & 0x8080808080808080ull);
   }

   [[gnu::always_inline]] inline constexpr uint64_t has_quote(const uint64_t chunk) noexcept
   {
      return has_zero(chunk ^ repeat_byte8('"'));
   }

   // Finds the closing quote of an object key, or nullptr when there is none where one could be.
   //
   // Bounded by the longest reflected key rather than by `end`: a key longer than that matches
   // nothing, so "not found" is already the right answer for the callers and there is no reason to
   // run off down the rest of the document looking for a quote. That bound is what makes an inline
   // scan the better choice over std::memchr, whose call overhead alone outweighs walking the two
   // or three words a key spans.
   template <size_t min_length, size_t max_length>
   [[gnu::always_inline]] inline constexpr const void* quote_memchr(auto&& it, auto end) noexcept
   {
      // A key shorter than min_length matches nothing either, so starting the scan there is safe:
      // it can only fail to find the quote, which is the answer such a key deserves.
      const size_t available = size_t(end - it);
      const size_t limit = available < max_length + 1 ? available : max_length + 1;
      size_t i = min_length < limit ? min_length : limit;

      if consteval {
         for (; i < limit; ++i) {
            if (it[i] == '"') {
               return it + i;
            }
         }
         return nullptr;
      }
      else {
         for (; limit - i >= 8; i += 8) {
            uint64_t chunk;
            std::memcpy(&chunk, it + i, 8);
            if constexpr (std::endian::native == std::endian::big) {
               chunk = std::byteswap(chunk);
            }
            const uint64_t test = has_quote(chunk);
            if (test) {
               return it + i + (size_t(std::countr_zero(test)) >> 3);
            }
         }
         for (; i < limit; ++i) {
            if (it[i] == '"') {
               return it + i;
            }
         }
         return nullptr;
      }
   }

   template <uint32_t Format, class T, auto HashInfo, hash_type Type>
   struct decode_hash;

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::single_element>
   {
      [[gnu::always_inline]] inline static constexpr size_t op(auto&& /*it*/, auto&& /*end*/) noexcept { return 0; }
   };

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::mod4>
   {
      [[gnu::always_inline]] inline static constexpr size_t op(auto&& it, auto&& /*end*/) noexcept { return uint8_t(*it) % 4; }
   };

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::xor_mod4>
   {
      static constexpr auto first_key_char = reflect<T>::keys[0][0];

      [[gnu::always_inline]] inline static constexpr size_t op(auto&& it, auto&& /*end*/) noexcept
      {
         return (uint8_t(*it) ^ first_key_char) % 4;
      }
   };

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::minus_mod4>
   {
      static constexpr auto first_key_char = reflect<T>::keys[0][0];

      [[gnu::always_inline]] inline static constexpr size_t op(auto&& it, auto&& /*end*/) noexcept
      {
         return (uint8_t(*it) - first_key_char) % 4;
      }
   };

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::unique_index>
   {
      static constexpr auto N = reflect<T>::size;
      static constexpr auto bsize = bucket_size(hash_type::unique_index, N);
      static constexpr auto uindex = HashInfo.unique_index;

      [[gnu::always_inline]] inline static constexpr size_t op(auto&& it, auto end) noexcept
      {
         if constexpr (HashInfo.sized_hash) {
            const auto* c = quote_memchr<HashInfo.min_length, HashInfo.max_length>(it, end);
            if (c) [[likely]] {
               const auto n = size_t(static_cast<std::decay_t<decltype(it)>>(c) - it);
               if (n == 0 || n > HashInfo.max_length || HashInfo.unique_index >= size_t(end - it)) [[unlikely]] {
                  return N; // error
               }

               const auto h = bitmix(uint16_t(it[HashInfo.unique_index]) | (uint16_t(n) << 8), HashInfo.seed);
               return HashInfo.table[h % bsize];
            }
            else [[unlikely]] {
               return N;
            }
         }
         else {
            if constexpr (N == 2) {
               if constexpr (uindex > 0) {
                  if (size_t(end - it) <= uindex) [[unlikely]] {
                     return N; // error
                  }
               }
               // Avoids using a hash table
               constexpr auto first_key_char = reflect<T>::keys[0][uindex];
               return size_t(bool(it[uindex] ^ first_key_char));
            }
            else {
               if constexpr (uindex > 0) {
                  if (size_t(end - it) <= uindex) [[unlikely]] {
                     return N; // error
                  }
               }
               return HashInfo.table[uint8_t(it[uindex])];
            }
         }
      }
   };

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::three_element_unique_index>
   {
      static constexpr auto N = reflect<T>::size;
      static constexpr auto uindex = HashInfo.unique_index;

      [[gnu::always_inline]] inline static constexpr size_t op(auto&& it, auto end) noexcept
      {
         if constexpr (uindex > 0) {
            if (size_t(end - it) <= uindex) [[unlikely]] {
               return N; // error
            }
         }
         // Avoids using a hash table
         constexpr auto first_key_char = reflect<T>::keys[0][uindex];
         return (uint8_t(it[uindex] ^ first_key_char) * HashInfo.seed) % 4;
      }
   };

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::front_hash>
   {
      static constexpr auto N = reflect<T>::size;
      static constexpr auto bsize = bucket_size(hash_type::front_hash, N);

      [[gnu::always_inline]] inline static constexpr size_t op(auto&& it, auto end) noexcept
      {
         if constexpr (HashInfo.front_hash_bytes == 2) {
            if (size_t(end - it) <= 2) [[unlikely]] {
               return N; // error
            }
            uint16_t h;
            if consteval {
               h = 0;
               for (size_t i = 0; i < 2; ++i) {
                  h |= static_cast<uint16_t>(static_cast<uint8_t>(it[i])) << (8 * i);
               }
            }
            else {
               std::memcpy(&h, it, 2);
               if constexpr (std::endian::native == std::endian::big) {
                  h = std::byteswap(h);
               }
            }
            return HashInfo.table[bitmix(h, HashInfo.seed) % bsize];
         }
         else if constexpr (HashInfo.front_hash_bytes == 4) {
            if (size_t(end - it) <= 4) [[unlikely]] {
               return N;
            }
            uint32_t h;
            if consteval {
               h = 0;
               for (size_t i = 0; i < 4; ++i) {
                  h |= static_cast<uint32_t>(static_cast<uint8_t>(it[i])) << (8 * i);
               }
            }
            else {
               std::memcpy(&h, it, 4);
               if constexpr (std::endian::native == std::endian::big) {
                  h = std::byteswap(h);
               }
            }
            return HashInfo.table[bitmix(h, HashInfo.seed) % bsize];
         }
         else if constexpr (HashInfo.front_hash_bytes == 8) {
            if (size_t(end - it) <= 8) [[unlikely]] {
               return N;
            }
            uint64_t h;
            if consteval {
               h = 0;
               for (size_t i = 0; i < 8; ++i) {
                  h |= static_cast<uint64_t>(static_cast<uint8_t>(it[i])) << (8 * i);
               }
            }
            else {
               std::memcpy(&h, it, 8);
               if constexpr (std::endian::native == std::endian::big) {
                  h = std::byteswap(h);
               }
            }
            return HashInfo.table[rich_bitmix(h, HashInfo.seed) % bsize];
         }
         else {
            static_assert(false_v<T>, "invalid hash algorithm");
         }
      }
   };

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::unique_per_length>
   {
      static constexpr auto N = reflect<T>::size;
      static constexpr auto bsize = bucket_size(hash_type::unique_per_length, N);

      [[gnu::always_inline]] inline static constexpr size_t op(auto&& it, auto end) noexcept
      {
         const auto* c = quote_memchr<HashInfo.min_length, HashInfo.max_length>(it, end);
         if (c) [[likely]] {
            const auto n = uint8_t(static_cast<std::decay_t<decltype(it)>>(c) - it);
            const auto pos = per_length_info<T>.unique_index[n];
            if (size_t(end - it) <= pos) [[unlikely]] {
               return N; // error
            }
            const auto h = bitmix(uint16_t(it[pos]) | (uint16_t(n) << 8), HashInfo.seed);
            return HashInfo.table[h % bsize];
         }
         else [[unlikely]] {
            return N;
         }
      }
   };

   template <class T, auto HashInfo>
   struct decode_hash<0, T, HashInfo, hash_type::full_flat>
   {
      static constexpr auto N = reflect<T>::size;
      static constexpr auto bsize = bucket_size(hash_type::full_flat, N);
      static constexpr auto min_length = HashInfo.min_length;
      static constexpr auto max_length = HashInfo.max_length;
      static constexpr auto length_range = max_length - min_length;

      [[gnu::always_inline]] inline static constexpr size_t op(auto&& it, auto end) noexcept
      {
         // Bounds checks ensure we can safely read the string content and determine its length.
         // Note: This is used for both object keys and enum values, so we cannot assume
         // extra characters exist after the closing quote (e.g., standalone enum: "value")

         if constexpr (length_range == 0) {
            if (size_t(end - it) <= min_length) [[unlikely]] {
               return N;
            }
            const auto h = full_hash<HashInfo.min_length, HashInfo.max_length, HashInfo.seed>(it, min_length);
            return HashInfo.table[h % bsize];
         }
         else {
            if constexpr (length_range == 1) {
               // Bound before forming the pointer, not after: `it + min_length` is undefined once it
               // runs past one-past-the-end, whether or not it is dereferenced, and a key shorter
               // than min_length gets here. The test is the same one, written as a count.
               if ((end - it) <= std::ptrdiff_t(min_length)) [[unlikely]] {
                  return N;
               }
               const auto* const quote = it + min_length; // in bounds, and readable

               const auto n = min_length + uint8_t(*quote != '"');
               const auto h = full_hash<HashInfo.min_length, HashInfo.max_length, HashInfo.seed>(it, n);
               return HashInfo.table[h % bsize];
            }
            else {
               const auto* c = quote_memchr<HashInfo.min_length, HashInfo.max_length>(it, end);
               if (c) [[likely]] {
                  const auto n = uint8_t(static_cast<std::decay_t<decltype(it)>>(c) - it);
                  const auto h = full_hash<HashInfo.min_length, HashInfo.max_length, HashInfo.seed>(it, n);
                  return HashInfo.table[h % bsize];
               }
               else [[unlikely]] {
                  return N;
               }
            }
         }
      }
   };

   template <size_t N>
   consteval auto bytes_to_unsigned_type() noexcept
   {
      if constexpr (N == 1) {
         return uint8_t{};
      }
      else if constexpr (N == 2) {
         return uint16_t{};
      }
      else if constexpr (N == 4) {
         return uint32_t{};
      }
      else if constexpr (N == 8) {
         return uint64_t{};
      }
      else {
         return;
      }
   }

   template <size_t N>
   using unsigned_bytes_t = std::decay_t<decltype(bytes_to_unsigned_type<N>())>;

   template <const std::string_view& Str, size_t N>
      requires(N <= 8)
   consteval auto pack()
   {
      using T = unsigned_bytes_t<N>;
      T v{};
      for (size_t i = 0; i < N; ++i) {
         v |= (static_cast<T>(uint8_t(Str[i])) << ((i % 8) * 8));
      }
      return v;
   }

   template <const std::string_view& Str, size_t N>
      requires(N > 8)
   consteval auto pack()
   {
      constexpr auto chunks = N / 8;
      std::array<uint64_t, ((chunks > 0) ? chunks + 1 : 1)> v{};
      for (size_t i = 0; i < N; ++i) {
         const auto chunk = i / 8;
         v[chunk] |= (static_cast<uint64_t>(uint8_t(Str[i])) << ((i % 8) * 8));
      }
      return v;
   }

   template <const std::string_view& Str, size_t N>
      requires(N <= 8)
   consteval auto pack_buffered()
   {
      using T = unsigned_bytes_t<N>;
      T v{};
      for (size_t i = 0; i < Str.size(); ++i) {
         v |= (static_cast<T>(uint8_t(Str[i])) << ((i % 8) * 8));
      }
      return v;
   }

   template <const std::string_view& Str, size_t N = Str.size()>
   [[gnu::always_inline]] inline bool comparitor(const auto* other) noexcept
   {
      // pack() builds values in little-endian order (byte 0 in LSB position).
      // On big-endian systems, memcpy produces native (big-endian) values,
      // so we need to byteswap to match the packed representation.
      if constexpr (N == 8) {
         static constexpr auto packed = pack<Str, 8>();
         uint64_t in;
         std::memcpy(&in, other, 8);
         if constexpr (std::endian::native == std::endian::big) {
            in = std::byteswap(in);
         }
         return (in == packed);
      }
      else if constexpr (N == 7) {
         static constexpr auto packed = pack_buffered<Str, 8>();
         uint64_t in{};
         std::memcpy(&in, other, 7);
         if constexpr (std::endian::native == std::endian::big) {
            in = std::byteswap(in);
         }
         return (in == packed);
      }
      else if constexpr (N == 6) {
         static constexpr auto packed = pack_buffered<Str, 8>();
         uint64_t in{};
         std::memcpy(&in, other, 6);
         if constexpr (std::endian::native == std::endian::big) {
            in = std::byteswap(in);
         }
         return (in == packed);
      }
      else if constexpr (N == 5) {
         static constexpr auto packed = pack<Str, 4>();
         uint32_t in;
         std::memcpy(&in, other, 4);
         if constexpr (std::endian::native == std::endian::big) {
            in = std::byteswap(in);
         }
         return (in == packed) & (Str[4] == other[4]);
      }
      else if constexpr (N == 4) {
         static constexpr auto packed = pack<Str, 4>();
         uint32_t in;
         std::memcpy(&in, other, 4);
         if constexpr (std::endian::native == std::endian::big) {
            in = std::byteswap(in);
         }
         return (in == packed);
      }
      else if constexpr (N == 3) {
         static constexpr auto packed = pack<Str, 2>();
         uint16_t in;
         std::memcpy(&in, other, 2);
         if constexpr (std::endian::native == std::endian::big) {
            in = std::byteswap(in);
         }
         return (in == packed) & (Str[2] == other[2]);
      }
      else if constexpr (N == 2) {
         static constexpr auto packed = pack<Str, 2>();
         uint16_t in;
         std::memcpy(&in, other, 2);
         if constexpr (std::endian::native == std::endian::big) {
            in = std::byteswap(in);
         }
         return (in == packed);
      }
      else if constexpr (N == 1) {
         return Str[0] == other[0];
      }
      else if constexpr (N == 0) {
         return true;
      }
      else {
         // Clang and GCC optimize this extremely well for constexpr std::string_view
         // Packing data can create more binary on GCC
         // The other cases probably aren't needed as compiler explorer shows them optimized equally well as memcmp
         return 0 == std::memcmp(Str.data(), other, N);
      }
   }

   template <size_t I, class Lambda>
   constexpr auto make_jump_function()
   {
      return +[](Lambda& l) { l.template operator()<I>(); };
   }

   // Important: index must be less than N. No check is made in release builds: the dispatch assumes an
   // in-range index, so an out-of-range one is undefined behavior. Callers passing an index derived from
   // input must validate it first. Debug builds assert it.
   template <size_t N>
   inline constexpr void visit(auto&& lambda, const size_t index)
   {
      if constexpr (N > 0) {
         assert(index < N && "glz::visit index out of range");
         // Explicit sizes for small N to help the compiler and make debugging easier
         if constexpr (N == 1) {
            (void)index;
            (void)(lambda.template operator()<0>());
         }
         else if constexpr (N == 2) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            default:
               std::unreachable();
            }
         }
         else if constexpr (N == 3) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            case 2:
               lambda.template operator()<2>();
               break;
            default:
               std::unreachable();
            }
         }
         else if constexpr (N == 4) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            case 2:
               lambda.template operator()<2>();
               break;
            case 3:
               lambda.template operator()<3>();
               break;
            default:
               std::unreachable();
            }
         }
         else if constexpr (N == 5) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            case 2:
               lambda.template operator()<2>();
               break;
            case 3:
               lambda.template operator()<3>();
               break;
            case 4:
               lambda.template operator()<4>();
               break;
            default:
               std::unreachable();
            }
         }
         else if constexpr (N == 6) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            case 2:
               lambda.template operator()<2>();
               break;
            case 3:
               lambda.template operator()<3>();
               break;
            case 4:
               lambda.template operator()<4>();
               break;
            case 5:
               lambda.template operator()<5>();
               break;
            default:
               std::unreachable();
            }
         }
         else if constexpr (N == 7) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            case 2:
               lambda.template operator()<2>();
               break;
            case 3:
               lambda.template operator()<3>();
               break;
            case 4:
               lambda.template operator()<4>();
               break;
            case 5:
               lambda.template operator()<5>();
               break;
            case 6:
               lambda.template operator()<6>();
               break;
            default:
               std::unreachable();
            }
         }
         else if constexpr (N == 8) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            case 2:
               lambda.template operator()<2>();
               break;
            case 3:
               lambda.template operator()<3>();
               break;
            case 4:
               lambda.template operator()<4>();
               break;
            case 5:
               lambda.template operator()<5>();
               break;
            case 6:
               lambda.template operator()<6>();
               break;
            case 7:
               lambda.template operator()<7>();
               break;
            default:
               std::unreachable();
            }
         }
         else if constexpr (N == 9) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            case 2:
               lambda.template operator()<2>();
               break;
            case 3:
               lambda.template operator()<3>();
               break;
            case 4:
               lambda.template operator()<4>();
               break;
            case 5:
               lambda.template operator()<5>();
               break;
            case 6:
               lambda.template operator()<6>();
               break;
            case 7:
               lambda.template operator()<7>();
               break;
            case 8:
               lambda.template operator()<8>();
               break;
            default:
               std::unreachable();
            }
         }
         else if constexpr (N == 10) {
            switch (index) {
            case 0:
               lambda.template operator()<0>();
               break;
            case 1:
               lambda.template operator()<1>();
               break;
            case 2:
               lambda.template operator()<2>();
               break;
            case 3:
               lambda.template operator()<3>();
               break;
            case 4:
               lambda.template operator()<4>();
               break;
            case 5:
               lambda.template operator()<5>();
               break;
            case 6:
               lambda.template operator()<6>();
               break;
            case 7:
               lambda.template operator()<7>();
               break;
            case 8:
               lambda.template operator()<8>();
               break;
            case 9:
               lambda.template operator()<9>();
               break;
            default:
               std::unreachable();
            }
         }
         else {
#ifdef _MSC_VER
            using Lambda = std::decay_t<decltype(lambda)>;
            static const auto jump_table = []<size_t... I>(std::index_sequence<I...>) {
               return std::array{make_jump_function<I, Lambda>()...};
            }(std::make_index_sequence<N>{});
#else
            static constexpr auto jump_table = []<size_t... I>(std::index_sequence<I...>) {
               return std::array{+[](std::decay_t<decltype(lambda)>& l) { l.template operator()<I>(); }...};
            }(std::make_index_sequence<N>{});
#endif

#if defined(__clang__)
            [[assume(index < N)]];
#endif
            jump_table[index](lambda);

            // This code runs significantly slower on Clang
            // Simple tests with assembly show that this should be faster,
            // but full Glaze assembly need to be looked into
            /*[&, index]<size_t... I>(std::index_sequence<I...>) {
               (void)((index == I ? lambda.template operator()<I>() : void()), ...);
            }(std::make_index_sequence<N>{});*/
         }
      }
   }
} // namespace lookup_glaze
