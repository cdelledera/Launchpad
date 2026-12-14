import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const root = fileURLToPath(new URL("../", import.meta.url));
const events = new Map(),
  nodes = new Map(),
  storage = new Map(),
  pending = [];
let apiCookie = "",
  child,
  ui;
function node(key) {
  if (!nodes.has(key)) {
    const listeners = {},
      attrs = new Map();
    nodes.set(key, {
      dataset: {},
      innerHTML: "",
      textContent: "",
      open: false,
      disabled: false,
      elements: {},
      listeners,
      classList: {
        add() {},
        remove() {},
        toggle() {
          return true;
        },
      },
      setAttribute: (k, v) => attrs.set(k, v),
      getAttribute: (k) => attrs.get(k),
      removeAttribute: (k) => attrs.delete(k),
      addEventListener(k, fn) {
        listeners[k] = fn;
      },
      scrollIntoView() {},
      insertAdjacentHTML() {},
      showModal() {
        this.open = true;
      },
      close() {
        this.open = false;
      },
      replaceChildren() {
        this.innerHTML = "";
        this.textContent = "";
      },
      querySelector(s) {
        const m = s.match(/^\[name="(.+)"\]$/);
        return m ? this.elements[m[1]] || null : node(key + s);
      },
      reportValidity() {
        return true;
      },
    });
  }
  return nodes.get(key);
}
function formNode(selector, values) {
  const root = node(selector);
  root.elements = Object.fromEntries(
    Object.entries(values).map(([k, v]) => [k, { name: k, value: String(v) }]),
  );
  root.id = selector.slice(1);
  return root;
}
const mockDocument = {
  querySelector: node,
  querySelectorAll: () => [],
  documentElement: { dataset: { theme: "light" } },
  body: { classList: { remove() {}, toggle() {} } },
  addEventListener(event, fn) {
    events.set(event, [...(events.get(event) || []), fn]);
  },
};
async function click(action, id = "") {
  const btn = { disabled: false, dataset: { act: action, id } },
    e = {
      target: { closest: (s) => (s === "[data-act]" ? btn : null) },
      preventDefault() {},
    };
  for (const cb of events.get("click") || []) await cb(e);
  assert.equal(btn.disabled, false);
}
before(async () => {
  globalThis.document = mockDocument;
  globalThis.location = { hash: "#scraper" };
  globalThis.window = {
    showPage: (id) => {
      window.current = id;
    },
    addEventListener() {},
    scrollTo() {},
    confirm: () => true,
  };
  globalThis.localStorage = {
    getItem: (k) => storage.get(k),
    setItem: (k, v) => storage.set(k, v),
  };
  globalThis.FormData = class {
    constructor(f) {
      this.f = f;
    }
    *[Symbol.iterator]() {
      for (const [k, v] of Object.entries(this.f.elements)) yield [k, v.value];
    }
  };
  child = spawn(process.env.PYTHON || "python3", ["tests/ui_bridge.py"], {
    cwd: root,
    stdio: ["pipe", "pipe", "inherit"],
  });
  createInterface({ input: child.stdout }).on("line", (line) => {
    const req = pending.shift();
    if (req) req(JSON.parse(line));
  });
  globalThis.fetch = (path, options = {}) =>
    new Promise((resolve) => {
      pending.push((r) => {
        if (r.headers["Set-Cookie"])
          apiCookie = r.headers["Set-Cookie"].split(";")[0];
        resolve({
          ok: r.status < 400,
          status: r.status,
          json: async () => r.data,
        });
      });
      child.stdin.write(
        JSON.stringify({
          path,
          method: options.method || "GET",
          headers: options.headers || {},
          body: options.body || "",
          cookie: apiCookie,
        }) + "\n",
      );
    });
  ui = await import("../web/ui.js");
  await import("../web/app.js");
});
after(async () => {
  if (child) {
    const ended = once(child, "exit");
    child.stdin.end();
    await ended;
  }
});

