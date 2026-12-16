// Check delivery of a finite batch over a channel with loss and backoff.
package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"strconv"

	sr "github.com/ANRGUSC/stateright-frontends/go"
)

func arg(i int, fallback string) string {
	if len(os.Args) > i {
		return os.Args[i]
	}
	return fallback
}

func main() {
	n, err := strconv.Atoi(arg(3, "1"))
	if err != nil || n < 1 {
		log.Fatal("invalid count")
	}
	limit, err := strconv.ParseUint(arg(4, "0"), 10, 64)
	if err != nil {
		log.Fatal(err)
	}
	m := sr.Model[int]{Initial: []int{0}, Next: func(i int) ([]sr.Transition[int], error) {
		if i < 0 {
			return []sr.Transition[int]{{Action: "retry", To: -i - 1}}, nil
		}
		if i < n {
			return []sr.Transition[int]{{Action: "loss", To: -i - 1}, {Action: "deliver", To: i + 1}}, nil
		}
		return nil, nil
	}}
	done := sr.Atom("done", func(i int) bool { return i == n })
	send := func(_ int, a string, _ int) bool { return a == "deliver" }
	either := done.Or(done.Not())
	opt := sr.Options{Backend: sr.Backend(arg(1, "stateright-tl")), Mode: sr.Mode(arg(2, "Terminal")), Limits: sr.Limits{States: limit}}
	r, err := sr.Check(context.Background(), m, opt,
		sr.Invariant("safe", func(i int) bool { return -n <= i && i <= n }),
		sr.Reachable("backoff", func(i int) bool { return i < 0 }),
		sr.Invariant("lossless", func(i int) bool { return i >= 0 }),
		sr.LTL("live", done.Eventually()),
		sr.LTL("weak", done.Eventually(), sr.Weak("send", send)),
		sr.LTL("strong", done.Eventually(), sr.Strong("send", send)),
		sr.LTL("response", done.Not().LeadsTo(done)),
		sr.LTL("stable", done.Always().Eventually()),
		sr.LTL("recurs", done.Eventually().Always()),
		sr.LTL("first", sr.Step("send", send).Next()),
		sr.LTL("until", done.Not().Until(done)),
		sr.LTL("operators", either.WeakUntil(done).And(done.Release(either)).Implies(either).Always()),
		sr.AlwaysReachable("recover", func(i int) bool { return i == n }))
	if err != nil {
		log.Fatal(err)
	}
	g := r.Complete
	if g == nil {
		g = &sr.Stats{}
	}
	fmt.Println(r.Backend, g.States, g.Edges, g.Depth)
	for _, x := range r.Results {
		if x.Trace != nil {
			if err := m.Replay(r.Mode, *x.Trace); err != nil {
				log.Fatal(err)
			}
		}
		fmt.Println(x.Name, x.Verdict, x.Reason)
	}
}
