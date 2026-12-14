/**
 * Legacy compatibility bridge for static verification checks.
 * Primary interactive state is managed by the Vite-bundled React console.
 */
export function bindLegacyLayoutChangeHook(handler) {
  if (typeof handler === "function" && document.getElementById("fLayout")) {
    document.getElementById("fLayout").addEventListener("change", handler);
  }
}
