package main

import (
	"encoding/json"
	"fmt"
	"slices"

	sr "github.com/ANRGUSC/stateright-frontends/go"
	"github.com/ANRGUSC/stateright-frontends/go/examples/raft/wire"
)

type scenario string

const (
	rolling   scenario = "rolling"
	overlap   scenario = "overlap"
	migration scenario = "migration"
)

func (n node) contains(x string) bool {
	return slices.ContainsFunc(n.Committed, func(e record) bool { return e.Data == x })
}
func (s state) leader() int {
	for i, n := range s.Nodes {
		if !n.Down && n.Leader {
			return i
		}
	}
	return -1
}
func (s state) stopped() int {
	count := 0
	for _, n := range s.Nodes {
		if n.Down {
			count++
		}
	}
	return count
}

func agreement(s state) bool {
	for i, a := range s.Nodes {
		for _, b := range s.Nodes[:i] {
			k := min(len(a.Committed), len(b.Committed))
			if !slices.Equal(a.Committed[:k], b.Committed[:k]) {
				return false
			}
		}
	}
	return true
}
func accepted(s state) bool {
	return slices.ContainsFunc(s.Nodes[:], func(n node) bool { return !n.Down && n.contains("B") })
}
func complete(s state) bool {
	for _, n := range s.Nodes {
		if !n.New || n.Down || !n.contains("B") {
			return false
		}
	}
	return s.leader() >= 0
}

func mixed(s state) bool {
	old, newer := false, false
	for _, n := range s.Nodes {
		if !n.Down {
			old = old || !n.New
			newer = newer || n.New
		}
	}
	return old && newer
}

func properties() []sr.Property[state] {
	pending := sr.Atom("submitted", func(s state) bool { return s.Submitted })
	ack := sr.Atom("committed", accepted)
	done := sr.Atom("complete", complete)
	work := sr.Weak("controller", func(_ state, a string, _ state) bool { return a != "poll" })
	return []sr.Property[state]{
		sr.Invariant("committed prefixes agree", agreement),
		sr.LTL("submitted B eventually commits", pending.LeadsTo(ack), work),
		sr.LTL("rollout eventually stabilizes", done.Always().Eventually(), work),
		sr.Reachable("mixed-version commit of B", func(s state) bool {
			return s.MixedWrite && accepted(s)
		}),
		sr.Reachable("append lost before commit", func(s state) bool { return s.Dropped && !accepted(s) }),
		sr.Reachable("all replicas upgraded", complete),
	}
}

type transition = sr.Transition[state]

// Controller policy: stop one old node, elect a replacement if needed,
// and issue B during any one of the three outages. Once submitted, B must
// commit before restart. The overlap mutation can take the last live
// follower down before the write. Polling never advances protocol time.
func (l *lab) model(sc scenario) (sr.Model[state], error) {
	initial, err := l.initial()
	if err != nil {
		return sr.Model[state]{}, err
	}
	next := func(s state) ([]transition, error) {
		out := []transition{{Action: "poll", To: s}}
		add := func(a string, t state) { out = append(out, transition{Action: a, To: t}) }
		down, leader := s.stopped(), s.leader()
		if down == 0 {
			for i, n := range s.Nodes {
				if n.New {
					continue
				}
				t := s
				t.Nodes[i].Down = true
				t.Nodes[i].Leader = false
				add(fmt.Sprintf("stop %d", i+1), t)
			}
			return out, nil
		}
		if leader < 0 {
			for i, n := range s.Nodes {
				if n.Down {
					continue
				}
				t := s
				if err := l.drive(&t, i, wire.Event{Op: "campaign"}, false); err != nil {
					return nil, err
				}
				if t.leader() != i {
					return nil, fmt.Errorf("campaign %d failed in synchronous quorum", i+1)
				}
				add(fmt.Sprintf("elect %d", i+1), t)
			}
			return out, nil
		}
		if !s.Submitted {
			if sc == overlap && down == 1 && mixed(s) && s.Nodes[leader].New {
				for i, n := range s.Nodes {
					if n.Down || i == leader {
						continue
					}
					t := s
					t.Nodes[i].Down = true
					add(fmt.Sprintf("stop %d early", i+1), t)
				}
			}
			for _, drop := range []bool{false, true} {
				if drop && down > 1 {
					continue
				}
				t := s
				t.Submitted = true
				t.MixedWrite = mixed(s)
				if err := l.drive(&t, leader, wire.Event{Op: "propose", Data: []byte("B")}, drop); err != nil {
					return nil, err
				}
				action := fmt.Sprintf("propose B on %d", leader+1)
				if drop {
					action += " and lose AppendEntries"
				}
				add(action, t)
			}
			// Defer B only if another planned outage remains.
			if down > 1 || !slices.ContainsFunc(s.Nodes[:], func(n node) bool { return !n.New && !n.Down }) {
				return out, nil
			}
		} else if !accepted(s) {
			if !s.Retried {
				t := s
				t.Retried = true
				for range 2 {
					if err := l.drive(&t, leader, wire.Event{Op: "tick"}, false); err != nil {
						return nil, err
					}
				}
				add("retry via two heartbeats", t)
			}
			return out, nil
		}
		for i, n := range s.Nodes {
			if !n.Down {
				continue
			}
			t := s
			damage := sc == migration && !slices.ContainsFunc(s.Nodes[:], func(n node) bool { return n.New })
			if err := l.restart(&t, i, damage); err != nil {
				return nil, err
			}
			action := fmt.Sprintf("restart %d on 3.6", i+1)
			if damage {
				action += " with A changed to X"
			}
			add(action, t)
		}
		return out, nil
	}
	return sr.Model[state]{
		Initial: []state{initial}, Next: next,
		// Keep complete local histories. Equality on status or committed
		// prefixes alone would discard Raft's volatile replication state.
		Key: func(s state) string {
			b, err := json.Marshal(s)
			if err != nil {
				panic(err)
			}
			return string(b)
		},
	}, nil
}
