import test from "node:test";
import assert from "node:assert/strict";
import { Model, atom, ctlStar, invariant, reachable } from "@anrgusc/stateright";

for (const backend of ["stateright", "stateright-tl"])
  test(backend + " parallel edges and structural keys", async () => {
    const m = new Model(
      [{ id: 0 }, { id: 0 }, { id: 1 }],
      (s) =>
        s.id ? [] : [1, 2].map((id) => ({ action: "send Δ", to: { id } })),
      (s) => s.id,
    );
    const r = await m.check(
      [
        reachable("target", (s) => s.id === 2),
        reachable("missing", (s) => s.id === 3),
      ],
      { backend },
    );
    assert.equal(r.complete.states, 3);
    assert.equal(r.results[1].verdict, "Unreachable");
    const t = r.results[0].trace;
    assert.equal(t.prefix[0].slot, 1);
    assert.throws(() => m.replay({ ...t, start: { id: 9 } }));
    assert.throws(() => m.replay({ ...t, prefix: [], cycle: t.prefix }));
    t.prefix[0].slot = 0;
    assert.throws(() => m.replay(t));
  });
test("abort and reject callback and transport failures", async () => {
  const p = invariant("ok", () => true),
    m = new Model([0], () => []);
  await assert.rejects(
    new Model([0], () => {
      throw new Error("broken");
    }).check([p]),
    /broken/,
  );
  await assert.rejects(m.check([p, p]));
  await assert.rejects(m.check([invariant("bad", () => 1)]));
  await assert.rejects(m.check([p], { limits: { states: -1 } }));
  await assert.rejects(m.check([p], { engine: "missing-checker-7fd1" }));
  await assert.rejects(m.check([p], { signal: AbortSignal.abort() }));
});

for (const backend of ["stateright", "stateright-tl"])
  test(backend + " shared and independent CTL* path choices", async () => {
    const m = new Model([0], (s) =>
      s ? [] : [1, 2].map((to) => ({ action: "commit", to })),
    );
    const a = atom("left", (s) => s === 1).eventually();
    const b = atom("right", (s) => s === 2).eventually();
    const r = await m.check(
      [
        ctlStar("both options", a.exists().and(b.exists())),
        ctlStar("one path", a.and(b).exists()),
        ctlStar("some outcome", a.or(b).forAll()),
        ctlStar("can still go left", a.exists().always().forAll()),
        reachable("left", (s) => s === 1),
      ],
      { backend },
    );
    assert.deepEqual(
      r.results.map((x) => x.verdict),
      backend === "stateright"
        ? [...Array(4).fill("Inconclusive"), "Witness"]
        : ["Verified", "Violated", "Verified", "Violated", "Witness"],
    );
    assert.throws(() => ctlStar("bad", a.exists(), []), /fairness/);
  });