test("feature routes and theme work through the delegated click handler", async () => {
  for (const p of [
    "home",
    "scraper",
    "groups",
    "history",
    "organizer",
    "analytics",
    "editor",
    "settings",
  ]) {
    location.hash = "#" + p;
    await ui.render();
    assert.equal(window.current, p);
    assert.match(node("#" + p).innerHTML, /<h1>/);
    assert.doesNotMatch(node("#" + p).innerHTML, /Unable to load this view/);
  }
  await click("theme", "dark");
  assert.equal(document.documentElement.dataset.theme, "dark");
  assert.equal(storage.get("launchpad-theme"), "dark");
  await click("theme", "light");
  assert.equal(storage.get("launchpad-theme"), "light");
});

test("research submit, reference planning and partial draft saving reach the actual API", async () => {
  location.hash = "#scraper";
  await ui.render();
  const f = formNode("#scrape-form", {
    platform: "Instagram",
    handles: "demo.creator",
    days: "30",
    limit: 4,
    start: "",
    end: "",
    name: "UI flow",
    budget: 1,
  });
  const ev = { target: f, preventDefault() {} };
  for (const listener of events.get("submit")) await listener(ev);
  const jobs = (await ui.api("jobs")).jobs;
  assert.equal(jobs[0].status, "Complete");
  assert.equal(jobs[0].saved, 4);
  const posts = (await ui.api("jobs/" + jobs[0].id + "/results")).posts;
  await click("plan-post", posts[0].snapshot_id);
  assert.equal(location.hash, "organizer");
  location.hash = "#organizer";
  formNode("#idea-form", { platform: "Instagram" });
  await ui.render();
  assert.match(node("#dialog-content").innerHTML, /Original saved score/);
  const saved = (await ui.api("ideas")).ideas[0];
  assert.equal(saved.source_id, posts[0].id);
  assert.equal(saved.breakdown.score, posts[0].breakdown.score);
  await ui.closeDialog();
  assert.ok(node("#organizer").innerHTML.includes('href="' + saved.reference.url + '"'));
  await ui.api("ideas/" + saved.id, "PUT", {
    updated: saved.updated,
    reference: { url: "https://vimeo.com/12345" },
  });
  await ui.render();
  assert.match(
    node("#organizer").innerHTML,
    /href="https:\/\/vimeo\.com\/12345"/,
  );
  await click("new-idea", "Original");
  formNode("#idea-form", {
    status: "Not Started",
    caption: "Caption",
    overall: "Test the opening",
  });
  await click("save-idea");
  const all = (await ui.api("ideas")).ideas;
  assert.equal(
    all.find((i) => i.caption === "Caption").overall,
    "Test the opening",
  );
});

test("collections use the live provider and reject retired sample requests", async () => {
  location.hash = "#scraper";
  await ui.render();
  assert.doesNotMatch(node("#scraper").innerHTML, /Try sample scrape|Demo fixtures|Data source/);
  assert.equal(ui.S.actions.has("sample-scrape"), false);
  const before = (await ui.api("jobs")).jobs.length;
  const settings = { platform: "Instagram", handles: ["example"], mode: "demo" };
  await assert.rejects(ui.api("credits/quote", "POST", settings), /Only live/);
  await assert.rejects(ui.api("jobs", "POST", settings), /Only live/);
  assert.equal((await ui.api("jobs")).jobs.length, before);
  await click("add-account");
  assert.doesNotMatch(node("#dialog-content").innerHTML, /Try a demo profile/);
  assert.match(node("#dialog-content").innerHTML, /Enter manually/);
  await ui.closeDialog();
});

test("calculator keeps a real zero distinct from disabled and hidden inputs", async () => {
  await click("calculator");
  formNode("#score-form", {
    platform: "Instagram",
    m_views: 1000,
    s_views: "auto",
    m_followers: 1000,
    s_followers: "auto",
    m_age_hours: 24,
    s_age_hours: "auto",
    m_likes: 0,
    s_likes: "hidden",
    m_comments: 0,
    s_comments: "disabled",
    m_shares: 0,
    s_shares: "auto",
  });
  await click("calculate");
  const html = node("#score-out").innerHTML;
  assert.match(html, /50 \/ 100/);
  assert.match(html, /hidden/);
  assert.match(html, /disabled/);
  assert.match(html, /5×shares/);
  assert.doesNotMatch(html, /2×comments/);
  await ui.closeDialog();
});

