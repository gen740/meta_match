// Linked separately from lookup() without LTO. Construction and checking are untimed.
#include "keys.hh"

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

auto lookup(std::string_view key) -> std::size_t;

auto field_lookup(std::string_view& tail) -> std::size_t;

template <class Probe>
auto time_queries(const std::vector<std::string>& queries, std::uint64_t expected, Probe probe) -> void {
  constexpr std::size_t passes = 128;
  std::uint64_t sum = 0;
  const auto start = std::chrono::steady_clock::now();
  for (std::size_t i = 0; i < passes; ++i)
    for (const auto& query : queries) sum += probe(query);
  const auto ns = std::chrono::duration<double, std::nano>(
      std::chrono::steady_clock::now() - start).count();
  if (sum != expected * passes) throw std::runtime_error("checksum mismatch");
  std::cout << ns / (queries.size() * passes) << '\n';
}

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  const std::string_view mode = argv[1];
  std::mt19937 rng(1817);
  std::vector<std::string> queries;
  constexpr std::size_t count = 4096;
  for (std::size_t i = 0; i < count; ++i) {
    std::string key(keys[i % keys.size()]);
    if (mode == "hot") {
      key = i % 10 ? keys.front() : keys[(i / 10) % keys.size()];
    } else if (mode == "longer") {
      key.resize(max_length + 1, '!');
    } else if (mode == "mixed" || mode == "quoted_mixed") {
      key = keys[(i / 2) % keys.size()];
      if (i % 2) key.back() = '~';
    } else if (mode == "late") {
      // A byte absent from every fixture; preserve the length and shared prefix.
      key.back() = '~';
    } else if (mode != "hits" && mode != "quoted_hits") {
      return 2;
    }
    queries.push_back(std::move(key));
  }
  std::shuffle(queries.begin(), queries.end(), rng);
  std::uint64_t expected = 0;
  for (const auto& query : queries) {
    const auto it = std::find(keys.begin(), keys.end(), query);
    const auto index = static_cast<std::size_t>(it - keys.begin());
    if (lookup(query) != index) throw std::runtime_error("lookup disagrees with linear search");
    expected += index;
  }
  for (std::size_t i = 0; i < keys.size(); ++i)
    if (lookup(keys[i]) != i) throw std::runtime_error("wrong hit index");
  if (lookup({}) != keys.size()) throw std::runtime_error("unexpected empty-key hit");
  if (mode == "quoted_mixed" || mode == "quoted_hits") {
    expected = 0;
    for (auto& query : queries) {
      const auto index = lookup(query);
      query += "\":0,";
      std::string_view tail = query;
      const auto actual = field_lookup(tail);
      const auto remaining = index < keys.size() ? std::string_view(":0,") : std::string_view(query);
      if (actual != index || tail != remaining) throw std::runtime_error("wrong field or cursor");
      expected += index + remaining.size();
    }
    time_queries(queries, expected, [](std::string_view tail) {
      const auto index = field_lookup(tail);
      return index + tail.size();
    });
  } else {
    time_queries(queries, expected, lookup);
  }
}
