// Package wire is the version-independent interface to a single Raft worker.
// All Raft messages, entries and HardState values use their protobuf bytes.
package wire

type Disk struct {
	Hard    []byte
	Entries [][]byte
}

type Event struct {
	Op   string
	Data []byte
}

// Request reconstructs one node from its last boot image and all local
// inputs since boot. Other nodes' private Raft state is irrelevant here.
type Request struct {
	ID     uint64
	Boot   Disk
	Events []Event
}

type Reply struct {
	Version  string
	Disk     Disk
	Leader   bool
	Messages [][]byte
}
