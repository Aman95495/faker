"use strict";

const statuses = {
  upcoming: ["Upcoming", "·"], active: ["Running", ""], retrying: ["Retrying", ""],
  succeeded: ["Passed", "✓"], failed: ["Failed", "×"], skipped: ["Skipped", "–"],
  clarification: ["Needs clarification", "?"], stopped: ["Stopped", "■"],
};
const $ = (id) => document.getElementById(id);
const stages = Array.from(document.querySelectorAll("button[data-stage]"));
const linkPattern = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/(?:actions\/runs\/\d+(?:\/job\/\d+)?|pull\/\d+)$/;
let last = "";

function link(parent, title, url) {
  if (typeof url !== "string" || !linkPattern.test(url)) return;
  const a = document.createElement("a");
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.textContent = title;
  parent.append(a);
}

for (const button of stages) {
  button.dataset.state = "upcoming";
  button.addEventListener("click", () => {
    const details = $(button.getAttribute("aria-controls"));
    const open = details.hidden;
    for (const node of stages) {
      $(node.getAttribute("aria-controls")).hidden = true;
      node.setAttribute("aria-expanded", "false");
    }
    details.hidden = !open;
    $("inspector-empty").hidden = open;
    button.setAttribute("aria-expanded", String(!details.hidden));
  });
}

function render(data) {
  $("task").textContent = data.task;
  const status = data.conclusion || data.status;
  $("run-status").textContent = String(status).replaceAll("_", " ");
  $("notice").textContent = data.notice;
  $("links").replaceChildren();
  link($("links"), "GitHub run", data.run_url);
  link($("links"), "Draft PR", data.draft);
  $("jobs").replaceChildren();
  for (const job of data.jobs) link($("jobs"), `${job.name} · ${job.conclusion || job.status}`, job.url);
  const terminal = data.status === "completed";
  for (const button of stages) {
    const events = data.events.filter((event) => event.stage === button.dataset.stage);
    const recent = events.at(-1);
    const noEventsFailure = terminal && !data.events.length && data.conclusion !== "success"
      && button.dataset.stage === "context";
    let state = recent?.status || (noEventsFailure ? "failed" : terminal ? "skipped" : "upcoming");
    if (terminal && ["active", "retrying"].includes(state)) state = "stopped";
    const [label, mark] = statuses[state] || statuses.upcoming;
    button.dataset.state = state;
    button.querySelector(".stage-status").textContent = label;
    button.querySelector(".mark").textContent = mark;
    const panel = $(button.getAttribute("aria-controls"));
    button.disabled = events.length === 0;
    const fingerprint = JSON.stringify(events);
    if (panel.dataset.fingerprint === fingerprint) continue;
    panel.dataset.fingerprint = fingerprint;
    const oldScroll = panel.scrollTop;
    panel.replaceChildren();
    const summary = document.createElement("h3");
    summary.textContent = "Summary";
    panel.append(summary);
    const verdict = document.createElement("p");
    verdict.textContent = label;
    panel.append(verdict);
    const history = document.createElement("p");
    history.className = "muted";
    history.textContent = events.map((event) => [event.time ? new Date(event.time).toLocaleTimeString() : "", event.message].filter(Boolean).join(" · ")).join(" · ") || "This stage did not provide details.";
    const attempts = document.createElement("h3");
    attempts.textContent = "Attempts and errors";
    panel.append(attempts, history);
    const details = new Map(events.flatMap((event) => event.details.map((detail) => [detail.title, detail.text])));
    for (const [title, body] of details) {
      const heading = document.createElement("h3");
      const section = /response|summary/i.test(title) ? "Response" : /instructions/i.test(title) ? "Request" : "Context";
      heading.textContent = section + " · " + title;
      const pre = document.createElement("pre");
      pre.textContent = body;
      panel.append(heading, pre);
    }
    if (!details.size && events.length) {
      const unavailable = document.createElement("p");
      unavailable.className = "muted";
      unavailable.textContent = "No redacted request or validated response details are available.";
      panel.append(unavailable);
    }
    panel.scrollTop = oldScroll;
  }
}

async function poll() {
  try {
    const response = await fetch("events", { cache: "no-store" });
    if (!response.ok) throw new Error("Progress unavailable");
    const text = await response.text();
    if (text !== last) {
      render(JSON.parse(text));
      last = text;
    }
  } catch {
    $("notice").textContent = "The local viewer is not responding. Existing progress is still shown.";
  }
  setTimeout(poll, 3000);
}
poll();
