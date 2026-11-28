"use strict";

const byId = (id) => document.getElementById(id);
const selector = byId("project");
const refresh = byId("refresh");
const show = (id, value) => { byId(id).textContent = value; };
const words = (text) => text ? text.replaceAll("-", " ").replace(/^./, (x) => x.toUpperCase()) : "Unknown";
const observed = (time) => new Date(time).toLocaleString();
let generation = 0;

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
  const project = view?.project;
  const ledger = view?.ledger;
  show("repository", project?.repository ?? "Unavailable");
  if (project && /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(project.repository)
      && !project.repository.split("/").some((part) => part === "." || part === "..")) {
    const link = document.createElement("a");
    link.textContent = project.repository;
    link.href = new URL(project.repository, "https://github.com/").href;
    link.rel = "noreferrer";
    byId("repository").replaceChildren(link);
  }
  show("branches", project ? "Integration: " + project.integration + " · Release: " + project.release
       : "Selected local configuration could not be verified.");
  show("activation", words(view?.activation));
  show("activated-at", view?.activation_recorded_at ? "Recorded " + observed(view.activation_recorded_at)
       : "No matching activation receipt.");
  show("ledger", ledger ? words(ledger.phase) : "Unavailable");
  const hold = [];
  if (ledger?.status) hold.push(words(ledger.status));
  if (ledger?.owner_hold) hold.push("Owner attention");
  if (ledger?.remote) hold.push(words(ledger.remote));
  if (ledger?.cleanup) hold.push(words(ledger.cleanup));
  if (ledger?.work?.binding_matches === false) hold.push("Historical profile binding");
  show("hold", hold.join(" · ") || (ledger ? "No hold recorded." : "Selected ledger absent or unreadable."));
  const roles = (project?.roster ?? []).map((r) => row(words(r.name), r.login ?? "#" + r.account_id));
  byId("roles").replaceChildren(...(roles.length ? roles : [row("Configuration", "Unavailable")]));
  const health = [["Configuration / local", view?.configuration], ["Ledger / local", view?.ledger_source],
                  ["GitHub inventory", view?.provider]].map(([label, source]) => {
    const state = source?.state ?? "unavailable";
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
  render(null);
  refresh.disabled = true;
  show("message", "Reading selected local sources…");
  try {
    const view = await get("/api/projects/" + encodeURIComponent(selected));
    if (request !== generation) return;
    render(view);
    if (!view.project || !view.ledger) show("message", "Local view updated with unavailable sources.");
    else show("message", "Local view updated.");
  } catch {
    if (request !== generation) return;
    render(null);
    show("message", "Selected project could not be read. Try Refresh local data.");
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
void start();
