"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const test = require("node:test");

// Run the scripts together as a page, advancing browser timers without waiting ten minutes.
function dashboard({ holdDashboardRequests = false } = {}) {
  let now = 0, nextId = 0;
  const timers = new Map();
  function schedule(fn, ms, repeat = false) {
    timers.set(++nextId, { fn, at: now + ms, interval: repeat ? ms : 0 });
    return nextId;
  }
  const idle = () => new Promise(resolve => setImmediate(resolve));
  async function advance(ms) {
    const end = now + ms;
    for (;;) {
      const next = Array.from(timers.entries()).sort((a, b) => a[1].at - b[1].at)[0];
      if (!next || next[1].at > end) break;
      const [id, timer] = next;
      now = timer.at;
      if (timer.interval) timer.at += timer.interval;
      else timers.delete(id);
      timer.fn();
      await idle();
    }
    now = end;
  }

  function element(id) {
    return Object.assign(new EventTarget(), {
      id, dataset: {}, classList: { add() {}, remove() {}, toggle() {} },
      focus() {}, setAttribute() {}, append() {}, appendChild() {},
      replaceChildren() {}, textContent: "", hidden: false,
    });
  }
  const nodes = new Map();
  function byId(id) {
    if (!nodes.has(id)) nodes.set(id, element(id));
    return nodes.get(id);
  }
  const shell = byId("shell");
  shell.hidden = true;
  const names = ["weather", "buses", "photos"];
  const nav = names.map(name => {
    const button = byId(name + "-button");
    button.dataset.screen = name;
    return button;
  });
  const document = Object.assign(new EventTarget(), {
    hidden: false, visibilityState: "visible", getElementById: byId,
    documentElement: element("html"), body: element("body"),
    createElement: element,
    querySelector(selector) {
      if (selector === ".dashboard-shell") return shell;
      return nav.find(button => selector.includes(button.dataset.screen));
    },
    querySelectorAll(selector) {
      if (selector === ".screen") return names.map(name => byId(name + "-screen"));
      if (selector === ".nav-button") return [...nav, byId("display-mode-button")];
      return [];
    },
  });
  const requests = [];
  function fetch(url, { signal }) {
    return new Promise(resolve => {
      requests.push({ url, signal, respond: body => resolve({ ok: true, json: async () => body }) });
      if (url === "api/photos") requests.at(-1).respond({ status: "ok", photos: [] });
      if (url === "api/dashboard" && !holdDashboardRequests) {
        requests.at(-1).respond({ weather: null, transit: { stops: [] } });
      }
    });
  }
  const locks = [];
  const wakeLock = { request: async () => {
    const lock = Object.assign(new EventTarget(), {
      released: false,
      async release() { this.released = true; this.dispatchEvent(new Event("release")); },
    });
    locks.push(lock);
    return lock;
  } };
  const window = Object.assign(new EventTarget(), {
    matchMedia: () => ({ matches: false }),
    setTimeout: schedule, setInterval: (fn, ms) => schedule(fn, ms, true),
    clearTimeout: id => timers.delete(id), clearInterval: id => timers.delete(id),
  });
  const context = vm.createContext({
    window, document, fetch, AbortController, navigator: { wakeLock },
    Date: class extends Date { static now() { return now; } },
  });
  for (const file of ["dashboard-core.js", "photos.js", "dashboard.js"]) {
    vm.runInContext(readFileSync(path.join(__dirname, "..", "static", file), "utf8"), context, { filename: file });
  }
  async function click(button) {
    document.dispatchEvent(new Event("pointerdown"));
    document.dispatchEvent(new Event("click"));
    button.dispatchEvent(new Event("click"));
    await idle();
  }
  async function visible(value) {
    document.hidden = !value;
    document.visibilityState = value ? "visible" : "hidden";
    document.dispatchEvent(new Event("visibilitychange"));
    await idle();
  }
  return { shell, advance, idle, click, visible, byId, requests, timers, locks, nav };
}

test("standby pauses all requests and timers until a tap starts weather and rotation", async () => {
  const page = dashboard();
  await page.advance(24 * 60 * 60_000);
  assert.equal(page.shell.hidden, true);
  assert.equal(page.timers.size, 0);
  assert.equal(page.requests.length, 0);
  assert.equal(page.locks.length, 0);

  await page.click(page.byId("wake-dashboard"));
  assert.equal(page.shell.hidden, false);
  assert.equal(page.byId("weather-screen").hidden, false);
  assert.equal(page.locks.length, 1);
  assert.ok(page.requests.some(req => req.url === "api/dashboard"));

  await page.advance(20_000);
  assert.equal(page.byId("buses-screen").hidden, false);
  assert.ok(page.requests.some(req => req.url === "api/photos"));
  await page.advance(20_000);
  assert.equal(page.byId("photos-screen").hidden, false);
  assert.ok(page.requests.filter(req => req.url === "api/dashboard").length >= 2);

  // A real interaction restarts the ten minutes. Automatic slides and polling do not.
  await page.click(page.nav[1]);
  assert.equal(page.byId("buses-screen").hidden, false);
  await page.advance(599_999);
  assert.equal(page.shell.hidden, false);
  await page.advance(1);
  assert.equal(page.shell.hidden, true);
  assert.equal(page.byId("wake-dashboard").hidden, false);
  assert.equal(page.locks[0].released, true);
  const requestCount = page.requests.length;
  await page.advance(24 * 60 * 60_000);
  assert.equal(page.requests.length, requestCount);
  assert.equal(page.timers.size, 0);
});

test("hiding the dashboard aborts work and discards late data after the next wake", async () => {
  const page = dashboard({ holdDashboardRequests: true });
  await page.click(page.byId("wake-dashboard"));
  const old = page.requests.find(req => req.url === "api/dashboard");
  await page.visible(false);
  assert.equal(old.signal.aborted, true);
  assert.equal(page.locks[0].released, true);
  assert.equal(page.timers.size, 0);
  const count = page.requests.length;
  await page.visible(true);
  assert.equal(page.shell.hidden, true);
  await page.advance(60_000);
  assert.equal(page.requests.length, count);

  await page.click(page.byId("wake-dashboard"));
  const fresh = page.requests.filter(req => req.url === "api/dashboard").at(-1);
  assert.notEqual(old, fresh);
  const weather = page.byId("weather-loading");
  const loading = weather.textContent;
  assert.match(loading, /loading/i);
  old.respond({ weather: null, transit: { stops: [] } });
  await page.idle();
  assert.equal(weather.textContent, loading);
  fresh.respond({ weather: null, transit: { stops: [] } });
  await page.idle();
  assert.match(weather.textContent, /unavailable/i);
  assert.equal(page.locks.length, 2);
});
