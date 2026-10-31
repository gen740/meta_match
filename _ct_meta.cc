// Compile-time comparison: key-only schema and direct handlers.
#include "ct_keys.hh"
#include "meta_match.hh"

#define CT_META_HANDLER(key, index) \
  meta_match::make_handler<key>(ct_fixture::BenchFn<index>{}),
auto commands = std::tuple{CT_KEYS(CT_META_HANDLER)};
#undef CT_META_HANDLER

CT_NOINLINE bool dispatch(std::string_view v) {
  return meta_match::match(v, commands);
}

int main() { return ct_fixture::run_queries(dispatch); }
