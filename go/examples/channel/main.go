// Check delivery of a finite batch over a channel with loss and backoff.
package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"strconv"

	gr "github.com/ANRGUSC/stateright-frontends/go"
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
	m := gr.Model[int]{Initial: []int{0}, Next: func(i int) ([]gr.Transition[int], error) {
		if i < 0 {
			return []gr.Transition[int]{{Action: "retry", To: -i - 1}}, nil
		}
		if i < n {
			return []gr.Transition[int]{{Action: "loss", To: -i - 1}, {Action: "deliver", To: i + 1}}, nil
		}
		return nil, nil
	}}
	done := gr.Atom("done", func(i int) bool { return i == n })
	send := func(_ int, a string, _ int) bool { return a == "deliver" }
	either := done.Or(done.Not())
	opt := gr.Options{Backend: gr.Backend(arg(1, "stateright-tl")), Mode: gr.Mode(arg(2, "Terminal")), Limits: gr.Limits{States: limit}}
	r, err := gr.Check(context.Background(), m, opt,
		gr.Invariant("safe", func(i int) bool { return -n <= i && i <= n }),
		gr.Reachable("backoff", func(i int) bool { return i < 0 }),
		gr.Invariant("lossless", func(i int) bool { return i >= 0 }),
		gr.LTL("live", done.Eventually()),
		gr.LTL("weak", done.Eventually(), gr.Weak("send", send)),
		gr.LTL("strong", done.Eventually(), gr.Strong("send", send)),
		gr.LTL("response", done.Not().LeadsTo(done)),
		gr.LTL("stable", done.Always().Eventually()),
		gr.LTL("recurs", done.Eventually().Always()),
		gr.LTL("first", gr.Step("send", send).Next()),
		gr.LTL("until", done.Not().Until(done)),
		gr.LTL("operators", either.WeakUntil(done).And(done.Release(either)).Implies(either).Always()),
		gr.AlwaysReachable("recover", func(i int) bool { return i == n }))
	if err != nil {
		log.Fatal(err)
	}
	g := r.Complete
	if g == nil {
		g = &gr.Stats{}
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
