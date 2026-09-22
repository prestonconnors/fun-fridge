(function exposeDashboardCore(root, factory) {
  const helpers = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = helpers;
  } else {
    root.FridgeDashboardCore = helpers;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function buildDashboardCore() {
  "use strict";

  function arrivalTiming(arrivalAt, walkMinutes, now = Date.now()) {
    const arrivalMs = new Date(arrivalAt).getTime();
    const minutes = Number.isFinite(arrivalMs)
      ? Math.max(0, Math.ceil((arrivalMs - now) / 60_000))
      : 0;
    const leaveMinutes = minutes - Number(walkMinutes || 0);
    return {
      etaMinutes: minutes,
      etaLabel: minutes <= 1 ? "DUE" : `${minutes} min`,
      leaveNow: leaveMinutes <= 0,
      leaveSoon: leaveMinutes <= 5,
      leaveLabel: leaveMinutes <= 0 ? "LEAVE NOW" : `Leave in ${leaveMinutes}`,
    };
  }

  function canCatchArrival(arrivalAt, walkMinutes, now = Date.now()) {
    return arrivalTiming(arrivalAt, walkMinutes, now).etaMinutes >= Number(walkMinutes || 0);
  }

  function selectReachableArrivals(arrivals, walkMinutes, now = Date.now()) {
    // Choose the display limit only after filtering at the current render time.
    // The snapshot retains later candidates for subsequent countdown updates.
    return arrivals
      .filter((arrival) => canCatchArrival(arrival.arrival_at, walkMinutes, now))
      .sort((a, b) => Date.parse(a.arrival_at) - Date.parse(b.arrival_at))
      .slice(0, 3);
  }

  function shouldShowAdviceIcon(name, level) {
    if (name === "umbrella") return level === "take" || level === "maybe";
    if (name === "sunscreen") return ["yes", "high", "extra"].includes(level);
    return true;
  }

  function formatUv(value) {
    if (value === null || value === undefined || value === "") return "--";
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(1).replace(".0", "") : "--";
  }

  return { arrivalTiming, canCatchArrival, selectReachableArrivals, formatUv, shouldShowAdviceIcon };
});
