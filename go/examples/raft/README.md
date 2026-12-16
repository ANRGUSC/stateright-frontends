# Checking a three-voter Raft upgrade

Can a write commit while an operator replaces the Raft implementation on one voter at a time? This example runs actual `RawNode` code from [etcd Raft v3.5.20](https://github.com/etcd-io/etcd/tree/raft/v3.5.20/raft) and [Raft v3.6.0](https://github.com/etcd-io/raft/tree/v3.6.0). The operator, storage migration, network and workload are a finite Go model.

## Reproduce

From the repository root, run `make demo`. The [sample output](sample.txt) includes the counterexamples. To capture every state of each witness and counterexample, then replay with new workers, run the following commands.

```sh
make all
export GORIGHT_WORKERS="$PWD/bin"
export GORIGHT_ENGINE="$PWD/engine/target/release/goright-engine"
go -C go run ./examples/raft -scenario rolling
go -C go run ./examples/raft -json > /tmp/goright.jsonl
go -C go run ./examples/raft -replay /tmp/goright.jsonl
```

Select `rolling`, `overlap`, `migration` or `all`. The JSON lines contain one report per scenario. Replay reconstructs the Go transitions and checks the saved targets and cycles. Run the full check again to establish the reported verdicts. The demo includes intentional violations, so use `make test` to fail a build when a verdict changes.

## Results

| Scenario | States | Edges | Committed prefixes agree | B eventually commits | Rollout eventually stabilizes |
|---|---:|---:|---|---|---|
| One at a time | 494 | 987 | Verified | Verified | Verified |
| Allow overlapping stops | 506 | 1,011 | Verified | Violated | Violated |
| Corrupt a migrated entry | 494 | 987 | Violated | Verified | Verified |

The maximum shortest-path depth was 11 in each graph. All three had witnesses for a mixed-version commit of B, loss of an append before commit and a completed upgrade. A rollout can succeed on one execution while another execution blocks forever.

**Availability failure.** Stop node 1 and elect node 2. Bring 1 back on 3.6, stop 2 and elect 1. The faulty controller now stops 3 early. The new leader accepts a proposal for B into its local log. Two heartbeats cannot obtain a majority. The controller waits for the write to commit before allowing a restart. Only the `poll` self-loop remains. Weak fairness permits that cycle because no useful controller action is enabled. Preventing the second stop removes this execution.

**Consistency failure.** Stop node 2 and restart it on 3.6 with a migration that rewrites the bytes of committed A to X at the same index and term. The restarted replica and its peers disagree immediately. This is a deliberate violation of the durable-storage contract. Progress alone would miss it.

Both faults are injected in the surrounding Go code. Neither result establishes a defect in Raft or the etcd server.

## What the checker observes

- **Agreement** compares every pair of durable logs, including stopped replicas, through the smaller commit index. It compares index, term and payload. The shared snapshot at index 1 is fixed.
- **Write progress** is `G(submitted_B → F committed_B)`. Commitment means at least one live replica's persisted HardState marks B committed. A successful return from `Propose` alone is insufficient.
- **Rollout stabilization** is `F G complete`. Completion requires all voters running 3.6 with B committed locally and a leader present.
- Both temporal queries assume weak fairness on the class of all controller actions other than `poll`. A continuously available opportunity to advance cannot be ignored forever. Safety has no fairness restriction.

## Exploration boundary

1. Start with three voters on 3.5, a common term-1 snapshot, node 1 elected and write A committed everywhere. The initialization is deterministic.
2. Branch over all six upgrade orders. When the leader goes down, branch over both live candidates. A campaign drains the election and replication exchange. Unexpected campaign failure aborts the run.
3. Issue B once during the first, second or third planned outage. Branch over delivering or dropping one data-bearing AppendEntries to the live follower. A pending write gets one retry phase of two leader heartbeats. Restarts wait for the submitted write to commit.
4. A restart loads the old HardState and entries into the 3.6 worker, discards volatile state and drives two leader heartbeats for catch-up. The overlap variant also permits stopping the last old follower when the live pair has a new leader. The migration variant damages the first restart.
5. Observe states between controller actions. Messages to stopped nodes are lost. Other traffic drains in FIFO order with each Ready batch stably sorted by destination. Explicit polling is possible everywhere. The guards on Ready batches and deliveries abort the run on overflow. They never silently prune a branch.

There are no arbitrary packet permutations, mid-batch crashes, follower timeout races, membership changes or concurrent client transactions. Only leaders tick. Elections use explicit campaigns, so a randomized follower timeout cannot select a branch. The progress checks express eventual commitment and completion under these scheduling assumptions. They do not measure downtime or prove client-visible linearizability.

## Implementation

[The controller](model.go) defines the model, mutations, fairness and properties. [The harness](cluster.go) exchanges serialized Raft messages between workers. [The worker](worker/main.go) calls `NewRawNode`, `Campaign`, `Propose`, `Step`, `Tick`, `Ready` and `Advance`. It persists entries and HardState before releasing messages and assumes immediate application. Both module versions register the same protobuf names. Building the worker twice with different imports isolates those registrations without changing either dependency.

Each worker reconstructs an individual node from its boot image and the complete sequence of inputs since boot. Only the final operation's messages are routed. The harness caches these pure calls by the full request bytes. GoRight keys states by the full serialized cluster, including those histories. This retains separate paths when volatile state could differ. It is conservative and more expensive than a proven smaller abstraction.

## Extending the experiment

The next useful step is to expose individual in-flight message deliveries and crash points around persistence as model transitions. Bound the number of outstanding messages, writes and timeouts explicitly. Then add client histories for linearizable reads and writes, and compare old-only, new-only and mixed deployments under identical schedules. Keep counterexamples that reproduce against an independent harness before attributing any failure to an upstream release.
