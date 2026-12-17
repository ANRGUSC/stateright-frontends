package stateright

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"unicode/utf8"
)

const protocol = "stateright/1"

// Formula nodes are transmitted in postorder. Predicate IDs refer to slots in
// this array. Only IDs, action labels and valuations cross the process boundary.
type node struct {
	Op    string `json:"op"`
	Name  string `json:"name"`
	Left  int    `json:"left"`
	Right int    `json:"right"`
}
type assumption struct {
	ID     int  `json:"id"`
	Strong bool `json:"strong"`
}
type query struct {
	Kind string       `json:"kind"`
	Root int          `json:"root"`
	Fair []assumption `json:"fair"`
}
type request struct {
	Version string  `json:"version"`
	Initial []int   `json:"initial"`
	Mode    Mode    `json:"mode"`
	Limits  Limits  `json:"limits"`
	Nodes   []node  `json:"nodes"`
	Queries []query `json:"queries"`
}
type action struct {
	Name string `json:"name"`
	To   int    `json:"to"`
	True []int  `json:"truth"`
}
type row struct {
	True    []int    `json:"truth"`
	Actions []action `json:"actions"`
}
type response struct {
	Backend  string        `json:"backend"`
	Version  string        `json:"version"`
	Expand   *int          `json:"expand"`
	Complete *Stats        `json:"complete"`
	Results  []Result[int] `json:"results"`
}

type session[S any] struct {
	model  Model[S]
	ids    map[any]int
	states []S
	exprs  []*expr[S]
}

func (s *session[S]) intern(v S) (int, error) {
	k, err := s.model.key(v)
	if err != nil {
		return 0, err
	}
	if id, ok := s.ids[k]; ok {
		return id, nil
	}
	id := len(s.states)
	s.ids[k] = id
	s.states = append(s.states, v)
	return id, nil
}

func (s *session[S]) prepare(opt Options, props []Property[S]) (request, error) {
	r := request{Version: protocol, Mode: opt.Mode, Limits: opt.Limits}
	if r.Mode == "" {
		r.Mode = Terminal
	}
	if r.Mode != Terminal && r.Mode != TLC {
		return r, fmt.Errorf("stateright: unknown mode %q", r.Mode)
	}
	if len(s.model.Initial) == 0 || s.model.Next == nil || len(props) == 0 {
		return r, errors.New("stateright: supply initial states, Next and at least one property")
	}
	for _, v := range s.model.Initial {
		id, err := s.intern(v)
		if err != nil {
			return r, err
		}
		r.Initial = append(r.Initial, id)
	}

	seen := make(map[*expr[S]]int)
	var visit func(*expr[S]) (int, error)
	visit = func(e *expr[S]) (int, error) {
		if e == nil {
			return 0, errors.New("stateright: missing formula or fairness predicate")
		}
		if i, ok := seen[e]; ok {
			return i, nil
		}
		n := node{Op: e.op, Name: e.name}
		var err error
		switch e.op {
		case "state", "step":
			if e.name == "" || (e.state == nil && e.step == nil) {
				return 0, errors.New("stateright: atom requires a name and predicate")
			}
		case "not", "next", "always", "eventually", "exists", "forall":
			n.Left, err = visit(e.left)
		default:
			n.Left, err = visit(e.left)
			if err == nil {
				n.Right, err = visit(e.right)
			}
		}
		if err != nil {
			return 0, err
		}
		id := len(r.Nodes)
		seen[e] = id
		r.Nodes = append(r.Nodes, n)
		s.exprs = append(s.exprs, e)
		return id, nil
	}

	names := map[string]bool{}
	for _, p := range props {
		if p.name == "" || names[p.name] {
			return r, fmt.Errorf("stateright: empty or duplicate property name %q", p.name)
		}
		names[p.name] = true
		id, err := visit(p.formula.root)
		if err != nil {
			return r, err
		}
		q := query{Kind: p.kind, Root: id, Fair: []assumption{}}
		for _, f := range p.fair {
			j, err := visit(f.taken.root)
			if err != nil {
				return r, err
			}
			q.Fair = append(q.Fair, assumption{j, f.strong})
		}
		r.Queries = append(r.Queries, q)
	}
	return r, nil
}

func (s *session[S]) expand(ctx context.Context, id int) (row, error) {
	r := row{True: []int{}, Actions: []action{}}
	if id < 0 || id >= len(s.states) {
		return r, fmt.Errorf("unknown state %d", id)
	}
	v := s.states[id]
	for j, p := range s.exprs {
		if p.state != nil && p.state(v) {
			r.True = append(r.True, j)
		}
	}
	next, err := s.model.Next(v)
	if err != nil {
		return r, fmt.Errorf("expand state %d: %w", id, err)
	}
	for _, t := range next {
		if err := ctx.Err(); err != nil {
			return r, err
		}
		if t.Action == "" || !utf8.ValidString(t.Action) {
			return r, fmt.Errorf("invalid action name at state %d", id)
		}
		to, err := s.intern(t.To)
		if err != nil {
			return r, err
		}
		a := action{Name: t.Action, To: to, True: []int{}}
		for j, p := range s.exprs {
			if p.step != nil && p.step(v, t.Action, t.To) {
				a.True = append(a.True, j)
			}
		}
		r.Actions = append(r.Actions, a)
	}
	return r, nil
}

