import { createEVM } from "@ethereumjs/evm";
import {
  Account,
  hexToBytes,
  bytesToBigInt,
  setLengthLeft,
  bigIntToBytes,
} from "@ethereumjs/util";
import solc from "solc";
import { Model } from "../javascript/index.js";

const slot = new Uint8Array(32);

// String inputs remain self-contained. Bundles use Solidity source unit names.
export function compile(source, name) {
  const { entry, sources, resolveImport } = typeof source === "string"
    ? { entry: "Model.sol", sources: { "Model.sol": { content: source } } }
    : source;
  const input = {
    language: "Solidity",
    sources,
    settings: {
      evmVersion: "shanghai",
      outputSelection: {
        "*": {
          "*": [
            "abi",
            "storageLayout",
            "evm.bytecode.object",
            "evm.methodIdentifiers",
          ],
        },
      },
    },
  };
  const output = JSON.parse(solc.compile(JSON.stringify(input), { import: resolveImport }));
  const errors = output.errors?.filter((e) => e.severity === "error");
  if (errors?.length)
    throw new Error(errors.map((e) => e.formattedMessage).join("\n"));
  const contract = output.contracts?.[entry]?.[name];
  if (!contract?.evm.bytecode.object)
    throw new Error("missing creation bytecode");
  return contract;
}

export async function singleWordModel(source, name, actions) {
  const contract = compile(source, name);
  const {
    storageLayout: { storage },
    evm,
    abi,
  } = contract;
  if (
    storage.length !== 1 ||
    storage[0].slot !== "0" ||
    storage[0].type !== "t_uint256" ||
    abi.some((entry) => entry.type === "constructor" && entry.inputs.length)
  ) {
    throw new Error(
      "expected one uint256 at slot zero and no constructor arguments",
    );
  }
  const deploy = await createEVM();
  const { createdAddress, execResult } = await deploy.runCall({
    data: hexToBytes("0x" + evm.bytecode.object),
    gasLimit: 3000000n,
  });
  if (execResult.exceptionError || !createdAddress)
    throw new Error("deployment failed");
  const code = await deploy.stateManager.getCode(createdAddress);
  if (!code.length) throw new Error("missing runtime bytecode");
  const initial = bytesToBigInt(
    await deploy.stateManager.getStorage(createdAddress, slot),
  );
  const calls = actions.map((action) => {
    const selector = evm.methodIdentifiers[action];
    if (!selector || !action.endsWith("()"))
      throw new Error("invalid action " + action);
    return { action, data: hexToBytes("0x" + selector) };
  });

  return new Model([initial], async (state) => {
    const edges = [];
    for (const { action, data } of calls) {
      // Restore each branch independently, including on replay.
      const vm = await createEVM();
      const db = vm.stateManager;
      await db.putAccount(createdAddress, new Account());
      await db.putCode(createdAddress, code);
      await db.putStorage(
        createdAddress,
        slot,
        setLengthLeft(bigIntToBytes(state), 32),
      );
      const { execResult } = await vm.runCall({
        to: createdAddress,
        data,
        gasLimit: 500000n,
      });
      if (execResult.exceptionError) {
        throw new Error(action + ": " + execResult.exceptionError.error);
      }
      edges.push({
        action,
        to: bytesToBigInt(await db.getStorage(createdAddress, slot)),
      });
    }
    return edges;
  });
}

// Replay every prefix in a fresh world. Observed slots need not be a state key.
export async function historyModel(source, name, actions, depth, slots = [0n]) {
  const { evm, abi } = compile(source, name);
  if (!Number.isSafeInteger(depth) || depth < 0 ||
      abi.some(e => e.type === "constructor" && e.inputs.length))
    throw new Error("expected finite depth and no constructor arguments");
  const calls = new Map();
  for (const signature of actions) {
    const id = evm.methodIdentifiers[signature];
    if (!id || !signature.endsWith("()") || calls.has(signature))
      throw new Error("invalid action " + signature);
    calls.set(signature, hexToBytes("0x" + id));
  }
  if (!calls.size) throw new Error("empty action set");
  const keys = slots.map(n => {
    if (typeof n !== "bigint" || n < 0n || n >= 2n ** 256n)
      throw new Error("invalid storage slot");
    return setLengthLeft(bigIntToBytes(n), 32);
  });
  async function observe(history) {
    const vm = await createEVM();
    const { createdAddress: to, execResult } = await vm.runCall({
      data: hexToBytes("0x" + evm.bytecode.object), gasLimit: 3000000n,
    });
    if (!to || execResult.exceptionError) throw new Error("deployment failed");
    for (const action of history) {
      if (!(await vm.stateManager.getCode(to)).length) throw new Error("missing code");
      const result = await vm.runCall({ to, data: calls.get(action), gasLimit: 500000n });
      if (result.execResult.exceptionError) throw new Error("call failed " + action);
    }
    const words = [];
    for (const key of keys)
      words.push(bytesToBigInt(await vm.stateManager.getStorage(to, key)));
    return { history, words };
  }
  return new Model([await observe([])], async ({ history }) => {
    const edges = [];
    if (history.length < depth)
      for (const action of calls.keys())
        edges.push({ action, to: await observe([...history, action]) });
    return edges;
  }, s => JSON.stringify([s.history, s.words.map(String)]));
}
