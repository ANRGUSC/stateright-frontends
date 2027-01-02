// Cross-check React.tla's MissedUpdate example at the property level.
// A layout effect changes the store after render but before passive setup.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { cpSync, mkdtempSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { Model, invariant, reachable } from "@anrgusc/stateright";

const checkout = resolve(process.argv[2]);
const load = createRequire(
  join(checkout, "tests/conformance/react-18.3.1/package.json"),
);
const { window } = new (load("jsdom").JSDOM)("");
Object.assign(globalThis, {
  window,
  document: window.document,
  IS_REACT_ACT_ENVIRONMENT: true,
});
const {
  act,
  createElement: h,
  useState,
  useLayoutEffect,
  useEffect,
  version,
} = load("react");
assert.equal(version, "18.3.1");
const { createRoot } = load("react-dom/client");

async function price(when, fixed) {
  let value = 1;
  const listeners = new Set();
  function change() {
    value = 2;
    for (const notify of listeners) notify(value);
  }
  function Price() {
    const [seen, setSeen] = useState(1);
    useLayoutEffect(() => {
      if (when === "gap") change();
    }, []);
    useEffect(() => {
      if (fixed) setSeen(value);
      listeners.add(setSeen);
      return () => listeners.delete(setSeen);
    }, []);
    return h("output", null, String(seen));
  }
  const box = document.createElement("div");
  const root = createRoot(box);
  try {
    if (when === "before") change();
    await act(async () => root.render(h(Price)));
    if (when === "after") await act(async () => change());
    assert.equal(listeners.size, 1);
    return { when, value, seen: Number(box.textContent) };
  } finally {
    await act(async () => root.unmount());
    assert.equal(listeners.size, 0);
  }
}

const dir = mkdtempSync(join(tmpdir(), "react-store-"));
try {
  cpSync(join(checkout, "modules"), dir, { recursive: true });
  for (const fixed of [false, true]) {
    const name = fixed ? "MissedUpdateFixed" : "MissedUpdate";
    for (const ext of [".cfg", ".tla"]) {
      const file = name + ext;
      cpSync(join(checkout, "examples", file), join(dir, file));
    }
    const result = spawnSync(
      process.env.MANYAN ?? "manyan",
      ["-workers", "1", name + ".tla"],
      { cwd: dir, encoding: "utf8", timeout: 30000 },
    );
    assert.equal(result.status, fixed ? 0 : 12, result.stderr);
    assert.match(
      result.stdout,
      fixed
        ? /No error has been found/
        : /Invariant ShowsStoreValue is violated/,
    );
    const model = new Model(
      [{ when: null }],
      async (s) => {
        if (s.when) return [];
        const row = [];
        for (const action of ["before", "gap", "after"]) {
          const to = await price(action, fixed);
          assert.equal(to.seen, fixed || action === "after" ? 2 : 1);
          row.push({ action, to });
        }
        return row;
      },
      JSON.stringify,
    );
    const report = await model.check([
      reachable(
        "commit gap exercised",
        (s) => s.when === "gap" && s.value === 2,
      ),
      invariant("ShowsStoreValue", (s) => !s.when || s.seen === s.value),
    ]);
    const verdicts = report.results.map((r) => r.verdict);
    assert.deepEqual(verdicts, [
      "Witness",
      result.status === 0 ? "Verified" : "Violated",
    ]);
    console.log(name, version, verdicts);
  }
} finally {
  rmSync(dir, { recursive: true, force: true });
}