func (s *session[S]) decode(t *Trace[int]) (*Trace[S], error) {
	valid := func(id int) bool { return id >= 0 && id < len(s.states) }
	if !valid(t.Start) {
		return nil, errors.New("stateright: invalid trace root")
	}
	out := &Trace[S]{Start: s.states[t.Start], Prefix: []Hop[S]{}, Cycle: []Hop[S]{}}
	for i, hops := range [][]Hop[int]{t.Prefix, t.Cycle} {
		dst := &out.Prefix
		if i == 1 {
			dst = &out.Cycle
		}
		for _, h := range hops {
			if !valid(h.To) {
				return nil, errors.New("stateright: invalid trace target")
			}
			*dst = append(*dst, Hop[S]{Slot: h.Slot, Action: h.Action, To: s.states[h.To]})
		}
	}
	return out, nil
}

// Check launches one Rust process and checks all properties on the same graph.
// Exhausted search limits yield Inconclusive. Execution failures return an
// error and no verdicts. Cancellation cannot preempt a running Go callback.
func Check[S any](ctx context.Context, m Model[S], opt Options, props ...Property[S]) (*Report[S], error) {
	s := session[S]{model: m, ids: map[any]int{}}
	req, err := s.prepare(opt, props)
	if err != nil {
		return nil, err
	}
	path := opt.Engine
	if opt.Backend != "" {
		if opt.Backend != Both && opt.Backend != TL && opt.Backend != Upstream {
			return nil, fmt.Errorf("unknown backend %q", opt.Backend)
		}
		if path == "" {
			path = "stateright-engine"
			if opt.Backend == Both {
				path = "stateright-both"
			}
			if opt.Backend == Upstream {
				path = "stateright-upstream"
			}
		}
	}
	if path == "" {
		path = os.Getenv("SR_ENGINE")
	}
	if path == "" {
		path = "stateright-engine"
	}
	cmd := exec.CommandContext(ctx, path)
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	in, err := cmd.StdinPipe()
	if err != nil {
		return nil, err
	}
	defer in.Close()
	out, err := cmd.StdoutPipe()
	if err != nil {
		return nil, err
	}
	defer out.Close()
	if err = cmd.Start(); err != nil {
		return nil, fmt.Errorf("stateright: start %s (build with make engine): %w", path, err)
	}
	waited := false
	defer func() {
		if !waited {
			_ = cmd.Process.Kill()
			_ = cmd.Wait()
		}
	}()
	fail := func(err error) error {
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		waited = true
		if ctx.Err() != nil {
			return ctx.Err()
		}
		return fmt.Errorf("stateright: %w (%s)", err, stderr.String())
	}
	send, recv := json.NewEncoder(in), json.NewDecoder(out)
	if err = send.Encode(req); err != nil {
		return nil, fail(err)
	}
	var msg response
	for {
		msg = response{}
		if err = recv.Decode(&msg); err != nil {
			return nil, fail(err)
		}
		if msg.Version != protocol {
			return nil, errors.New("stateright: engine protocol mismatch")
		}
		if msg.Expand == nil {
			break
		}
		r, err := s.expand(ctx, *msg.Expand)
		if err != nil {
			return nil, err
		}
		if err = send.Encode(r); err != nil {
			return nil, fail(err)
		}
	}
	_ = in.Close()
	err = cmd.Wait()
	waited = true
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	if err != nil {
		return nil, fmt.Errorf("stateright: engine: %w (%s)", err, stderr.String())
	}
	if (msg.Backend != string(Both) && msg.Backend != string(Upstream) && msg.Backend != string(TL)) || (opt.Backend != "" && Backend(msg.Backend) != opt.Backend) {
		return nil, fmt.Errorf("stateright: unexpected backend %q", msg.Backend)
	}
	if g := msg.Complete; g != nil && (g.States != len(s.states) || g.Edges < g.States || g.Depth < 0 || g.Depth >= g.States) {
		return nil, errors.New("stateright: inconsistent complete graph statistics")
	}
	if len(msg.Results) != len(props) {
		return nil, errors.New("stateright: missing results")
	}
	report := &Report[S]{Backend: msg.Backend, Mode: req.Mode, Complete: msg.Complete}
	for i, x := range msg.Results {
		p := props[i]
		ok := false
		switch x.Verdict {
		case Inconclusive:
			ok = x.Reason != "" && x.Trace == nil
		case Verified, Unreachable:
			ok = msg.Complete != nil && x.Trace == nil && (x.Verdict == Unreachable) == (p.kind == "reach")
		case Witness, Violated:
			ok = msg.Complete != nil && x.Trace != nil && (x.Verdict == Witness) == (p.kind == "reach") && (len(x.Trace.Cycle) > 0) == (p.kind == "ltl")
		}
		if !ok {
			return nil, fmt.Errorf("stateright: invalid result for %q", p.name)
		}
		result := Result[S]{Name: p.name, Verdict: x.Verdict, Reason: x.Reason}
		if x.Trace != nil {
			result.Trace, err = s.decode(x.Trace)
			if err != nil {
				return nil, err
			}
		}
		report.Results = append(report.Results, result)
	}
	return report, nil
}
