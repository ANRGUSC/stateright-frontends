// Compare the same safety question on two compact descriptions. Neither
// measurement includes React rendering. No substitution for CTL checking.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Model, invariant } from "@anrgusc/stateright";
import { advance, balanced, choices, initial } from "./subscriptions.mjs";

async function explicit(size, leak) {
  const model = new Model(
    [initial(size)],
    (slots) =>
      choices(slots).map((id) => ({
        action: String(id),
        to: advance(slots, id, true, leak),
      })),
    JSON.stringify,
  );
  const report = await model.check([invariant("balanced", balanced)]);
  assert.equal(report.results[0].verdict, leak ? "Violated" : "Verified");
  assert.equal(report.complete.states, 3 ** size);
}

function spec(size, leak) {
  const fields = (fn, sep = ", ") =>
    Array.from({ length: size }, (_, i) => fn(i)).join(sep);
  // Removed choices stutter. This preserves reachable states for safety.
  return `struct State { ${fields((i) => `p${i}: Int, n${i}: Int`)} }
impl State {
  action init() -> State { State { ${fields((i) => `p${i}: 0, n${i}: 0`)} } }
  action next(self) -> State {
    any x in 0..${size} { State {
      ${fields(
        (
          i,
        ) => `p${i}: if x == ${i} && self.p${i} < 2 { self.p${i} + 1 } else { self.p${i} },
      n${i}: if x == ${i} && self.p${i} == 0 { self.n${i} + ${leak ? 2 : 1} }
        else { if x == ${i} && self.p${i} == 1 { self.n${i} - ${leak ? 0 : 1} } else { self.n${i} } }`,
        ",\n      ",
      )}
    } }
  }
  fn safe(self) -> Bool {
    ${fields((i) => `self.p${i} >= 0 && self.p${i} <= 2 && self.n${i} == (if self.p${i} == 1 { 1 } else { 0 })`, " &&\n    ")}
  }
}
model subscriptions { init = State::init; next = State::next; invariants = [State::safe]; deadlock = false; }
`;
}

function symbolic(size, leak, enumerate = false) {
  const dir = mkdtempSync(join(tmpdir(), "react-proof-"));
  try {
    const file = join(dir, "subscriptions.spock");
    writeFileSync(file, spec(size, leak));
    const run = spawnSync(
      process.env.SPOCK ?? "spock",
      [
        enumerate ? "check" : "prove",
        "--workers",
        "1",
        "--no-cache",
        "--json",
        file,
      ],
      { encoding: "utf8", timeout: 30000 },
    );
    if (run.error) throw run.error;
    assert.ok(run.stdout, run.stderr);
    const r = JSON.parse(run.stdout);
    assert.equal(r.model, "subscriptions");
    assert.deepEqual(r.unchecked, []);
    if (enumerate) {
      assert.equal(run.status, 0);
      assert.equal(r.outcome.kind, "ok");
      assert.equal(r.distinct, 3 ** size);
      return;
    }
    if (leak) {
      assert.ok(
        run.status !== 0 &&
          r.outcome.kind === "failed" &&
          r.failures.some((f) => f.reachability?.kind === "reachable"),
        run.stdout,
      );
      return;
    }
    assert.ok(
      run.status === 0 &&
        r.passed &&
        r.outcome.kind === "proved" &&
        r.failed === 0 &&
        r.unknown === 0 &&
        r.obligations > 0 &&
        r.proved === r.obligations &&
        r.unchecked.length === 0,
      run.stdout,
    );
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

const prove = process.argv.includes("--spock");
await explicit(2, true);
if (prove) symbolic(2, true);
for (const n of [2, 4, 6, 8, 10]) {
  if (prove) symbolic(n, false, true);
  const times = { explicit: [], spock: [] };
  for (let i = 0; i < 5; i++) {
    const methods = prove ? [explicit, symbolic] : [explicit];
    if (i % 2) methods.reverse();
    for (const fn of methods) {
      const start = performance.now();
      await fn(n, false);
      times[fn === explicit ? "explicit" : "spock"].push(
        +(performance.now() - start).toFixed(2),
      );
    }
  }
  console.log(JSON.stringify({ n, states: 3 ** n, ...times }));
}
