import { spawn } from "node:child_process";
import { appendFile, mkdtemp, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

const phase = process.env.INPUT_PHASE;
const temp = process.env.RUNNER_TEMP;
if (!["work", "publish"].includes(phase)) throw new Error("Invalid Goose relay phase");
// Modules run from the workspace root, which holds the trusted runner checkout.
const args = phase === "work"
  ? ["-m", "goose.runner.pipeline", "project-base", join(temp, "goose-candidate.json"), join(temp, "goose-checkpoint.json")]
  : ["-m", "goose.runner.publish", "project-base", join(temp, "goose-artifact", "goose-candidate.json"), process.env.TESTED_DIGEST];

if (phase === "work" && process.env.GOOSE_PR) args.splice(0, args.length, "-m", "goose.runner.review");

const directory = await mkdtemp(join(temp, "goose-progress-"));
const spool = join(directory, "progress.ndjson");
await writeFile(spool, "");
const env = { ...process.env, GOOSE_EVENTS: spool };
for (const name of Object.keys(env)) {
  // The trusted relay alone gets artifact-service credentials.
  if (/^(ACTIONS_RUNTIME_|ACTIONS_RESULTS_|ACTIONS_ID_TOKEN_)/.test(name)) delete env[name];
}
const child = spawn("python3", ["-B", ...args], { env, stdio: "inherit" });
let exit;
const finished = new Promise((resolve) => {
  child.once("exit", (code) => { exit = code ?? 1; resolve(); });
  child.once("error", () => { exit = 1; resolve(); });
});

import { batches } from "./batches.mjs";
let client;
try {
  const packagePath = join(temp, "goose-progress-deps/node_modules/@actions/artifact");
  const { createRequire } = await import("node:module");
  const entry = createRequire(import.meta.url).resolve(packagePath);
  const { DefaultArtifactClient } = await import(pathToFileURL(entry));
  client = new DefaultArtifactClient();
} catch {
  console.log("Goose check: live progress uploader unavailable; terminal progress continues.");
}

const stream = batches(async (sequence, bytes) => {
  const file = join(directory, "events.ndjson");
  await writeFile(file, bytes);
  const name = ["goose-progress", process.env.GITHUB_RUN_ATTEMPT, phase, sequence].join("-");
  await client.uploadArtifact(name, [file], directory, { retentionDays: 1 });
});
async function flush(final = false) {
  return client && stream.flush(await readFile(spool), final);
}

while (exit === undefined) {
  await Promise.race([finished, delay(12000, undefined, { ref: false })]);
  if (exit === undefined) await flush();
}
await finished;
// Never assert delivery from a child exit. Only the trusted publisher can confirm it.
if (exit !== 0) {
  const event = { stage: "publish", status: "stopped", time: Date.now(),
    message: phase === "publish" ? "Publication incomplete. Check remote receipts before retry." :
      "Work stopped. No publication authorized.", details: [] };
  await appendFile(spool, JSON.stringify(event) + "\n");
}
while (await flush(true)) { /* Drain only complete, bounded batches. */ }
if (!stream.closed) {
  console.log("Goose check: progress incomplete. Consult the terminal logs for the final outcome.");
}
process.exitCode = exit;
