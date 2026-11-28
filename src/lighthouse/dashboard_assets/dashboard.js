"use strict";

const byId = (id) => document.getElementById(id);
const selector = byId("project");
const refresh = byId("refresh");
const remoteRefresh = byId("github-refresh");
const remoteResource = byId("github-resource");
const remoteInspect = byId("github-inspect");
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

function qualify(view, previous, remote = false) {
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
  if (previous.github) {
    if (remote || output.binding_unverified) {
      const github = { ...view.github };
      for (const field of ["issues", "pulls", "merged", "currency"]) {
        if (!github[field] && previous.github[field]) github[field] = { ...previous.github[field], stale: true };
      }
      output.github = github;
    } else {
      output.github = previous.github;
    }
  }
  if (previous.inspection) output.inspection = remote || output.binding_unverified
    ? { ...previous.inspection, stale: true } : previous.inspection;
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
  renderGitHub(view);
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
                  ["GitHub inventory", inventoryHealth(view?.github)]].map(([label, source]) => {
    const state = freshness(source, now);
    const detail = source?.success ? "Last successful read: " + observed(source.success)
      + (source.complete === false ? " · Partial" : "") : "No successful observation.";
    return row(label, words(state), detail, state);
  });
  byId("source-list").replaceChildren(...health);
  renderGitHubFreshness(view?.github);
}

const collections = [
  ["issues", "Open issues"], ["pulls", "Open pull requests"], ["merged", "Recently observed merges"],
];

function snapshotHealth(snapshot) {
  return snapshot ? { state: snapshot.stale ? "stale" : "current", success: snapshot.observed } : null;
}

function inventoryHealth(github) {
  const sources = collections.map(([key]) => snapshotHealth(github?.[key])).filter(Boolean);
  if (!sources.length) return null;
  const oldest = sources.reduce((left, right) => Date.parse(left.success) <= Date.parse(right.success) ? left : right);
  return { ...oldest, state: sources.some((item) => item.state === "stale") ? "stale" : "current",
    complete: sources.length === collections.length && collections.every(([key]) => github[key].complete) };
}

function renderGitHubFreshness(github) {
  byId("github-metrics").replaceChildren(...collections.map(([key, label]) => {
    const source = github?.[key];
    if (!source) return row(label, "Unavailable", "No successful observation.", "unavailable");
    const state = freshness(snapshotHealth(source), Date.now());
    const count = String(source.resources.length);
    const total = key === "merged" ? count + " in sample" : source.complete ? count : "At least " + count;
    const scope = key === "merged" ? "One recent closed-PR page; not a total"
      : source.complete ? "Complete open collection" : "Bounded partial collection";
    return row(label, total + (state === "stale" ? " · Stale" : ""), scope + " · " + observed(source.observed), state);
  }));
  const currency = github?.currency;
  const stale = freshness(snapshotHealth(currency), Date.now()) === "stale";
  show("github-currency", currency ? "Integration definition: " + words(currency.state) + " · "
    + currency.revision.slice(0, 12) + (stale ? " · Stale" : "") : "Integration definition currency: unknown.");
  const detail = visible?.inspection;
  if (detail) show("github-inspection-age", freshness(snapshotHealth(detail), Date.now()) === "stale"
    ? "Stale · " + observed(detail.observed) : "Observed " + observed(detail.observed));
}

