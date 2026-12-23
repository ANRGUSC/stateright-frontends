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

## Scope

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
