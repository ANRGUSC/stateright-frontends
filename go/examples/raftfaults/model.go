package raftfaults

import (
	"fmt"
	"slices"
	"strings"

	sr "github.com/ANRGUSC/stateright-frontends/go"
	pb "go.etcd.io/raft/v3/raftpb"
)

// Policy selects deliberate mutations of the embedding, never of RawNode.
type Policy struct {
	UnsafeLocalRead bool // bypass ReadIndex on the isolated replica
	AckBeforeSync   bool // release the follower's ack before syncing B
	Corrupt         bool // flip a byte of committed data on peer 3
}

type Observation struct {
	Hazard string
	// Observed immediately after proposing X, before the competing campaign.
	MinorityCommit bool
	// Current measurements, including the pre-healing B checkpoint.
	CommittedB                  bool
	StableCopies                int
	SameTermLeaders             bool
	Diverged                    bool
	OldRead, NewRead            string // empty string means no response
	Dropped, Reordered, Crashed bool
}

// Prefix is part of the key, even if two observations coincide. Each step
// replays real nodes from the same snapshot and the complete action sequence.
type State struct {
	Prefix string
	Observation
}

func (c *cluster) observe() {
	o := &c.seen
	o.StableCopies = 0
	o.CommittedB = c.peers[1].stable.value() == "B"
	for i, n := range c.peers {
		a := n.raw.BasicStatus()
		if carriesB(n.stable.entries) {
			o.StableCopies++
		}
		for _, other := range c.peers[:i] {
			b := other.raw.BasicStatus()
			if a.ID == a.Lead && b.ID == b.Lead && a.Term == b.Term {
				o.SameTermLeaders = true
			}
			k := min(n.stable.hard.Commit, other.stable.hard.Commit) - 1
			if !slices.EqualFunc(n.stable.entries[:k], other.stable.entries[:k],
				func(x, y pb.Entry) bool {
					return x.Term == y.Term && x.Index == y.Index && string(x.Data) == string(y.Data)
				}) {
				o.Diverged = true
			}
		}
	}
}

func (c *cluster) step(action string) error {
	old, newer := c.peers[0].raw, c.peers[1].raw
	switch action {
	case "isolate", "block-in", "block-out":
		c.cut = action
	case "propose-X":
		if err := old.Propose([]byte("X")); err != nil {
			return err
		}
		if err := c.drive(1); err != nil {
			return err
		}
		c.seen.MinorityCommit = c.peers[0].stable.value() == "X"
	case "elect-2":
		if err := newer.Campaign(); err != nil {
			return err
		}
		if err := c.drive(2); err != nil {
			return err
		}
		if newer.BasicStatus().Lead != 2 {
			return fmt.Errorf("campaign failed with two connected voters")
		}
	case "B-normal", "B-drop", "B-reorder", "B-crash":
		c.fault = strings.TrimPrefix(action, "B-")
		if err := newer.Propose([]byte("B")); err != nil {
			return err
		}
		if err := c.drive(2); err != nil {
			return err
		}
		if c.fault != "normal" && c.fault != "" {
			return fmt.Errorf("fault %s did not fire", c.fault)
		}
	case "retry", "heal":
		if action == "heal" {
			c.cut = ""
		}
		for range 2 {
			newer.Tick()
			if err := c.drive(2); err != nil {
				return err
			}
		}
		if c.held != nil {
			return fmt.Errorf("packet not released")
		}
	case "read-old":
		if c.policy.UnsafeLocalRead {
			c.seen.OldRead = c.peers[0].stable.value()
			break
		}
		old.ReadIndex([]byte("old"))
		if err := c.drive(1); err != nil {
			return err
		}
	case "read-new":
		newer.ReadIndex([]byte("new"))
		if err := c.drive(2); err != nil {
			return err
		}
	case "corrupt-3":
		n := &c.peers[2]
		for i, e := range n.stable.entries {
			if string(e.Data) == "B" && e.Index <= n.stable.hard.Commit {
				n.stable.entries[i].Data = []byte("C")
				return n.boot(3)
			}
		}
		return fmt.Errorf("no committed B on 3")
	default:
		return fmt.Errorf("unknown action %q", action)
	}
	return nil
}

