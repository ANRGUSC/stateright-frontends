# Experimental Solidity frontend

[Counter.sol](Counter.sol) increments up to two or resets to zero. The
[adapter](frontend.js) compiles Solidity with solc-js 0.8.30 (Shanghai target)
and executes creation bytecode in EthereumJS EVM. Each successor and replay
step restores the deployed code and storage in a fresh EVM, calls the chosen
function using its compiler-generated selector, and reads the resulting
storage word as a JavaScript bigint. The [JavaScript client](../javascript/)
sends those transitions to the selected checker. No RPC endpoint is needed.

Use Node 22.13+ and npm from a checkout. Put the desired
[checker executables](../docs/install.md) on PATH for the last two commands.

```sh
cd evm
npm ci
npm test
npm run check -- stateright-tl
npm run check -- stateright
```

[The driver](counter.js) checks three reachable states, six edges and depth
two, then replays each returned trace. The expected verdicts are:

| Property | Verdict | Explanation |
| --- | --- | --- |
| bounded | Verified | The counter never exceeds two. |
| full | Witness | Two increments reach capacity. |
| below capacity | Violated | The same path refutes the strict bound. |
| returns to zero repeatedly | Violated | Repeating increment at capacity leaves the counter at two. |
| with fair reset | Verified | Weak fairness forces the continuously enabled reset to recur. |

## Multiple callers and payable transactions

[Contributions.sol](Contributions.sol) accepts a dynamic string and funds up to
a constructor-defined cap. [The harness](contributions.js) supplies two accounts
and actions. Both commands above also check these seven histories through
depth two and replay the traces. The sum of mapping credits matches the
contract balance and total, and funds across all three accounts remain constant.
Alice adding two wei and Bob adding one reaches the cap. Alice adding twice
causes a revert on her second payment. The rollback preserves her funds and
credit while consuming her nonce.

Use [transactionModel](transactions.js) with a self-contained Solidity source,
contract name and options object.

- Set `accounts` to a map of hex addresses to initial wei balances. Set
  `deployer`, optional `constructorArgs` and optional `endowment`.
- Give a finite `depth` and ordered `actions`. Each action has a unique
  `label`, a `from` account, an ABI `method` signature and optional `args`,
  `value` and `gasLimit`. Use bigint for wei amounts, gas and slot IDs.
  Ethers encodes arguments, including dynamic types and tuples.
- Set `reads` to an ordered list of ABI getter calls with `from`, `method`
  and optional `args`. Each runs in isolation under static execution.
  Use `slots` for raw storage words.
- Inspect `history`, contract `balance`, `words`, raw ABI `observations`
  and `users[address]` with lowercase addresses for balances and nonces.
  The `last` field starts as null, then records `reverted`, gas spent,
  raw return or revert `data`, and logs as address, topics and data triples.

Each state replays the complete history in a fresh EthereumJS VM using
`runTx` for deployment and every transaction. The state key includes the
history so that hidden changes in mappings or other contracts survive.
Reverts remain observable. Invalid transactions, failed probes, deployment
errors and exceptional halts such as out-of-gas stop exploration.

This is a bounded tree with exponential cost. It uses one entry contract,
synthetic unsigned senders, Shanghai rules, zero transaction fees and one
transaction per synthetic block beginning at block one and timestamp
1700000000, advancing by twelve seconds. Deployment gets five million gas,
and calls default to one million. The harness omits consensus, historical
block hashes, fee markets, and external network state. Use it for contracts
whose behavior fits those assumptions. The older direct-call APIs below
remain available for smaller models.

## Single storage word

Pass a self-contained source string, contract name and ordered list of
zero-argument signatures to `await singleWordModel(source, name, actions)`.
The adapter checks for a single uint256 at slot zero and a constructor
without arguments. Each selected call is always offered, including self-loops.
Reverts and out-of-gas errors stop exploration. The example caps exploration
at 16 states and expects a complete graph.

Use only contracts whose entire changing state is that word. The layout
check cannot detect hidden assembly storage or dependencies on other accounts.
Calls use fixed EVM defaults, zero value and 500,000 gas. The harness omits
transaction fees, changing callers, chain history, external contract state
and scheduling inside a call. Predicates observe storage and action names,
not events or return data. Extend the snapshot and environment before
modeling contracts that depend on any of those features.

## Multiple storage slots

Use `await historyModel(source, name, ["prepare()", "copy()"], 3, [0n, 1n])`
to explore up to three calls and observe storage slots zero and one.
Predicates receive an ordered array of signatures in `state.history` and
an array of bigint values in `state.words`. Each prefix starts from a new
deployment and re-executes all its calls. Equal observations can have
different futures, as the two-slot example in [test.js](test.js) shows.
The tree grows exponentially. A completed check covers the selected
depth only. This models direct EVM calls in one fixed environment. Restrict
contracts to persistent storage semantics without transaction-specific
features such as transient storage or changing block context.

