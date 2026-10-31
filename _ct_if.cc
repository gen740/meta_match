// Compile-time comparison: ordered short-circuit equality chain.
#include "ct_keys.hh"

using namespace ct_fixture;
auto commands = make_commands();

template <std::size_t... I>
bool dispatch_impl(std::string_view v, std::index_sequence<I...>) {
  return ((v == kKeys[I] ? (std::get<I>(commands)(), true) : false) || ...);
}

CT_NOINLINE bool dispatch(std::string_view v) {
  return dispatch_impl(v, std::make_index_sequence<kKeys.size()>{});
}

int main() { return run_queries(dispatch); }
