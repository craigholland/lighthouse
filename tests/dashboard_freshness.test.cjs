// Run the shipped browser script with inert DOM, exact clock, and typed HTTP fixtures.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const script = readFileSync(join(__dirname, "../src/lighthouse/dashboard_assets/dashboard.js"), "utf8");
const base = Date.parse("2026-11-28T12:00:00Z");
const good = { state: "current", observed: new Date(base).toISOString(), success: new Date(base).toISOString(), complete: true };
const unavailable = { state: "unavailable", observed: good.observed, success: null, complete: null };

function response(name, binding, overrides = {}) {
  return {
    project: { repository: "example/" + name, integration: "development", release: "main", roster: [] },
    ledger: { phase: "hold", status: "execution-unknown", owner_hold: true },
    activation: "unknown", configuration: good, ledger_source: good, provider: unavailable,
    display_binding: binding, ...overrides,
  };
}

function browser(initial) {
  const inputs = new Map();
  const events = {};
  const queue = [ { projects: ["alpha", "beta"] }, initial ];
  const urls = [];
  let tick = base;
  class Clock extends Date { static now() { return tick; } }
  function element() {
    return {
      textContent: "", children: [], dataset: {},
      append(...children) { this.children.push(...children); },
      replaceChildren(...children) {
        this.children = children;
        if (children[0]?.value) this.value = children[0].value;
      },
      addEventListener(name, callback) { this[name] = callback; },
    };
  }
  function get(id) {
    if (!inputs.has(id)) inputs.set(id, element());
    return inputs.get(id);
  }
  const document = {
    getElementById: get, createElement: element,
    addEventListener(name, fn) { events[name] = fn; },
  };
  const window = {
    setInterval(fn) { events.timer = fn; },
    addEventListener(name, fn) { events[name] = fn; },
  };
  vm.runInNewContext(script, {
    document, window, URL, Date: Clock,
    fetch(url, options) {
      assert.equal(options.headers["X-Lighthouse-Dashboard"], "1");
      urls.push(url);
      assert(queue.length, "unexpected background request");
      const item = queue.shift();
      return item instanceof Error ? Promise.reject(item) : Promise.resolve({ ok: true, json: async () => item });
    },
  });
  return {
    ready: () => new Promise(setImmediate),
    refresh(value) { queue.push(value); return get("refresh").click(); },
    select(key, value) { get("project").value = key; queue.push(value); return get("project").change(); },
    advance(ms, event) { tick = base + ms; events[event](); },
    state(index) { return get("source-list").children[index].children[1].textContent; },
    detail(index) { return get("source-list").children[index].children[2].textContent; },
    text(id) { return get(id).textContent; },
    urls,
  };
}

test("individual source failure and whole request failure retain only same-binding last success", async () => {
  const page = browser(response("alpha", "first"));
  await page.ready();
  assert.equal(page.state(1), "Current");
  assert.match(page.text("hold"), /Owner attention/);
  const last = page.detail(1);
  await page.refresh(response("alpha", "first", { ledger: null, ledger_source: unavailable }));
  assert.equal(page.state(0), "Current");
  assert.equal(page.state(1), "Stale");
  assert.equal(page.detail(1), last);
  assert.match(page.text("hold"), /Owner attention \(last recorded\)/);
  await page.refresh(new Error("private-transport-fixture"));
  assert.equal(page.state(0), "Stale");
  assert.equal(page.state(1), "Stale");
  assert.equal(page.state(2), "Unavailable");
  assert.match(page.text("ledger"), /current binding unverified/);
  await page.select("beta", response("beta", "beta-binding", { ledger: null, ledger_source: unavailable }));
  assert.equal(page.state(1), "Unavailable");
  assert.doesNotMatch(page.text("hold"), /Owner attention/);
  await page.select("alpha", response("alpha", "first", { ledger: null, ledger_source: unavailable }));
  assert.match(page.text("hold"), /Owner attention \(last recorded\)/);
  await page.refresh(response("alpha", "second", { ledger: null, ledger_source: unavailable }));
  assert.equal(page.state(1), "Unavailable");
  assert.doesNotMatch(page.text("hold"), /Owner attention/);
});

test("clock-only five-minute aging and tab resume do not poll", async () => {
  const page = browser(response("alpha", "first"));
  await page.ready();
  page.advance(299_999, "timer");
  assert.equal(page.state(0), "Current");
  assert.equal(page.state(1), "Current");
  page.advance(300_000, "timer");
  assert.equal(page.state(0), "Stale");
  assert.equal(page.state(1), "Stale");
  assert.match(page.text("hold"), /Owner attention \(last recorded\)/);
  assert.equal(page.state(2), "Unavailable");
  assert.equal(page.urls.length, 2);
  const suspended = browser(response("alpha", "first"));
  await suspended.ready();
  suspended.advance(350_000, "visibilitychange");
  assert.equal(suspended.state(1), "Stale");
  assert.equal(suspended.urls.length, 2);
});

test("no prior success remains unavailable after failure", async () => {
  const page = browser({ display_binding: null, configuration: unavailable, ledger_source: unavailable });
  await page.ready();
  await page.refresh(new Error("fixture failure"));
  assert.equal(page.state(0), "Unavailable");
  assert.equal(page.state(1), "Unavailable");
  assert.doesNotMatch(page.text("message"), /stale/i);
});
