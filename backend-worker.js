// Runs the FusionML Python backend inside the browser with Pyodide (Python compiled to WebAssembly).
// Pyodide checks every package against the SHA-256 in its lock file.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const BUNDLE = "backend-ebf64b638e62.zip"; // filled in by scripts/build_site.py
const progress = (text) => postMessage({ progress: text });

async function start() {
  progress("Downloading Python…");
  // Fetch the app bundle while Python and its libraries download.
  const bundle = fetch(new URL(BUNDLE, import.meta.url)).then((r) => {
    if (!r.ok) throw new Error(`${BUNDLE}: HTTP ${r.status}`);
    return r.arrayBuffer();
  });
  bundle.catch(() => {}); // reported when awaited below
  const py = await loadPyodide();
  progress("Downloading scientific libraries…");
  await py.loadPackage(["fastapi", "pandas", "scipy", "scikit-learn", "joblib", "tzdata"], { messageCallback: () => {} });
  progress("Starting the backend…");
  py.unpackArchive(await bundle, "zip", { extractDir: "/app" });
  py.runPython(`
import os, sys
os.chdir("/app")
sys.path.insert(0, "/app")
import bridge
bridge.use_inline_threads()
from backend.main import app
async def _call(method, target, body):
    return list(await bridge.call(app, method, target, body))
`);
  const call = py.globals.get("_call");
  progress(null);
  return async (method, target, body) => {
    const result = await call(method, target, body);
    const [status, text] = result.toJs();
    result.destroy();
    return { status, text };
  };
}

const ready = start();
ready.catch((err) => postMessage({ fatal: String(err?.message ?? err) }));

onmessage = async ({ data: { id, method, target, body } }) => {
  try {
    postMessage({ id, ...(await (await ready)(method, target, body)) });
  } catch (err) {
    postMessage({ id, error: String(err?.message ?? err) });
  }
};
