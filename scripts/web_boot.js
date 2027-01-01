/* Boot overlay, local runtime redirect, staged progress and Retry. */
(function () {
  const STEP_TIMEOUT_MS = 60000;
  const CDN_HOST = "https://pygame-web.github.io/cdn/";

  function localCdn(url) {
    if (typeof url !== "string") return url;
    if (url.indexOf(CDN_HOST) === 0) {
      return new URL(url.slice(CDN_HOST.length), new URL("cdn/", location.href)).href;
    }
    return url.replace("/cdn//", "/cdn/");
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
    if (typeof input === "string") {
      return originalFetch(localCdn(input), signed);
    }
    if (input && typeof input.url === "string") {
      const rewritten = localCdn(input.url);
      const request = new Request(rewritten, input);
      return originalFetch(request, signed);
    }
    return originalFetch(input, signed);
  };

  const overlay = document.createElement("div");
  overlay.id = "cc-boot";
  overlay.innerHTML =
    '<div class="cc-card">' +
    "<h1>Charter &amp; Cinders</h1>" +
    '<p id="cc-stage">Starting…</p>' +
    '<progress id="cc-progress" max="100" value="4"></progress>' +
    '<p id="cc-detail">Loading the game.</p>' +
    '<button id="cc-retry" type="button" hidden>Retry</button>' +
    "</div>";
  const style = document.createElement("style");
  style.textContent =
    "#cc-boot{position:fixed;inset:0;z-index:40;display:flex;align-items:center;justify-content:center;" +
    "background:#120e0c;color:#ece0c4;font-family:sans-serif;padding:24px;box-sizing:border-box}" +
    "#cc-boot .cc-card{width:min(420px,100%);text-align:center}" +
    "#cc-boot h1{color:#e8c460;font-size:28px;margin:0 0 16px}" +
    "#cc-boot progress{width:100%;height:16px}" +
    "#cc-retry{margin-top:16px;min-height:48px;min-width:140px;font-size:18px;" +
    "background:#483020;color:#ece0c4;border:2px solid #e8c460;border-radius:10px}";
  document.documentElement.appendChild(style);

  function mount() {
    if (!document.body) return;
    if (!document.getElementById("cc-boot")) document.body.appendChild(overlay);
  }
  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount);

  let stageStarted = Date.now();
  let failed = false;
  let stageName = "Starting";
  const stages = { runtime: 15, python: 40, graphics: 70, title: 100 };

  window.ccSetStage = function (name, detail) {
    if (failed) return;
    mount();
    stageStarted = Date.now();
    stageName = detail || name;
    const stage = document.getElementById("cc-stage");
    const info = document.getElementById("cc-detail");
    const bar = document.getElementById("cc-progress");
    if (stage) stage.textContent = detail || name;
    if (info) info.textContent = "This step can take up to a minute on a slow connection.";
    if (bar && stages[name]) bar.value = stages[name];
    if (name === "title") {
      window.ccReady = true;
      const boot = document.getElementById("cc-boot");
      if (boot) boot.remove();
    }
  };

  window.ccFail = function (message, step) {
    failed = true;
    mount();
    const stage = document.getElementById("cc-stage");
    const info = document.getElementById("cc-detail");
    const retry = document.getElementById("cc-retry");
    const failedStep = step || stageName || "Starting";
    if (stage) stage.textContent = "Could not start: " + failedStep;
    if (info) info.textContent = message || "A download failed or timed out.";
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
    if (failed || window.ccReady) return;
    if (Date.now() - stageStarted > STEP_TIMEOUT_MS) {
      window.ccFail("This step took longer than a minute. Check the connection and retry.", stageName);
    }
  }, 1000);

  const warm = [
    "cdn/0.9.3/pythons.js",
    "cdn/0.9.3/cpython312/main.js",
    "cdn/0.9.3/cpython312/main.wasm",
    "cdn/0.9.3/cpython312/main.data",
    "cdn/index-0.9.3-cp312.json",
    "cdn/cp312/pygame_ce-2.5.7-cp312-cp312-wasm32_bi_emscripten.whl",
    "web.tar.gz",
  ];
  window.ccSetStage("runtime", "Downloading the game runtime");
  Promise.all(warm.map(function (path) {
    return originalFetch(path, { credentials: "same-origin" }).then(function (response) {
      const type = response.headers.get("content-type") || "";
      if (!response.ok || type.indexOf("text/html") !== -1) throw new Error(path);
      return response.arrayBuffer();
    });
  })).then(function () {
    window.ccSetStage("python", "Starting Python");
  }).catch(function (error) {
    window.ccFail("Could not download " + (error && error.message ? error.message : "the game files") + ".", stageName);
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("sw.js").catch(function () {});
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
