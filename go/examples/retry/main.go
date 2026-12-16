// A lost transmission can repeat forever unless successful delivery is fair.
package main

import (
	"context"
	"fmt"
	"log"

	sr "github.com/ANRGUSC/stateright-frontends/go"
)

func main() {
	m := sr.Model[bool]{
		Initial: []bool{false},
		Next: func(done bool) ([]sr.Transition[bool], error) {
			if done {
				return nil, nil
			}
			return []sr.Transition[bool]{
				{Action: "lose", To: false},
				{Action: "deliver", To: true},
			}, nil
		},
	}
	done := sr.Atom("done", func(v bool) bool { return v })
	delivery := sr.Weak("deliver", func(_ bool, a string, _ bool) bool { return a == "deliver" })
	r, err := sr.Check(context.Background(), m, sr.Options{},
		sr.LTL("eventual delivery", done.Eventually()),
		sr.LTL("under weak fairness", done.Eventually(), delivery))
	if err != nil {
		log.Fatal(err)
	}
	for _, x := range r.Results {
		fmt.Printf("%s: %s\n", x.Name, x.Verdict)
		if x.Trace != nil {
			if err := m.Replay(r.Mode, *x.Trace); err != nil {
				log.Fatal(err)
			}
			fmt.Printf("  repeat %q forever\n", x.Trace.Cycle[0].Action)
		}
	}
}
