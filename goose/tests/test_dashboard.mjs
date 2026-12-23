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
    ...["repair-1", "change-review-2", "verification-2", "repair-2", "change-review-3", "verification-3"].map(
      (id) => stage(id, "repair", id.startsWith("repair") ? "agent" : "model"),
    ),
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
model = G.derive(manifest, {
  status: "completed",
  conclusion: "success",
  events: [
    event("context", "succeeded", "ok", 1),
    event("brainstorm", "clarification", "needs clarification: Which locale?", 2),
  ],
});
assert.equal(model.question.id, "brainstorm");
model = G.derive(manifest, { status: "completed", conclusion: "failure", events: [] });
assert.equal(model.byId.get("context").state, "failed");

assert.equal(G.clock(65_000), "1:05");
assert.equal(G.clock(3_725_000), "1:02:05");
console.log("Dashboard tool parsing, station states, run figures and swarm and review state passed.");

const record = { sender: "tester", recipient: "implementer", points: ["<input>"], paths: ["test.py"] };
const activity = G.messages([
  {
    time: 4,
    stage: "edit",
    details: [
      { title: "Team message", text: JSON.stringify(record) },
      { title: "Team message", text: "incomplete" },
    ],
  },
]);
assert.equal(activity.length, 1);
assert.equal(activity[0].points[0], "<input>");
assert.equal(activity[0].stage, "edit");

const detail = (title, content) => ({ title, text: JSON.stringify(content) });
const item = { root: 42, kind: "discussion_r", author: "alex", body: "<b>unchanged</b>" };
const threads = G.feedback([
  { details: [detail("Feedback", item), detail("Triage", { kind: item.kind, root: 42, decision: "revise" })] },
  {
    message: "Replied to https://github.com/sam/repo/pull/1#discussion_r42",
    details: [{ title: "Reply", text: "Done." }],
  },
  {
    message: "Replied to https://github.com/sam/repo/pull/1#issuecomment-15",
    details: [{ title: "Reply", text: "Hi" }],
  },
  { details: [detail("Feedback", { kind: "constructor", root: 5 }), { title: "Triage", text: "broken" }] },
]);
assert.equal(threads.length, 2);
assert.equal(threads[0].body, item.body);
assert.equal(threads[0].decision, "revise");
assert.equal(threads[0].reply, "Done.");
assert.equal(threads[1].id, "issuecomment-15");
const run = {
  ...live,
  events: [
    ...live.events.slice(0, 3),
    {
      stage: "edit",
      status: "active",
      details: [detail("Team message", { ...record, sender: "orchestrator", recipient: "tester" })],
    },
    ...live.events.slice(3),
  ],
};
const team = G.team(manifest, run, G.derive(manifest, run));
assert.equal(team.active, "tester");
assert.equal(team.swarm, true);
assert.equal(team.tools[0].role, "tester");
assert.equal(G.team(manifest, live, G.derive(manifest, live)).swarm, false);
run.status = "completed";
assert.equal(G.team(manifest, run, G.derive(manifest, run)).active, null);

const rig = readFileSync(new URL("../dashboard/mascots.js", import.meta.url), "utf8");
const rigContext = {};
runInNewContext(rig + "\nglobalThis.rig = Mascots;", rigContext);
for (let i = 0; i < 9; i++) {
  const pose = (action, x = 0) => rigContext.rig.character(i, 2, 1, action, x, 0, true).flat();
  const rest = pose(1);
  assert.ok(rest.length > 0 && rest.length % 18 === 0);
  assert.ok(rest.every(Number.isFinite));
  assert.notDeepEqual(rest, pose(0.45));
  assert.notDeepEqual(rest, pose(1, 1));
}
const history = G.segments('Prompt\n[{"path":"test.py","messages":[{"body":"<script>example</script>"}]}]\nStage');
assert.equal(history[1][0].messages[0].body, "<script>example</script>");
assert.equal(G.segments("[truncated")[0], "[truncated");
const routed = G.derive(manifest, { mode: "swarm", status: "in_progress", events: [] });
assert.equal(routed.stages[0].label, "Manager & specialists");
assert.equal(routed.byId.has("brainstorm"), false);
assert.equal(G.derive(manifest, { review: 4, events: [] }).stages[0].label, "Review triage");

assert.equal(G.measured().cost,"—");
const usage = {units:3,measured:2,priced:2,input:1500,output:140,tokens:1640,nano_usd:1234567};
assert.deepEqual({...G.measured(usage)}, {cost:"$0.0012 *",tokens:"1,640 *",split:"1,500 in · 140 out"});
assert.equal(G.measured({...usage,priced:0}).cost,"—");
assert.equal(G.measured({...usage,units:2,nano_usd:12}).cost,"<$0.0001");

// GitHub success and a discovered link alone cannot override the resolved verdict.
for (const title of ["Partially delivered", "Delivery unconfirmed", "User input required", "No eligible feedback"]) {
  const view = G.derive(manifest, {
    status: "completed", conclusion: "success", draft: "observed", result: { title },
    events: [event("edit", "active", "late", 100)],
  });
  assert.equal(view.outcomeTitle, title);
  assert.equal(view.live, false);
  assert.equal(view.byId.get("edit").state, "stopped");
}
assert.equal(G.derive(manifest, { status: "completed", conclusion: "success" }).outcomeTitle, "Outcome unconfirmed");

// Activity is independent of display stage, ownership and replay.
const ops = ["success","success","success","failed","refused"].map((state,i)=>({
  ...event("context","active","replace_in_file sample: Replaced lines 1-2",i),
  activity:{state, actor:"swarm/manager", operation:"replace_in_file",id:String(i)}
}));
const observed = G.derive(manifest,{mode:"swarm",events:[...ops,...ops],net:{files:0}});
assert.equal(observed.edits,3);
assert.equal(observed.tools.length,5);
assert.equal(G.derive(manifest,{events:ops.slice(0,3).map(({activity,...e})=>e)}).edits,3);
for (const action of ["verify","decline","clarify","answer","implement"]) {
  const t = {key:"abc",action};
  assert.equal(G.disposition(t,{}),action+(action==="clarify"?" · unresolved":"")+" · reply unconfirmed");
  const result = {expected:{abc:{pending:true}},effects:{abc:{state:"confirmed"}}};
  assert.equal(G.disposition(t,result),action+" · unresolved · reply published");
}
const {batches} = await import("../runner/batches.mjs");
const headers = [];
const relay = batches(async (n,b) => {
  headers.push(JSON.parse(b.toString().split("\n")[0]));
  if (n===1) throw Error("ack lost");
});
const bytes = Buffer.from("{}\n{}\n");
await relay.flush(bytes);
assert.equal(relay.confirmed,0);
await relay.flush(bytes);
assert.deepEqual(headers[0],headers[1]);
await relay.flush(bytes,true);
assert.deepEqual(headers[2],{first:3,count:0,final:true});
assert.equal(relay.confirmed,2);
assert.equal(relay.closed,true);
