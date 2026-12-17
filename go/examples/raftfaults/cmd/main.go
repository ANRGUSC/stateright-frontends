package main

import (
	"context"
	"flag"
	"fmt"
	"log"
	"time"

	sr "github.com/ANRGUSC/stateright-frontends/go"
	"github.com/ANRGUSC/stateright-frontends/go/examples/raftfaults"
)

func main() {
	var p raftfaults.Policy
	flag.BoolVar(&p.UnsafeLocalRead, "local-read", false, "answer directly on the old leader")
	flag.BoolVar(&p.AckBeforeSync, "early-ack", false, "acknowledge B before follower fsync")
	flag.BoolVar(&p.Corrupt, "corrupt", false, "damage one committed entry during restart")
	flag.Parse()
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	model := p.Model()
	report, err := sr.Check(ctx, model, sr.Options{Limits: sr.Limits{States: 1000}}, raftfaults.Properties()...)
	if err != nil {
		log.Fatal(err)
	}
	for _, r := range report.Results {
		fmt.Printf("%-44s %s\n", r.Name, r.Verdict)
		if r.Verdict == sr.Inconclusive {
			log.Fatal(r.Reason)
		}
		if r.Trace != nil {
			if err := model.Replay(report.Mode, *r.Trace); err != nil {
				log.Fatal(err)
			}
			for _, step := range r.Trace.Prefix {
				fmt.Printf("  %s", step.Action)
			}
			fmt.Println()
		}
	}
}
