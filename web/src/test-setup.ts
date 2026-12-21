// jsdom has no ResizeObserver, which the hand and seat ring use to fit themselves.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
