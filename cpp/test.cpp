#include "stateright.hpp"
#include <cassert>
using namespace stateright;
int main() {
  bool broken = false;
  Model<int> m(
      {0, 0, 1},
      [&](int i) -> vector<Transition<int>> {
        if (broken)
          throw std::logic_error("callback");
        if (i)
          return {};
        return {{"send Δ", 1}, {"send Δ", 2}};
      },
      [](int i) { return std::to_string(i); });
  m.reachable("target", [](int i) { return i == 2; });
  m.reachable("missing", [](int i) { return i == 3; });
  for (auto b : {SR_TL, SR_UPSTREAM}) {
    sr_options o{};
    o.backend = b;
    auto r = m.check(o);
    auto t = *r.results[0].trace;
    assert(r.complete->states == 3 && r.results[1].verdict == "Unreachable" &&
           t.prefix[0].slot == 1);
    m.replay(t);
    t.prefix[0].slot = 0;
    try {
      m.replay(t);
      assert(false);
    } catch (const std::runtime_error &) {
    }
  }
  broken = true;
  try {
    m.check();
    assert(false);
  } catch (const std::logic_error &) {
  }
}
