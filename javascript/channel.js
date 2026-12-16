import {
  Model,
  atom,
  step,
  weak,
  strong,
  invariant,
  reachable,
  alwaysReachable,
  ltl,
} from "@anrgusc/stateright";

const [backend = "stateright-tl", mode = "Terminal", count = "1", limit = "0"] =
  process.argv.slice(2);
const n = Number(count);
if (!Number.isSafeInteger(n) || n < 1) throw new Error("invalid count");
const channel = new Model([0], (i) => {
  if (i < 0) return [{ action: "retry", to: -i - 1 }];
  if (i < n)
    return [
      { action: "loss", to: -i - 1 },
      { action: "deliver", to: i + 1 },
    ];
  return [];
});
const done = atom("done", (i) => i === n),
  send = step("send", (_, a) => a === "deliver"),
  either = done.or(done.not());
const r = await channel.check(
  [
    invariant("safe", (i) => Math.abs(i) <= n),
    reachable("backoff", (i) => i < 0),
    invariant("lossless", (i) => i >= 0),
    ltl("live", done.eventually()),
    ltl("weak", done.eventually(), weak(send)),
    ltl("strong", done.eventually(), strong(send)),
    ltl("response", done.not().leadsTo(done)),
    ltl("stable", done.always().eventually()),
    ltl("recurs", done.eventually().always()),
    ltl("first", send.next()),
    ltl("until", done.not().until(done)),
    ltl(
      "operators",
      either.weakUntil(done).and(done.release(either)).implies(either).always(),
    ),
    alwaysReachable("recover", (i) => i === n),
  ],
  { backend, mode, limits: { states: Number(limit) } },
);
const g = r.complete;
console.log(r.backend, g?.states ?? 0, g?.edges ?? 0, g?.depth ?? 0);
for (const x of r.results) {
  if (x.trace) channel.replay(x.trace, mode);
  console.log(x.name, x.verdict, x.reason);
}
