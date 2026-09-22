(function exposePhotos(root, factory) {
  const helpers = factory();
  if (typeof module === "object" && module.exports) module.exports = helpers;
  else root.FridgePhotos = helpers;
})(typeof globalThis !== "undefined" ? globalThis : this, function buildPhotos() {
  "use strict";

  const CATALOG_REFRESH_MS = 24 * 60 * 60_000;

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
        const newIds = new Set(photos.map(photo => photo.id));
        this.queue = this.queue.filter(photo => newIds.has(photo.id));
        this.queue.push(...shufflePhotos(photos.filter(photo => !oldIds.has(photo.id)), [], this.random));
        this.photos = photos;
        this.loaded.clear();
        this.nextRefresh = this.clock() + CATALOG_REFRESH_MS;
      } catch (error) {
        this.nextRefresh = this.clock() + 30_000;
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
