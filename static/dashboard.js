"use strict";

const NEW_YORK_TIMEZONE = "America/New_York";
const REFRESH_INTERVAL_MS = 30_000;
const ROTATION_INTERVAL_MS = 20_000;
const SCREENS = ["weather", "buses", "photos"];
const { arrivalTiming, selectReachableArrivals, formatUv, shouldShowAdviceIcon } = globalThis.FridgeDashboardCore;

const state = {
  snapshot: null,
  activeScreen: "weather",
  rotationTimer: null,
  wakeLock: null,
  wakeRequested: false,
  installPrompt: null,
};

const elements = {
  weatherLoading: document.getElementById("weather-loading"),
  weatherContent: document.getElementById("weather-content"),
  busGrid: document.getElementById("bus-grid"),
  wakeState: document.getElementById("wake-state"),
  displayModeButton: document.getElementById("display-mode-button"),
  displayModeLabel: document.getElementById("display-mode-label"),
};

const photoSlideshow = new globalThis.FridgePhotos.PhotoSlideshow({
  async loadCatalog() {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 12_000);
    try {
      const response = await fetch("api/photos", { cache: "no-store", signal: controller.signal });
      if (!response.ok) throw new Error("Photo folder unavailable");
      return await response.json();
    } finally {
      window.clearTimeout(timeout);
    }
  },
  loadImage(photo) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      const timeout = window.setTimeout(() => {
        img.onload = img.onerror = null;
        img.src = "";
        reject(new Error("Photo timed out"));
      }, 15_000);
      img.alt = "Photo from Fridge Pics";
      img.decoding = "async";
      img.referrerPolicy = "no-referrer";
      // Public photos must load the same way with or without a Google login.
      // Set this before src so cross-origin requests omit cookies/credentials.
      img.crossOrigin = "anonymous";
      img.onload = () => {
        window.clearTimeout(timeout);
        img.onload = img.onerror = null;
        resolve(img);
      };
      img.onerror = () => {
        window.clearTimeout(timeout);
        img.onload = img.onerror = null;
        reject(new Error("Photo unavailable"));
      };
      img.src = photo.url;
    });
  },
  render(slide) {
    const stage = document.getElementById("photo-stage");
    stage.classList.toggle("photo-pair", slide.length === 2);
    stage.replaceChildren(...slide.map(item => {
      const frame = document.createElement("div");
      frame.className = "photo-frame";
      frame.appendChild(item.image);
      return frame;
    }));
  },
  setStatus(message) {
    const status = document.getElementById("photo-status");
    status.textContent = message;
    status.classList.toggle("is-hidden", !message);
  },
});

function weatherIcon(iconName, className = "weather-icon") {
  const safeIcons = new Set(["sun", "cloud", "partly-cloudy", "rain", "snow", "storm", "fog"]);
  const icon = safeIcons.has(iconName) ? iconName : "cloud";
  return `<svg class="${className}" aria-hidden="true"><use href="#icon-${icon}"></use></svg>`;
}

function setText(id, value) {
  const element = document.getElementById(id);
  if (element) element.textContent = value;
}

function renderWeather(weatherEnvelope) {
  if (!weatherEnvelope || !weatherEnvelope.data) {
    elements.weatherLoading.textContent = "Weather is temporarily unavailable";
    elements.weatherLoading.classList.add("error");
    elements.weatherLoading.classList.remove("is-hidden");
    elements.weatherContent.classList.add("is-hidden");
    return;
  }

  const weather = weatherEnvelope.data;
  const current = weather.current;
  const today = weather.today;
  const outlook = weather.next_12_hours;

  elements.weatherLoading.classList.add("is-hidden");
  elements.weatherContent.classList.remove("is-hidden");
  document.getElementById("current-icon").setAttribute("href", `#icon-${current.icon || "cloud"}`);
  setText("current-temperature", current.temperature_f ?? "--");
  setText("current-condition", current.condition || "Conditions unavailable");
  setText("feels-like", `${current.feels_like_f ?? "--"}°`);
  setText("today-high", `${today.high_f ?? "--"}°`);
  setText("today-low", `${today.low_f ?? "--"}°`);
  setText("current-uv", `${formatUv(current.uv_index)} / ${formatUv(today.uv_max)}`);
  setText(
    "forecast-summary",
    `${outlook.maximum_precipitation_probability}% chance of rain`,
  );

  renderAdvice("umbrella", weather.advice.umbrella);
  renderAdvice("sunscreen", weather.advice.sunscreen);
  renderAdvice("clothing", weather.advice.clothing);
  renderTimeline(weather.timeline || []);
}

