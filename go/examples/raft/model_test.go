package main

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"testing"
	"time"

	sr "github.com/ANRGUSC/stateright-frontends/go"
)

func TestRaftRollout(t *testing.T) {
	if os.Getenv("SR_WORKERS") == "" {
		t.Setenv("SR_WORKERS", "../../../bin")
	}
	if os.Getenv("SR_ENGINE") == "" {
		t.Setenv("SR_ENGINE", "../../../engine/target/release/stateright-engine")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	l, err := openLab(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer l.close()
	var saved bytes.Buffer
	for _, tc := range []struct {
		sc               scenario
		states, edges    int
		safety, progress sr.Verdict
	}{
		{rolling, 494, 987, sr.Verified, sr.Verified},
		{overlap, 506, 1011, sr.Verified, sr.Violated},
		{migration, 494, 987, sr.Violated, sr.Verified},
	} {
		t.Run(string(tc.sc), func(t *testing.T) {
			m, err := l.model(tc.sc)
			if err != nil {
				t.Fatal(err)
			}
			r, err := sr.Check(ctx, m, sr.Options{Limits: sr.Limits{States: 2000}}, properties()...)
			if err != nil {
				t.Fatal(err)
			}
			if g := r.Complete; g == nil || g.States != tc.states || g.Edges != tc.edges || g.Depth != 11 {
				t.Fatalf("unexpected graph %+v", g)
			}
			want := []sr.Verdict{tc.safety, tc.progress, tc.progress, sr.Witness, sr.Witness, sr.Witness}
			if len(r.Results) != len(want) {
				t.Fatal(r.Results)
			}
			for i, x := range r.Results {
				if x.Verdict != want[i] {
					t.Fatalf("%s: got %s %s, want %s", x.Name, x.Verdict, x.Reason, want[i])
				}
			}
			commit := r.Results[3].Trace.Prefix
			s := commit[len(commit)-1].To
			if !mixed(s) || s.stopped() != 1 || !s.Submitted || !accepted(s) {
				t.Fatal("no mixed write")
			}
			if tc.sc == overlap {
				tr := r.Results[1].Trace
				last := tr.Prefix[len(tr.Prefix)-1].To
				if last.stopped() != 2 || !last.Submitted || accepted(last) || !last.Retried || actions(tr.Cycle) != "poll" {
					t.Fatalf("unexpected availability trace: %s", actions(tr.Prefix))
				}
			}
			if tc.sc == migration {
				tr := r.Results[0].Trace
				if agreement(tr.Prefix[len(tr.Prefix)-1].To) || len(tr.Cycle) != 0 {
					t.Fatal("wrong safety witness")
				}
			}
			if err := json.NewEncoder(&saved).Encode(evidence{tc.sc, r}); err != nil {
				t.Fatal(err)
			}
		})
	}
	// Reset both upstream runtimes and all memoized histories before replay.
	fresh, err := openLab(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer fresh.close()
	if err := replay(fresh, &saved); err != nil {
		t.Fatal(err)
	}
}

// The six original queries are shared. Upstream additionally checks whether
// completion remains possible, without imposing scheduler fairness.
func TestCompareRaft(t *testing.T) {
	upstream := os.Getenv("SR_COMPARE")
	if upstream == "" {
		t.Skip("run make compare to exercise both engines")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	l, err := openLab(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer l.close()
	for _, sc := range []scenario{rolling, overlap, migration} {
		m, err := l.model(sc)
		if err != nil {
			t.Fatal(err)
		}
		ps := append(properties(), sr.AlwaysReachable("recoverable", complete))
		a, err := sr.Check(ctx, m, sr.Options{}, ps...)
		if err != nil {
			t.Fatal(err)
		}
		b, err := sr.Check(ctx, m, sr.Options{Engine: upstream}, ps...)
		if err != nil {
			t.Fatal(err)
		}
		if a.Backend != "stateright-tl" || b.Backend != "stateright" || a.Complete == nil || b.Complete == nil || *a.Complete != *b.Complete {
			t.Fatalf("%s: wrong engine or graph stats %v %v", sc, a.Complete, b.Complete)
		}
		for i, x := range a.Results {
			if x.Verdict == sr.Inconclusive || x.Verdict != b.Results[i].Verdict {
				t.Fatalf("%s / %s: TL %s, upstream %s", sc, x.Name, x.Verdict, b.Results[i].Verdict)
			}
		}
		rec := b.Results[len(ps)-1]
		want := sr.Verified
		if sc == overlap {
			want = sr.Violated
		}
		if rec.Verdict != want {
			t.Fatalf("%s: unexpected recoverability %s", sc, rec.Verdict)
		}
		if rec.Trace != nil {
			if err := m.Replay(b.Mode, *rec.Trace); err != nil {
				t.Fatal(err)
			}
			end := rec.Trace.Prefix[len(rec.Trace.Prefix)-1].To
			if end.stopped() != 2 || end.Submitted {
				t.Fatal("expected a trap before the blocked proposal")
			}
		}
		t.Logf("%s: %d matching verdicts, %d states, %d edges. Upstream recoverability %s", sc, len(ps), a.Complete.States, a.Complete.Edges, rec.Verdict)
	}
}
