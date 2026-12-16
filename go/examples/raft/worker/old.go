//go:build raft35

package main

import (
	raft "go.etcd.io/etcd/raft/v3"
	pb "go.etcd.io/etcd/raft/v3/raftpb"
)

const version = "3.5.20"
const leader = raft.StateLeader

type (
	config    = raft.Config
	logger    = raft.DefaultLogger
	rawNode   = raft.RawNode
	memory    = raft.MemoryStorage
	message   = pb.Message
	hardState = pb.HardState
	entry     = pb.Entry
	snapshot  = pb.Snapshot
	metadata  = pb.SnapshotMetadata
	conf      = pb.ConfState
)

var (
	newStorage    = raft.NewMemoryStorage
	newNode       = raft.NewRawNode
	emptyHard     = raft.IsEmptyHardState
	emptySnapshot = raft.IsEmptySnap
)