func trapAssertion(prefix string, state *State) {
	if failure := recover(); failure != nil {
		reason, ok := failure.(protocolAssertion)
		if !ok {
			panic(failure)
		}
		*state = State{Prefix: prefix, Observation: Observation{Hazard: "RawNode: " + string(reason)}}
	}
}

func (p Policy) replay(prefix string) (state State, err error) {
	defer trapAssertion(prefix, &state)
	c, err := start(p)
	if err != nil {
		return State{}, err
	}
	for _, action := range strings.Fields(prefix) {
		if err := c.step(action); err != nil {
			return State{}, fmt.Errorf("%s: %w", prefix, err)
		}
		c.observe()
	}
	return State{Prefix: prefix, Observation: c.seen}, nil
}

func (p Policy) choices(s State) []string {
	if s.Hazard != "" {
		return nil
	}
	if s.Prefix == "" {
		return []string{"isolate", "block-in", "block-out"}
	}
	actions := strings.Fields(s.Prefix)
	switch actions[len(actions)-1] {
	case "isolate", "block-in", "block-out":
		return []string{"propose-X"}
	case "propose-X":
		return []string{"elect-2"}
	case "elect-2":
		return []string{"B-normal", "B-drop", "B-reorder", "B-crash"}
	case "B-crash":
		// After violating stable-storage assumptions, stop at the bad ack.
		if p.AckBeforeSync {
			return nil
		}
		return []string{"retry"}
	case "B-drop", "B-reorder":
		return []string{"retry"}
	case "B-normal", "retry":
		return []string{"read-old"}
	case "read-old":
		return []string{"read-new"}
	case "read-new":
		return []string{"heal"}
	case "heal":
		if p.Corrupt {
			return []string{"corrupt-3"}
		}
	}
	return nil
}

func (p Policy) Model() sr.Model[State] {
	return sr.Model[State]{Initial: []State{{}}, Next: func(s State) ([]sr.Transition[State], error) {
		var row []sr.Transition[State]
		for _, a := range p.choices(s) {
			t, err := p.replay(strings.TrimSpace(s.Prefix + " " + a))
			if err != nil {
				return nil, err
			}
			row = append(row, sr.Transition[State]{Action: a, To: t})
		}
		return row, nil
	}}
}

func Properties() []sr.Property[State] {
	return []sr.Property[State]{
		sr.Invariant("no protocol assertion", func(s State) bool { return s.Hazard == "" }),
		sr.Invariant("no minority commit", func(s State) bool { return !s.MinorityCommit }),
		sr.Invariant("no two leaders in one term", func(s State) bool { return !s.SameTermLeaders }),
		sr.Invariant("committed prefixes agree", func(s State) bool { return !s.Diverged }),
		sr.Invariant("B commit needs two stable copies", func(s State) bool { return !s.CommittedB || s.StableCopies >= 2 }),
		sr.Invariant("connected majority commits B before healing", func(s State) bool {
			return s.Hazard != "" || !(strings.HasSuffix(s.Prefix, " B-normal") || strings.HasSuffix(s.Prefix, " retry")) || s.CommittedB
		}),
		sr.Invariant("old replica never returns stale data", func(s State) bool { return s.OldRead == "" || s.OldRead == "B" }),
		sr.Invariant("majority ReadIndex returns B", func(s State) bool {
			return s.Hazard != "" || !strings.HasSuffix(s.Prefix, " read-new") || s.NewRead == "B"
		}),
		sr.Reachable("B committed with just two copies", func(s State) bool { return s.CommittedB && s.StableCopies == 2 }),
		sr.Reachable("dropped append", func(s State) bool { return s.Dropped }),
		sr.Reachable("heartbeat overtakes append", func(s State) bool { return s.Reordered }),
		sr.Reachable("crash before fsync", func(s State) bool { return s.Crashed }),
	}
}
