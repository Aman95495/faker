import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

// app.js runs its pure logic without a DOM; start() only runs when the page has a manifest.
const source = readFileSync(new URL("../dashboard/app.js", import.meta.url), "utf8");
const context = {};
runInNewContext(source + "\nglobalThis.G = Goose;", context);
const G = context.G;

const plan = ["context", "brainstorm", "plan-review"];
const stage = (id, zone, kind) => ({ id, label: id, zone, kind, about: "" });
const manifest = {
  plan,
  stages: [
    ...plan.map((id) => stage(id, "plan", "model")),
    stage("edit", "build", "agent"),
    stage("change-review", "prove", "model"),
    stage("verification", "prove", "runner"),
    ...["repair-1", "change-review-2", "verification-2", "repair-2", "change-review-3", "verification-3"].map((id) => stage(id, "repair", id.startsWith("repair") ? "agent" : "model")),
    stage("publish", "ship", "runner"),
  ],
};
const event = (id, status, message, time) => ({ stage: id, status, message, time, details: [] });

// Tool lines from runner/tools.py become structured actions.
assert.deepEqual(
  { ...G.parseTool("run_tests : targeted: PASSED") },
  { tool: "run_tests", verb: "Test", target: "Targeted tests", result: "PASSED", bad: false, ok: true },
);
assert.equal(G.parseTool("replace_in_file faker/a.py: refused").bad, true);
assert.equal(G.parseTool("run_tests : focused 1: PASSED, focused 2: FAILED").ok, false);
assert.equal(G.parseTool("Starting the agent session"), null);

// A live run: planning passed, the agent is working.
const live = {
  status: "in_progress",
  events: [
    event("context", "succeeded", "ok", 1000),
    event("brainstorm", "succeeded", "ok", 2000),
    event("plan-review", "succeeded", "ok", 3000),
    event("edit", "active", "Starting the agent session", 4000),
    event("edit", "active", "create_file tests/test_x.py: Created tests/test_x.py. Syntax check passed.", 5000),
    event("edit", "active", "run_tests : targeted: FAILED", 6000),
    event("edit", "active", "replace_in_file faker/a.py: Replaced lines 1-2 of faker/a.py.", 7000),
    event("edit", "active", "run_tests : targeted: PASSED", 8000),
  ],
};
let model = G.derive(manifest, live);
assert.equal(model.current.id, "edit");
assert.equal(model.byId.get("edit").state, "active");
assert.equal(model.byId.get("verification").state, "upcoming");
assert.deepEqual([model.passed, model.total, model.attempts, model.edits, model.tests.length], [3, 7, 1, 2, 2]);
assert.equal(model.byId.get("repair-1").short, "Repair 1");
assert.equal(model.byId.get("change-review-2").short, "Review");

// A finished run: unreached stations are "not run", a station left active is stopped, questions surface.
model = G.derive(manifest, { ...live, status: "completed", conclusion: "failure" });
assert.equal(model.byId.get("edit").state, "stopped");
assert.equal(model.byId.get("publish").state, "skipped");
model = G.derive(manifest, { status: "completed", conclusion: "success", events: [event("context", "succeeded", "ok", 1), event("brainstorm", "clarification", "needs clarification: Which locale?", 2)] });
assert.equal(model.question.id, "brainstorm");
model = G.derive(manifest, { status: "completed", conclusion: "failure", events: [] });
assert.equal(model.byId.get("context").state, "failed");

// The map: wide screens get two horizontal lanes inside the width; phones get a vertical line.
const wide = G.layout(manifest, 1200);
assert.equal(wide.vertical, false);
for (const point of wide.points.values()) assert.ok(point.x >= 60 && point.x <= 1140, `x ${point.x}`);
assert.ok(wide.points.get("repair-1").y > wide.points.get("edit").y);
assert.ok(wide.points.get("publish").x > wide.points.get("verification-3").x);
assert.equal(wide.points.get("context").side, "up");
assert.equal(wide.points.get("brainstorm").side, "down");
assert.deepEqual([...wide.captions.map((caption) => caption.zone)], ["plan", "build", "prove", "repair"]);
const [planCaption, buildCaption] = wide.captions;
assert.ok(planCaption.x + planCaption.width <= buildCaption.x, "zone captions must not overlap");
assert.equal(wide.segments.filter((segment) => segment.zone === "repair").length, 7);
const narrow = G.layout(manifest, 390);
assert.equal(narrow.vertical, true);
for (const point of narrow.points.values()) assert.ok(point.x < 390 && point.y < narrow.size.h);
const ys = manifest.stages.map((item) => narrow.points.get(item.id).y);
assert.ok(ys.every((y, index) => index === 0 || y > ys[index - 1] || manifest.stages[index].id === "publish"));

assert.equal(G.clock(65_000), "1:05");
assert.equal(G.clock(3_725_000), "1:02:05");
console.log("Dashboard tool parsing, station states, run figures and metro layout passed.");

const record = {sender: "tester", recipient: "implementer", points: ["<input>"], paths: ["test.py"]};
const activity = G.messages([{time: 4, stage: "edit", details: [
  {title: "Team message", text: JSON.stringify(record)}, {title: "Team message", text: "incomplete"}
]}]);
assert.equal(activity.length, 1);
assert.equal(activity[0].points[0], "<input>");
assert.equal(activity[0].stage, "edit");
