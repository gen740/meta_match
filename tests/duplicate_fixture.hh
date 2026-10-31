#include "meta_match.hh"
#include <tuple>

#ifdef MM_TEST_DISTINCT
#define MM_SECOND_KEY "a distinct positive-control key"
#else
#define MM_SECOND_KEY MM_FIRST_KEY
#endif

int main() {
  // Different callable types: uniqueness must be based only on key bytes/length.
  auto handlers = std::tuple{
      meta_match::make_handler<MM_FIRST_KEY>([] {}),
      meta_match::make_handler<MM_SECOND_KEY>([] {})};
  return meta_match::match("unrelated runtime input", handlers) ? 0 : 1;
}
