"use strict";

// Pure logic first (tested in node without a DOM), then rendering. All run text is set with textContent only.
const Goose = (() => {
  const VERBS = {
    list_files: "List",
    search: "Search",
    read_file: "Read",
    replace_in_file: "Edit",
    create_file: "Create",
    delete_file: "Delete",
    run_tests: "Test",
  };
  const TOOL_LINE =
    /^(list_files|search|read_file|replace_in_file|create_file|delete_file|run_tests) (.*?): (.*)$/s;
  const STATE_LABEL = {
    upcoming: "Upcoming",
    active: "Working",
    retrying: "Retrying",
    succeeded: "Passed",
    failed: "Failed",
    skipped: "Not run",
    clarification: "Needs your answer",
    stopped: "Stopped",
  };
  const KIND_LABEL = { model: "Model step", agent: "Agent session", runner: "Runner check" };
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
    return {
      tool,
      verb: VERBS[tool],
      target: what,
      result: detail,
      bad,
      ok: !bad && (tool !== "run_tests" || /PASSED/.test(result)),
    };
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
    const compact =
      (data.review || data.mode === "swarm") && !manifest.plan.slice(1).some((id) => own.get(id)?.length);
    const planned = compact ? manifest.plan.slice(0, 1) : manifest.plan;
    const stages = manifest.stages
      .filter((s) => !manifest.plan.includes(s.id) || planned.includes(s.id))
      .map((stage, index) => {
        if (compact && index === 0)
          stage = {
            ...stage,
            label: data.review ? "Review triage" : "Manager & specialists",
            about: data.review
              ? "Assess requests on the current PR head."
              : "Inspect the repository, work directly or ask specialists for evidence.",
          };
        const list = own.get(stage.id);
        let state = list.at(-1)?.status || "upcoming";
        if (!list.length && terminal)
          state = !events.length && index === 0 && data.conclusion !== "success" ? "failed" : "skipped";
        if (terminal && (state === "active" || state === "retrying")) state = "stopped";
        return {
          ...stage,
          short: shortLabel(stage),
          events: list,
          state,
          reached: list.length > 0,
          start: list[0]?.time,
          end: list.at(-1)?.time,
        };
      });
    const byId = new Map(stages.map((stage) => [stage.id, stage]));
    const latest = events.length ? byId.get(events.at(-1).stage) : null;
    const working = latest && ["active", "retrying"].includes(latest.state) ? latest : null;
    for (const stage of stages) {
      if (stage !== working && ["active", "retrying"].includes(stage.state)) stage.state = "stopped";
    }
    const current = working || latest || null;
    const seen = new Set();
    const tools = [];
    let edits = 0;
    for (const e of events) {
      const a = e.activity;
      const tool = parseTool(e.message);
      if (a) {
        if (seen.has(a.id)) continue;
        seen.add(a.id);
        if (a.state === "success" && ["replace_in_file","create_file","delete_file"].includes(a.operation)) edits++;
      } else if (tool && /^(Replaced lines |Created |Wrote |Deleted )/.test(tool.result)) edits++;
      if (tool) tools.push({...tool, role:a?.actor, state:a?.state});
    }
    if (data.activity) edits = Object.values(data.activity).reduce((n, counts) =>
      n + ["replace_in_file","create_file","delete_file"].reduce((v,k) => v+(counts[k+".success"]||0),0),0);
    const tests = tools.filter((tool) => tool.tool === "run_tests" && !/refused/.test(tool.result));
    const main = [...planned, "edit", "change-review", "verification", "publish"];
    return {
      stages,
      byId,
      current,
      live: !terminal,
      outcomeTitle: data.result?.title || (terminal ? "Outcome unconfirmed" : "Observing"),
      tools,
      edits,
      tests,
      passed: main.filter((id) => byId.get(id)?.state === "succeeded").length,
      total: main.length,
      attempts: data.candidate_attempt ?? ["edit", "repair-1", "repair-2"].filter((id) => byId.get(id)?.reached).length,
      question: stages.find((stage) => stage.state === "clarification") || null,
    };
  }

  function measured(u) {
    const format = n => n.toLocaleString("en-US");
    const amount = (u?.nano_usd || 0) / 1e9;
    const cost = amount && amount < .0001 ? "<$0.0001" : "$" + amount.toFixed(4);
    return {
      cost: u?.estimated && u?.reported ? "Mixed" : u?.priced ? cost + (u.priced < u.units ? " *" : "") : "—",
      tokens: u?.measured ? format(u.tokens) + (u.measured < u.units ? " *" : "") : "—",
      split: u?.measured && (u.input_known ?? u.measured) >= u.measured && (u.output_known ?? u.measured) >= u.measured && u.input + u.output === u.tokens ? format(u.input) + " in · " + format(u.output) + " out" : "Split unavailable",
    };
  }

  function clock(ms) {
    const seconds = Math.max(0, Math.round(ms / 1000));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const rest = String(seconds % 60).padStart(2, "0");
    return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
  }

  function json(text) {
    try {
      return JSON.parse(text);
    } catch {
      return null;
    }
  }

  // Old runs combined instructions, thread JSON and task prose into one field.
  function segments(text) {
    return String(text)
      .split("\n")
      .map((line) => {
        const value = line.startsWith("[") ? json(line) : null;
        return Array.isArray(value) && value.length && value.every((t) => Array.isArray(t?.messages))
          ? value
          : line;
      });
  }

  function messages(events) {
    const result = [];
    for (const event of events) {
      for (const detail of event.details || []) {
        if (detail.title !== "Team message") continue;
        const entry = json(detail.text);
        if (
          !entry ||
          !roles.includes(entry.sender) ||
          ![...roles, "team"].includes(entry.recipient) ||
          !Array.isArray(entry.points) ||
          !Array.isArray(entry.paths)
        )
          continue;
        result.push({ ...entry, time: event.time, stage: event.stage });
      }
    }
    return result;
  }

  const roles = ["orchestrator", "researcher", "architect", "tester", "implementer", "reviewer"];
  const kinds = {
    discussion_r: "Inline comment",
    issuecomment: "PR comment",
    pullrequestreview: "Review summary",
  };
  const anchor = (kind, root) => kind + (kind === "discussion_r" ? "" : "-") + root;
  function disposition(t, result) {
    const pair = Object.entries(result?.expected || {}).find(([key,item]) =>
      t.key ? key === t.key : item.kind === t.kind && anchor(item.kind,item.root) === t.id);
    const effect = pair && result.effects?.[pair[0]];
    const action = t.action || pair?.[1].action || "unresolved";
    const pending = pair?.[1].pending || action === "clarify" || action === "unresolved";
    const receipt = effect?.state === "confirmed" ? (effect.existing ? "previously replied" : "reply published") :
      "reply " + (effect?.state || (pair ? "pending confirmation" : "unconfirmed"));
    return action + (pending && action !== "unresolved" ? " · unresolved" : "") + " · " + receipt;
  }

  function feedback(events) {
    const threads = new Map();
    for (const e of events)
      for (const d of e.details || []) {
        if (d.title === "Reply") {
          const hit = /#(discussion_r|issuecomment|pullrequestreview)-?(\d+)$/.exec(e.message);
          if (!hit) continue;
          const id = anchor(hit[1], hit[2]);
          threads.set(id, { kind: hit[1], ...threads.get(id), id, reply: d.text });
        }
        if (d.title !== "Feedback" && d.title !== "Triage") continue;
        const info = json(d.text);
        if (!info || !Object.hasOwn(kinds, info.kind) || !Number.isSafeInteger(info.root)) continue;
        const id = anchor(info.kind, info.root);
        threads.set(id, { ...threads.get(id), ...info, id });
      }
    return [...threads.values()];
  }

  function team(manifest, data, model) {
    const log = messages(data.team_log || data.events);
    let active = null;
    const tools = [];
    const owners = new Map();
    for (const e of data.events) {
      const sent = messages([e])[0];
      if (sent) {
        owners.set(e.stage, sent.recipient === "team" ? sent.sender : sent.recipient);
        if (sent.sender === "orchestrator" && ["tester", "implementer"].includes(sent.recipient))
          owners.set(e.stage, sent.recipient);
      }
      const tool = parseTool(e.message);
      const actor = e.activity?.actor?.replace(/^swarm\//,"");
      const owner = ["manager","act","coordinate"].includes(actor) ? "orchestrator" :
        actor === "gate" ? "reviewer" : actor;
      if (roles.includes(owner)) owners.set(e.stage,owner);
      if (tool) tools.push({ ...tool, time:e.time, role:owner || owners.get(e.stage) });
    }
    const stage = model.current;
    if (model.live && ["active", "retrying"].includes(stage?.state)) {
      active =
        owners.get(stage.id) ||
        manifest.roles?.[stage.id] ||
        (stage.id.startsWith("change-review")
          ? "reviewer"
          : stage.kind === "agent"
            ? owners.get(stage.id) || "orchestrator"
            : null);
    }
    const swarm =
      data.mode === "swarm" ||
      log.length > 0 ||
      data.events.some((e) => e.details?.some((d) => d.title === "Execution mode" && d.text === "swarm"));
    return { log, active, tools, swarm };
  }
  return {
    measured,
    segments,
    messages,
    parseTool,
    derive,
    clock,
    json,
    STATE_LABEL,
    KIND_LABEL,
    roles,
    kinds,
    feedback, disposition, anchor,
    team,
  };
})();

