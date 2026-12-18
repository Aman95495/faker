"use strict";

// Pure logic first (tested in node without a DOM), then rendering. All run text is set with textContent only.
const Goose = (() => {
  const VERBS = { list_files: "List", search: "Search", read_file: "Read", replace_in_file: "Edit", create_file: "Create", delete_file: "Delete", run_tests: "Test" };
  const TOOL_LINE = /^(list_files|search|read_file|replace_in_file|create_file|delete_file|run_tests) (.*?): (.*)$/s;
  const STATE_LABEL = { upcoming: "Upcoming", active: "Working", retrying: "Retrying", succeeded: "Passed", failed: "Failed", skipped: "Not run", clarification: "Needs your answer", stopped: "Stopped" };
  const KIND_LABEL = { model: "Model step", agent: "Agent session", runner: "Runner check" };
  const ZONE_CAPTION = { plan: ["Plan", "a model reasons, no tools"], build: ["Build", "agent in a sandbox"], prove: ["Prove", "review and checks"], repair: ["Repair loop", "invalid edits, review findings or failed checks"] };
  const REPAIR = ["repair-1", "change-review-2", "verification-2", "repair-2", "change-review-3", "verification-3"];

  function parseTool(message) {
    const match = TOOL_LINE.exec(message || "");
    if (!match) return null;
    const [, tool, target, result] = match;
    const bad = /refused|FAILED|failed/.test(result);
    let what = target.trim();
    let detail = result;
    if (tool === "run_tests" && !/refused/.test(result)) {
      what = /targeted/.test(result) ? "Targeted tests" : "Focused checks";
      detail = result.replace(/targeted: /, "");
    }
    return { tool, verb: VERBS[tool], target: what, result: detail, bad, ok: !bad && (tool !== "run_tests" || /PASSED/.test(result)) };
  }

  function shortLabel(stage) {
    if (stage.id.startsWith("repair-")) return "Repair " + stage.id.slice(7);
    if (stage.id.startsWith("change-review-")) return "Review";
    if (stage.id.startsWith("verification-")) return "Checks";
    return stage.label;
  }

  function derive(manifest, data) {
    const events = Array.isArray(data.events) ? data.events : [];
    const own = new Map(manifest.stages.map((stage) => [stage.id, []]));
    for (const event of events) own.get(event.stage)?.push(event);
    const terminal = data.status === "completed";
    const stages = manifest.stages.map((stage, index) => {
      const list = own.get(stage.id);
      let state = list.at(-1)?.status || "upcoming";
      if (!list.length && terminal) state = !events.length && index === 0 && data.conclusion !== "success" ? "failed" : "skipped";
      if (terminal && (state === "active" || state === "retrying")) state = "stopped";
      return { ...stage, short: shortLabel(stage), events: list, state, reached: list.length > 0, start: list[0]?.time, end: list.at(-1)?.time };
    });
    const byId = new Map(stages.map((stage) => [stage.id, stage]));
    const latest = events.length ? byId.get(events.at(-1).stage) : null;
    const working = [...stages].reverse().find((stage) => stage.state === "active" || stage.state === "retrying");
    const current = working || latest || null;
    const tools = stages.filter((stage) => stage.kind === "agent").flatMap((stage) => stage.events.map((event) => parseTool(event.message)).filter(Boolean));
    const tests = tools.filter((tool) => tool.tool === "run_tests" && !/refused/.test(tool.result));
    const main = [...manifest.plan, "edit", "change-review", "verification", "publish"];
    return {
      stages,
      byId,
      current,
      live: !terminal,
      tools,
      edits: tools.filter((tool) => ["replace_in_file", "create_file", "delete_file"].includes(tool.tool) && !tool.bad).length,
      tests,
      passed: main.filter((id) => byId.get(id)?.state === "succeeded").length,
      total: main.length,
      attempts: ["edit", "repair-1", "repair-2"].filter((id) => byId.get(id)?.reached).length,
      question: stages.find((stage) => stage.state === "clarification") || null,
    };
  }

  // Track units: main line left to right; the repair branch runs on a second lane and rejoins at publish.
  function layout(manifest, width) {
    const main = [...manifest.plan, "edit", "change-review", "verification"];
    const zoneOf = new Map(manifest.stages.map((stage) => [stage.id, stage.zone]));
    const vertical = width < 720;
    // A vertical map stacks zone captions between stations, so zone changes need a larger gap there.
    const gap = vertical ? 1 : 0.6;
    const units = new Map();
    let t = 0;
    main.forEach((id, index) => {
      if (index && zoneOf.get(id) !== zoneOf.get(main[index - 1])) t += gap;
      units.set(id, { t, lane: 0 });
      t += 1;
    });
    const branch = t + (vertical ? 0.8 : 0);
    REPAIR.forEach((id, index) => units.set(id, { t: branch + index, lane: 1 }));
    units.set("publish", { t: branch + REPAIR.length + 0.4, lane: 0 });
    const total = branch + REPAIR.length + 0.4;
    const points = new Map();
    let unit;
    let size;
    if (vertical) {
      unit = 50;
      size = { w: width, h: 64 + total * unit + 40 };
      for (const [id, { t: at, lane }] of units) points.set(id, { x: lane ? 84 : 28, y: 64 + at * unit, side: "right" });
    } else {
      unit = (width - 120) / total;
      size = { w: width, h: 262 };
      let flip = false;
      for (const [id, { t: at, lane }] of units) {
        flip = lane ? flip : !flip;
        points.set(id, { x: 60 + at * unit, y: lane ? 196 : 104, side: lane ? "down" : flip ? "up" : "down" });
      }
    }
    const order = [...main, "publish"];
    const segments = [];
    order.slice(1).forEach((id, index) => segments.push({ from: order[index], to: id, zone: id === "publish" ? "ship" : zoneOf.get(id) }));
    const loop = ["verification", ...REPAIR, "publish"];
    loop.slice(1).forEach((id, index) => segments.push({ from: loop[index], to: id, zone: "repair" }));
    // Captions sit over the start of each zone and are as wide as the zone, so neighbours never overlap.
    const captions = [];
    const zones = ["plan", "build", "prove", "repair"];
    const starts = zones.map((zone) => manifest.stages.find((stage) => stage.zone === zone && points.has(stage.id)));
    zones.forEach((zone, index) => {
      const first = starts[index];
      if (!first) return;
      const point = points.get(first.id);
      if (vertical) return captions.push({ zone, x: point.x + 20, y: point.y - 50, width: width - point.x - 36 });
      const next = zone === "repair" ? points.get("publish") : starts.slice(index + 1).map((stage) => stage && points.get(stage.id)).find(Boolean);
      const end = next ? next.x - (zone === "prove" ? 0 : 30) : width - 20;
      captions.push({ zone, x: point.x - 12, y: zone === "repair" ? point.y - 56 : 8, width: Math.max(48, end - point.x) });
    });
    return { points, segments, captions, size, vertical, unit };
  }

  function clock(ms) {
    const seconds = Math.max(0, Math.round(ms / 1000));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const rest = String(seconds % 60).padStart(2, "0");
    return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
  }

  function json(text) {
    try { return JSON.parse(text); } catch { return null; }
  }

  function messages(events) {
    const result = [];
    for (const event of events) {
      for (const detail of event.details || []) {
        if (detail.title !== "Team message") continue;
        const entry = json(detail.text);
        if (!entry || !Array.isArray(entry.points) || !Array.isArray(entry.paths)) continue;
        result.push({ ...entry, time: event.time, stage: event.stage });
      }
    }
    return result;
  }

  return { messages, parseTool, derive, layout, clock, json, STATE_LABEL, KIND_LABEL, ZONE_CAPTION };
})();