function renderGitHub(view) {
  const selected = remoteResource.value;
  const items = new Map();
  for (const [key] of collections) {
    for (const item of view?.github?.[key]?.resources ?? []) {
      const kind = key === "issues" ? "issues" : "pulls";
      items.set(kind + "/" + item.number, (kind === "issues" ? "Issue #" : "PR #") + item.number + " · " + item.title);
    }
  }
  const choices = Array.from(items, ([value, title]) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = title;
    return option;
  });
  if (!choices.length) {
    const unavailable = document.createElement("option");
    unavailable.textContent = "Nothing to inspect yet";
    choices.push(unavailable);
  }
  remoteResource.replaceChildren(...choices);
  if (items.has(selected)) remoteResource.value = selected;
  remoteResource.disabled = !items.size;
  remoteInspect.disabled = !items.size;
  remoteRefresh.disabled = !view?.project;
  const detail = byId("github-inspection");
  detail.replaceChildren();
  if (view?.inspection) {
    const data = view.inspection;
    const heading = document.createElement("p");
    const link = document.createElement("a");
    link.href = data.resource.url;
    link.rel = "noreferrer";
    link.textContent = "#" + data.resource.number + " " + data.resource.title;
    heading.append(link);
    const story = document.createElement("p");
    story.textContent = words(data.association) + " · " + words(data.review_state);
    const age = document.createElement("p");
    age.id = "github-inspection-age";
    age.className = "detail";
    detail.append(heading, story, age);
    const reviews = document.createElement("ul");
    reviews.className = "data-list";
    for (const review of data.reviews ?? []) {
      const entry = document.createElement("li");
      const ref = document.createElement("a");
      ref.href = review.url;
      ref.rel = "noreferrer";
      ref.textContent = (review.login ?? "#" + review.actor) + " · " + words(review.verdict.toLowerCase());
      entry.append(ref, document.createTextNode(review.current ? "Effective current head" : "Historical / not effective"));
      reviews.append(entry);
    }
    detail.append(reviews);
  }
}

async function update(remote = false) {
  const selected = selector.value;
  if (!selected) return;
  const request = ++generation;
  const previous = views.get(selected);
  render(previous ?? null);
  refresh.disabled = true;
  remoteRefresh.disabled = true;
  remoteInspect.disabled = true;
  if (remote) show("github-message", "Reading selected repository…");
  else show("github-message", "GitHub is read only when explicitly requested.");
  show("message", "Reading selected local sources…");
  try {
    const view = await get("/api/projects/" + encodeURIComponent(selected) + (remote ? "/github" : ""));
    if (request !== generation) return;
    const display = qualify(view, previous, remote);
    views.set(selected, display);
    render(display);
    if (remote) show("github-message", view.github?.error ? "GitHub read incomplete or unavailable."
      : "Selected repository observed. Inspect a listed Issue or PR.");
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
    if (remote) show("github-message", "GitHub refresh failed. Prior evidence is stale.");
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

async function inspect() {
  const selected = selector.value;
  const target = remoteResource.value;
  const previous = views.get(selected);
  if (!previous?.display_binding || !/^(issues|pulls)\/[1-9][0-9]*$/.test(target)) return;
  const request = ++generation;
  remoteInspect.disabled = true;
  show("github-message", "Reading selected GitHub resource…");
  try {
    const result = await get("/api/projects/" + encodeURIComponent(selected) + "/github/" + target);
    if (request !== generation) return;
    if (result.display_binding !== previous.display_binding) {
      const display = result.display_binding ? result : qualify(null, previous);
      views.set(selected, display);
      render(display);
      show("github-message", "Selected binding changed. Refresh local and GitHub data.");
      return;
    }
    if (!result.inspection) throw new Error("Selected resource unavailable");
    const display = { ...qualify(result, previous), inspection: result.inspection };
    views.set(selected, display);
    render(display);
    show("github-message", "Selected resource observed.");
  } catch {
    if (request !== generation) return;
    const same = previous.inspection && previous.inspection.resource.number === Number(target.split("/")[1])
      && previous.inspection.resource.url.includes(target.startsWith("issues") ? "/issues/" : "/pull/");
    const display = { ...previous, inspection: same ? { ...previous.inspection, stale: true } : null };
    views.set(selected, display);
    render(display);
    show("github-message", "Selected resource unavailable.");
  } finally {
    if (request === generation) remoteInspect.disabled = remoteResource.disabled;
  }
}

selector.addEventListener("change", () => update());
refresh.addEventListener("click", () => update());
remoteRefresh.addEventListener("click", () => update(true));
remoteInspect.addEventListener("click", inspect);
window.setInterval(renderFreshness, 1_000);
window.addEventListener("focus", renderFreshness);
document.addEventListener("visibilitychange", renderFreshness);
void start();
