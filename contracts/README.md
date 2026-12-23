# Generate a bounded contract harness

From the repository root, put both [checker binaries](../README.md) on PATH
and install the toolchain for your platform. The launcher uses Python 3.
For a first run with Node 22.13 or newer, try a published ERC20 implementation.

```sh
npm ci --prefix evm --ignore-scripts
work=$(mktemp -d)
./stateright-contract init solidity evm/node_modules/@openzeppelin/contracts/token/ERC20/ERC20.sol "$work/token.json" --name ERC20 --root evm/node_modules
./stateright-contract check solidity "$work/token.json"
./stateright-contract replay solidity "$work/token.json"
```

Inspect the JSON before checking. The ERC20 plan samples two callers and
a small set of ABI methods. A successful approval is enough for the witness.
It says nothing about conservation of supply. Add application properties
when that is the question you want to answer.

| Platform | Input and automation | Scope of the checked benchmark | Histories |
| --- | --- | --- | ---: |
| [Solidity](../evm/) | ABI and local source imports, sampled inputs, payable deployment, calls and reads | 28 published contracts from OpenZeppelin, ENS, Solady and Solmate. 27 ran with defaults. TimelockController uses an explicit schedule signature. | 734 |
| [Soroban](../soroban/) | Wasm specification, typed calls and result shapes | 10 upstream Stellar examples with hand-written expectations, mocked authorization, one action filter and one depth override | 67 |
| [Aptos](../move/) | Module discovery and reviewed call recipes | Four upstream examples with generated Move tests at depth three | 60 |
| [Sui](../sui/) | Module discovery and reviewed call recipes | Four upstream examples with generated Move tests at depth three | 60 |

These are 46 distinct upstream sources, including 18 SDK examples. The
921 histories count empty prefixes once per contract. Both checkers run on
the same finite model. All executions are local. The corpus is curated and
the counts do not estimate coverage of arbitrary deployed contracts.

Use `init PLATFORM INPUT PLAN`, `check PLATFORM PLAN` and `replay PLATFORM PLAN`.
Platforms are `solidity`, `soroban`, `aptos` and `sui`. Solidity and Soroban
plans allow editing the sampled actions. Move plans identify a supported
module and are checked against its recipe and source. Keep source trees
and the evidence files beside the plans available for replay. The platform
guides describe toolchain setup, supported types and limitations.

## Reproduce the measurements

Use the pinned tool versions in [CI](../.github/workflows/contracts.yml).
After the existing application suite has installed dependencies, run

```sh
export PYTHONPATH="$PWD/python"
python3 -m unittest discover -s contracts
python3 contracts/temporal.py
python3 contracts/benchmark.py /tmp/benchmark-results.json
python3 soroban/test_generate.py
bash contracts/smoke.sh
```

The benchmark builds the upstream examples, invokes both engines and
requires replay. CI publishes per-source results and elapsed times.
[The inventory](inventory.json) is independent of the reported successes.
A missing contract, duplicate source, incomplete result, or drop below 27
default Solidity runs fails the gate. The existing 16 application fixtures
are counted separately.

[The temporal examples](temporal.py) use explicit cyclic protocol models.
A pending payout can be retried forever even when settlement remains
reachable. Weak fairness on the continuously enabled payout removes this
cycle. The demo also checks recurring redemption and nested CTL* recovery.
These results apply only to the example graphs. Finite call trees alone
cannot establish unbounded progress on a live chain.
