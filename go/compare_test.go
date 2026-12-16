package goright_test

import (
	"os"
	"testing"

	gr "github.com/ANRGUSC/stateright-frontends/go"
)

func TestRecoverability(t *testing.T) {
	// Goal 1 is reachable immediately, but taking the second transition
	// instead traps this system forever in 2.
	m := machine([]edge{{Action: "commit", To: 1}, {Action: "trap", To: 2}}, nil, nil)
	p := func(i int) bool { return i == 1 }
	r := check(t, m, gr.Options{}, gr.Reachable("can commit", p), gr.AlwaysReachable("can still commit", p))
	switch r.Backend {
	case "stateright":
		expect(t, r, gr.Witness, gr.Violated)
		path := r.Results[1].Trace
		if len(path.Prefix) != 1 || path.Prefix[0].Action != "trap" || len(path.Cycle) != 0 {
			t.Fatal(path)
		}
	case "stateright-tl":
		expect(t, r, gr.Witness, gr.Inconclusive)
	default:
		t.Fatalf("unknown backend %q", r.Backend)
	}
}

// Compare actual executables on all 3-vertex directed graphs with initial
// state 0. Distinct traces are legitimate. Every returned trace is replayed.
func TestCompareGraphs(t *testing.T) {
	upstream := os.Getenv("GORIGHT_COMPARE")
	if upstream == "" {
		t.Skip("run make compare to exercise both engines")
	}
	p := gr.Atom("one", func(i int) bool { return i == 1 })
	q := gr.Atom("two", func(i int) bool { return i == 2 })
	two := gr.Strong("to two", func(_ int, _ string, u int) bool { return u == 2 })
	out := gr.Weak("change state", func(i int, _ string, u int) bool { return i != u })
	ps := []gr.Property[int]{
		gr.Invariant("exclude two", func(i int) bool { return i != 2 }),
		gr.Reachable("reach one", func(i int) bool { return i == 1 }),
		gr.LTL("F", q.Eventually()),
		gr.LTL("G", p.Not().Always()),
		gr.LTL("GF", p.Eventually().Always()),
		gr.LTL("FG", p.Always().Eventually()),
		gr.LTL("response", p.LeadsTo(q)),
		gr.LTL("WF response", p.Implies(q.Eventually()).Always(), out),
		gr.LTL("SF eventually", q.Eventually(), two),
		gr.LTL("fair stabilization", q.Or(p).Always().Eventually(), out, two),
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
		for _, mode := range []gr.Mode{gr.Terminal, gr.TLC} {
			a := check(t, m, gr.Options{Mode: mode}, ps...)
			b := check(t, m, gr.Options{Mode: mode, Engine: upstream}, ps...)
			if a.Backend != "stateright-tl" || b.Backend != "stateright" || a.Complete == nil || b.Complete == nil || *a.Complete != *b.Complete {
				t.Fatalf("mask %09b / %s: graph mismatch %+v %+v", mask, mode, a, b)
			}
			for i, x := range a.Results {
				y := b.Results[i]
				if x.Verdict == gr.Inconclusive || x.Verdict != y.Verdict {
					t.Fatalf("mask %09b / %s / %s: TL %s, upstream %s %s", mask, mode, x.Name, x.Verdict, y.Verdict, y.Reason)
				}
				count++
			}
		}
	}
	t.Logf("%d matching verdicts on 512 directed graphs, two stutter modes and %d queries", count, len(ps))
}
