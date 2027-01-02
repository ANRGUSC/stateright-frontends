import assert from "node:assert/strict";
import {
  atom,
  ctlStar,
  invariant,
  ltl,
  Model,
  reachable,
} from "@anrgusc/stateright";
import { profileModel } from "../harness.js";
import { advance, choices, balanced } from "./subscriptions.mjs";

const { act, createElement: h, StrictMode, useEffect } = await import("react");
const { createRoot } = await import("react-dom/client");

// Every state is a settled render. Keep histories distinct, even when the DOM
// coincides, and check each new observation against the independent model.
async function render(history, size, strict, leak) {
  const box = document.createElement("div");
  const root = createRoot(box);
  const live = Array(size).fill(0);
  const phase = Array(size).fill(0);
  function Child({ id }) {
    useEffect(() => {
      live[id]++;
      return () => {
        if (!leak) live[id]--;
      };
    }, [id]);
    return h("span", { "data-id": id });
  }
  let expected = phase.map(() => [0, 0]);
  try {
    for (const id of [null, ...history]) {
      if (id !== null) {
        phase[id]++;
        expected = advance(expected, id, strict, leak);
      }
      const children = phase.map((p, i) =>
        p === 1 ? h(Child, { key: i, id: i }) : null,
      );
      await act(async () =>
        root.render(strict ? h(StrictMode, null, children) : children),
      );
      const observed = phase.map((p, i) => {
        assert.equal(!!box.querySelector(`[data-id="${i}"]`), p === 1);
        return [p, live[i]];
      });
      assert.deepEqual(
        observed,
        expected,
        JSON.stringify({ history, strict, leak }),
      );
    }
    return { history, slots: phase.map((p, i) => [p, live[i]]) };
  } finally {
    await act(async () => root.unmount());
  }
}

for (const strict of [false, true]) {
  for (const leak of [false, true]) {
    const run = (history) => render(history, 2, strict, leak);
    const model = new Model(
      [await run([])],
      async ({ history, slots }) => {
        const row = [];
        for (const id of choices(slots)) {
          row.push({
            action: (slots[id][0] ? "remove " : "mount ") + id,
            to: await run([...history, id]),
          });
        }
        return row;
      },
      (s) => JSON.stringify(s.history),
    );
    const drained = atom("drained", (s) =>
      s.slots.every(([p, n]) => p === 2 && n === 0),
    );
    const report = await model.check([
      reachable("both mounted", (s) => s.slots.every(([p]) => p === 1)),
      invariant("subscriptions", (s) => balanced(s.slots)),
      ctlStar("AG EF drained", drained.eventually().exists().always().forAll()),
    ]);
    const expected = leak ? "Violated" : "Verified";
    const verdicts = report.results.map((r) => r.verdict);
    console.log({ strict, leak, states: report.complete.states, verdicts });
    assert.equal(report.complete.states, 19);
    assert.deepEqual(verdicts, ["Witness", expected, expected]);
  }
}

for (const [ignoreStale, retry] of [
  [false, false],
  [false, true],
  [true, false],
]) {
  const model = await profileModel({ clicks: 2, ignoreStale, retry });
  const stale = atom("stale", (s) => !!s.shown && s.shown !== s.selected);
  const fresh = atom("fresh", (s) => !!s.shown && s.shown === s.selected);
  const both = atom("two pending", (s) => s.pending.length === 2);
  const fork = both.and(stale.next().exists()).and(fresh.next().exists());
  const report = await model.check([
    ctlStar("EF two pending", both.eventually().exists()),
    ctlStar(
      "EF(two pending AND EX stale AND EX fresh)",
      fork.eventually().exists(),
    ),
    invariant("never stale", (s) => !s.shown || s.shown === s.selected),
    ltl("FG fresh", fresh.always().eventually()),
    ctlStar("AG EF fresh", fresh.eventually().exists().always().forAll()),
  ]);
  const verdicts = report.results.map((r) => r.verdict);
  console.log({ ignoreStale, retry, states: report.complete.states, verdicts });
  assert.deepEqual(
    verdicts,
    ignoreStale
      ? ["Verified", "Violated", "Verified", "Verified", "Verified"]
      : [
          "Verified",
          "Verified",
          "Violated",
          "Violated",
          retry ? "Verified" : "Violated",
        ],
  );
}