## Four settlement scenarios

After `npm ci --ignore-scripts`, run `npm run applications` from this directory
with all three checker executables on PATH. The [driver](applications/check.js)
uses the [Solidity fixtures](applications/Settlement.sol) and both engines.
For every prefix, a separate JavaScript reference calculation uses just the
ordered action labels to predict the getter values, success or revert and
contract and user balances. The driver also checks accounting, requests a
completion witness and deliberately tests a false invariant. It re-executes
both returned traces and requires the exact size of the complete bounded tree.
The emitted count includes the empty history.

| Fixture | Choices × depth | Histories | Completion witness | Deliberately false claim |
|---|---|---:|---|---|
| Delivery escrow | 4 choices, depth 3 | 85 | Seller ships, buyer accepts | The deposit can never be refunded |
| Store credit | 4 choices, depth 3 | 85 | A delegate spends two of three approved credits | The agent never holds three credits |
| Timed auction | 4 choices, depth 4 | 341 | A higher bid wins, the first bidder withdraws and the seller settles | Settlement always empties the contract |
| Joint payout | 5 choices, depth 3 | 156 | Two distinct signers approve and a recipient executes | A quorum immediately pays the recipient |

For example, settlement can leave the losing bid in the auction contract
until the losing bidder collects it. The accounting check includes that
liability. The escrow and auction deadlines are 36 seconds after deployment.
The third transaction reaches the deadline even when earlier calls reverted.

These are original, reduced application fixtures. Each uses the fixed actors,
amounts and method choices in the driver. Recipients are externally owned
accounts. The store credit example models balances and delegated spending,
and the joint payout models one fixed 2-of-3 decision. The results cover
only these finite inputs and the transaction model described above.

## Generate a transaction harness

Run these commands from this directory after `npm ci --ignore-scripts`.
Install `stateright-both`, `stateright-engine` and `stateright-upstream` on PATH.

```sh
node generate.js init Counter.sol /tmp/counter.json
node generate.js check /tmp/counter.json
node generate.js replay /tmp/counter.json
node generate.js benchmark
```

`init INPUT PLAN [NAME [ROOT]]` defaults to the filename stem and the input's
directory. Set ROOT to a common directory containing the entry and all imported
Solidity files. For example, to use the pinned OpenZeppelin package, run

```sh
node generate.js init node_modules/@openzeppelin/contracts/utils/escrow/Escrow.sol /tmp/escrow.json Escrow node_modules
```

The plan contains the exact compiler input sources and editable
`transactionModel` options. Check and replay use this snapshot. Re-run init
to incorporate source updates. Constructor arguments and call arguments
use small samples (one, true, zero bytes, a short string, or the other
caller for address arguments). Constructors use the deployer for addresses.
Arrays and tuples are sampled recursively, with one element for dynamic
arrays and a 32-element limit per fixed dimension. Payable constructors
and methods get one wei each. Bigints in the plan use `{"bigint":"1"}`.

By default, the generator selects up to four non-view signatures in ethers
iteration order, adds a second caller for the selected method with the
fewest arguments and probes up to two zero-argument view or pure methods.
Inspect `omitted` for the remaining functions. Fallback and receive calls,
linked libraries, external dependencies requiring deployed contracts, and
application-specific valid input domains require separate modeling.

`check` uses both engines to enumerate every history through depth two by
default, including the initial state. It requires each sender's nonce to
match its transactions including deployment, reverted calls to emit no logs,
and at least one full-length history ending in a successful transaction.
Earlier calls in a witness can revert. A missing witness fails the run.
Adjust the plan's methods, arguments, probes or funding when generic samples
cannot exercise the intended behavior. The witness is replayed and saved to
`PLAN.trace.json`. The separate replay command re-executes its transitions
against fresh local EthereumJS worlds. These checks cover transaction
semantics and bounded reachability. They establish no application-level
invariants beyond the selected checks.

### Upstream corpus

[corpus.js](corpus.js) selects 28 published Solidity sources from OpenZeppelin
Contracts 4.9.6 and 5.0.2, ENS Contracts 1.1.4, Solady 0.0.245 and Solmate
6.8.0. The [lockfile](package-lock.json) pins the npm archives. This includes
reusable contracts and presets. The two WETH implementations come from
different projects. All deployments are local.

The benchmark emits one JSON line per successful source and exits nonzero
on any failure. A substring argument filters source paths, for example
`node generate.js benchmark PaymentSplitter`. All 28 generate with default
settings. The default actions exercise 27 successfully. TimelockController
needs a selected schedule signature because none of its first four methods
can complete in this fixture. The configured suite checks 734 histories
across the 28 contracts. No fixture overrides constructor funding.
