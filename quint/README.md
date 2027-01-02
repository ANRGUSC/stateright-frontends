# Quint frontend (experimental)

Use Node 22+, npm and the checker executables on PATH as described in the
[root README](../README.md). From the checkout root run

```sh
cd quint
npm ci
node check.mjs channel.qnt --invariant safe --reachable done --recover done
node check.mjs channel.qnt --eventually done
npm test
```

The [channel](channel.qnt) has five states and seven transitions. The first
command verifies the bound, finds a delivery witness and confirms that delivery
is possible from every reachable state. The second exits with status 1 and
prints a cycle of losses and retries. No fairness is assumed.

The pinned Quint CLI compiles and type checks the source. This adapter interprets
the flattened JSON and supplies every enabled branch to the existing
[JavaScript client](../javascript/), which replays returned traces. Action
names identify the last named subaction. Branch slots distinguish alternatives.

Use a module named after the file or pass `--main NAME`. Define actions
`init` and `step` and named Boolean state predicates. Repeat any query flag.

| Flag | Property |
|---|---|
| --invariant P | AG P |
| --reachable P | EF P |
| --recover P | AG EF P |
| --eventually P | LTL F P |

The default is `--backend stateright-tl` with Terminal semantics.
Use `stateright` for upstream or `both` to compare them.
The shared client also accepts `sanguine-tl` and `all` with the corresponding
executables installed. Set `--states N` to change the 100000 state limit.
This does not bound the number of choices generated in a single step.
Exit status 0 means all queries succeeded, 1 means a violation or unreachable
target, and 2 means an error or inconclusive exploration.

## Supported fragment

- Scalar bool, str and safe integer variables. Integer addition, subtraction,
  multiplication, negation, comparisons, Boolean operators and conditionals.
- Nullary definitions, guarded all, branching any, and finite
  `nondet i = Set(...).oneOf()` as in [swap](swap.qnt).
- Every enabled branch assigns every variable exactly once. Assignments
  read the previous state, independent of their order.

Use closed models. Parameterized operators, collection-valued states, general
set operations, assumptions and native temporal declarations are outside the
fragment. Only requested predicates are checked. Unsupported expressions
raise an error when evaluated. This is an independent interpreter for the
subset and has no general equivalence guarantee with the Quint simulator.
