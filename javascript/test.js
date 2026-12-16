import test from "node:test";
import assert from "node:assert/strict";
import { Model, invariant, reachable } from "@anrgusc/stateright";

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