function start() {
  const G = Goose;
  const $ = (id) => document.getElementById(id);
  const manifest = JSON.parse($("manifest").textContent);
  const linkPattern = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/(?:actions\/runs\/\d+(?:\/job\/\d+)?|pull\/\d+)$/;
  const svgNS = "http://www.w3.org/2000/svg";
  let data = { status: "queued", events: [], jobs: [] };
  let model = G.derive(manifest, data);
  let pinned = null;
  let last = "";
  let shape = null;
  let printed = "";
  const stationEls = new Map();

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function link(parent, title, url) {
    if (typeof url !== "string" || !linkPattern.test(url)) return;
    const anchor = el("a", "", title);
    anchor.href = url;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    parent.append(anchor);
  }

  function selected() {
    return model.byId.get(pinned) || model.current || model.stages[0];
  }

  function drawMap() {
    const map = $("map");
    const width = map.clientWidth || 1200;
    shape = G.layout(manifest, width);
    map.style.height = shape.size.h + "px";
    const svg = $("track");
    svg.replaceChildren();
    for (const segment of shape.segments) {
      const a = shape.points.get(segment.from);
      const b = shape.points.get(segment.to);
      const path = document.createElementNS(svgNS, "path");
      const bend = shape.vertical ? `C${a.x} ${(a.y + b.y) / 2} ${b.x} ${(a.y + b.y) / 2} ${b.x} ${b.y}` : `C${(a.x + b.x) / 2} ${a.y} ${(a.x + b.x) / 2} ${b.y} ${b.x} ${b.y}`;
      path.setAttribute("d", a.x === b.x || a.y === b.y ? `M${a.x} ${a.y}L${b.x} ${b.y}` : `M${a.x} ${a.y}${bend}`);
      path.setAttribute("class", "seg");
      path.style.stroke = `var(--${segment.zone})`;
      path.dataset.from = segment.from;
      path.dataset.to = segment.to;
      svg.append(path);
    }
    const token = document.createElementNS(svgNS, "g");
    token.setAttribute("class", "token");
    token.id = "token";
    const ring = document.createElementNS(svgNS, "circle");
    ring.setAttribute("r", "15");
    const core = document.createElementNS(svgNS, "circle");
    core.setAttribute("r", "6");
    core.setAttribute("class", "core");
    token.append(ring, core);
    svg.append(token);
    for (const node of map.querySelectorAll(".station,.zone")) node.remove();
    stationEls.clear();
    for (const caption of shape.captions) {
      const [title, note] = G.ZONE_CAPTION[caption.zone];
      const tag = el("div", "zone", title);
      if (caption.width >= 150) tag.append(el("span", "", note));
      tag.style.width = caption.width + "px";
      tag.style.color = `var(--${caption.zone})`;
      tag.style.left = caption.x + "px";
      tag.style.top = caption.y + "px";
      map.append(tag);
    }
    for (const stage of model.stages) {
      const point = shape.points.get(stage.id);
      if (!point) continue;
      const button = el("button", "station" + (point.side === "up" ? " up" : ""));
      button.type = "button";
      button.dataset.stage = stage.id;
      button.style.setProperty("--z", `var(--${stage.zone})`);
      button.style.left = point.x + "px";
      if (!shape.vertical) button.style.width = Math.max(64, Math.min(126, (point.side === "down" && stage.zone === "repair" ? 1 : 2) * shape.unit - 8)) + "px";
      if (!shape.vertical) button.style.marginLeft = `-${parseFloat(button.style.width) / 2}px`;
      button.style.top = point.side === "up" ? point.y + 11 + "px" : point.y - 11 + "px";
      if (point.side === "up") button.style.transform = "translateY(-100%)";
      const label = el("span", "label");
      label.append(el("span", "name", stage.short), el("span", "state", ""));
      button.append(el("span", "dot"), label);
      button.addEventListener("click", () => { pinned = pinned === stage.id ? null : stage.id; render(true); });
      map.append(button);
      stationEls.set(stage.id, button);
    }
    paintMap();
  }

  function paintMap() {
    if (!shape) return;
    const current = model.current;
    const chosen = selected();
    for (const stage of model.stages) {
      const button = stationEls.get(stage.id);
      if (!button) continue;
      button.dataset.state = stage.state;
      button.querySelector(".state").textContent = G.STATE_LABEL[stage.state];
      button.setAttribute("aria-pressed", String(stage === chosen));
      button.setAttribute("aria-label", `${stage.label}: ${G.STATE_LABEL[stage.state]}`);
    }
    for (const path of $("track").querySelectorAll("path")) {
      const from = model.byId.get(path.dataset.from);
      const to = model.byId.get(path.dataset.to);
      const done = from?.reached && to?.reached;
      const live = model.live && from?.reached && to === current && current.state !== "succeeded";
      path.setAttribute("class", "seg" + (live ? " live" : done ? "" : " todo"));
    }
    const token = $("token");
    const point = current && shape.points.get(current.id);
    token.style.display = point ? "" : "none";
    if (point) token.style.transform = `translate(${point.x}px, ${point.y}px)`;
  }

  function feedRow(time, verb, what, result, tone, kind) {
    const row = el("li", tone || "");
    row.append(el("span", "t", time));
    if (verb) {
      row.append(el("span", "verb v-" + kind, verb));
      const target = el("span", "what");
      target.append(el("code", "", what || ""));
      row.append(target, el("span", "res", result));
    } else {
      row.className = "note";
      row.append(el("span", "", what));
    }
    return row;
  }

  function details(stage, box) {
    const merged = new Map();
    for (const event of stage.events) for (const detail of event.details || []) {
      const title = detail.title === "Reply" ? event.message : detail.title;
      merged.set(title, detail.text);
    }
    const response = G.json(merged.get("Validated model response") || "");
    if (response && Array.isArray(response.points)) {
      box.append(el("h3", "", `Answer: ${String(response.status || "").replace("_", " ")}`));
      const list = el("ul", "points");
      for (const point of response.points) list.append(el("li", "", String(point)));
      box.append(list);
      if (Array.isArray(response.paths) && response.paths.length) {
        const chips = el("div", "chips");
        for (const path of response.paths) chips.append(el("code", "chip", String(path)));
        box.append(el("h3", "", "Files it cited"), chips);
      }
      merged.delete("Validated model response");
    }
    if (merged.has("Agent summary")) {
      box.append(el("h3", "", "Agent's summary"), el("p", "", merged.get("Agent summary")));
      merged.delete("Agent summary");
    }
    const edits = G.json(merged.get("Validated edit summary") || "");
    if (edits) {
      const list = el("ul", "checks");
      for (const [path, info] of Object.entries(edits)) {
        const row = el("li");
        row.append(el("code", "", path), el("span", "", `${info.operation}: ${info["previous lines"]} to ${info["proposed lines"]} lines`));
        list.append(row);
      }
      box.append(el("h3", "", "Files in the candidate"), list);
      merged.delete("Validated edit summary");
    }
    const checks = G.json(merged.get("Check results") || "");
    if (checks) {
      const list = el("ul", "checks");
      for (const [name, verdict] of Object.entries(checks)) {
        const row = el("li");
        row.append(el("span", "", name), el("span", verdict === "passed" ? "pass" : "fail", verdict === "passed" ? "Passed" : "Failed"));
        list.append(row);
      }
      box.append(el("h3", "", "Checks the runner ran"), list);
      merged.delete("Check results");
    }
    const failures = G.json(merged.get("Redacted failed checks") || "");
    if (failures) {
      for (const [name, text] of Object.entries(failures)) merged.set(`Output of ${name}`, text);
      merged.delete("Redacted failed checks");
    }
    merged.delete("Agent actions");
    if (merged.size) box.append(el("h3", "", "What it was given and returned"));
    for (const [title, text] of merged) {
      const fold = el("details", "raw");
      fold.append(el("summary", "", title), el("pre", "", text));
      box.append(fold);
    }
  }

  function inspect() {
    const stage = selected();
    const box = $("inspector");
    const print = JSON.stringify([stage.id, stage.state, stage.events.length, pinned, model.live]);
    if (print === printed) return;
    printed = print;
    const open = new Set([...box.querySelectorAll("details[open] summary")].map((node) => node.textContent));
    box.replaceChildren();
    const head = el("div", "ihead");
    const title = el("div");
    title.append(el("h2", "", stage.label));
    const chips = el("div", "chips");
    chips.append(el("span", `chip k-${stage.kind}`, G.KIND_LABEL[stage.kind]), el("span", `chip s-${stage.state}`, G.STATE_LABEL[stage.state]));
    if (stage.start && stage.end) chips.append(el("span", "chip", G.clock(stage.end - stage.start)));
    title.append(chips);
    head.append(title);
    if (pinned) {
      const follow = el("button", "follow", model.live ? "Follow live" : "Show latest");
      follow.type = "button";
      follow.addEventListener("click", () => { pinned = null; render(true); });
      head.append(follow);
    }
    box.append(head, el("p", "about", stage.about));
    if (!stage.events.length) {
      box.append(el("p", "empty", stage.state === "skipped" ? "This station was not needed in this run." : "Nothing has happened here yet."));
      return;
    }
    const start = stage.events[0].time;
    const feed = el("ol", "feed");
    let tools = 0;
    for (const event of stage.events) {
      const time = G.clock(event.time - start);
      const tool = stage.kind === "agent" ? G.parseTool(event.message) : null;
      if (tool) {
        tools += 1;
        feed.append(feedRow(time, tool.verb, tool.target, tool.result, tool.bad ? "bad" : tool.ok ? "ok" : "", tool.verb.toLowerCase()));
      } else if (event.message && !/^Attempt \d+$/.test(event.message)) {
        feed.append(feedRow(time, "", `${G.STATE_LABEL[event.status] || event.status}: ${event.message}`, "", "", ""));
      }
    }
    if (stage.kind === "agent") {
      const own = stage.events.map((event) => G.parseTool(event.message)).filter(Boolean);
      const tally = el("p", "tally");
      const add = (count, label) => { const item = el("span"); item.append(el("b", "", String(count)), document.createTextNode(" " + label)); tally.append(item); };
      add(tools, "tool actions");
      add(own.filter((tool) => ["Edit", "Create", "Delete"].includes(tool.verb) && !tool.bad).length, "edits");
      add(own.filter((tool) => tool.tool === "run_tests" && /PASSED/.test(tool.result) && !tool.bad).length, "test runs passed");
      add(own.filter((tool) => tool.tool === "run_tests" && tool.bad && !/refused/.test(tool.result)).length, "failed");
      add(own.filter((tool) => /refused/.test(tool.result)).length, "refused");
      box.append(el("h3", "", "What the agent did"), tally, feed);
    } else {
      box.append(el("h3", "", "Timeline"), feed);
    }
    details(stage, box);
    for (const summary of box.querySelectorAll("details summary")) if (open.has(summary.textContent)) summary.parentElement.open = true;
  }

  let lastTeam = "";
  function teamActivity() {
    const messages = G.messages(data.events);
    const key = JSON.stringify(messages);
    if (!messages.length || key === lastTeam) {
      $("team").hidden = !messages.length;
      return;
    }
    lastTeam = key;
    $("team").hidden = false;
    const roster = $("roles");
    const timeline = $("messages");
    timeline.replaceChildren();
    const roles = ["orchestrator", "researcher", "architect", "tester", "implementer", "reviewer"];
    for (const role of roles) {
      let panel = document.getElementById("role-" + role);
      if (!panel) {
        panel = el("details");
        panel.id = "role-" + role;
        panel.append(el("summary"), el("ul"));
        roster.append(panel);
      }
      const own = messages.filter(m => m.sender === role || m.recipient === role);
      panel.firstChild.textContent = role + " · " + own.length;
      panel.lastChild.replaceChildren();
      for (const m of own) {
        const text = [m.sender + " → " + m.recipient, ...m.points, ...m.paths].join(" · ");
        panel.lastChild.append(el("li", "", text));
      }
      if (!own.length) panel.lastChild.append(el("li", "", "No messages yet"));
    }
    for (const m of messages) {
      const when = new Date(m.time).toLocaleTimeString();
      timeline.append(el("li", "", when + " · " + m.sender + " → " + m.recipient + " · " + m.points.join(" ")));
    }
  }

  function header() {
    teamActivity();
    const lines = String(data.task || "Goose run").split("\n").filter((line) => line.trim());
    $("task").textContent = (lines[0] || "Goose run").replace(/^[#>*\s-]+/, "");
    $("task-more").hidden = lines.length < 2;
    $("task-full").textContent = data.task || "";
    const pill = $("status");
    const where = model.current ? model.current.label : "";
    let text = "Queued on GitHub";
    let tone = "";
    if (model.live && model.current) [text, tone] = [`Running: ${where}`, "live"];
    else if (model.live && data.status === "in_progress") [text, tone] = ["Starting the runner", "live"];
    else if (!model.live && data.review) {
      [text, tone] = data.conclusion === "success" ? ["Review round finished", "good"] : ["Review round stopped", "bad"];
    }
    else if (!model.live && model.question) [text, tone] = ["Waiting for your answer", "ask"];
    else if (!model.live && data.draft && data.conclusion === "success") [text, tone] = ["Draft ready for review", "good"];
    else if (!model.live && data.draft) [text, tone] = ["Draft opened with failing checks", "bad"];
    else if (!model.live && data.conclusion === "success") [text, tone] = ["Finished without a draft", ""];
    else if (!model.live) [text, tone] = [where ? `Stopped at ${where}` : "Stopped", "bad"];
    pill.textContent = text;
    pill.dataset.tone = tone;
    $("links").replaceChildren();
    link($("links"), "GitHub run", data.run_url);
    link($("links"), "Draft pull request", data.draft);
    if (data.review) link($("links"), "Review PR #" + data.review, data.run_url.split("/actions/")[0] + "/pull/" + data.review);
    $("f-stations").textContent = `${model.passed} of ${model.total}`;
    const actions = $("f-actions");
    actions.textContent = String(model.tools.length);
    actions.append(el("small", "", model.tools.length ? `${model.edits} edits, ${model.tests.length} test runs` : "no session yet"));
    $("f-attempts").textContent = `${model.attempts} of 3`;
    $("notice").textContent = data.notice || "";
    $("jobs").replaceChildren();
    for (const job of data.jobs || []) link($("jobs"), `${job.name}: ${job.conclusion || job.status}`, job.url);
    if (!(data.jobs || []).length) $("jobs").append(el("span", "empty", "Not started yet."));
    const question = !data.review && model.question;
    $("question").hidden = !question;
    if (question) {
      $("question-text").textContent = question.events.at(-1)?.message || "";
      const run = /actions\/runs\/(\d+)/.exec(data.run_url || "");
      $("question-command").textContent = `bash goose/run.sh --resume ${run ? run[1] : "RUN_ID"} "your answer"`;
    }
    tick();
  }

  function tick() {
    const events = data.events || [];
    const begin = Date.parse(data.started || "") || events[0]?.time;
    const end = model.live ? Date.now() : events.at(-1)?.time;
    $("f-elapsed").textContent = begin && end ? G.clock(end - begin) : "0:00";
  }

  function render(force) {
    model = G.derive(manifest, data);
    if (force) printed = "";
    header();
    paintMap();
    inspect();
  }

  async function poll() {
    try {
      const response = await fetch("events", { cache: "no-store" });
      if (!response.ok) throw new Error("unavailable");
      const text = await response.text();
      if (text !== last) {
        last = text;
        data = JSON.parse(text);
        render(false);
      }
    } catch {
      $("notice").textContent = "The local viewer is not responding. The last progress is still shown.";
    }
    setTimeout(poll, 3000);
  }

  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && pinned) { pinned = null; render(true); } });
  const observer = new ResizeObserver(() => drawMap());
  observer.observe($("map"));
  setInterval(() => { if (model.live) tick(); }, 1000);
  render(true);
  poll();
}

if (typeof document !== "undefined" && document.getElementById("manifest")) start();
