package goright_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"testing"
	"time"

	gr "github.com/ANRGUSC/stateright-frontends/go"
)

type edge = gr.Transition[int]

func machine(rows ...[]edge) gr.Model[int] {
	return gr.Model[int]{Initial: []int{0}, Next: func(s int) ([]edge, error) { return rows[s], nil }}
}

func check(t *testing.T, m gr.Model[int], opt gr.Options, ps ...gr.Property[int]) *gr.Report[int] {
	t.Helper()
	if opt.Engine == "" && os.Getenv("GORIGHT_ENGINE") == "" {
		opt.Engine = filepath.Join("..", "engine", "target", "release", "goright-engine")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	r, err := gr.Check(ctx, m, opt, ps...)
	if err != nil {
		t.Fatal(err)
	}
	for _, x := range r.Results {
		if x.Trace != nil {
			b, err := json.Marshal(x.Trace)
			if err != nil {
				t.Fatal(err)
			}
			var tr gr.Trace[int]
			if err := json.Unmarshal(b, &tr); err != nil {
				t.Fatal(err)
			}
			if err := m.Replay(r.Mode, tr); err != nil {
				t.Fatalf("%s replay: %v", x.Name, err)
			}
		}
	}
	return r
}

func expect(t *testing.T, r *gr.Report[int], vs ...gr.Verdict) {
	t.Helper()
	if len(r.Results) != len(vs) {
		t.Fatalf("got %d results", len(r.Results))
	}
	for i, v := range vs {
		if x := r.Results[i]; x.Verdict != v {
			t.Errorf("%s got %s %s, want %s", x.Name, x.Verdict, x.Reason, v)
		}
	}
}

func TestGraphAndReplay(t *testing.T) {
	m := machine([]edge{{Action: "advance", To: 1}, {Action: "advance", To: 2}}, nil, nil)
	m.Initial = []int{0, 0, 1}
	r := check(t, m, gr.Options{},
		gr.Invariant("no 2", func(v int) bool { return v != 2 }),
		gr.Reachable("starts at 1", func(v int) bool { return v == 1 }),
		gr.Reachable("missing", func(v int) bool { return v == 3 }),
		gr.Invariant("nonnegative", func(v int) bool { return v >= 0 }))
	expect(t, r, gr.Violated, gr.Witness, gr.Unreachable, gr.Verified)
	if g := r.Complete; g == nil || g.States != 3 || g.Depth != 1 || g.Edges != 4 {
		t.Fatal(g)
	}
	if tr := r.Results[1].Trace; tr.Start != 1 || len(tr.Prefix) != 0 {
		t.Fatal(tr)
	}
	tr := r.Results[0].Trace
	if len(tr.Prefix) != 1 || tr.Prefix[0].Slot != 1 || tr.Prefix[0].To != 2 {
		t.Fatal(tr)
	}
	tr.Prefix[0].Slot = 0
	if m.Replay(r.Mode, *tr) == nil {
		t.Fatal("accepted wrong target")
	}
	if m.Replay(r.Mode, gr.Trace[int]{Cycle: []gr.Hop[int]{{Action: "advance", Slot: 1, To: 2}}}) == nil {
		t.Fatal("accepted open cycle")
	}
}

func TestFairness(t *testing.T) {
	// Service is enabled every other step along the losing cycle.
	m := machine([]edge{{Action: "pass", To: 1}, {Action: "serve", To: 2}}, []edge{{Action: "back", To: 0}}, nil)
	service := func(_ int, a string, _ int) bool { return a == "serve" }
	p := gr.Atom("done", func(v int) bool { return v == 2 }).Eventually()
	r := check(t, m, gr.Options{},
		gr.LTL("weak", p, gr.Weak("service", service)),
		gr.LTL("strong", p, gr.Strong("service", service)),
		gr.LTL("none", p))
	expect(t, r, gr.Violated, gr.Verified, gr.Violated)
	if len(r.Results[0].Trace.Cycle) < 2 {
		t.Fatal("missing cycle")
	}
}

func TestOperatorsAndStuttering(t *testing.T) {
	m := machine([]edge{{Action: "advance", To: 1}}, nil)
	p := gr.Atom("same name", func(v int) bool { return v == 0 })
	q := gr.Atom("same name", func(v int) bool { return v == 1 })
	a := gr.Step("action", func(s int, a string, to int) bool { return s == 0 && a == "advance" && to == 1 })
	tests := []gr.Property[int]{
		gr.LTL("boolean", p.And(q.Not()).And(q.Or(p))),
		gr.LTL("until", p.Until(q)),
		gr.LTL("release", q.Release(p.Or(q))),
		gr.LTL("weak until", p.WeakUntil(q)),
		gr.LTL("step", a.And(a.Not().Next())),
		gr.LTL("next", q.Next()),
		gr.LTL("progress", p.LeadsTo(q)),
		gr.LTL("relation", a.Implies(q.Next()).Always()),
		gr.LTL("real steps only", a.Always()),
		gr.LTL("stable", q.Always().Eventually()),
	}
	r := check(t, m, gr.Options{}, tests...)
	if r.Backend == "stateright" {
		// Unsupported formulas must not borrow the TL backend or silently pass.
		u := gr.Inconclusive
		expect(t, r, u, u, u, u, u, u, gr.Verified, u, u, gr.Verified)
	} else {
		expect(t, r, gr.Verified, gr.Verified, gr.Verified, gr.Verified, gr.Verified, gr.Verified, gr.Verified, gr.Verified, gr.Violated, gr.Verified)
		if r.Results[8].Trace.Cycle[0].Slot != -1 {
			t.Fatal("missing synthetic stutter")
		}
	}
	tlc := check(t, m, gr.Options{Mode: gr.TLC},
		tests[6], gr.LTL("fair", p.LeadsTo(q), gr.Weak("work", func(int, string, int) bool { return true })))
	expect(t, tlc, gr.Violated, gr.Verified)
	if m.Replay(gr.Terminal, *tlc.Results[0].Trace) == nil {
		t.Fatal("nonterminal stutter")
	}
}

func TestLimits(t *testing.T) {
	m := machine([]edge{{Action: "go", To: 1}}, []edge{{Action: "go", To: 2}}, nil)
	end := func(v int) bool { return v == 2 }
	for reason, limit := range map[string]gr.Limits{"States": {States: 2}, "Edges": {Edges: 2}, "Depth": {Depth: 1}, "Product": {ProductNodes: 1}} {
		t.Run(reason, func(t *testing.T) {
			r := check(t, m, gr.Options{Limits: limit}, gr.LTL("live", gr.Atom("end", end).Eventually()), gr.Reachable("reach", end))
			if reason == "Product" && r.Backend == "stateright" {
				// Upstream does not construct an LTL product.
				expect(t, r, gr.Verified, gr.Witness)
				return
			}
			if reason == "Product" {
				expect(t, r, gr.Inconclusive, gr.Witness)
			} else {
				expect(t, r, gr.Inconclusive, gr.Inconclusive)
				if r.Complete != nil {
					t.Fatal("partial graph reported complete")
				}
			}
			if r.Results[0].Reason != reason {
				t.Fatal(r.Results[0])
			}
		})
	}
}

func TestErrors(t *testing.T) {
	if os.Getenv("GORIGHT_ENGINE") == "" {
		t.Setenv("GORIGHT_ENGINE", "../engine/target/release/goright-engine")
	}
	ctx := context.Background()
	m := machine(nil)
	p := gr.Invariant("ok", func(int) bool { return true })
	for _, ps := range [][]gr.Property[int]{nil, {p, p}, {gr.LTL("empty", gr.Formula[int]{})}, {gr.Invariant[int]("nil", nil)}} {
		if r, err := gr.Check(ctx, m, gr.Options{}, ps...); err == nil || r != nil {
			t.Fatal("invalid query succeeded")
		}
	}
	cancelled, cancel := context.WithCancel(ctx)
	cancel()
	if _, err := gr.Check(cancelled, m, gr.Options{}, p); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	bad := errors.New("failed transition")
	m.Next = func(int) ([]edge, error) { return nil, bad }
	if r, err := gr.Check(ctx, m, gr.Options{}, p); !errors.Is(err, bad) || r != nil {
		t.Fatalf("callback failed: %v %v", r, err)
	}
}

func TestStateIdentity(t *testing.T) {
	if os.Getenv("GORIGHT_ENGINE") == "" {
		t.Setenv("GORIGHT_ENGINE", "../engine/target/release/goright-engine")
	}
	ctx := context.Background()
	p := gr.Invariant("ok", func([]int) bool { return true })
	m := gr.Model[[]int]{Initial: [][]int{{0}, {0}}, Next: func([]int) ([]gr.Transition[[]int], error) { return nil, nil }}
	if _, err := gr.Check(ctx, m, gr.Options{}, p); err == nil {
		t.Fatal("missing key accepted")
	}
	m.Key = func(x []int) string { return fmt.Sprint(x) }
	r, err := gr.Check(ctx, m, gr.Options{}, p)
	if err != nil || r.Complete.States != 1 || r.Results[0].Verdict != gr.Verified {
		t.Fatal(r, err)
	}
	f := gr.Model[float64]{Initial: []float64{math.NaN()}, Next: func(float64) ([]gr.Transition[float64], error) { return nil, nil }}
	if _, err := gr.Check(ctx, f, gr.Options{}, gr.Invariant("p", func(float64) bool { return true })); err == nil {
		t.Fatal("NaN identity accepted")
	}
}

// Exhaust every directed graph on two vertices. For target 1 and initial 0,
// F target holds exactly when 0 has only the edge to 1. The other cases admit
// either an explicit self-loop or an implicit dead-end stutter at 0.
func TestTwoStateGraphs(t *testing.T) {
	for mask := 0; mask < 16; mask++ {
		var rows [2][]edge
		for i := 0; i < 4; i++ {
			if mask&(1<<i) != 0 {
				rows[i/2] = append(rows[i/2], edge{Action: "step", To: i % 2})
			}
		}
		p := func(s int) bool { return s == 1 }
		r := check(t, machine(rows[:]...), gr.Options{},
			gr.LTL("eventual", gr.Atom("target", p).Eventually()), gr.Reachable("reach", p))
		live, reach := gr.Violated, gr.Unreachable
		if mask&3 == 2 {
			live = gr.Verified
		}
		if mask&2 != 0 {
			reach = gr.Witness
		}
		expect(t, r, live, reach)
	}
}
