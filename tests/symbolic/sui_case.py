import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sui"))
import badge
import stateright as sr
from objects import checked_model

model = checked_model(Path(badge.__file__).with_suffix(".move"),
                      ["award", "send"], 3, badge.observation)
report = model.check(
    sr.invariant("points", lambda s: s.value // 2 == s.history.count("award")),
    sr.reachable("transfer", lambda s: s.value == 5),
    sr.invariant("owner", lambda s: s.value < 2 or s.value % 2 == 0),
    backend="stateright-tl",
)
assert [r.verdict for r in report.results] == ["Verified", "Witness", "Violated"]
for r in report.results:
    if r.trace:
        model.replay(r.trace, report.mode)
    print(r.name, r.verdict)
