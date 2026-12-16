package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"slices"

	"github.com/ANRGUSC/stateright-frontends/go/examples/raft/wire"
	pb "go.etcd.io/raft/v3/raftpb"
)

type worker struct {
	cmd     *exec.Cmd
	in      io.WriteCloser
	dec     *json.Decoder
	version string
	// A pure memoization keyed by the complete boot image and input history.
	cache map[string]wire.Reply
}

func start(ctx context.Context, path, version string) (*worker, error) {
	cmd := exec.CommandContext(ctx, path)
	cmd.Stderr = os.Stderr
	in, err := cmd.StdinPipe()
	if err != nil {
		return nil, err
	}
	out, err := cmd.StdoutPipe()
	if err != nil {
		in.Close()
		return nil, err
	}
	if err := cmd.Start(); err != nil {
		in.Close()
		out.Close()
		return nil, err
	}
	return &worker{cmd, in, json.NewDecoder(out), version, make(map[string]wire.Reply)}, nil
}

func (w *worker) close() {
	_ = w.in.Close()
	_ = w.cmd.Wait()
}

func (w *worker) call(q wire.Request) (wire.Reply, error) {
	var r wire.Reply
	b, err := json.Marshal(q)
	if err != nil {
		return r, err
	}
	if cached, ok := w.cache[string(b)]; ok {
		return cached, nil
	}
	if _, err = w.in.Write(append(b, '\n')); err != nil {
		return r, err
	}
	if err = w.dec.Decode(&r); err != nil {
		return r, fmt.Errorf("raft %s node %d: %w", w.version, q.ID, err)
	}
	if r.Version != w.version {
		return r, fmt.Errorf("expected Raft %s, received %s", w.version, r.Version)
	}
	w.cache[string(b)] = r
	return r, nil
}

type lab struct{ old, new *worker }

func openLab(ctx context.Context) (*lab, error) {
	dir := os.Getenv("GORIGHT_WORKERS")
	if dir == "" {
		dir = "bin"
	}
	old, err := start(ctx, filepath.Join(dir, "raft35"), "3.5.20")
	if err != nil {
		return nil, err
	}
	newer, err := start(ctx, filepath.Join(dir, "raft36"), "3.6.0")
	if err != nil {
		old.close()
		return nil, err
	}
	return &lab{old, newer}, nil
}
func (l *lab) close() { l.old.close(); l.new.close() }

type record struct {
	Index, Term uint64
	Data        string
}
type node struct {
	New, Down, Leader bool
	History           wire.Request
	Disk              wire.Disk
	Committed         []record
}
type state struct {
	Nodes                                   [3]node
	Submitted, MixedWrite, Dropped, Retried bool
}

// The snapshot is fixed at index 1. All subsequent entries are normal entries.
// Observe only the prefix marked committed by durable HardState.
func committed(d wire.Disk) ([]record, error) {
	var h pb.HardState
	if err := h.Unmarshal(d.Hard); err != nil {
		return nil, err
	}
	if h.Commit < 1 || h.Commit > uint64(len(d.Entries)+1) {
		return nil, fmt.Errorf("invalid commit index %d", h.Commit)
	}
	var rs []record
	for i, data := range d.Entries[:h.Commit-1] {
		var e pb.Entry
		if err := e.Unmarshal(data); err != nil {
			return nil, err
		}
		if e.Index != uint64(i+2) || e.Type != pb.EntryNormal {
			return nil, fmt.Errorf("invalid entry at %d", i+2)
		}
		rs = append(rs, record{e.Index, e.Term, string(e.Data)})
	}
	return rs, nil
}

// Mutate only the fresh successor. Shared input histories and cached worker
// replies are immutable. In particular, append must not reuse a sibling's array.
func (l *lab) apply(s *state, i int, ev wire.Event) ([][]byte, error) {
	n := &s.Nodes[i]
	if n.Down {
		return nil, fmt.Errorf("input to stopped node %d", i+1)
	}
	if ev.Op != "" {
		n.History.Events = append(slices.Clip(n.History.Events), ev)
	}
	w := l.old
	if n.New {
		w = l.new
	}
	r, err := w.call(n.History)
	if err != nil {
		return nil, err
	}
	n.Disk, n.Leader = r.Disk, r.Leader
	n.Committed, err = committed(r.Disk)
	return r.Messages, err
}

// One model step drains a bounded, deterministic FIFO exchange. Packets for a
// stopped node are lost. Crossing the guard aborts the check, never the branch.
func (l *lab) drive(s *state, i int, ev wire.Event, drop bool) error {
	queue, err := l.apply(s, i, ev)
	if err != nil {
		return err
	}
	for count := 0; len(queue) > 0; count++ {
		if count >= 256 {
			return fmt.Errorf("network did not quiesce")
		}
		b := queue[0]
		queue = queue[1:]
		var msg pb.Message
		if err := msg.Unmarshal(b); err != nil {
			return err
		}
		if msg.To < 1 || msg.To > 3 {
			return fmt.Errorf("unexpected peer %d", msg.To)
		}
		j := int(msg.To) - 1
		if s.Nodes[j].Down {
			continue
		}
		if drop && msg.Type == pb.MsgApp && len(msg.Entries) > 0 {
			s.Dropped = true
			drop = false
			continue
		}
		replies, err := l.apply(s, j, wire.Event{Op: "deliver", Data: b})
		if err != nil {
			return err
		}
		queue = append(slices.Clip(queue), replies...)
	}
	if drop {
		return fmt.Errorf("no append was eligible to drop")
	}
	return nil
}

func (l *lab) initial() (state, error) {
	var s state
	for i := range s.Nodes {
		s.Nodes[i].History.ID = uint64(i + 1)
		if err := l.drive(&s, i, wire.Event{}, false); err != nil {
			return s, err
		}
	}
	for _, ev := range []wire.Event{{Op: "campaign"}, {Op: "propose", Data: []byte("A")}, {Op: "tick"}} {
		if err := l.drive(&s, 0, ev, false); err != nil {
			return s, err
		}
	}
	for _, n := range s.Nodes {
		if !n.contains("A") {
			return s, fmt.Errorf("initial write did not replicate")
		}
	}
	return s, nil
}

// Inject a faulty storage migration outside Raft. This deliberately violates
// the assumption that restart preserves the bytes of committed entries.
func corrupt(d wire.Disk) (wire.Disk, error) {
	d.Entries = slices.Clone(d.Entries)
	for i, b := range d.Entries {
		var e pb.Entry
		if err := e.Unmarshal(b); err != nil {
			return d, err
		}
		if string(e.Data) == "A" {
			e.Data = []byte("X")
			data, err := e.Marshal()
			d.Entries[i] = data
			return d, err
		}
	}
	return d, fmt.Errorf("missing entry A")
}

func (l *lab) restart(s *state, i int, damage bool) error {
	d := s.Nodes[i].Disk
	if damage {
		var err error
		d, err = corrupt(d)
		if err != nil {
			return err
		}
	}
	s.Nodes[i] = node{New: true, History: wire.Request{ID: uint64(i + 1), Boot: d}}
	if err := l.drive(s, i, wire.Event{}, false); err != nil {
		return err
	}
	// Heartbeat responses let the leader discover a lagging follower.
	for round := 0; round < 2; round++ {
		if err := l.drive(s, s.leader(), wire.Event{Op: "tick"}, false); err != nil {
			return err
		}
	}
	return nil
}
