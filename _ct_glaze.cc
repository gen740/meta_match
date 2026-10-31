// Compile-time comparison: Glaze hash decode, verification, index switch.
#include "ct_keys.hh"
#include <glaze/core/opts.hpp>
#include <glaze/core/reflect.hpp>

using namespace ct_fixture;
using keys_t = glz::keys_wrapper<kKeys>;
constexpr auto& kInfo = glz::hash_info<keys_t>;
auto commands = make_commands();

CT_NOINLINE bool dispatch(std::string_view v) {
  // This corpus has only two-byte keys. Reject other lengths before calling
  // Glaze, including empty/default views, so no short-view read is possible.
  if (v.size() != 2) {
    return false;
  }
  const auto index =
      glz::decode_hash_with_size<glz::JSON, keys_t, kInfo, kInfo.type>::op(
          v.data(), v.data() + v.size(), v.size());
  if (index >= kKeys.size() || kKeys[index] != v) {
    return false;
  }
  switch (index) {
#define CT_GLAZE_CASE(key, index) \
  case index: std::get<index>(commands)(); return true;
    CT_KEYS(CT_GLAZE_CASE)
#undef CT_GLAZE_CASE
  default: return false;
  }
}

int main() { return run_queries(dispatch); }
