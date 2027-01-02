// Add a JSONL sink to the pinned upstream runner without changing its comparisons.
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { resolve, join } from "node:path";
import assert from "node:assert/strict";

const [checkout, output, ...scenarios] = process.argv.slice(2);
const revision = "62988722bda31381fdb69499522362189080d025";
assert.equal(
  spawnSync("git", ["-C", checkout, "rev-parse", "HEAD"], {
    encoding: "utf8",
  }).stdout.trim(),
  revision,
);
const dir = resolve(checkout, "tests/conformance");
const source = readFileSync(join(dir, "run.mjs"), "utf8");
const marker = "  const problems = [];";
assert.equal(source.split(marker).length, 2);
const runner = join(dir, `.capture-${process.pid}.mjs`);
const sink = `
  if (!observed.size || !allowed[0].size) throw Error("empty trace set: " + label);
  appendFileSync(process.env.LOG_PATH, JSON.stringify({
    name, version, mode, observed: [...observed], allowed: [...allowed[0]]
  }) + "\\n");
`;
writeFileSync(output, "");
writeFileSync(
  runner,
  'import { appendFileSync } from "node:fs";\n' +
    source.replace(marker, sink + marker),
);
try {
  const run = spawnSync(process.execPath, [runner, ...scenarios], {
    stdio: "inherit",
    env: { ...process.env, LOG_PATH: resolve(output) },
  });
  process.exitCode = run.status ?? 1;
} finally {
  unlinkSync(runner);
}
