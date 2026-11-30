(function exposePhotos(root, factory) {
  const helpers = factory();
  if (typeof module === "object" && module.exports) module.exports = helpers;
  else root.FridgePhotos = helpers;
})(typeof globalThis !== "undefined" ? globalThis : this, function buildPhotos() {
  "use strict";

  const CATALOG_REFRESH_MS = 24 * 60 * 60_000;
  const CATALOG_RETRY_MS = 30_000;

  function shufflePhotos(photos, previousIds = [], random = Math.random) {
    const shuffled = [...photos];
    for (let i = shuffled.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1));
      [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }
    // Prefer photos that weren't on the previous slide at each shuffle boundary.
    return [
      ...shuffled.filter(photo => !previousIds.includes(photo.id)),
      ...shuffled.filter(photo => previousIds.includes(photo.id)),
    ];
  }

  class PhotoSlideshow {
    constructor({ loadCatalog, loadImage, render, setStatus, random = Math.random, clock = Date.now }) {
      Object.assign(this, { loadCatalog, loadImage, render, setStatus, random, clock });
      this.photos = [];
      this.queue = [];
      this.previousIds = [];
      this.loaded = new Map();
      this.nextRefresh = 0;
      this.prepared = null;
      this.showing = false;
    }

    async refreshCatalog() {
      if (this.clock() < this.nextRefresh) return;
      try {
        const catalog = await this.loadCatalog();
        if (catalog.status === "unavailable") throw new Error("Photo folder unavailable");
        const photos = catalog.photos || [];
        const oldIds = new Set(this.photos.map(photo => photo.id));
        const newPhotos = new Map(photos.map(photo => [photo.id, photo]));
        const remaining = this.queue.filter(photo => newPhotos.has(photo.id)).map(photo => newPhotos.get(photo.id));
        // Show newly discovered photos promptly without discarding the existing deck.
        this.queue = [
          ...shufflePhotos(photos.filter(photo => !oldIds.has(photo.id)), [], this.random),
          ...remaining,
        ];
        this.photos = photos;
        this.loaded.clear();
        const seconds = catalog.refresh_after_seconds;
        const delay = Number.isFinite(seconds) && seconds > 0
          ? Math.min(CATALOG_REFRESH_MS, Math.max(1_000, seconds * 1_000))
          : CATALOG_REFRESH_MS;
        this.nextRefresh = this.clock() + (catalog.status === "stale" ? Math.min(delay, CATALOG_RETRY_MS) : delay);
      } catch (error) {
        this.nextRefresh = this.clock() + CATALOG_RETRY_MS;
        if (!this.photos.length) throw error;
      }
    }

    async takePhoto(accept = () => true) {
      for (const photo of this.queue.slice(0, 8)) {
        let loaded = this.loaded.get(photo.id);
        try {
          if (!loaded) {
            const image = await this.loadImage(photo);
            loaded = { photo, image, portrait: image.naturalHeight > image.naturalWidth };
            this.loaded.set(photo.id, loaded);
            while (this.loaded.size > 6) this.loaded.delete(this.loaded.keys().next().value);
          }
        } catch (_error) {
          this.queue = this.queue.filter(candidate => candidate.id !== photo.id);
          continue;
        }
        if (!accept(loaded)) continue;
        this.queue = this.queue.filter(candidate => candidate.id !== photo.id);
        return loaded;
      }
      return null;
    }

    async buildSlide() {
      await this.refreshCatalog();
      if (!this.photos.length) {
        const error = new Error("No photos");
        error.empty = true;
        throw error;
      }
      if (!this.queue.length) this.queue = shufflePhotos(this.photos, this.previousIds, this.random);
      const first = await this.takePhoto();
      if (!first) throw new Error("Photo previews unavailable");
      const slide = [first];
      if (first.portrait) {
        const second = await this.takePhoto(candidate => candidate.portrait);
        if (second) slide.push(second);
      }
      return slide;
    }

    prepare() {
      if (!this.prepared) {
        this.prepared = this.buildSlide();
        // Preloading can fail before the Photos page is visible.
        this.prepared.catch(() => {});
      }
      return this.prepared;
    }

    async showNext() {
      if (this.showing) return;
      this.showing = true;
      if (!this.previousIds.length) this.setStatus("Loading photos…");
      try {
        const slide = await this.prepare();
        this.previousIds = slide.map(item => item.photo.id);
        this.render(slide);
        this.setStatus("");
      } catch (error) {
        this.setStatus(error.empty ? "Add pictures to your Fridge Pics folder" : "Photos temporarily unavailable");
      } finally {
        this.prepared = null;
        this.showing = false;
      }
    }
  }

  return { PhotoSlideshow, shufflePhotos };
});
