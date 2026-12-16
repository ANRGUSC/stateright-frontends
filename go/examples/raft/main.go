package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"strings"
	"time"

	gr "github.com/ANRGUSC/stateright-frontends/go"
)

func actions(hops []gr.Hop[state]) string {
	var labels []string
	for _, h := range hops {
		if h.Slot < 0 {
			labels = append(labels, "stutter")
		} else {
			labels = append(labels, h.Action)
		}
	}
	return strings.Join(labels, " -> ")
}

type evidence struct {
	Scenario scenario          `json:"scenario"`
	Report   *gr.Report[state] `json:"report"`
}

// Replay concrete transitions in a new process. This checks execution only.
// Re-run Check to obtain fresh verdicts on the full graph.
func replay(l *lab, src io.Reader) error {
	d := json.NewDecoder(src)
	count := 0
	for {
		var e evidence
		if err := d.Decode(&e); err != nil {
			if errors.Is(err, io.EOF) {
				break
			}
			return err
		}
		if e.Report == nil || e.Report.Mode != gr.Terminal || (e.Scenario != rolling && e.Scenario != migration && e.Scenario != overlap) {
			return fmt.Errorf("invalid report")
		}
		m, err := l.model(e.Scenario)
		if err != nil {
			return err
		}
		for _, x := range e.Report.Results {
			if x.Trace == nil {
				if x.Verdict == gr.Violated || x.Verdict == gr.Witness {
					return fmt.Errorf("missing trace for %s", x.Name)
				}
				continue
			}
			if err := m.Replay(e.Report.Mode, *x.Trace); err != nil {
				return fmt.Errorf("%s/%s: %w", e.Scenario, x.Name, err)
			}
			count++
			fmt.Printf("replayed %s / %s (%d prefix, %d cycle)\n", e.Scenario, x.Name, len(x.Trace.Prefix), len(x.Trace.Cycle))
		}
	}
	if count == 0 {
		return fmt.Errorf("no traces in input")
	}
	return nil
}

func run() error {
	sc := flag.String("scenario", "all", "rolling, overlap, migration, or all")
	raw := flag.Bool("json", false, "emit reports with full replay traces as JSON lines")
	replayFile := flag.String("replay", "", "re-execute traces from a saved JSON lines file")
	recovery := flag.Bool("recovery", false, "also ask upstream Stateright whether rollout completion remains possible from every state")
	flag.Parse()
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	l, err := openLab(ctx)
	if err != nil {
		return err
	}
	defer l.close()
	if *replayFile != "" {
		f, err := os.Open(*replayFile)
		if err != nil {
			return err
		}
		defer f.Close()
		return replay(l, f)
	}
	found := false
	for _, cfg := range []scenario{rolling, overlap, migration} {
		if *sc != "all" && *sc != string(cfg) {
			continue
		}
		found = true
		m, err := l.model(cfg)
		if err != nil {
			return err
		}
		ps := properties()
		if *recovery {
			ps = append(ps, gr.AlwaysReachable("completion remains possible", complete))
		}
		r, err := gr.Check(ctx, m, gr.Options{Limits: gr.Limits{States: 10000, Edges: 50000, ProductNodes: 100000}}, ps...)
		if err != nil {
			return err
		}
		for _, x := range r.Results {
			if x.Trace != nil {
				if err := m.Replay(r.Mode, *x.Trace); err != nil {
					return err
				}
			}
		}
		if *raw {
			if err := json.NewEncoder(os.Stdout).Encode(evidence{cfg, r}); err != nil {
				return err
			}
		} else {
			fmt.Printf("\n%s", cfg)
			if g := r.Complete; g != nil {
				fmt.Printf(" · %d states, %d edges, depth %d", g.States, g.Edges, g.Depth)
			}
			fmt.Println()
			for _, x := range r.Results {
				verdict := string(x.Verdict)
				if x.Reason != "" {
					verdict += " (" + x.Reason + ")"
				}
				fmt.Printf("  %-34s %s\n", x.Name, verdict)
				if x.Verdict == gr.Violated {
					fmt.Println("    prefix:", actions(x.Trace.Prefix))
					if len(x.Trace.Cycle) > 0 {
						fmt.Println("    repeat:", actions(x.Trace.Cycle))
					}
				}
			}
		}
		for _, x := range r.Results {
			if x.Verdict == gr.Inconclusive {
				return fmt.Errorf("%s: %s", x.Name, x.Reason)
			}
		}
	}
	if !found {
		return fmt.Errorf("unknown scenario %q", *sc)
	}
	return nil
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
