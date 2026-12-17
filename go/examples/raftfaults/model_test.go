package raftfaults

import (
	"context"
	"os"
	"testing"
	"time"

	sr "github.com/ANRGUSC/stateright-frontends/go"
)

func TestCheckFaults(t *testing.T) {
	if os.Getenv("SR_ENGINE") == "" {
		t.Setenv("SR_ENGINE", "../../../engine/target/release/stateright-engine")
	}
	for _, tc := range []struct {
		p         Policy
		violation string
		states    int
	}{
		{Policy{}, "", 67},
		{Policy{UnsafeLocalRead: true}, "old replica never returns stale data", 67},
		{Policy{AckBeforeSync: true}, "B commit needs two stable copies", 55},
		{Policy{Corrupt: true}, "committed prefixes agree", 79},
	} {
		ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
		m := tc.p.Model()
		ps := Properties()
		report, err := sr.Check(ctx, m, sr.Options{Limits: sr.Limits{States: 100}}, ps...)
		cancel()
		if err != nil {
			t.Fatal(err)
		}
		if report.Complete == nil || report.Complete.States != tc.states || len(report.Results) != len(ps) {
			t.Fatalf("policy %+v: unexpected graph %+v", tc.p, report.Complete)
		}
		witnessed := false
		for i, r := range report.Results {
			want := sr.Verified
			if i >= len(ps)-4 {
				want = sr.Witness
			}
			if r.Name == tc.violation {
				want = sr.Violated
				witnessed = true
			}
			if r.Verdict != want {
				t.Fatalf("%+v %s got %s, want %s", tc.p, r.Name, r.Verdict, want)
			}
			if want != sr.Verified {
				if r.Trace == nil || len(r.Trace.Prefix) == 0 {
					t.Fatalf("missing witness for %s", r.Name)
				}
				if err := m.Replay(report.Mode, *r.Trace); err != nil {
					t.Fatal(err)
				}
			}
		}
		if tc.violation != "" && !witnessed {
			t.Fatalf("missing expected check %s", tc.violation)
		}
	}
}

func TestQuorumBeforeHealing(t *testing.T) {
	for _, cut := range []string{"isolate", "block-in", "block-out"} {
		for _, action := range []string{"B-normal", "B-drop", "B-reorder", "B-crash"} {
			prefix := cut + " propose-X elect-2 " + action
			first, err := (Policy{}).replay(prefix)
			if err != nil {
				t.Fatal(err)
			}
			if first.MinorityCommit || first.CommittedB != (action == "B-normal") || first.StableCopies != map[bool]int{false: 1, true: 2}[first.CommittedB] {
				t.Fatalf("wrong quorum before retry: %+v", first)
			}
			if action != "B-normal" {
				prefix += " retry"
			}
			read, err := (Policy{}).replay(prefix + " read-old read-new")
			if err != nil {
				t.Fatal(err)
			}
			if !read.CommittedB || read.NewRead != "B" || read.OldRead != "" || read.Diverged {
				t.Fatalf("unexpected observations: %+v", read)
			}
		}
	}
}

func TestOnlyProtocolAssertionIsAHazard(t *testing.T) {
	var s State
	func() {
		defer trapAssertion("elect-2", &s)
		protocolLogger{}.Panicf("bad vote %d", 3)
	}()
	if s.Hazard != "RawNode: bad vote 3" || len((Policy{}).choices(s)) != 0 {
		t.Fatal(s)
	}
	defer func() {
		if recover() != "harness" {
			t.Fatal("unexpected panic was swallowed")
		}
	}()
	defer trapAssertion("elect-2", &s)
	panic("harness")
}
