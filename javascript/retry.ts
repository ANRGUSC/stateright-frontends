import { Model, atom, ctlStar, step, strong, ltl, reachable } from "@anrgusc/stateright";

type Packet = Readonly<{ delivered: boolean }>;
const sender = new Model<Packet>(
  [{ delivered: false }],
  (s) =>
    s.delivered
      ? []
      : [
          { action: "lose", to: s },
          { action: "deliver", to: { delivered: true } },
        ],
  (s) => s.delivered,
);
const done = atom<Packet>("done", (s) => s.delivered);
const deliver = step<Packet>("deliver", (_, a) => a === "deliver");
const report = await sender.check([
  reachable<Packet>("delivery", (s) => s.delivered),
  ltl("unfair", done.eventually()),
  ltl("fair", done.eventually(), strong(deliver)),
  ctlStar("can still deliver", done.eventually().exists().always().forAll()),
]);
for (const r of report.results) {
  if (r.trace) sender.replay(r.trace, report.mode);
  console.log(r.name, r.verdict);
}
if (
  report.results.map((r) => r.verdict).join(",") !== "Witness,Violated,Verified,Verified"
)
  throw Error("unexpected results");