test("testing shows an unlimited balance and quotes live runs", async () => {
  location.hash = "#scraper";
  await ui.render();
  const html = node("#scraper").innerHTML;
  assert.doesNotMatch(html, /Live payment source/);
  const q = await ui.api("credits/quote", "POST", {
    mode: "live",
    platform: "Instagram",
    handles: ["example"],
  });
  assert.equal(q.source, "testing");
  assert.equal(q.max_credits, 0);
  assert.equal(q.ready, true);
  assert.doesNotMatch(q.reason, /balance|credits/i);
  location.hash = "#settings";
  await ui.render();
  const content = node("#settings").innerHTML;
  assert.match(content, /Unlimited credits/);
  assert.doesNotMatch(
    content,
    /Shared trial pool|credit grants|Apify token|Save primary key|Add backup key/,
  );
  await assert.rejects(
    ui.api("keys", "POST", { key: "fixture_visitor_key" }),
    /server operator/,
  );
});

test("original and reference drafts open with only their core inputs", async () => {
  location.hash = "#organizer";
  await ui.render();
  await click("new-idea", "Original");
  let html = node("#dialog-content").innerHTML;
  assert.match(html, /Overall idea/);
  assert.match(html, /Caption/);
  assert.match(html, /Status/);
  assert.match(html, /Finished link/);
  assert.doesNotMatch(
    html,
    /Idea title|Reference link|Setup or tension|Production notes|name="platform"/,
  );
  assert.match(html, /Add field/);
  await ui.closeDialog();
  await click("new-idea", "Reference");
  html = node("#dialog-content").innerHTML;
  assert.match(html, /Reference link/);
  assert.match(html, /Reference concept/);
  assert.match(html, /Caption[^<]*<textarea[^>]*name="ref_concept"/);
  assert.doesNotMatch(html, /Reference concept [23]/);
  assert.doesNotMatch(
    html,
    /Reference hook|Creator handle|Reference script|type="url"/,
  );
  await ui.closeDialog();
});

test("the existing channel tools wire OAuth and analyze a script", async () => {
  const listeners = {},
    visible = new Set(),
    alerts = [],
    els = {};
  const el = (id) =>
    els[id] ||
    (els[id] = {
      innerHTML: "",
      textContent: "",
      disabled: false,
      addEventListener: (type, fn) => (listeners[id] = fn),
      classList: {
        add: () => visible.delete(id),
        remove: () => visible.add(id),
      },
      get value() {
        return ctx.input || "";
      },
    });
  const ctx = {
    input: "",
    document: {
      getElementById: el,
      addEventListener: (event, fn) => (listeners[event] = fn),
    },
    window: { location: {} },
    fetch: async (url) =>
      url === "/api/analyze-script"
        ? {
            ok: true,
            json: async () => ({
              is_valid_script: true,
              score: 85,
              word_count: 9,
              estimated_seconds: 4,
              summary: "Good pacing.",
              hook_feedback: "Strong hook.",
              hook_rewrites: [],
              retention_risks: [],
              broll_cues: [],
            }),
          }
        : { ok: true, json: async () => ({ connected: false }) },
    alert: (t) => alerts.push(t),
  };
  vm.runInNewContext(
    readFileSync(new URL("../web/script.js", import.meta.url), "utf8"),
    ctx,
  );
  await listeners.DOMContentLoaded();
  listeners["connect-youtube"]();
  assert.equal(ctx.window.location.href, "/auth/login");
  await listeners["analyze-script"]();
  assert.equal(alerts.length, 1);
  ctx.input = "An example long enough for the original script analyzer.";
  await listeners["analyze-script"]();
  assert.ok(visible.has("analysis-results"));
  assert.match(els["analysis-results"].innerHTML, /9 words/);
});
