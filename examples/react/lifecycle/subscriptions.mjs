// Each keyed child can mount and be removed once. At a development StrictMode
// mount, React runs setup, cleanup, setup. A leaky cleanup does nothing.
export const initial = (size) => Array.from({ length: size }, () => [0, 0]);
export const choices = (slots) => slots.flatMap(([p], i) => (p < 2 ? [i] : []));
export const balanced = (slots) =>
  slots.every(([p, n]) => n === Number(p === 1));
export function advance(slots, id, strict, leak) {
  const [p, n] = slots[id];
  if (p === 0) return slots.with(id, [1, n + (strict && leak ? 2 : 1)]);
  if (p === 1) return slots.with(id, [2, n - (leak ? 0 : 1)]);
  throw Error("already removed");
}
