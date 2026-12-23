import { createBlock } from "@ethereumjs/block";
import { Common, Mainnet, Hardfork } from "@ethereumjs/common";
import { createEVM } from "@ethereumjs/evm";
import { createLegacyTx } from "@ethereumjs/tx";
import {
  Account, bytesToHex, bytesToBigInt, createAddressFromString,
  setLengthLeft, bigIntToBytes,
} from "@ethereumjs/util";
import { createVM, runTx } from "@ethereumjs/vm";
import { Interface } from "ethers";
import { Model } from "../javascript/index.js";
import { compile } from "./frontend.js";

function uint(n) {
  if (typeof n !== "bigint" || n < 0n || n >= 2n ** 256n)
    throw new Error("expected uint256 bigint");
  return n;
}

// Full call histories distinguish states even when none of the probes differ.
export async function transactionModel(source, name, {
  depth, accounts, deployer, constructorArgs = [], endowment = 0n,
  actions, reads = [], slots = [],
}) {
  if (!Number.isSafeInteger(depth) || depth < 0 || !Array.isArray(actions) || !actions.length)
    throw new Error("expected a finite depth and nonempty actions");
  const balances = new Map();
  for (const [address, value] of Object.entries(accounts)) {
    const key = createAddressFromString(address).toString();
    if (balances.has(key)) throw new Error("duplicate account");
    balances.set(key, uint(value));
  }
  function sender(address) {
    const a = createAddressFromString(address);
    if (!balances.has(a.toString())) throw new Error("unknown sender");
    return a;
  }
  const { abi, evm } = compile(source, name);
  const iface = new Interface(abi);
  const deployment = {
    from: sender(deployer), value: uint(endowment),
    data: "0x" + evm.bytecode.object + iface.encodeDeploy(constructorArgs).slice(2),
    gasLimit: 5000000n,
  };
  function encode({ from, method, args = [] }) {
    return { from: sender(from), data: iface.encodeFunctionData(method, args) };
  }
  const calls = new Map();
  for (const action of actions) {
    const { label, value = 0n, gasLimit = 1000000n } = action;
    if (typeof label !== "string" || !label || calls.has(label))
      throw new Error("expected unique nonempty action labels");
    calls.set(label, { ...encode(action), value: uint(value), gasLimit: uint(gasLimit) });
  }
  const probes = reads.map(read => ({ ...encode(read), method: read.method }));
  const keys = slots.map(n => setLengthLeft(bigIntToBytes(uint(n)), 32));
  const common = new Common({ chain: Mainnet, hardfork: Hardfork.Shanghai });

  async function observe(history) {
    const vm = await createVM({ common });
    const db = vm.stateManager;
    for (const [address, balance] of balances) {
      await db.putAccount(createAddressFromString(address), new Account(0n, balance));
    }
    function block(i) {
      return createBlock({ header: {
        number: BigInt(i + 1), timestamp: 1700000000n + 12n * BigInt(i),
        baseFeePerGas: 0n, gasLimit: 30000000n,
      } }, { common });
    }
    async function execute({ from, data, value, gasLimit }, to, i) {
      const nonce = (await db.getAccount(from))?.nonce ?? 0n;
      // Local VM simulation only. The harness chooses each synthetic sender.
      const tx = createLegacyTx({ nonce, to, gasPrice: 0n, gasLimit, value, data },
        { common, freeze: false });
      tx.getSenderAddress = () => from;
      return runTx(vm, { tx, block: block(i) });
    }
    const created = await execute(deployment, undefined, 0);
    const to = created.createdAddress;
    if (created.execResult.exceptionError || !to || !(await db.getCode(to)).length)
      throw new Error("deployment failed");
    let last = null;
    for (const [i, label] of history.entries()) {
      if (!(await db.getCode(to)).length) throw new Error("missing target code");
      const { execResult, totalGasSpent } = await execute(calls.get(label), to, i + 1);
      const error = execResult.exceptionError?.error;
      if (error && error !== "revert") throw new Error(label + ": " + error);
      last = {
        reverted: error === "revert", gas: totalGasSpent,
        data: bytesToHex(execResult.returnValue),
        logs: (execResult.logs ?? []).map(([address, topics, data]) =>
          [bytesToHex(address), topics.map(t => bytesToHex(t)), bytesToHex(data)]),
      };
    }
    const observations = [];
    for (const { from, data, method } of probes) {
      // Isolate even the caller nonce change performed by runCall.
      await db.checkpoint();
      try {
        const view = await createEVM({ common, stateManager: db });
        const { execResult } = await view.runCall({
          to, caller: from, origin: from, isStatic: true,
          data: Uint8Array.from(Buffer.from(data.slice(2), "hex")),
          gasLimit: 1000000n, block: block(history.length),
        });
        if (execResult.exceptionError) throw new Error("observation failed");
        iface.decodeFunctionResult(method, execResult.returnValue);
        observations.push(bytesToHex(execResult.returnValue));
      } finally {
        await db.revert();
      }
    }
    const words = [];
    for (const key of keys) words.push(bytesToBigInt(await db.getStorage(to, key)));
    const users = {};
    for (const address of balances.keys()) {
      const account = await db.getAccount(createAddressFromString(address));
      users[address] = { balance: account?.balance ?? 0n, nonce: account?.nonce ?? 0n };
    }
    return { history, last, observations, words, users,
      balance: (await db.getAccount(to))?.balance ?? 0n };
  }
  return new Model([await observe([])], async ({ history }) => {
    const edges = [];
    if (history.length < depth) {
      for (const action of calls.keys())
        edges.push({ action, to: await observe([...history, action]) });
    }
    return edges;
  }, state => JSON.stringify(state, (_, v) => typeof v === "bigint" ? { bigint: v.toString() } : v));
}
