// Build this command twice. The two raftpb packages register the same
// protobuf names, so each process links exactly one upstream release.
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"os"
	"sort"

	"github.com/ANRGUSC/stateright-frontends/go/examples/raft/wire"
)

type replica struct {
	node  *rawNode
	store *memory
}

func boot(id uint64, disk wire.Disk) (*replica, error) {
	store := newStorage()
	// A common, already-applied snapshot establishes the three voters.
	base := snapshot{Metadata: metadata{Index: 1, Term: 1, ConfState: conf{Voters: []uint64{1, 2, 3}}}}
	if err := store.ApplySnapshot(base); err != nil {
		return nil, err
	}
	h := hardState{Term: 1, Commit: 1}
	if len(disk.Hard) > 0 {
		h = hardState{}
		if err := h.Unmarshal(disk.Hard); err != nil {
			return nil, err
		}
	}
	if err := store.SetHardState(h); err != nil {
		return nil, err
	}
	entries := make([]entry, len(disk.Entries))
	for i, data := range disk.Entries {
		if err := entries[i].Unmarshal(data); err != nil {
			return nil, err
		}
	}
	if err := store.Append(entries); err != nil {
		return nil, err
	}
	n, err := newNode(&config{
		ID: id, Storage: store, Applied: h.Commit,
		ElectionTick: 10, HeartbeatTick: 1, MaxSizePerMsg: 1 << 20, MaxInflightMsgs: 16,
		Logger: &logger{Logger: log.New(io.Discard, "", 0)},
	})
	if err != nil {
		return nil, err
	}
	return &replica{n, store}, nil
}

// Persist the Ready batch before releasing messages. Application is immediate.
// The fixed configuration never transfers snapshots or changes membership.
func (r *replica) drain() ([][]byte, error) {
	var messages [][]byte
	for batches := 0; r.node.HasReady(); batches++ {
		if batches >= 64 {
			return nil, errors.New("Ready did not quiesce")
		}
		rd := r.node.Ready()
		if !emptySnapshot(rd.Snapshot) {
			return nil, errors.New("unexpected snapshot")
		}
		if err := r.store.Append(rd.Entries); err != nil {
			return nil, err
		}
		if !emptyHard(rd.HardState) {
			if err := r.store.SetHardState(rd.HardState); err != nil {
				return nil, err
			}
		}
		// Raft can iterate a map of peers. Keep per-destination FIFO order.
		sort.SliceStable(rd.Messages, func(i, j int) bool { return rd.Messages[i].To < rd.Messages[j].To })
		for _, m := range rd.Messages {
			data, err := m.Marshal()
			if err != nil {
				return nil, err
			}
			messages = append(messages, data)
		}
		r.node.Advance(rd)
	}
	return messages, nil
}

func (r *replica) image() (wire.Disk, error) {
	var d wire.Disk
	h, _, err := r.store.InitialState()
	if err != nil {
		return d, err
	}
	d.Hard, err = h.Marshal()
	if err != nil {
		return d, err
	}
	last, err := r.store.LastIndex()
	if err != nil || last == 1 {
		return d, err
	}
	es, err := r.store.Entries(2, last+1, ^uint64(0))
	if err != nil {
		return d, err
	}
	for _, e := range es {
		data, err := e.Marshal()
		if err != nil {
			return d, err
		}
		d.Entries = append(d.Entries, data)
	}
	return d, nil
}

func execute(q wire.Request) (wire.Reply, error) {
	resp := wire.Reply{Version: version}
	r, err := boot(q.ID, q.Boot)
	if err != nil {
		return resp, err
	}
	resp.Messages, err = r.drain()
	if err != nil {
		return resp, err
	}
	// Prefix outputs were already routed when these inputs were first
	// encountered. Only expose outputs from the final operation.
	for _, ev := range q.Events {
		switch ev.Op {
		case "campaign":
			err = r.node.Campaign()
		case "propose":
			err = r.node.Propose(ev.Data)
		case "tick":
			if r.node.BasicStatus().RaftState != leader {
				return resp, errors.New("only leaders may tick in this model")
			}
			r.node.Tick()
		case "deliver":
			var m message
			if err = m.Unmarshal(ev.Data); err != nil {
				return resp, err
			}
			if m.To != q.ID {
				return resp, errors.New("wrong destination")
			}
			err = r.node.Step(m)
		default:
			return resp, fmt.Errorf("unknown op %q", ev.Op)
		}
		if err != nil {
			return resp, err
		}
		resp.Messages, err = r.drain()
		if err != nil {
			return resp, err
		}
	}
	resp.Leader = r.node.BasicStatus().RaftState == leader
	resp.Disk, err = r.image()
	return resp, err
}

func main() {
	dec, enc := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var q wire.Request
		err := dec.Decode(&q)
		if errors.Is(err, io.EOF) {
			return
		}
		if err != nil {
			log.Fatal(err)
		}
		resp, err := execute(q)
		if err != nil {
			log.Fatal(err)
		}
		if err := enc.Encode(resp); err != nil {
			log.Fatal(err)
		}
	}
}
