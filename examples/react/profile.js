import { createElement as h, useEffect, useState } from "react";

// Shows the profile of the selected user. With ignoreStale off, a slow response
// for an earlier selection overwrites the current one.
export function Profile({ load, ignoreStale, retry = false }) {
  const [selected, setSelected] = useState("");
  const [shown, setShown] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!selected) return;
    let stale = false;
    setShown("");
    load(selected).then((name) => {
      if (!(ignoreStale && stale)) setShown(name);
    });
    return () => {
      stale = true;
    };
  }, [selected, load, ignoreStale, attempt]);
  return h(
    "div",
    null,
    ["ann", "bob"].map((name) =>
      h(
        "button",
        { key: name, id: name, onClick: () => setSelected(name) },
        name,
      ),
    ),
    retry &&
      h(
        "button",
        { id: "retry", onClick: () => setAttempt((n) => n + 1) },
        "retry",
      ),
    h("output", { id: "selected" }, selected),
    h("output", { id: "shown" }, shown),
  );
}
