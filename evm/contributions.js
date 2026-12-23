import { readFileSync } from "node:fs";
import { transactionModel } from "./transactions.js";

export const alice = "0x1111111111111111111111111111111111111111";
export const bob = "0x2222222222222222222222222222222222222222";
const source = readFileSync(new URL("./Contributions.sol", import.meta.url), "utf8");

export function contributions(depth = 2) {
  return transactionModel(source, "Contributions", {
    depth, accounts: { [alice]: 10n, [bob]: 10n },
    deployer: alice, constructorArgs: [3n],
    actions: [
      { label: "Alice adds 2", from: alice, method: "add(string)", args: ["a"], value: 2n },
      { label: "Bob adds 1", from: bob, method: "add(string)", args: ["b"], value: 1n },
    ],
    slots: [0n],
    reads: [alice, bob].map(user => ({ from: user, method: "credit(address)", args: [user] })),
  });
}
