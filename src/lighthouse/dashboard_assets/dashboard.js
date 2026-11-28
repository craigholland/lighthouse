"use strict";

const byId = (id) => document.getElementById(id);
const selector = byId("project");
const refresh = byId("refresh");
const show = (id, value) => { byId(id).textContent = value; };
const words = (text) => text ? text.replaceAll("-", " ").replace(/^./, (x) => x.toUpperCase()) : "Unknown";
const observed = (time) => new Date(time).toLocaleString();
const views = new Map(); // Only the server's bounded, explicitly selected projects.
let generation = 0;
let visible = null;

function freshness(source, now) {
  const state = source?.state ?? "unavailable";
  const success = Date.parse(source?.success);
  if (state !== "current" || !Number.isFinite(success)) return state;
  return now - success >= 300_000 ? "stale" : state;
}

function qualify(view, previous) {
  if (!previous?.display_binding || (view?.display_binding && view.display_binding !== previous.display_binding)) return view;
  if (!view?.display_binding) {
    // No proof of the current binding: show only old evidence, never combine it with new data.
    view = { display_binding: previous.display_binding, binding_unverified: true };
  }
  const output = { ...view };
  for (const [key, fields] of [
    ["configuration", ["project"]],
    ["ledger_source", ["ledger"]],
    ["provider", ["observed_issue_count", "issue_count_is_lower_bound"]],
  ]) {
    if (view[key]?.success || !previous[key]?.success) continue;
    output[key] = { ...previous[key], observed: view[key]?.observed ?? previous[key].observed, state: "stale" };
    for (const field of fields) output[field] = previous[field];
  }
  if (!view.activation_recorded_at && previous.activation_recorded_at) {
    output.activation = previous.activation;
    output.activation_recorded_at = previous.activation_recorded_at;
    output.activation_stale = true;
  }
  return output;
}

async function get(route) {
  const result = await fetch(route, { headers: {"X-Lighthouse-Dashboard": "1"}, cache: "no-store" });
  if (!result.ok) throw new Error("Dashboard data unavailable");
  return result.json();
}

function row(label, state, detail, kind) {
  const item = document.createElement("li");
  const title = document.createElement("span");
  title.textContent = label;
  const value = document.createElement("span");
  value.textContent = state;
  if (kind) value.dataset.state = kind;
  item.append(title, value);
  if (detail) {
    const time = document.createElement("small");
    time.textContent = detail;
    item.append(time);
  }
  return item;
}

function render(view) {
  visible = view;
  const project = view?.project;
  show("repository", project?.repository ?? "Unavailable");
  if (project && /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(project.repository)
      && !project.repository.split("/").some((part) => part === "." || part === "..")) {
    const link = document.createElement("a");
    link.textContent = project.repository;
    link.href = new URL(project.repository, "https://github.com/").href;
    link.rel = "noreferrer";
    byId("repository").replaceChildren(link);
  }

  const roles = (project?.roster ?? []).map((r) => row(words(r.name), r.login ?? "#" + r.account_id));
  byId("roles").replaceChildren(...(roles.length ? roles : [row("Configuration", "Unavailable")]));
  renderFreshness();
}

function renderFreshness() {
  const view = visible;
  const project = view?.project;
  const ledger = view?.ledger;
  const now = Date.now();
  const configuration = freshness(view?.configuration, now);
  const ledgerState = freshness(view?.ledger_source, now);
  const staleNote = view?.binding_unverified ? " · Stale, current binding unverified" : " · Stale";
  show("branches", project ? "Integration: " + project.integration + " · Release: " + project.release
       + (configuration === "stale" ? staleNote : "") : "Selected local configuration could not be verified.");
  show("activation", words(view?.activation));
  show("activated-at", view?.activation_recorded_at ? "Recorded " + observed(view.activation_recorded_at)
       + (view.activation_stale || configuration === "stale" ? staleNote : "") : "No matching activation receipt.");
  show("ledger", ledger ? words(ledger.phase) + (ledgerState === "stale" ? staleNote : "") : "Unavailable");
  const hold = [];
  if (ledger?.status) hold.push(words(ledger.status));
  if (ledger?.owner_hold) hold.push(ledgerState === "stale" ? "Owner attention (last recorded)" : "Owner attention");
  if (ledger?.remote) hold.push(words(ledger.remote));
  if (ledger?.cleanup) hold.push(words(ledger.cleanup));
  if (ledger?.work?.binding_matches === false) hold.push("Historical profile binding");
  show("hold", hold.join(" · ") || (ledger ? "No hold recorded." : "Selected ledger absent or unreadable."));
  const health = [["Configuration / local", view?.configuration], ["Ledger / local", view?.ledger_source],
                  ["GitHub inventory", view?.provider]].map(([label, source]) => {
    const state = freshness(source, now);
    const detail = source?.success ? "Last successful read: " + observed(source.success)
      + (source.complete === false ? " · Partial" : "") : "No successful observation.";
    return row(label, words(state), detail, state);
  });
  byId("source-list").replaceChildren(...health);
}

async function update() {
  const selected = selector.value;
  if (!selected) return;
  const request = ++generation;
  const previous = views.get(selected);
  render(previous ?? null);
  refresh.disabled = true;
  show("message", "Reading selected local sources…");
  try {
    const view = await get("/api/projects/" + encodeURIComponent(selected));
    if (request !== generation) return;
    const display = qualify(view, previous);
    views.set(selected, display);
    render(display);
    if (display.configuration?.state === "stale" || display.ledger_source?.state === "stale" || display.activation_stale) {
      show("message", "Local view includes stale evidence.");
    } else if (!view.project || !view.ledger) {
      show("message", "Local view updated with unavailable sources.");
    } else {
      show("message", "Local view updated.");
    }
  } catch {
    if (request !== generation) return;
    const display = qualify(null, previous);
    if (display) views.set(selected, display);
    render(display);
    show("message", display ? "Refresh failed. Showing stale evidence." : "Selected project could not be read.");
  } finally {
    if (request === generation) refresh.disabled = false;
  }
}

async function start() {
  try {
    const result = await get("/api/projects");
    selector.replaceChildren(...result.projects.map((project) => {
      const option = document.createElement("option");
      option.value = project;
      option.textContent = project;
      return option;
    }));
    selector.disabled = false;
    await update();
  } catch {
    render(null);
    show("message", "Dashboard selection unavailable. Restart with a valid private settings packet.");
  }
}

selector.addEventListener("change", update);
refresh.addEventListener("click", update);
window.setInterval(renderFreshness, 1_000);
window.addEventListener("focus", renderFreshness);
document.addEventListener("visibilitychange", renderFreshness);
void start();
