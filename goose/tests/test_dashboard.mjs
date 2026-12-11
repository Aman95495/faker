import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

function node() {
  const children = [];
  return {
    children, dataset: {}, attributes: {}, disabled: true, hidden: true,
    replaceChildren() { children.length = 0; },
    append(...items) { children.push(...items); },
    setAttribute(key, value) { this.attributes[key] = value; },
    getAttribute(key) { return this.attributes[key]; },
    addEventListener(_, listener) { this.click = listener; },
    querySelector(selector) { return this[selector] ??= node(); },
  };
}
const buttons = ["context", "brainstorm", "publish"].map((stage) => {
  const button = node();
  button.dataset.stage = stage;
  button.setAttribute("aria-controls", `detail-${stage}`);
  return button;
});
const ids = new Map();
const document = {
  getElementById(id) { if (!ids.has(id)) ids.set(id, node()); return ids.get(id); },
  querySelectorAll() { return buttons; },
  createElement: node,
};
const context = { document, setTimeout() {}, fetch: () => new Promise(() => {}) };
runInNewContext(readFileSync(new URL("../dashboard/app.js", import.meta.url), "utf8"), context);
const base = { task: "Public task", status: "queued", jobs: [], events: [] };
context.render(base);
assert.ok(buttons.every((button) => button.disabled));

const event = { stage: "context", status: "retrying", message: "Retry 1", details: [{ title: "Notes", text: "<script>x</script>" }] };
context.render({ ...base, status: "in_progress", events: [event] });
assert.equal(buttons[0].dataset.state, "retrying");
assert.equal(buttons[0][".stage-status"].textContent, "Retrying");
assert.equal(buttons[0].disabled, false);
assert.ok(buttons.slice(1).every((button) => button.disabled));
const first = document.getElementById("detail-context");
assert.equal(first.hidden, true);
buttons[0].click();
assert.equal(first.hidden, false);
assert.equal(first.children.at(-1).textContent, "<script>x</script>");

context.render({ ...base, status: "in_progress", events: [{ ...event, status: "succeeded" }] });
assert.equal(buttons[0][".mark"].textContent, "✓");
assert.equal(first.hidden, false);

context.render({ ...base, status: "completed", conclusion: "failure" });
assert.equal(buttons[0].dataset.state, "failed");
assert.ok(buttons.every((button) => button.disabled));
context.render({ ...base, status: "completed", conclusion: "cancelled", events: [{ ...event, status: "active" }] });
assert.equal(buttons[0].dataset.state, "stopped");
assert.ok(buttons.slice(1).every((button) => button.disabled));
console.log("Dashboard stages, blocked future stages, details, text rendering and early failure passed.");
