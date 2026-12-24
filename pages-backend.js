// Static-hosting build only: answers the page's /api requests from the Python backend running in a
// web worker instead of from a server. Loaded before scripts/main.js by scripts/build_site.py.
(() => {
  const worker = new Worker(new URL("backend-worker.js", document.currentScript.src), { type: "module" });
  const realFetch = window.fetch.bind(window);
  const pending = new Map();
  let nextId = 0;
  let fatal = null;

  const failure = (message) =>
    JSON.stringify({ error: { type: "BrowserBackendError", message: `The in-browser Python backend failed: ${message}. Check your connection and reload the page.` } });
  const respond = (text, status) => new Response(text, { status, headers: { "Content-Type": "application/json" } });

  function fail(message) {
    fatal = message;
    showProgress(null);
    for (const resolve of pending.values()) resolve(respond(failure(message), 503));
    pending.clear();
  }

  function showProgress(text) {
    const chip = document.getElementById("backend-status");
    if (text && chip) {
      chip.textContent = text;
      chip.title = "This page runs its Python backend in your browser. The first visit downloads it and can take up to a minute; later visits are faster.";
    }
    const list = document.getElementById("preset-list");
    let note = document.getElementById("pages-loading");
    if (!text) note?.remove();
    else if (list && !note) {
      note = document.createElement("p");
      note.id = "pages-loading";
      note.className = "hint";
      note.textContent = "Loading Python and the model into your browser. The first visit can take up to a minute; later visits are faster.";
      list.before(note);
    }
  }

  worker.onmessage = ({ data }) => {
    if ("progress" in data) return showProgress(data.progress);
    if (data.fatal) return fail(data.fatal);
    const resolve = pending.get(data.id);
    pending.delete(data.id);
    resolve?.(data.error ? respond(failure(data.error), 500) : respond(data.text, data.status));
  };
  worker.onerror = (event) => fail(event.message || "it could not be downloaded");

  window.fetch = (input, init = {}) => {
    if (typeof input !== "string" || !input.startsWith("/api")) return realFetch(input, init);
    if (fatal) return Promise.resolve(respond(failure(fatal), 503));
    // The caller's abort signal is its server timeout; it does not apply to the one-off download.
    return new Promise((resolve) => {
      const id = ++nextId;
      pending.set(id, resolve);
      worker.postMessage({ id, method: init.method ?? "GET", target: input, body: init.body });
    });
  };
})();