function renderAdvice(name, advice) {
  const card = document.getElementById(`${name}-card`);
  card.dataset.tone = advice.tone || "neutral";
  const icon = card.querySelector(".recommendation-icon");
  if (icon) icon.classList.toggle("is-hidden", !shouldShowAdviceIcon(name, advice.level));
  setText(`${name}-title`, advice.title || "No guidance");
  setText(`${name}-detail`, advice.detail || "");
  if (name === "clothing") renderClothingAccessories(advice.accessories || []);
}

function renderClothingAccessories(accessories) {
  const container = document.getElementById("clothing-accessories");
  const allowed = new Set(["outerwear", "hat", "gloves", "shoes", "sunglasses"]);
  const icons = accessories.filter((name) => allowed.has(name));
  container.replaceChildren();
  icons.forEach((name) => {
    const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    icon.setAttribute("class", "accessory-icon");
    icon.setAttribute("viewBox", "0 0 64 64");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#icon-${name}`);
    icon.appendChild(use);
    container.appendChild(icon);
  });
  container.classList.toggle("is-hidden", icons.length === 0);
}

function renderTimeline(timeline) {
  const container = document.getElementById("weather-timeline");
  container.replaceChildren();
  timeline.slice(0, 4).forEach((item) => {
    const wrapper = document.createElement("div");
    wrapper.className = "timeline-item";
    wrapper.innerHTML = `
      ${weatherIcon(item.icon)}
      <div class="timeline-time">${formatHour(item.time)}</div>
      <div>
        <span class="timeline-temp">${item.temperature_f}°</span>
        <span class="timeline-rain"> ${item.precipitation_probability}%</span>
      </div>`;
    container.appendChild(wrapper);
  });
}

function renderTransit(transit) {
  const now = Date.now();
  elements.busGrid.replaceChildren();
  const stops = transit?.stops || [];
  if (!stops.length) {
    const error = document.createElement("div");
    error.className = "loading-panel error";
    error.textContent = "MTA arrivals are temporarily unavailable";
    elements.busGrid.appendChild(error);
    return;
  }

  stops.forEach((stop) => {
    const card = document.createElement("article");
    card.className = `bus-card surface${stop.status !== "ok" ? " is-stale" : ""}`;
    card.dataset.stopCode = stop.code;

    const stopInfo = document.createElement("div");
    stopInfo.className = "stop-info";
    stopInfo.innerHTML = `
      <h2>${escapeHtml(stop.label)}</h2>
      <span class="walk-time">${stop.walk_minutes} min walk</span>`;

    const arrivals = document.createElement("div");
    arrivals.className = "arrival-list";
    const reachableArrivals = selectReachableArrivals(stop.arrivals || [], stop.walk_minutes, now);
    if (!reachableArrivals.length) {
      const message = document.createElement("div");
      message.className = `no-arrivals${stop.status === "unavailable" ? " error" : ""}`;
      message.textContent = stop.status === "unavailable" ? "Live data unavailable" : "No reachable buses";
      arrivals.appendChild(message);
    } else {
      reachableArrivals.forEach((arrival) => arrivals.appendChild(arrivalRow(arrival, stop.walk_minutes, now)));
    }

    card.append(stopInfo, arrivals);
    elements.busGrid.appendChild(card);
  });
}

function arrivalRow(arrival, walkMinutes, now) {
  const timing = arrivalTiming(arrival.arrival_at, walkMinutes, now);
  const row = document.createElement("div");
  row.className = "arrival-row";
  const isSbs = String(arrival.route).toUpperCase().includes("SBS");
  row.innerHTML = `
    <span class="route-group"><span class="route-badge${isSbs ? " sbs" : ""}">${escapeHtml(arrival.route)}</span><small class="arrival-source">${arrival.is_live ? "LIVE" : "SCHED"}</small></span>
    <strong class="eta">${timing.etaLabel}</strong>
    <span class="leave-time${timing.leaveSoon ? " urgent" : ""}">${timing.leaveLabel}</span>`;
  return row;
}

async function fetchDashboard() {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 9_000);
  try {
    const response = await fetch("api/dashboard", {
      cache: "no-store",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!response.ok) throw new Error("Dashboard request failed");
    const snapshot = await response.json();
    state.snapshot = snapshot;
    renderWeather(snapshot.weather);
    renderTransit(snapshot.transit);
  } catch (_error) {
    if (!state.snapshot) {
      elements.weatherLoading.textContent = "Dashboard data unavailable";
      elements.weatherLoading.classList.add("error");
      const message = document.createElement("div");
      message.className = "loading-panel error";
      message.textContent = "Dashboard data unavailable";
      elements.busGrid.replaceChildren(message);
    }
  } finally {
    window.clearTimeout(timeout);
  }
}

