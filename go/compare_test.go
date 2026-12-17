package stateright_test

import (
	"os"
	"testing"

	sr "github.com/ANRGUSC/stateright-frontends/go"
)

func TestRecoverability(t *testing.T) {
	// Goal 1 is reachable immediately, but taking the second transition
	// instead traps this system forever in 2.
	m := machine([]edge{{Action: "commit", To: 1}, {Action: "trap", To: 2}}, nil, nil)
	p := func(i int) bool { return i == 1 }
	r := check(t, m, sr.Options{}, sr.Reachable("can commit", p), sr.AlwaysReachable("can still commit", p))
	switch r.Backend {
	case "stateright", "stateright-tl":
		expect(t, r, sr.Witness, sr.Violated)
		path := r.Results[1].Trace
		if len(path.Prefix) != 1 || path.Prefix[0].Action != "trap" || len(path.Cycle) != 0 {
			t.Fatal(path)
		}
	default:
		t.Fatalf("unknown backend %q", r.Backend)
	}
}

// Compare actual executables on all 3-vertex directed graphs with initial
// state 0. Distinct traces are legitimate. Every returned trace is replayed.
func TestCompareGraphs(t *testing.T) {
	upstream := os.Getenv("SR_COMPARE")
	if upstream == "" {
		t.Skip("run make compare to exercise both engines")
	}
	p := sr.Atom("one", func(i int) bool { return i == 1 })
	q := sr.Atom("two", func(i int) bool { return i == 2 })
	two := sr.Strong("to two", func(_ int, _ string, u int) bool { return u == 2 })
	out := sr.Weak("change state", func(i int, _ string, u int) bool { return i != u })
	ps := []sr.Property[int]{
		sr.Invariant("exclude two", func(i int) bool { return i != 2 }),
		sr.Reachable("reach one", func(i int) bool { return i == 1 }),
		sr.AlwaysReachable("recover", func(i int) bool { return i == 1 }),
		sr.LTL("F", q.Eventually()),
		sr.LTL("G", p.Not().Always()),
		sr.LTL("GF", p.Eventually().Always()),
		sr.LTL("FG", p.Always().Eventually()),
		sr.LTL("response", p.LeadsTo(q)),
		sr.LTL("WF response", p.Implies(q.Eventually()).Always(), out),
		sr.LTL("SF eventually", q.Eventually(), two),
		sr.LTL("fair stabilization", q.Or(p).Always().Eventually(), out, two),
	}
	count := 0
	for mask := 0; mask < 1<<9; mask++ {
		var rows [3][]edge
		for i := 0; i < 9; i++ {
			if mask&(1<<i) != 0 {
				rows[i/3] = append(rows[i/3], edge{Action: "step", To: i % 3})
			}
		}
		m := machine(rows[:]...)
		for _, mode := range []sr.Mode{sr.Terminal, sr.TLC} {
			a := check(t, m, sr.Options{Mode: mode}, ps...)
			b := check(t, m, sr.Options{Mode: mode, Engine: upstream}, ps...)
			if a.Backend != "stateright-tl" || b.Backend != "stateright" || a.Complete == nil || b.Complete == nil || *a.Complete != *b.Complete {
				t.Fatalf("mask %09b / %s: graph mismatch %+v %+v", mask, mode, a, b)
			}
			for i, x := range a.Results {
				y := b.Results[i]
				if x.Verdict == sr.Inconclusive || x.Verdict != y.Verdict {
					t.Fatalf("mask %09b / %s / %s: TL %s, upstream %s %s", mask, mode, x.Name, x.Verdict, y.Verdict, y.Reason)
				}
				count++
			}
		}
	}
	t.Logf("%d matching verdicts on 512 directed graphs, two stutter modes and %d queries", count, len(ps))
}
