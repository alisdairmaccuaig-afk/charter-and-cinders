/* Boot overlay, local runtime redirect, staged progress and Retry. */
(function () {
  window.ccCacheName = "charter-cinders-0167645e451b";
  const STALL_MS = 30000;
  const IDLE_MS = 60000;
  const CDN_HOST = "https://pygame-web.github.io/cdn/";

  function localCdn(url) {
    if (typeof url !== "string") return url;
    if (url.indexOf(CDN_HOST) === 0) {
      return new URL(url.slice(CDN_HOST.length), new URL("cdn/", location.href)).href;
    }
    return url.replace("/cdn//", "/cdn/");
  }

  let lastByte = Date.now();
  let lastActivity = Date.now();
  let bytesSeen = 0;
  let inFlight = 0;

  function noteActivity() {
    lastActivity = Date.now();
  }

  function noteBytes(count) {
    if (!count) return;
    bytesSeen += count;
    lastByte = Date.now();
    lastActivity = lastByte;
    const info = document.getElementById("cc-detail");
    if (!failed && !window.ccReady) {
      const stage = document.getElementById("cc-stage");
      const bar = document.getElementById("cc-progress");
      const info = document.getElementById("cc-detail");
      if (stage && (!stage.textContent || stage.textContent.indexOf("Starting") === 0)) {
        stage.textContent = "Downloading the game runtime";
      }
      if (bar) {
        // About 23 MB of runtime arrives before the title, counted after gzip decoding.
        const filled = Math.max(8, Math.min(95, Math.round((bytesSeen / 24000000) * 95)));
        bar.value = filled;
      }
      if (info) {
        const mb = (bytesSeen / (1024 * 1024)).toFixed(1);
        info.textContent = "Downloaded " + mb + " MB. Still loading.";
      }
    }
  }

  function watchBody(response) {
    if (!response || !response.body || typeof response.clone !== "function") {
      noteActivity();
      return response;
    }
    // clone() leaves the original body free for WebAssembly streaming.
    const copy = response.clone();
    if (!copy.body || !copy.body.getReader) {
      noteActivity();
      return response;
    }
    const reader = copy.body.getReader();
    (function pump() {
      reader.read().then(function (part) {
        if (part.done) return;
        noteBytes(part.value ? part.value.byteLength : 0);
        pump();
      }).catch(function () {});
    })();
    return response;
  }

  const originalFetch = window.fetch.bind(window);
  function withSignIn(init) {
    // The private app only serves game files when the sign-in cookie is sent.
    // pygbag asks for credentials: "omit", which drops that cookie.
    const next = Object.assign({}, init || {});
    next.credentials = "same-origin";
    if (next.mode === "no-cors") next.mode = "same-origin";
    return next;
  }
  window.fetch = function (input, init) {
    const signed = withSignIn(init);
    let pending;
    if (typeof input === "string") {
      pending = originalFetch(localCdn(input), signed);
    } else if (input && typeof input.url === "string") {
      const rewritten = localCdn(input.url);
      const request = new Request(rewritten, input);
      pending = originalFetch(request, signed);
    } else {
      pending = originalFetch(input, signed);
    }
    inFlight += 1;
    noteActivity();
    const url = typeof input === "string" ? input : (input && input.url) || "";
    return pending.then(function (response) {
      inFlight = Math.max(0, inFlight - 1);
      noteActivity();
      if (response && !response.ok && isCritical(url)) {
        window.ccFail("Could not download " + shortName(url) + " (" + response.status + ").", stageName);
      }
      return watchBody(response);
    }, function (error) {
      inFlight = Math.max(0, inFlight - 1);
      noteActivity();
      if (isCritical(url)) {
        window.ccFail("Could not download " + shortName(url) + ".", stageName);
      }
      throw error;
    });
  };

  const xhrOpen = XMLHttpRequest.prototype.open;
  const xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.ccUrl = typeof url === "string" ? localCdn(url) : url;
    return xhrOpen.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function () {
    const xhr = this;
    let seen = 0;
    inFlight += 1;
    noteActivity();
    xhr.addEventListener("progress", function (event) {
      const loaded = event.loaded || 0;
      noteBytes(Math.max(0, loaded - seen));
      seen = loaded;
    });
    xhr.addEventListener("loadend", function () {
      inFlight = Math.max(0, inFlight - 1);
      noteActivity();
    });
    return xhrSend.apply(this, arguments);
  };

  const overlay = document.createElement("div");
  overlay.id = "cc-boot";
  overlay.innerHTML =
    '<div class="cc-card">' +
    "<h1>Charter &amp; Cinders</h1>" +
    '<p id="cc-stage">Starting…</p>' +
    '<progress id="cc-progress" max="100" value="4"></progress>' +
    '<p id="cc-detail">Loading the game.</p>' +
    '<p id="cc-tech" hidden></p>' +
    '<button id="cc-retry" type="button" hidden>Retry</button>' +
    "</div>";
  const style = document.createElement("style");
  style.textContent =
    "#cc-boot{position:fixed;inset:0;z-index:1000000;display:flex;align-items:center;justify-content:center;" +
    "background:#120e0c;color:#ece0c4;font-family:sans-serif;padding:24px;box-sizing:border-box}" +
    "#cc-boot .cc-card{width:min(420px,100%);text-align:center}" +
    "#cc-boot h1{color:#e8c460;font-size:28px;margin:0 0 16px}" +
    "#cc-boot progress{width:100%;height:16px}" +
    "#cc-tech{font-size:12px;color:#c8b89a;margin-top:8px}" +
    "#cc-retry{margin-top:16px;min-height:48px;min-width:140px;font-size:18px;" +
    "background:#483020;color:#ece0c4;border:2px solid #e8c460;border-radius:10px}" +
    "#infobox{display:none !important}";
  document.documentElement.appendChild(style);

  function mount() {
    if (!document.body) return;
    if (!document.getElementById("cc-boot")) document.body.appendChild(overlay);
    const box = document.getElementById("infobox");
    if (box) box.style.display = "none";
  }
  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount);

  let failed = false;
  let stageName = "Downloading the game runtime";

  function isCritical(url) {
    return /\.(wasm|data|whl|apk)(\?|$)/.test(url) || url.indexOf("web.tar.gz") !== -1 || url.indexOf("main.js") !== -1;
  }

  function shortName(url) {
    const clean = String(url).split("?")[0];
    const parts = clean.split("/");
    return parts[parts.length - 1] || clean;
  }
  const stages = { runtime: 15, python: 40, graphics: 70, title: 100 };

  window.ccSetStage = function (name, detail) {
    if (failed) return;
    mount();
    noteActivity();
    stageName = detail || name;
    const stage = document.getElementById("cc-stage");
    const info = document.getElementById("cc-detail");
    const bar = document.getElementById("cc-progress");
    if (stage) stage.textContent = detail || name;
    if (info && name !== "title") info.textContent = "Loading. A slow connection can take a while.";
    if (bar && stages[name]) bar.value = stages[name];
    if (name === "title") {
      window.ccReady = true;
      window.ccWorldStarting = false;
      const boot = document.getElementById("cc-boot");
      if (boot) boot.remove();
    }
  };

  window.ccFail = function (message, step, technical) {
    failed = true;
    window.ccWorldStarting = false;
    mount();
    const boot = document.getElementById("cc-boot");
    if (boot) boot.style.display = "flex";
    const stage = document.getElementById("cc-stage");
    const info = document.getElementById("cc-detail");
    const tech = document.getElementById("cc-tech");
    const retry = document.getElementById("cc-retry");
    const failedStep = step || stageName || "Starting";
    if (stage) stage.textContent = "Could not start: " + failedStep;
    if (info) info.textContent = message || "A download failed or timed out.";
    if (tech) {
      tech.hidden = !technical;
      tech.textContent = technical || "";
    }
    if (retry) retry.hidden = false;
  };

  document.addEventListener("click", function (event) {
    if (event.target && event.target.id === "cc-retry") location.reload();
  });

  window.addEventListener("error", function (event) {
    const target = event.target;
    if (target && (target.src || target.href)) {
      window.ccFail("Could not load " + (target.src || target.href), stageName);
    }
  }, true);

  setInterval(function () {
    if (failed) return;
    const watchingBoot = !window.ccReady;
    const watchingWorld = !!window.ccWorldStarting;
    if (!watchingBoot && !watchingWorld) return;
    const now = Date.now();
    if (inFlight > 0 && now - lastByte > STALL_MS) {
      window.ccFail("The download stopped. Check the connection and retry.", stageName);
      return;
    }
    // A finished download that failed is reported immediately. This idle limit
    // is only for a step that stops moving after the bytes have arrived.
    if (inFlight === 0 && now - lastActivity > IDLE_MS) {
      window.ccFail("This step stopped making progress. Check the connection and retry.", stageName);
    }
  }, 1000);

  function readInsets() {
    const probe = document.createElement("div");
    probe.style.cssText = "position:fixed;visibility:hidden;padding:env(safe-area-inset-top,0px) env(safe-area-inset-right,0px) env(safe-area-inset-bottom,0px) env(safe-area-inset-left,0px)";
    (document.body || document.documentElement).appendChild(probe);
    const style = getComputedStyle(probe);
    const insets = {
      top: parseFloat(style.paddingTop) || 0,
      right: parseFloat(style.paddingRight) || 0,
      bottom: parseFloat(style.paddingBottom) || 0,
      left: parseFloat(style.paddingLeft) || 0,
    };
    probe.remove();
    window.ccInsets = insets;
    return insets;
  }
  window.ccSafeInsets = function () {
    return window.ccInsets || readInsets();
  };
  readInsets();
  window.addEventListener("resize", readInsets);
  window.addEventListener("orientationchange", readInsets);

  window.ccSetStage("runtime", "Downloading the game runtime");

  if ("serviceWorker" in navigator) {
    const hadController = !!navigator.serviceWorker.controller;
    navigator.serviceWorker.addEventListener("controllerchange", function () {
      if (!hadController || window.ccReloadedForUpdate) return;
      window.ccReloadedForUpdate = true;
      location.reload();
    });
    navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).catch(function () {});
    Promise.resolve().then(function () {
      const expected = window.ccCacheName || "";
      if (!expected || !window.caches) return;
      return caches.keys().then(function (keys) {
        const stale = keys.some(function (key) { return key !== expected; });
        if (!stale || sessionStorage.getItem("cc-sw-reset") === expected) return;
        sessionStorage.setItem("cc-sw-reset", expected);
        return navigator.serviceWorker.getRegistrations().then(function (registrations) {
          return Promise.all(registrations.map(function (registration) { return registration.unregister(); }));
        }).then(function () {
          return Promise.all(keys.map(function (key) { return caches.delete(key); }));
        }).then(function () {
          return navigator.serviceWorker.register("sw.js", { updateViaCache: "none" });
        }).then(function () {
          location.reload();
        });
      });
    }).catch(function () {});
  }

  // Fetch the theme in the page. Awaiting fetch() from Python breaks pygbag's loop.
  window.ccThemeState = "idle";
  window.ccStartThemeFetch = function () {
    if (window.ccThemeState !== "idle") return;
    window.ccThemeState = "loading";
    fetch("title.ogg").then(function (response) {
      if (!response.ok) throw new Error("missing theme");
      return response.arrayBuffer();
    }).then(function (buffer) {
      window.ccThemeBytes = new Uint8Array(buffer);
      window.ccThemeState = "ready";
    }).catch(function () {
      window.ccThemeState = "missing";
    });
  };
})();
