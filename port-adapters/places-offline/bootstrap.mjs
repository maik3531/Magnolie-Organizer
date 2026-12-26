import { portPlaceClient } from "../place-client.mjs";

// Replaced exactly once at build time. The unbundled entry is inert.
const source = "__MAGNOLIE_FIXED_PLACES_WORKER__";
const uri = "magnolie-organizer://app/index.html";
const channel = window.__MAGNOLIE_BRUECKE__;
const WorkerClass = window.Worker;
function trusted() {
  try {
    return window === window.top && window.location.href === uri && document.URL === uri &&
      typeof channel === "string" && /^bridge_[0-9a-f]{32}$/.test(channel) &&
      window.__MAGNOLIE_BRUECKE__ === channel &&
      typeof window.webkit?.messageHandlers?.[channel]?.postMessage === "function" &&
      typeof WorkerClass === "function" && WorkerClass === window.Worker;
  } catch {
    return false;
  }
}

if (trusted() && source.startsWith("data:text/javascript;base64,") &&
    !("App" in window) && !("MagnoliePlacesBootstrap" in window) &&
    !("MagnoliePlacesReply" in window) && !("MagnoliePlaces" in window)) {
  let used = false;
  Object.defineProperty(window, "MagnoliePlacesBootstrap", {
    value({ scope, send, changed, getDefaultPlace }) {
      if (used || scope !== window || !trusted() || typeof send !== "function" ||
          typeof changed !== "function") throw new Error("UNAVAILABLE");
      used = true;
      const client = portPlaceClient({
        scope, getDefaultPlace: () => trusted() ? getDefaultPlace?.() : "",
        changed() {
          if (scope.MagnoliePlaces && !trusted()) dispose();
          else changed();
        },
        send: message => trusted() && message.cmd === "places" && send(message),
        createWorker() {
          if (!trusted()) throw new Error("UNAVAILABLE");
          return new WorkerClass(source);
        }
      });
      function dispose() {
        window.removeEventListener("hashchange", checkPage);
        window.removeEventListener("popstate", checkPage);
        window.removeEventListener("pagehide", dispose);
        client.dispose();
      }
      function checkPage() {
        if (!trusted()) dispose();
      }
      window.addEventListener("hashchange", checkPage);
      window.addEventListener("popstate", checkPage);
      window.addEventListener("pagehide", dispose, { once: true });
      return { reset: client.reset, defaultChanged: client.defaultChanged, dispose, unlock() {
        if (trusted()) client.unlock();
        else dispose();
      } };
    }
  });
}
