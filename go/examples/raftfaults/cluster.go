// Package raftfaults explores bounded faults around actual Raft v3.6 RawNodes.
package raftfaults

import (
	"fmt"
	"io"
	"log"
	"slices"
	"sort"

	raft "go.etcd.io/raft/v3"
	pb "go.etcd.io/raft/v3/raftpb"
)

// A fixed snapshot at index 1 establishes three voters. The application is a
// register. Applying the committed prefix is synchronous, as is boot recovery.
type disk struct {
	hard    pb.HardState
	entries []pb.Entry
}

func (d disk) value() string {
	var v string
	for _, e := range d.entries {
		if e.Index <= d.hard.Commit && len(e.Data) > 0 {
			v = string(e.Data)
		}
	}
	return v
}

type replica struct {
	raw    *raft.RawNode
	cache  *raft.MemoryStorage
	stable disk
}

func (n *replica) boot(id uint64) error {
	m := raft.NewMemoryStorage()
	snap := pb.Snapshot{Metadata: pb.SnapshotMetadata{Index: 1, Term: 1, ConfState: pb.ConfState{Voters: []uint64{1, 2, 3}}}}
	if err := m.ApplySnapshot(snap); err != nil {
		return err
	}
	if err := m.SetHardState(n.stable.hard); err != nil {
		return err
	}
	if err := m.Append(n.stable.entries); err != nil {
		return err
	}
	rn, err := raft.NewRawNode(&raft.Config{
		ID: id, Storage: m, Applied: n.stable.hard.Commit, HeartbeatTick: 1, ElectionTick: 10,
		MaxSizePerMsg: 1 << 20, MaxInflightMsgs: 16, Logger: protocolLogger{&raft.DefaultLogger{Logger: log.New(io.Discard, "", 0)}},
	})
	n.raw, n.cache = rn, m
	return err
}

func (n *replica) flush() error {
	h, _, err := n.cache.InitialState()
	if err != nil {
		return err
	}
	last, err := n.cache.LastIndex()
	if err != nil {
		return err
	}
	if last == 1 {
		n.stable = disk{hard: h}
		return nil
	}
	es, err := n.cache.Entries(2, last+1, ^uint64(0))
	if err != nil {
		return err
	}
	// Entries are immutable. Own the slice and replace any damaged payload
	// rather than changing bytes in the RawNode's working storage.
	n.stable = disk{h, slices.Clone(es)}
	return nil
}

type cluster struct {
	peers  [3]replica
	cut    string
	policy Policy
	fault  string
	held   *pb.Message
	dirty  bool
	seen   Observation
}

func (c *cluster) blocked(m pb.Message) bool {
	return (m.From == 1 && (c.cut == "isolate" || c.cut == "block-out")) ||
		(m.To == 1 && (c.cut == "isolate" || c.cut == "block-in"))
}

func carriesB(es []pb.Entry) bool {
	return slices.ContainsFunc(es, func(e pb.Entry) bool { return string(e.Data) == "B" })
}

// Delay the first unsynced append on peer 3 only. Safe storage releases no
// messages on crash. The AckBeforeSync mutant violates the embedding contract.
func (c *cluster) ready(id uint64) ([]pb.Message, error) {
	n := &c.peers[id-1]
	var out []pb.Message
	for batches := 0; n.raw.HasReady(); batches++ {
		if batches >= 64 {
			return nil, fmt.Errorf("Ready failed to drain")
		}
		rd := n.raw.Ready()
		if !raft.IsEmptySnap(rd.Snapshot) {
			return nil, fmt.Errorf("unexpected snapshot")
		}
		if err := n.cache.Append(rd.Entries); err != nil {
			return nil, err
		}
		if !raft.IsEmptyHardState(rd.HardState) {
			if err := n.cache.SetHardState(rd.HardState); err != nil {
				return nil, err
			}
		}
		if id == 3 && c.fault == "crash" && carriesB(rd.Entries) {
			c.fault = ""
			c.seen.Crashed = true
			if !c.policy.AckBeforeSync {
				return nil, n.boot(id)
			}
			c.dirty = true
		}
		if id != 3 || !c.dirty {
			if err := n.flush(); err != nil {
				return nil, err
			}
		}
		for _, r := range rd.ReadStates {
			if r.Index > n.stable.hard.Commit {
				return nil, fmt.Errorf("read ahead of applied state")
			}
			switch string(r.RequestCtx) {
			case "old":
				c.seen.OldRead = n.stable.value()
			case "new":
				c.seen.NewRead = n.stable.value()
			default:
				return nil, fmt.Errorf("unexpected read context")
			}
		}
		// Map iteration order must never influence a replay.
		sort.SliceStable(rd.Messages, func(i, j int) bool { return rd.Messages[i].To < rd.Messages[j].To })
		out = append(out, rd.Messages...)
		n.raw.Advance(rd)
	}
	return out, nil
}

func (c *cluster) drive(id uint64) error {
	queue, err := c.ready(id)
	if err != nil {
		return err
	}
	for count := 0; len(queue) > 0; count++ {
		if count >= 256 {
			return fmt.Errorf("network failed to quiesce")
		}
		m := queue[0]
		queue = queue[1:]
		if c.blocked(m) {
			continue
		}
		if m.To == 3 && m.Type == pb.MsgApp && carriesB(m.Entries) {
			switch c.fault {
			case "drop":
				c.fault = ""
				c.seen.Dropped = true
				continue
			case "reorder":
				c.fault = ""
				c.held = &m
				continue
			}
		}
		if err := c.peers[m.To-1].raw.Step(m); err != nil {
			return err
		}
		more, err := c.ready(m.To)
		if err != nil {
			return err
		}
		queue = append(queue, more...)
		// Deliver an actual heartbeat to 3 ahead of its delayed append.
		if m.To == 3 && m.Type == pb.MsgHeartbeat && c.held != nil {
			queue = append(queue, *c.held)
			c.held = nil
			c.seen.Reordered = true
		}
	}
	if c.dirty {
		c.dirty = false
		return c.peers[2].boot(3)
	}
	return nil
}

func start(p Policy) (*cluster, error) {
	c := &cluster{policy: p}
	for i := range c.peers {
		c.peers[i].stable.hard = pb.HardState{Term: 1, Commit: 1}
		if err := c.peers[i].boot(uint64(i + 1)); err != nil {
			return nil, err
		}
	}
	if err := c.peers[0].raw.Campaign(); err != nil {
		return nil, err
	}
	if err := c.drive(1); err != nil {
		return nil, err
	}
	if err := c.peers[0].raw.Propose([]byte("A")); err != nil {
		return nil, err
	}
	if err := c.drive(1); err != nil {
		return nil, err
	}
	for _, n := range c.peers {
		if n.stable.value() != "A" {
			return nil, fmt.Errorf("A did not commit")
		}
	}
	return c, nil
}

// RawNode normally aborts on a failed internal assertion. Tag only its own
// logger signals, so panics caused by the harness still fail the run.
type protocolAssertion string
type protocolLogger struct{ *raft.DefaultLogger }

func (protocolLogger) Fatal(v ...any) { panic(protocolAssertion(fmt.Sprint(v...))) }
func (protocolLogger) Fatalf(format string, v ...any) {
	panic(protocolAssertion(fmt.Sprintf(format, v...)))
}
func (protocolLogger) Panic(v ...any) { panic(protocolAssertion(fmt.Sprint(v...))) }
func (protocolLogger) Panicf(format string, v ...any) {
	panic(protocolAssertion(fmt.Sprintf(format, v...)))
}
