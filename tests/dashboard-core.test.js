"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {
  arrivalTiming,
  canCatchArrival,
  selectReachableArrivals,
  formatUv,
  shouldShowAdviceIcon,
} = require("../static/dashboard-core.js");

test("arrival timing subtracts walking minutes", () => {
  const now = Date.parse("2026-08-31T00:00:00Z");
  const result = arrivalTiming("2026-08-31T00:08:01Z", 3, now);
  assert.equal(result.etaMinutes, 9);
  assert.equal(result.etaLabel, "9 min");
  assert.equal(result.leaveLabel, "Leave in 6");
  assert.equal(result.leaveNow, false);
  assert.equal(result.leaveSoon, false);
});

test("arrival timing says leave now when the walk consumes the ETA", () => {
  const now = Date.parse("2026-08-31T00:00:00Z");
  const result = arrivalTiming("2026-08-31T00:02:30Z", 3, now);
  assert.equal(result.etaLabel, "3 min");
  assert.equal(result.leaveLabel, "LEAVE NOW");
  assert.equal(result.leaveNow, true);
  assert.equal(result.leaveSoon, true);
});

test("leave timing becomes urgent at five minutes", () => {
  const now = Date.parse("2026-08-31T00:00:00Z");
  assert.equal(arrivalTiming("2026-08-31T00:10:00Z", 5, now).leaveSoon, true);
  assert.equal(arrivalTiming("2026-08-31T00:11:00Z", 5, now).leaveSoon, false);
});

test("arrival catchability excludes waits shorter than the walk", () => {
  const now = Date.parse("2026-08-31T00:00:00Z");
  assert.equal(canCatchArrival("2026-08-31T00:04:00Z", 5, now), false);
  assert.equal(canCatchArrival("2026-08-31T00:05:00Z", 5, now), true);
});

for (const [label, walk, routes] of [
  ["Uptown", 5, ["M15", "M15-SBS", "M15", "M15-SBS", "M15"]],
  ["Downtown", 8, ["M15-SBS", "M15", "M15-SBS", "M15", "M15-SBS"]],
  ["Westside", 5, ["M31", "M57", "M31", "M31", "M57"]],
]) {
  test(`${label} replaces buses that become uncatchable between refreshes`, () => {
    const now = Date.parse("2026-09-15T12:00:00Z");
    const arrivals = [walk - 1 + 5 / 60, walk + 3, walk + 8, walk + 13, walk + 18]
      .map((minutes, index) => ({
        route: routes[index],
        arrival_at: new Date(now + minutes * 60_000).toISOString(),
      }));
    assert.deepEqual(selectReachableArrivals(arrivals, walk, now), arrivals.slice(0, 3));
    assert.deepEqual(selectReachableArrivals(arrivals, walk, now + 15_000), arrivals.slice(1, 4));
    assert.deepEqual(selectReachableArrivals(arrivals, walk, now + 5 * 60_000), arrivals.slice(2, 5));
    assert.deepEqual(selectReachableArrivals(arrivals, walk, now + 10 * 60_000), arrivals.slice(3));
    assert.deepEqual(selectReachableArrivals(arrivals, walk, now + 30 * 60_000), []);
    assert.deepEqual(selectReachableArrivals(arrivals, walk, now), arrivals.slice(0, 3));
  });
}

test("reachable arrivals are selected in time order across routes", () => {
  const now = Date.parse("2026-09-15T12:00:00Z");
  const arrivals = [
    { route: "M31", arrival_at: "2026-09-15T12:20:00Z" },
    { route: "M57", arrival_at: "2026-09-15T12:07:00Z" },
    { route: "M31", arrival_at: "2026-09-15T12:03:00Z" },
    { route: "M31", arrival_at: "2026-09-15T12:40:00Z" },
  ];
  assert.deepEqual(selectReachableArrivals(arrivals, 5, now), [arrivals[1], arrivals[0], arrivals[3]]);
});

test("advice icons appear only for actionable umbrella and sunscreen guidance", () => {
  assert.equal(shouldShowAdviceIcon("umbrella", "take"), true);
  assert.equal(shouldShowAdviceIcon("umbrella", "maybe"), true);
  assert.equal(shouldShowAdviceIcon("umbrella", "no"), false);
  assert.equal(shouldShowAdviceIcon("sunscreen", "yes"), true);
  assert.equal(shouldShowAdviceIcon("sunscreen", "high"), true);
  assert.equal(shouldShowAdviceIcon("sunscreen", "extra"), true);
  assert.equal(shouldShowAdviceIcon("sunscreen", "no"), false);
});

test("UV formatting keeps useful precision", () => {
  assert.equal(formatUv(7), "7");
  assert.equal(formatUv(7.25), "7.3");
  assert.equal(formatUv(undefined), "--");
  assert.equal(formatUv(null), "--");
});