function switchScreen(name, { manual = false } = {}) {
  if (!SCREENS.includes(name)) return;
  state.activeScreen = name;
  document.querySelectorAll(".screen").forEach((screen) => {
    const active = screen.id === `${name}-screen`;
    screen.classList.toggle("is-active", active);
    screen.hidden = !active;
  });
  document.querySelectorAll(".nav-button").forEach((button) => {
    const active = button.dataset.screen === name;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  document.querySelectorAll(".page-dot").forEach((dot) => {
    dot.classList.toggle("is-active", dot.dataset.dot === name);
  });
  if (name === "buses") photoSlideshow.prepare();
  if (name === "photos") photoSlideshow.showNext();
  if (manual) scheduleRotation();
}

function scheduleRotation() {
  window.clearTimeout(state.rotationTimer);
  if (document.hidden) return;
  state.rotationTimer = window.setTimeout(() => {
    switchScreen(SCREENS[(SCREENS.indexOf(state.activeScreen) + 1) % SCREENS.length]);
    scheduleRotation();
  }, ROTATION_INTERVAL_MS);
}

async function requestWakeLock() {
  state.wakeRequested = true;
  if (!("wakeLock" in navigator)) {
    elements.wakeState.textContent = "Use tablet screen timeout";
    return;
  }
  try {
    state.wakeLock = await navigator.wakeLock.request("screen");
    elements.wakeState.textContent = "Screen kept awake";
    elements.wakeState.classList.add("is-awake");
    state.wakeLock.addEventListener("release", () => {
      elements.wakeState.classList.remove("is-awake");
      elements.wakeState.textContent = "Wake lock paused";
    });
  } catch (_error) {
    elements.wakeState.textContent = "Use tablet screen timeout";
  }
}

function runningAsInstalledApp() {
  return window.matchMedia("(display-mode: fullscreen)").matches
    || window.matchMedia("(display-mode: standalone)").matches;
}

async function requestDisplayMode() {
  if (state.installPrompt) {
    const prompt = state.installPrompt;
    state.installPrompt = null;
    await prompt.prompt();
    const choice = await prompt.userChoice;
    if (choice.outcome !== "accepted") {
      elements.displayModeButton.classList.remove("is-installable");
      elements.displayModeLabel.textContent = "Full screen";
    }
    return;
  }

  try {
    if (document.fullscreenElement) {
      await document.exitFullscreen();
      return;
    }
    await document.documentElement.requestFullscreen();
    if (screen.orientation?.lock) {
      await screen.orientation.lock("landscape").catch(() => {});
    }
  } catch (_error) {
    elements.displayModeLabel.textContent = "Install via Chrome menu";
  }
}

function updateDisplayModeButton() {
  if (runningAsInstalledApp()) {
    elements.displayModeButton.hidden = true;
    return;
  }
  elements.displayModeButton.hidden = false;
  if (document.fullscreenElement) {
    elements.displayModeLabel.textContent = "Exit full screen";
  } else if (state.installPrompt) {
    elements.displayModeLabel.textContent = "Install fullscreen";
  } else {
    elements.displayModeLabel.textContent = "Full screen";
  }
}

function formatHour(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "--";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: NEW_YORK_TIMEZONE,
    hour: "numeric",
  }).format(date);
}

function escapeHtml(value) {
  const span = document.createElement("span");
  span.textContent = String(value ?? "");
  return span.innerHTML;
}

document.querySelectorAll(".nav-button").forEach((button) => {
  if (button.dataset.screen) {
    button.addEventListener("click", () => switchScreen(button.dataset.screen, { manual: true }));
  }
});

elements.displayModeButton.addEventListener("click", requestDisplayMode);
document.getElementById("next-photos").addEventListener("click", () => {
  photoSlideshow.showNext();
  scheduleRotation();
});

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  state.installPrompt = event;
  elements.displayModeButton.classList.add("is-installable");
  updateDisplayModeButton();
});

window.addEventListener("appinstalled", () => {
  state.installPrompt = null;
  elements.displayModeButton.hidden = true;
});

document.addEventListener("fullscreenchange", updateDisplayModeButton);

document.addEventListener(
  "pointerdown",
  () => {
    if (!state.wakeRequested) requestWakeLock();
  },
  { once: true },
);

document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    window.clearTimeout(state.rotationTimer);
  } else {
    scheduleRotation();
    if (state.wakeRequested && (!state.wakeLock || state.wakeLock.released)) requestWakeLock();
    fetchDashboard();
  }
});

window.setInterval(() => {
  if (state.snapshot) renderTransit(state.snapshot.transit);
}, 15_000);
window.setInterval(fetchDashboard, REFRESH_INTERVAL_MS);

updateDisplayModeButton();
switchScreen("weather");
scheduleRotation();
fetchDashboard();
photoSlideshow.prepare();
