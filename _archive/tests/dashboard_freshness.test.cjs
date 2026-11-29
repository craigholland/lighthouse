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
      addEventListener(name, callback) { this[name === "close" ? "_closed" : name] = callback; },
      close() { this.open = false; this._closed?.(); },
      focus() { events.focused = this; },
      showModal() { this.open = true; },
    };
  }
  function get(id) {
    if (!inputs.has(id)) inputs.set(id, element());
    return inputs.get(id);
  }
  const document = {
    getElementById: get, createElement: element, createTextNode: (text) => ({ textContent: text }),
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
    remote(value) { queue.push(value); return get("github-refresh").click(); },
    inspect(value) { queue.push(value); return get("github-inspect").click(); },
    clickCard() { get("board-unclassified").children[1].children[0].click(); },
    clickBoardInspect(value) { queue.push(value); get("board-inspect").click(); return new Promise(setImmediate); },
    changeBinding(key, value) { get("project").value = key; queue.push(value); return get("project").change(); },
    dialogOpen() { return get("board-detail").open; },
    modalContents() {
      const text = (el) => el.textContent + el.children.map(text).join(" ");
      return text(get("board-detail-data"));
    },
    unclassifiedText(index) { return get("board-unclassified").children[1].children[index].children[2].textContent; },
    closeBoard() { get("board-close").click(); },
    focusedCard() { return events.focused?.dataset.card; },
    metric(index) { return get("github-metrics").children[index].children[1].textContent; },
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


test("GitHub never loads automatically; explicit reads retain scoped partial or stale evidence", async () => {
  const page = browser(response("alpha", "first"));
  await page.ready();
  assert.deepEqual(page.urls, ["/api/projects", "/api/projects/alpha"]);
  assert.equal(page.metric(0), "Unavailable");
  const issue = { number: 7, title: "<em>literal</em>", url: "https://github.com/example/alpha/issues/7" };
  const inventory = {
    issues: { observed: good.observed, complete: false, resources: [issue] },
    pulls: { observed: good.observed, complete: true, resources: [] },
  };
  await page.remote(response("alpha", "first", { github: inventory }));
  assert.equal(page.urls.at(-1), "/api/projects/alpha/github");
  assert.equal(page.metric(0), "At least 1");
  assert.equal(page.metric(1), "0");
  await page.inspect(response("alpha", "first", { inspection: {
    resource: issue, observed: good.observed, association: "provider-only", review_state: "not-applicable", reviews: [],
  } }));
  assert.equal(page.urls.at(-1), "/api/projects/alpha/github/issues/7");
  await page.refresh(response("alpha", "first"));
  assert.equal(page.urls.at(-1), "/api/projects/alpha");
  assert.equal(page.metric(0), "At least 1");
  await page.remote(response("alpha", "first", { github: {error: "inventory-incomplete"} }));
  assert.equal(page.metric(0), "At least 1 · Stale");
  assert.equal(page.metric(1), "0 · Stale");
  await page.select("beta", response("beta", "second"));
  assert.equal(page.urls.at(-1), "/api/projects/beta");
  assert.equal(page.metric(0), "Unavailable");
});


test("typed board opens and closes a card, preserves changed-head warnings, and explicit inspect is scoped", async () => {
  const card = {
    key: "pull-8", category: "unclassified", kind: "pull", number: 8, title: "<em>fixture text</em>",
    reason: "unlinked-pull-request", association: "unlinked", review_state: "review-metadata-unobserved",
    reviews: [], head: "a".repeat(40), observed: good.observed, inspection: "pulls/8",
  };
  const first = response("alpha", "first", { console: { metrics: [], cards: [card] } });
  const page = browser(first);
  await page.ready();
  page.clickCard();
  assert.equal(page.dialogOpen(), true);
  assert.match(page.text("board-detail-title"), /PR #8 .*<em>fixture text<\/em>/);
  assert.equal(page.urls.length, 2); // Opening a card is local only.
  page.closeBoard();
  assert.equal(page.dialogOpen(), false);
  assert.equal(page.focusedCard(), "pull-8");
  page.clickCard();
  const revised = { ...card, head: "b".repeat(40) };
  await page.clickBoardInspect(response("alpha", "first", {
    console: { metrics: [], cards: [revised] },
    inspection: { resource: { number: 8, title: "fixture", url: "https://github.com/example/alpha/pull/8" },
      observed: good.observed, association: "unlinked", reviews: [], review_state: "unknown" },
  }));
  assert.equal(page.urls.at(-1), "/api/projects/alpha/github/pulls/8");
  assert.match(page.text("board-detail-note"), /Head changed/);
  await page.changeBinding("alpha", response("alpha", "second", { console: { metrics: [], cards: [card] } }));
  assert.match(page.text("board-detail-note"), /no longer observed/);
});


test("rejected modal reinspection immediately ages only its saved evidence and explains the failure", async () => {
  const first = {
    key: "pull-8", category: "unclassified", kind: "pull", number: 8, title: "Observed fixture",
    reason: "approval-without-verified-merge-readiness", association: "unlinked",
    review_state: "approved-without-verified-merge-readiness", head: "a".repeat(40),
    inspection: "pulls/8", observed: good.observed, review_observed: good.observed,
    reviews: [{ number: 8, actor: 102, verdict: "APPROVED", current: true, url: "https://github.com/example/alpha/pull/8" }],
  };
  const other = { ...first, number: 9, key: "pull-9", inspection: "pulls/9", title: "Unrelated fresh fixture" };
  const model = response("alpha", "first", { console: { metrics: [], cards: [first, other] } });
  const page = browser(model);
  await page.ready();
  page.clickCard();
  assert.match(page.modalContents(), /Effective at observation/);
  await page.clickBoardInspect(new Error("synthetic transport failure"));
  assert.equal(page.dialogOpen(), true);
  assert.match(page.text("board-detail-note"), /Inspection failed.*Stale/);
  assert.match(page.modalContents(), /Historical \/ not effective/);
  assert.doesNotMatch(page.modalContents(), /Effective at observation/);
  assert.doesNotMatch(page.unclassifiedText(1), /Stale/);
  await page.refresh(model);
  assert.match(page.text("board-detail-note"), /Inspection failed.*Stale/);
  await page.clickBoardInspect({ ...model, inspection: {
    resource: { number: 8, title: "Observed fixture", url: "https://github.com/example/alpha/pull/8" },
    observed: good.observed, association: "unlinked", review_state: "unknown", reviews: [],
  } });
  assert.doesNotMatch(page.text("board-detail-note"), /Inspection failed|Stale/);
  assert.match(page.modalContents(), /Effective at observation/);
});
