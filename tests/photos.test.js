"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { PhotoSlideshow, shufflePhotos } = require("../static/photos.js");

function harness(definitions) {
  const slides = [];
  const statuses = [];
  const loads = [];
  const catalog = { status: "ok", photos: definitions.map(([id]) => ({ id, url: `photos/${id}` })) };
  const state = { now: 0, catalog, offline: false, catalogRequests: 0 };
  const show = new PhotoSlideshow({
    loadCatalog: async () => {
      state.catalogRequests += 1;
      if (state.offline) throw new Error("offline");
      return state.catalog;
    },
    loadImage: async photo => {
      loads.push(photo.id);
      const [, width, height] = definitions.find(([id]) => id === photo.id);
      if (!width) throw new Error("broken photo");
      return { naturalWidth: width, naturalHeight: height };
    },
    render: slide => slides.push(slide.map(item => item.photo.id)),
    setStatus: text => statuses.push(text),
    random: () => 0.999,
    clock: () => state.now,
  });
  return { show, slides, statuses, loads, state };
}

test("landscape photos each get a full slide with no repeats until the deck ends", async () => {
  const { show, slides } = harness([["a", 1600, 900], ["b", 1200, 900], ["c", 1600, 1000]]);
  await show.showNext();
  await show.showNext();
  await show.showNext();
  await show.showNext();
  assert.deepEqual(slides, [["a"], ["b"], ["c"], ["a"]]);
});

test("portrait photos pair without discarding an intervening landscape photo", async () => {
  const { show, slides } = harness([["a", 900, 1600], ["b", 1600, 900], ["c", 900, 1200]]);
  await show.showNext();
  await show.showNext();
  assert.deepEqual(slides, [["a", "c"], ["b"]]);
});

test("a lone portrait is shown on its own", async () => {
  const { show, slides } = harness([["a", 900, 1600]]);
  await show.showNext();
  await show.showNext();
  assert.deepEqual(slides, [["a"], ["a"]]);
});

test("preloading shares one request and does not display the slide early", async () => {
  const { show, slides, loads } = harness([["a", 1600, 900]]);
  await Promise.all([show.prepare(), show.prepare()]);
  assert.deepEqual(loads, ["a"]);
  assert.deepEqual(slides, []);
  await show.showNext();
  assert.deepEqual(slides, [["a"]]);
});

test("broken photos are skipped and empty folders have a useful message", async () => {
  const { show, slides } = harness([["bad", 0, 0], ["good", 1600, 900]]);
  await show.showNext();
  assert.deepEqual(slides, [["good"]]);
  const empty = harness([]);
  await empty.show.showNext();
  assert.match(empty.statuses.at(-1), /Add pictures/);
  const broken = harness([["bad", 0, 0]]);
  await broken.show.showNext();
  assert.match(broken.statuses.at(-1), /temporarily unavailable/);
});

test("folder refresh adds new photos and removes deleted ones", async () => {
  const { show, slides, state } = harness([["a", 1600, 900], ["b", 1600, 900]]);
  state.catalog = { status: "ok", photos: [{ id: "a", url: "photos/a" }] };
  await show.showNext();
  state.catalog = { status: "ok", photos: [{ id: "b", url: "photos/b" }] };
  state.now += 24 * 60 * 60_000;
  await show.showNext();
  await show.showNext();
  assert.deepEqual(slides, [["a"], ["b"], ["b"]]);
});

test("temporary catalog failure still allows existing photos to rotate", async () => {
  const { show, slides, state } = harness([["a", 1600, 900], ["b", 1600, 900]]);
  await show.showNext();
  state.offline = true;
  state.now += 24 * 60 * 60_000;
  await show.showNext();
  assert.deepEqual(slides, [["a"], ["b"]]);
});

test("photo discovery runs once per day while existing photos keep rotating", async () => {
  const { show, slides, state } = harness([["a", 1600, 900], ["b", 1600, 900]]);
  await show.showNext();
  state.now = 6 * 60_000;
  await show.showNext();
  state.now = 24 * 60 * 60_000 - 1;
  await show.showNext();
  assert.equal(state.catalogRequests, 1);
  assert.equal(slides.length, 3);
  state.now += 1;
  await show.showNext();
  assert.equal(state.catalogRequests, 2);
  assert.equal(slides.length, 4);
});

test("cached server lists do not start a second 24-hour wait on the tablet", async () => {
  const { show, slides, state } = harness([["a", 1600, 900], ["b", 1600, 900]]);
  state.catalog = { status: "ok", refresh_after_seconds: 450, photos: [{ id: "a", url: "photos/a" }] };
  await show.showNext();
  state.now = 449_999;
  await show.showNext();
  assert.equal(state.catalogRequests, 1);
  state.catalog = { status: "ok", refresh_after_seconds: 86400, photos: [{ id: "b", url: "photos/b" }] };
  state.now = 450_000;
  await show.showNext();
  assert.equal(state.catalogRequests, 2);
  assert.deepEqual(slides.at(-1), ["b"]);
  assert.equal(show.nextRefresh, state.now + 24 * 60 * 60_000);
});

test("new photos appear before the remaining old queue without losing old photos", async () => {
  const { show, slides, state } = harness(["a", "b", "c", "d", "e"].map(id => [id, 1600, 900]));
  const allPhotos = state.catalog.photos;
  state.catalog = { status: "ok", photos: allPhotos.slice(0, 3) };
  await show.showNext();
  state.catalog = { status: "ok", photos: allPhotos };
  state.now = 24 * 60 * 60_000;
  for (let i = 0; i < 4; i++) await show.showNext();
  assert.deepEqual(slides, [["a"], ["d"], ["e"], ["b"], ["c"]]);
});

test("queued photos use refreshed URLs after the daily catalogue update", async () => {
  const { show, state } = harness([["a", 1600, 900], ["b", 1600, 900]]);
  const urls = [];
  show.loadImage = async photo => {
    urls.push(photo.url);
    return { naturalWidth: 1600, naturalHeight: 900 };
  };
  await show.showNext();
  state.catalog = { status: "ok", photos: [{ id: "b", url: "photos/b-new" }] };
  state.now = 24 * 60 * 60_000;
  await show.showNext();
  assert.equal(urls.at(-1), "photos/b-new");
});

test("a stale server list is retried soon instead of being cached for another day", async () => {
  const { show, state } = harness([["a", 1600, 900]]);
  state.catalog.status = "stale";
  await show.showNext();
  assert.equal(show.photos.length, 1);
  assert.equal(show.nextRefresh, 30_000);
  state.now = 30_000;
  state.catalog.status = "ok";
  await show.showNext();
  assert.equal(state.catalogRequests, 2);
});

test("shuffling preserves all photos and avoids repeating the preceding slide first", () => {
  const photos = ["a", "b", "c", "d"].map(id => ({ id }));
  const shuffled = shufflePhotos(photos, ["a", "b"], () => 0.5);
  assert.deepEqual(shuffled.map(p => p.id).sort(), ["a", "b", "c", "d"]);
  assert.ok(!["a", "b"].includes(shuffled[0].id));
  assert.deepEqual(photos.map(p => p.id), ["a", "b", "c", "d"]);
});
