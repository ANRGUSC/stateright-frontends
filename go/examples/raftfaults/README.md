# Raft reads and durability during a partition

Can an old leader return A after two connected voters commit B? Can the
majority commit without waiting for a third voter? The model runs three
unmodified [Raft v3.6.0 RawNodes](https://github.com/etcd-io/raft/tree/v3.6.0)
and compares the same schedules under several storage and read policies.

## Run from the repository root

```sh
make engine
export SR_ENGINE="$PWD/engine/target/release/stateright-engine"
go -C go run ./examples/raftfaults/cmd
go -C go run ./examples/raftfaults/cmd -local-read -early-ack -corrupt
go -C go test -count=1 ./examples/raftfaults/...
```

Use `make upstream` and set `SR_ENGINE` to
`$PWD/engine-upstream/target/release/stateright-upstream` to repeat with
upstream Stateright. Both commands print traces and replay them through the
same Go model. Use the tests to enforce expected verdicts in CI. Other Go
harnesses can import the example package and reuse `Policy{}.Model()`,
`Properties()` or the exported `State` observations.

## What runs

1. Elect node 1 and commit A everywhere. Block messages entering node 1,
   leaving it, or both. Propose X to 1. Check that it cannot commit X at
   this point. A later leader could legitimately commit an inherited X.
2. Campaign on node 2 during the cut and propose B. Deliver its append to
   3 normally, drop it, hold it until a heartbeat overtakes it, or crash 3
   between its cache write and simulated fsync. Cold restart reconstructs a
   fresh RawNode from the saved HardState and log. After a transient fault
   the model drives two leader ticks for retransmission.
3. Check commit and count durable copies **before healing**. Check that
   node 2 commits with two available voters. Check that the old replica
   cannot return stale data and that node 2 can answer a ReadIndex request.
   The model distinguishes a missing response from a read of A.
4. Heal and run two heartbeats. Compare the overlapping committed log
   prefixes, including term, index and data. Two leaders in different terms
   during the partition are allowed.

## Contract checks

The baseline spans 12 schedules and 67 states. All eight invariants verify.
Four separate reachability witnesses confirm a two-copy commit, loss,
reordering and a pre-sync crash. Running each mutation in isolation yields
the following reproducible results.

| Option | Change to the embedding | Expected violation |
|---|---|---|
| `-local-read` | Serve the old replica's applied value without ReadIndex | A returned after B committed |
| `-early-ack` | Release 3's response without durable storage, then crash and stop at this checkpoint | B committed on 2 with just one durable copy |
| `-corrupt` | Rewrite committed B to C on 3 during a restart after healing | Committed prefixes disagree |

Raft's [integration contract](https://github.com/etcd-io/raft/blob/v3.6.0/doc.go)
assigns persistence and application to the caller. The baseline selects
synchronous storage, immediate application, the default safe read option,
no pre-vote or quorum timeout checks, and no automatic client retries. It
models an atomic flush into a separate image before releasing messages.
These policies describe this harness. Production etcd has its own storage
and client configuration. The three failures illustrate injected application
errors and make no claim about defects in the library or server.

## Bounds and replay

Each state includes the entire command prefix. The harness re-executes
the prefix from the common snapshot for every successor. It sorts messages
in each Ready batch by destination with stable ties and drains traffic in
FIFO order except for the selected fault. Only the new leader ticks.
The limits of 64 Ready batches and 256 deliveries per exchange abort
exploration if exceeded. RawNode assertions reported through its configured
logger lead to a terminal failure state with a diagnostic. Ordinary driver
errors and unrelated panics abort the check.

These are selected schedules with observations at command boundaries.
There is no enumeration of arbitrary packet order, concurrent read intervals,
file-system behavior, majority storage loss or randomized election timeouts.
The read checks use a known preceding write and do not establish general
linearizability. See [the rolling upgrade model](../raft/) for a separate
mixed-version workload.
