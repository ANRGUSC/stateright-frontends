#include "stateright.hpp"
#include <iostream>
using namespace stateright;
int main(int argc, char **argv) try {
  sr_options o{};
  if (argc > 1) {
    if (string(argv[1]) == "all")
      o.backend = SR_ALL;
    else if (string(argv[1]) == "both")
      o.backend = SR_BOTH;
    else if (string(argv[1]) == "stateright")
      o.backend = SR_UPSTREAM;
    else if (string(argv[1]) == "sanguine-tl")
      o.backend = SR_SANGUINE;
    else if (string(argv[1]) != "stateright-tl")
      return 2;
  }
  if (argc > 2) {
    if (string(argv[2]) == "Tlc")
      o.mode = SR_TLC;
    else if (string(argv[2]) != "Terminal")
      return 2;
  }
  int n = argc > 3 ? std::stoi(argv[3]) : 1;
  if (n < 1)
    return 2;
  if (argc > 4)
    o.states = std::stoull(argv[4]);
  Model<int> m(
      {0},
      [n](int i) -> vector<Transition<int>> {
        if (i < 0)
          return {{"retry", -i - 1}};
        if (i < n)
          return {{"loss", -i - 1}, {"deliver", i + 1}};
        return {};
      },
      [](int i) { return std::to_string(i); });
  auto done = m.atom("done", [n](int i) { return i == n; });
  auto send =
      m.step("send", [](int, const string &a, int) { return a == "deliver"; });
  auto either = done | !done;
  m.invariant("safe", [n](int i) { return i >= -n && i <= n; });
  m.reachable("backoff", [](int i) { return i < 0; });
  m.invariant("lossless", [](int i) { return i >= 0; });
  m.ltl("live", done.eventually());
  m.ltl("weak", done.eventually(), {weak(send)});
  m.ltl("strong", done.eventually(), {strong(send)});
  m.ltl("response", (!done).leads_to(done));
  m.ltl("stable", done.always().eventually());
  m.ltl("recurs", done.eventually().always());
  m.ltl("first", send.next());
  m.ltl("until", (!done).until(done));
  m.ltl("operators", (either.weak_until(done) & done.release(either))
                         .implies(either)
                         .always());
  m.always_reachable("recover", [n](int i) { return i == n; });
  auto r = m.check(o);
  auto stats = r.complete.value_or(Stats{});
  std::cout << r.backend << " " << stats.states << " " << stats.edges << " "
            << stats.depth << "\n";
  for (auto &x : r.results) {
    if (x.trace)
      m.replay(*x.trace, r.mode);
    std::cout << x.name << " " << x.verdict << " " << x.reason << "\n";
  }
} catch (const std::exception &e) {
  std::cerr << e.what() << "\n";
  return 1;
}