function start() {
  const G = Goose;
  const $ = (id) => document.getElementById(id);
  const manifest = JSON.parse($("manifest").textContent);
  const main = $("workspace");
  const cap = (name) => name[0].toUpperCase() + name.slice(1);
  const at = (time) => new Date(time).toLocaleTimeString([], { hour12: false });
  let data, model, team, threads, view, role, thread, pinned, last, repoURL;
  let panel = "Handoffs";
  let expanded = false;
  const symbols = [
    ["♫", "✦", "♪"],
    ["?", "✧", "⌕"],
    ["▧", "◇", "▤"],
    ["○", "◌", "◯"],
    ["{}", "</>", ";"],
    ["✓", "✓", "✦"],
    ["{ }", "</>", "✦"],
    ["✓", "★", "✓"],
    ["✦", "!", "✧"],
  ];
  const reduced = () =>
    document.body.classList.contains("paused") || matchMedia("(prefers-reduced-motion: reduce)").matches;
  function react(node, click) {
    if (!node || reduced()) return;
    const sprite = node.querySelector(".bird");
    if (!sprite) return;
    const i = Number(sprite.dataset.index);
    const poses = [
      ["rotate(-9deg)", "rotate(8deg)"],
      ["scale(1.17) rotate(7deg)", "rotate(-6deg)"],
      ["rotateY(-26deg) rotateZ(-5deg)", "rotateY(18deg)"],
      ["rotate(11deg)", "rotate(-9deg)"],
      ["translateY(3%) rotate(-6deg)", "translateY(-5%) rotate(4deg)"],
      ["rotate(-8deg)", "rotate(5deg)"],
      ["rotateY(-18deg)", "rotateY(12deg)"],
      ["rotate(8deg)", "rotate(-7deg)"],
      ["rotate(-12deg)", "rotate(4deg)"],
    ];
    sprite
      .getAnimations()
      .filter((a) => a.id === "gesture")
      .forEach((a) => a.cancel());
    if (!Mascots.gesture(node, click))
      sprite.animate(
        [
          { transform: "none" },
          { transform: "perspective(450px) translateY(" + (click ? "-13%" : "-6%") + ") " + poses[i][0] },
          { transform: "perspective(450px) " + poses[i][1] },
          { transform: "none" },
        ],
        { id: "gesture", duration: click ? 640 : 490, easing: "ease-in-out" },
      );
    const rect = sprite.getBoundingClientRect();
    const n = click ? 6 : 3;
    for (let j = 0; j < n; j++) {
      const token = el("span", "spark spark" + i, symbols[i][j % 3]);
      token.setAttribute("aria-hidden", "true");
      document.body.append(token);
      const side = j % 2 ? 1 : -1;
      const x = rect.left + rect.width * (0.5 + side * 0.24),
        y = rect.top + rect.height * 0.38;
      const dx = side * (rect.width * 0.23 + 12 * (j % 3)),
        dy = -rect.height * 0.3 - 14 * (j % 3);
      const pose = (t) => {
        const rise = i === 3 ? dy * t * 1.6 : dy * t;
        const unfold = i === 2 ? `rotateY(${(1 - t) * 85}deg) scaleX(${0.15 + t})` : "";
        return `translate3d(${x + dx * t}px,${y + rise}px,0) rotate(${side * 20 * t}deg) scale(${0.5 + t}) ${unfold}`;
      };
      token
        .animate(
          [
            { transform: pose(0), opacity: 0 },
            { transform: pose(0.4), opacity: 1 },
            { transform: pose(1), opacity: 0 },
          ],
          { duration: click ? 820 : 610, delay: j * 42, easing: "ease-out" },
        )
        .finished.then(
          () => token.remove(),
          () => token.remove(),
        );
    }
  }
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }
  function box(cls, ...children) {
    const node = el("div", cls);
    node.append(...children);
    return node;
  }
  const label = (text) => el("h2", "", text);
  const note = (text) => el("p", "muted", text);
  function bird(index) {
    const node = el("span", "bird b" + index);
    node.dataset.index = index;
    node.setAttribute("aria-hidden", "true");
    return node;
  }
  function button(id, cls, text, action, pressed) {
    const b = el("button", cls, text);
    b.id = id;
    if (pressed != null) b.setAttribute("aria-pressed", pressed);
    b.onpointerenter = (e) => {
      if (e.pointerType === "mouse" && !b.disabled) react(b, false);
    };
    b.onfocus = () => {
      if (b.matches(":focus-visible")) react(b, false);
    };
    b.onclick = () => {
      const mascot = !!b.querySelector(".bird");
      action();
      render(true);
      if (mascot || id.startsWith("stage-") || id.startsWith("item-")) {
        react((mascot && $(id)) || $("hero") || $("outcomeBird"), true);
        if (!reduced())
          main.querySelector(".stageDetail,.inspector,.conversation")?.animate(
            [
              { opacity: 0.3, transform: "translateX(14px)" },
              { opacity: 1, transform: "none" },
            ],
            { duration: 300, easing: "ease-out" },
          );
      }
    };
    return b;
  }
  function link(parent, title, url) {
    if (
      !/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/(actions\/runs\/\d+(\/job\/\d+)?|pull\/\d+(#[\w-]+)?|commit\/[a-f0-9]{40})$/.test(
        url,
      )
    )
      return;
    const a = el("a", "", title + " ↗");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    parent.append(a);
  }
  function icon(state) {
    const node = el(
      "span",
      "dot " + state,
      { succeeded: "✓", failed: "!", stopped: "–", clarification: "?" }[state] || "",
    );
    node.setAttribute("aria-label", G.STATE_LABEL[state] || "Recorded");
    return node;
  }
  function prose(parent, text) {
    for (const [index, part] of String(text).split("```").entries()) {
      if (!part.trim()) continue;
      if (index % 2) parent.append(el("pre", "snippet", part.replace(/^[a-z0-9_-]*\n/i, "")));
      else parent.append(el("p", "body", part.trim()));
    }
  }
  function readable(title, text) {
    const wrap = box("transcript", el("h4", "", title));
    const captions = {
      points: "Findings",
      paths: "Files cited",
      status: "Decision",
      root: "Thread",
      outdated: "Outdated location",
      line: "Line",
      kind: "Comment type",
      handoffs: "Earlier decisions",
      round: "Attempt",
      recipient: "Assigned to",
      sender: "From",
      base: "Starting commit",
      messages: "Discussion",
      requests: "Reviewer requests",
      author: "Reviewer",
      body: "Comment",
      path: "File",
      requirements: "Acceptance checks",
      target: "Next specialist",
      read: "Read access",
      write: "Write access",
    };
    let count = 0;
    function render(parent, value, key = "", depth = 0) {
      if (++count > 130 || depth > 7) {
        if (count === 131) parent.append(note("Preview limited. Open structured data for the remainder."));
        return;
      }
      if (key)
        parent.append(
          el("strong", "field", Object.hasOwn(captions, key) ? captions[key] : key.replaceAll(/[-_]/g, " ")),
        );
      if (Array.isArray(value)) {
        if (!value.length) parent.append(note("None"));
        else if (key === "paths" || key === "read" || key === "write")
          for (const p of value.slice(0, 16)) parent.append(el("code", "chip", p));
        else
          for (const child of value.slice(0, 24)) {
            const unit = box("entry");
            render(unit, child, "", depth + 1);
            parent.append(unit);
          }
      } else if (value && typeof value === "object") {
        for (const [name, child] of Object.entries(value).slice(0, 32)) {
          if (name === "key" || name === "last_pending") continue;
          const group = box("record");
          render(group, child, name, depth + 1);
          parent.append(group);
        }
      } else
        prose(parent, value === null ? "Unavailable" : value === true ? "Yes" : value === false ? "No" : value);
    }
    const value = G.json(text);
    if (value && typeof value === "object") {
      render(wrap, value);
      const raw = el("details", "raw");
      raw.append(el("summary", "", "Structured data"), el("pre", "", JSON.stringify(value, null, 2)));
      wrap.append(raw);
    } else if (title === "Context paths" || title === "Pending files")
      for (const path of text.split("\n")) wrap.append(el("code", "chip", path));
    else if (title === "Repository excerpts" || title === "Agent actions") wrap.append(el("pre", "", text));
    else {
      let lines = [];
      for (const line of G.segments(text)) {
        if (typeof line === "string") lines.push(line);
        else {
          prose(wrap, lines.join("\n"));
          lines = [];
          render(wrap, line, "messages");
        }
      }
      prose(wrap, lines.join("\n"));
    }
    return wrap;
  }
  function patchView(file) {
    const fold = el("details", "patch");
    fold.append(el("summary", "", file.path + " · Published diff"));
    const pre = el("pre");
    for (const line of (file.patch || "Preview unavailable").split("\n"))
      pre.append(el("span", line.startsWith("+") ? "plus" : line.startsWith("-") ? "minus" : "", line + "\n"));
    fold.append(pre);
    return fold;
  }
  function activity(events) {
    const feed = box("feed");
    for (const e of [...events].reverse()) {
      const tool = G.parseTool(e.message);
      const item = el("details", "event");
      const head = el("summary");
      const past = !model.live || e !== data.events.at(-1);
      const status = past && ["active", "retrying"].includes(e.status) ? "recorded" : e.status;
      head.append(
        el("time", "", at(e.time)),
        el(
          "span",
          "",
          tool ? tool.verb + " " + tool.target : (model.byId.get(e.stage)?.short || "") + " · " + e.message,
        ),
        icon(tool ? (tool.bad ? "failed" : "succeeded") : status),
      );
      item.append(head);
      if (e.activity) item.append(note(e.activity.actor + " · " + e.activity.state));
      if (tool) item.append(el("pre", "", tool.result));
      else if (e.details?.length) for (const d of e.details) item.append(readable(d.title, d.text));
      else item.append(note(G.STATE_LABEL[e.status]));
      feed.append(item);
    }
    if (!events.length) feed.append(note("Waiting for the first event."));
    return feed;
  }
  function execution() {
    const rail = box("rail", label("Run progress"));
    const chosen = model.byId.get(pinned) || model.current || model.stages[0];
    const stages = model.stages.filter((s) => s.zone !== "repair" || s.reached);
    for (const s of stages) {
      const b = button(
        "stage-" + s.id,
        "station " + s.state,
        "",
        () => {
          pinned = pinned === s.id ? null : s.id;
          expanded = false;
        },
        chosen === s,
      );
      b.disabled = !s.reached;
      b.append(
        icon(s.state),
        el("span", "", s.short),
        el("small", "", s.reached && s.end > s.start ? G.clock(s.end - s.start) : ""),
      );
      b.title = G.STATE_LABEL[s.state] + " · " + s.about;
      rail.append(b);
    }
    if (pinned)
      rail.append(
        button("follow", "sub", "Follow latest", () => {
          pinned = null;
          expanded = false;
        }),
      );
    const working = ["active", "retrying"].includes(chosen.state);
    const subject =
      chosen.kind === "agent"
        ? 6
        : chosen.id.startsWith("verification")
          ? 3
          : chosen.id === "publish" || chosen.state === "succeeded"
            ? 7
            : 8;
    const detail = box("stageDetail");
    details(chosen, detail);
    const hero = button(
      "hero",
      "hero " + (working ? "working" : ""),
      "",
      () => {
        pinned = chosen.id;
        expanded = !expanded;
      },
      expanded,
    );
    hero.setAttribute("aria-label", (expanded ? "Hide" : "Show") + " stage details for " + chosen.label);
    hero.disabled = !chosen.reached;
    hero.append(bird(subject));
    if (expanded) {
      detail.prepend(label("Stage details"), note(chosen.about));
      const first = detail.querySelector("details");
      if (first) first.open = true;
      detail.append(activity(chosen.events));
    }
    const middle = box(
      "center grid",
      hero,
      el("div", "eyebrow " + chosen.state, G.STATE_LABEL[chosen.state]),
      label(chosen.label),
      note(chosen.events.at(-1)?.message || chosen.about),
      detail,
    );
    const stream = box(
      "stream",
      label(pinned ? chosen.short + " activity" : "Live activity"),
      activity(pinned ? chosen.events : data.events),
    );
    main.append(rail, middle, stream);
  }
  function details(stage, box) {
    const merged = new Map();
    for (const event of stage.events)
      for (const detail of event.details || []) {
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
      if (Array.isArray(response.work)) {
        box.append(el("h3", "", "Required changes"));
        for (const item of response.work) {
          const entry = el("div", "entry");
          entry.append(el("code", "chip", String(item?.path)), el("p", "", String(item?.action)));
          entry.append(note("Verify: " + String(item?.check)));
          box.append(entry);
        }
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
        row.append(
          el("code", "", path),
          el("span", "", `${info?.operation}: ${info?.["previous lines"]} to ${info?.["proposed lines"]} lines`),
        );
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
        row.append(
          el("span", "", name),
          el("span", verdict === "passed" ? "pass" : "fail", verdict === "passed" ? "Passed" : "Failed"),
        );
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
    if (data.change && stage.id === "publish") for (const file of data.change.files) box.append(patchView(file));
    merged.delete("Agent actions");
    if (merged.size) box.append(el("h3", "", "What it was given and returned"));
    for (const [title, text] of merged) {
      const fold = el("details", "raw");
      fold.append(el("summary", "", title), readable(title, text));
      box.append(fold);
    }
  }

  function swarm() {
    const selected = role || team.active || team.log.at(-1)?.sender || "orchestrator";
    const canvas = box("canvas grid");
    const map = box("map");
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 900 600");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");
    const positions = [
      [450, 100],
      [150, 300],
      [450, 300],
      [750, 300],
      [300, 500],
      [600, 500],
    ];
    const lastDelivery = team.log.filter((m) => G.roles.includes(m.recipient)).at(-1);
    function path(d, pulse) {
      const p = document.createElementNS(ns, "path");
      p.setAttribute("d", d);
      if (pulse) p.setAttribute("class", "pulse");
      svg.append(p);
    }
    for (const [a, b] of [
      [0, 1],
      [0, 2],
      [0, 3],
      [1, 4],
      [2, 4],
      [2, 5],
      [3, 5],
    ]) {
      const [x, y] = positions[a],
        [u, v] = positions[b];
      const d = "M" + x + " " + y + " V" + (y + 100) + " H" + u + " V" + v;
      path(d, false);
    }
    for (const [x, y] of positions.slice(1)) {
      const arrow = document.createElementNS(ns, "polygon");
      arrow.setAttribute("points", `${x - 6},${y - 95} ${x + 6},${y - 95} ${x},${y - 85}`);
      arrow.setAttribute("fill", "#aaa4bf");
      svg.append(arrow);
    }
    if (team.active) {
      const origin = lastDelivery?.recipient === team.active ? lastDelivery.sender : "orchestrator";
      const [x, y] = positions[Math.max(0, G.roles.indexOf(origin))];
      const [u, v] = positions[G.roles.indexOf(team.active)];
      if (origin !== team.active) {
        const middle = y === 100 && v === 500 ? "V200 H450 V400" : "V" + (y + v) / 2;
        path(`M${x} ${y} ${middle} H${u} V${v}`, true);
      }
    }
    map.append(svg);
    G.roles.forEach((name, i) => {
      const participated = team.log.some((m) => m.sender === name || m.recipient === name);
      const active = team.active === name;
      const sent = team.log.some((m) => m.sender === name);
      const state = active ? model.current.state : sent ? "succeeded" : participated ? "stopped" : "upcoming";
      const b = button(
        "role-" + name,
        "agent r" + i + " " + state,
        "",
        () => {
          role = name;
          panel = "Handoffs";
        },
        name === selected,
      );
      b.disabled = !active && !participated;
      b.append(bird(i), box("agentName", el("strong", "", cap(name)), icon(state)));
      b.setAttribute(
        "aria-label",
        cap(name) + " · " + (active ? G.STATE_LABEL[state] : participated ? "Participated" : "Waiting"),
      );
      map.append(b);
    });
    canvas.append(
      box(
        "canvasHead",
        el("strong", "", model.current?.label || "Waiting for runner"),
        el(
          "span",
          "muted",
          team.active ? cap(team.active) + " · " + G.STATE_LABEL[model.current.state] : "No active specialist",
        ),
      ),
      map,
    );
    const aside = box(
      "inspector",
      box(
        "row",
        label(cap(selected)),
        button("resetRole", "sub", role ? "Follow latest" : "Following", () => {
          role = null;
        }),
      ),
    );
    const choices = box("choices");
    for (const tab of ["Handoffs", "Tools", "Files"]) {
      choices.append(
        button(
          "panel" + tab,
          "",
          tab,
          () => {
            panel = tab;
          },
          panel === tab,
        ),
      );
    }
    aside.append(choices);
    const log = team.log.filter((m) => [m.sender, m.recipient].includes(selected));
    const tools = team.tools.filter((t) => t.role === selected);
    const content = box("history");
    if (panel === "Handoffs")
      for (const m of [...log].reverse()) {
        content.append(
          box(
            "post",
            box("row", el("strong", "", cap(m.sender) + " → " + cap(m.recipient)), el("time", "", at(m.time))),
            ...m.points.map((p) => el("p", "", p)),
          ),
        );
      }
    if (panel === "Tools")
      for (const t of [...tools].reverse()) {
        content.append(
          box("post", el("strong", t.bad ? "failed" : "", t.verb + " " + t.target), el("pre", "", t.result)),
        );
      }
    if (panel === "Files") {
      const files = new Set(log.flatMap((m) => m.paths));
      for (const t of tools) if (t.tool.endsWith("file") && !t.bad) files.add(t.target);
      for (const f of files) content.append(el("code", "post", f));
    }
    aside.append(content.childElementCount ? content : note("No " + panel.toLowerCase() + " recorded yet."));
    if (model.current)
      aside.append(box("post", el("strong", "", model.current.label), note(model.current.events.at(-1)?.message)));
    main.append(canvas, aside);
  }

  function reviews() {
    const selected = threads.find((t) => t.id === thread) || threads[0];
    const side = box("rail", label("Feedback · " + threads.length));
    const center = box("conversation");
    const right = box("inspector", label("Round outcome"));
    const disposition = t => G.disposition(t,data.result);
    for (const t of threads) {
      const b = button(
        "item-" + t.id,
        "item",
        "",
        () => {
          thread = t.id;
        },
        selected === t,
      );
      b.append(
        box(
          "row",
          el("strong", "", G.kinds[t.kind]),
          el("small", "", disposition(t)),
        ),
        el("small", "muted", [t.author, t.path].filter(Boolean).join(" · ")),
        el("p", "", t.body || "View on GitHub"),
      );
      side.append(b);
    }
    if (!selected)
      center.append(
        bird(8),
        label(model.live ? "Reading feedback" : "No feedback details"),
        note(model.current?.events.at(-1)?.message || "Check the run on GitHub for details."),
      );
    else {
      const t = selected;
      const source = box(
        "row",
        el("code", "", t.path ? t.path + (t.line ? " · L" + t.line : "") : G.kinds[t.kind]),
      );
      link(source, "Original thread", repoURL + "/pull/" + data.review + "#" + t.id);
      center.append(
        source,
        box(
          "post",
          el("strong", "", t.author || "Reviewer"),
          el("p", "", t.body || "This run has no comment preview."),
        ),
      );
      if (data.change && t.decision === "revise") {
        for (const file of data.change.files) {
          const fold = patchView(file);
          fold.open = file.path === t.path || data.change.files.length === 1;
          center.append(fold);
        }
      }
      center.append(
        box(
          "post",
          box(
            "row",
            bird(0),
            el("strong", "", "Goose"),
            el("small", "", disposition(t)),
          ),
          el("p", "", [t.assessment,...(t.points || []),...(t.paths || [])].filter(Boolean).join(" · ")),
          el("p", "", t.reply || "No reply text observed."),
        ),
      );
    }
    const receipts = Object.entries(data.result?.effects || {});
    const replies = receipts.filter(([k, effect]) => k.length === 64 && effect.state === "confirmed" && !effect.existing).length;
    const confirmed = data.result?.effects?.commit?.state === "confirmed";
    const check = model.stages.filter((s) => s.id.startsWith("verification") && s.reached).at(-1);
    const ok = !model.live && data.result?.success && replies > 0;
    const overview = button("outcomeBird", "outcomeBird", "", () => {
      view = "stages";
    });
    overview.setAttribute("aria-label", "Open run stages");
    overview.append(bird(ok ? 7 : 8));
    right.append(overview);
    for (const [state, text] of [
      [
        threads.length ? "succeeded" : "upcoming",
        threads.length + (threads.length === 1 ? " feedback item" : " feedback items"),
      ],
      [check?.state || "skipped", check ? "Checks · " + G.STATE_LABEL[check.state] : "Checks not run"],
      [confirmed ? "succeeded" : "upcoming", confirmed ? "Commit verified" : "No verified commit reported"],
      [
        ok && !data.result?.pending && replies === threads.length ? "succeeded" : "upcoming",
        replies + (replies === 1 ? " reply posted" : " replies posted"),
      ],
    ])
      right.append(box("outcome", icon(state), el("span", "", text)));
    if (data.change) link(right, "View commit", repoURL + "/commit/" + data.change.sha);
    right.append(
      note(
        model.live
          ? model.current?.events.at(-1)?.message || "Queued"
          : "Thread resolution and merging stay with the reviewer.",
      ),
      button("track", "sub", "Inspect run stages →", () => {
        view = "stages";
      }),
    );
    if (data.previous?.length) {
      right.append(el("h3", "", "Previous rounds"));
      for (const run of data.previous) link(right, "Run #" + run, repoURL + "/actions/runs/" + run);
    }
    main.append(side, center, right);
  }

  $("breakdown").onclick = () => $("usage").showModal();
  function showUsage() {
    const u = data.usage;
    const a = data.result?.work?.accounting;
    const mismatch = data.history?.usage_mismatch;
    const totals = a && mismatch ? {
      ...a, nano_usd:a.estimated+a.reported, reported:a.reports, estimated:a.priced-a.reports
    } : u;
    const value = G.measured(totals);
    const vertex = u?.provider === "vertex-express";
    $("spend").textContent = value.cost;
    $("basis").textContent = mismatch ? "Attempt totals · partial detail" : !u ? (model.live ? "Awaiting usage" : "Unavailable") :
      !u.priced ? "Price unavailable" : (u.reported ? "CLI reported" : "Estimated") + (u.priced < u.units ? " · partial" : " · USD");
    $("tokens").textContent = value.tokens;
    $("split").textContent = u ? value.split : "Input / output";
    $("calls").textContent = totals?.units ?? "—";
    $("unit").textContent = !u || vertex ? "Observations" : "AI sessions";
    $("coverage").textContent = totals ? totals.measured + " of " + totals.units + " metered" : "Awaiting records";
    $("timing").textContent = model.live ? "In progress" : "Final duration";
    $("retries").textContent = data.retries ?? data.events.filter(e => e.retry?.state === "started").length;
    const repairs = Math.max(0,model.attempts-1);
    $("repairs").textContent = repairs + " repair" + (repairs === 1 ? "" : "s") + " · " + model.edits + " edits" + (data.net ? " · " + data.net.files + " net files" : "");
    const ledger = $("ledger");
    ledger.replaceChildren();
    $("usageNote").textContent = !u ? "No provider usage has been reported for this run." :
      u.model + " · " + u.provider + ". " + (vertex ?
        "Standard global text rates. Cached input and reasoning are included in the totals. " :
        "Session totals from the CLI. Missing pricing is shown as a dash. ") +
      "Estimates exclude Actions, credits, tax and discounts. An asterisk marks incomplete data. Retries count observed starts. A session can exceed an admission threshold. Repairs are separate.";
    if (mismatch) ledger.append(note("The attempt summary and received activity disagree. The bar uses the attempt summary. Detail includes received observations only."));
    if (!u) return;
    if (u.sessions) ledger.append(note(Object.keys(u.sessions).length + " sessions observed · " +
       u.partial + " partial · " + u.unavailable + " unavailable · " + u.malformed + " malformed · " + (u.units-u.priced) + " unpriced"));
    for (const k of ["estimated","reported"]) if (u[k]) ledger.append(note(k+" USD "+(u[k+"_nano"]/1e9).toFixed(6)));
    if (vertex && u.cached_known === u.units && u.thinking_known === u.units && u.input + u.output === u.tokens)
      ledger.append(note(u.cached.toLocaleString("en-US") + " cached input · " + u.thinking.toLocaleString("en-US") + " reasoning tokens"));
    for (const [label, groups] of [["By stage", u.stages], ["By agent step", u.roles], ["By session", u.sessions || {}]]) {
      const table = el("table");
      const row = (items, tag) => {
        const tr = el("tr");
        for (const item of items) tr.append(el(tag, "", String(item)));
        table.append(tr);
      };
      row([label,vertex ? "Calls" : "Sessions","Tokens","Model USD"],"th");
      for (const [key, stats] of Object.entries(groups)) {
        const display = groups === u.stages ? model.byId.get(key)?.label : null;
        const m = G.measured(stats);
        row([display || key.replaceAll("-", " "),stats.units,m.tokens,m.cost],"td");
      }
      ledger.append(table);
    }
  }

  function tick() {
    if (!data) return;
    const start = Date.parse(data.started) || data.events[0]?.time;
    const end = model.live ? Date.now() : Date.parse(data.ended) || data.events.at(-1)?.time;
    $("elapsed").textContent = (start && end ? G.clock(end - start) : "—");
  }

  function render(interaction = false) {
    const activeElement = document.activeElement;
    const focus = activeElement.id;
    const focusURL = activeElement.tagName === "A" ? activeElement.href : null;
    const focusedFold = activeElement.closest("details")?.firstChild.textContent;
    const railPosition = main.firstElementChild?.scrollLeft || 0;
    const positions = Array.from(main.children, (n) => n.scrollTop);
    const opened = new Map(
      Array.from(main.querySelectorAll("details"), (d) => [d.firstChild.textContent, d.open]),
    );
    const previous = main.className;
    const current = view || (data.review ? "reviews" : team.swarm ? "swarm" : "stages");
    const tabs = $("tabs");
    tabs.replaceChildren();
    for (const [id, title, enabled] of [
      ["stages", team.swarm ? "Run stages" : "Single Agent", true],
      ["swarm", "Swarm", team.swarm],
      ["reviews", "PR Reviews", !!data.review],
    ]) {
      const tab = button(
        "tab-" + id,
        "",
        title,
        () => {
          view = id;
        },
        id === current,
      );
      tab.disabled = !enabled;
      if (!enabled) tab.title = "Unavailable for this run";
      tabs.append(tab);
    }
    const status = model.outcomeTitle;
    $("status").textContent = status;
    $("status").className = model.live ? "active" : data.result?.success ? "succeeded" : "failed";
    showUsage();
    $("stats").textContent = model.attempts
      ? `Attempt ${model.attempts} of 3 · ${model.edits} ${model.edits === 1 ? "edit" : "edits"}`
      : model.edits ? model.edits + " observed edits" : "No observed edits";
    $("title").textContent = data.review ? "Review PR #" + data.review : data.task || "Goose run";
    $("title").title = data.task;
    $("repo").textContent = data.repo;
    $("meta").textContent =
      "Run #" +
      data.run +
      "   /   " +
      (team.swarm ? "Swarm" : "Single Agent") +
      "   /   " +
      (model.current?.label || status);
    const links = $("links");
    links.replaceChildren();
    link(links, "View on GitHub", data.run_url);
    if (data.review) link(links, "PR #" + data.review, repoURL + "/pull/" + data.review);
    else if (data.draft) link(links, "Open draft", data.draft);
    const notice = $("notice");
    const openDetails = new Set(Array.from(notice.querySelectorAll("details[open]"), d=>d.firstChild.textContent));
    notice.replaceChildren();
    if (data.recent_errors?.length) {
      const errors = document.createElement("details");
      errors.append(el("summary","","Recent interruptions and questions"));
      for (const text of data.recent_errors) errors.append(el("p","",text));
      notice.append(errors);
    }
    if (data.lineage) notice.append(el("span","",data.lineage));
    if (data.activity) {
      const detail = document.createElement("details");
      detail.append(el("summary","","Observed tool operations by owner"));
      for (const [owner,counts] of Object.entries(data.activity))
        detail.append(el("p","",owner + " · " + Object.entries(counts).map(([k,v])=>k+" × "+v).join(" · ")));
      notice.append(detail);
    }
    if (data.history) notice.append(el("span","", "Activity " + data.history.state +
      (data.last_event ? " · last event " + new Date(data.last_event).toLocaleTimeString() : "") +
      (data.result?.observation?.last_success ? " · last poll " + new Date(data.result.observation.last_success*1000).toLocaleTimeString() : "")));
    if (data.notice) notice.append(el("span", "", data.notice));
    if (!model.live && data.report) {
      for (const line of data.report) {
        const detail = el("span", "", line);
        const url = line.match(/https:\/\/github\.com\/[^\s]+$/)?.[0];
        if (url?.startsWith(repoURL + "/")) link(detail, "Open", url);
        notice.append(detail);
      }
    }
    for (const d of notice.querySelectorAll("details")) d.open = openDetails.has(d.firstChild.textContent);
    if (model.question) notice.append(el("span", "", model.question.events.at(-1).message));
    for (const job of data.jobs || [])
      if (job.conclusion && !["success", "skipped"].includes(job.conclusion)) link(notice, job.name, job.url);
    main.className = current;
    main.replaceChildren();
    ({ stages: execution, swarm, reviews })[current]();
    Mascots.mount();
    if (previous === current && !interaction) {
      for (const d of main.querySelectorAll("details"))
        if (opened.has(d.firstChild.textContent)) d.open = opened.get(d.firstChild.textContent);
      Array.from(main.children).forEach((n, i) => {
        n.scrollTop = positions[i] || 0;
      });
      main.firstElementChild.scrollLeft = railPosition;
      if (focusedFold)
        Array.from(main.querySelectorAll("summary"))
          .find((n) => n.textContent === focusedFold)
          ?.focus({ preventScroll: true });
    }
    if (main.firstElementChild && previous === current && interaction) {
      main.firstElementChild.scrollTop = positions[0] || 0;
      main.firstElementChild.scrollLeft = railPosition;
    }
    if (focus) $(focus)?.focus({ preventScroll: true });
    if (focusURL)
      Array.from(document.links)
        .find((a) => a.href === focusURL)
        ?.focus({ preventScroll: true });
    if (current === "stages" && !pinned && model.current && !main.firstElementChild.matches(":focus-within")) {
      const target = $("stage-" + model.current.id),
        rail = main.firstElementChild;
      if (target) rail.scrollTop = target.offsetTop - rail.offsetTop - rail.clientHeight / 2;
    }
    tick();
  }
  $("motion").onclick = () => {
    const paused = document.body.classList.toggle("paused");
    if (paused)
      document
        .getAnimations()
        .filter((a) => a.id === "gesture" || a.effect?.target?.classList.contains("spark"))
        .forEach((a) => a.cancel());
    Mascots.resume();
    $("motion").setAttribute("aria-pressed", paused);
    $("motion").textContent = paused ? "Resume motion" : "Pause motion";
  };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && data) {
      pinned = role = thread = view = null;
      expanded = false;
      render(true);
    }
  });
  async function poll() {
    try {
      const res = await fetch("events", { cache: "no-store", signal: AbortSignal.timeout(12000) });
      if (!res.ok) throw Error();
      const raw = await res.text();
      if (raw !== last) {
        data = JSON.parse(raw);
        repoURL = "https://github.com/" + data.repo;
        model = G.derive(manifest, data);
        team = G.team(manifest, data, model);
        threads = G.feedback(data.feedback || data.events);
        for (const [key,item] of Object.entries(data.result?.expected || {})) {
          if (item.kind && !threads.some(t=>t.key===key || t.id===G.anchor(item.kind,item.root)))
            threads.push({...item,key,id:G.anchor(item.kind,item.root)});
        }
        document.body.classList.remove("offline");
        render();
        last = raw;
      }
    } catch {
      last = null;
      $("notice").textContent = "Viewer disconnected. Showing the last available snapshot.";
      $("status").textContent = "Offline";
      document.body.classList.add("offline");
    }
    setTimeout(poll, 3000);
  }
  setInterval(tick, 1000);
  poll();
}

if (typeof document !== "undefined" && document.getElementById("manifest")) start();
