// HTTP client for the FusionML backend. Every failure becomes an ApiError with the backend's
// {error: {type, message}} fields, or a NetworkError/Timeout when the server cannot be reached.

export class ApiError extends Error {
  constructor(status, type, message, details = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.type = type;
    this.details = details;
  }
}

export function createApi({ base = "", fetchImpl = globalThis.fetch?.bind(globalThis), timeoutMs = 20000 } = {}) {
  async function request(method, path, body) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    let response;
    try {
      response = await fetchImpl(`${base}/api${path}`, {
        method,
        headers: body === undefined ? { Accept: "application/json" } : { Accept: "application/json", "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (err) {
      if (err?.name === "AbortError") throw new ApiError(0, "Timeout", `The server did not answer within ${timeoutMs / 1000} s.`);
      throw new ApiError(0, "NetworkError", "Cannot reach the FusionML backend. Is the server running (python -m uvicorn backend.main:app)?");
    } finally {
      clearTimeout(timer);
    }
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      throw new ApiError(response.status, "BadResponse", `The server answered ${response.status} without valid JSON.`);
    }
    if (!response.ok) {
      const e = payload?.error;
      if (e) throw new ApiError(response.status, e.type ?? "Error", e.message ?? "Request failed", e.details ?? null);
      throw new ApiError(response.status, "Error", `Request failed with HTTP ${response.status}.`);
    }
    return payload;
  }

  const get = (path) => request("GET", path);
  const post = (path, body) => request("POST", path, body);
  const qs = (params) => new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null)).toString();

  return {
    health: () => get("/health"),
    elements: () => get("/elements"),
    nuclides: (Z, measuredOnly = false) => get(`/nuclides?${qs({ Z, measured_only: measuredOnly })}`),
    nuclide: (label) => get(`/nuclides/${encodeURIComponent(label)}`),
    particles: () => get("/particles"),
    reactions: () => get("/supported-reactions"),
    analyseReaction: (body) => post("/physics/reaction", body),
    qValue: (body) => post("/physics/q-value", body),
    convertEnergy: (body) => post("/physics/convert-energy", body),
    predict: (body) => post("/ml/predict", body),
    modelInfo: () => get("/ml/model-info"),
    metrics: () => get("/ml/metrics"),
    plotData: (body) => post("/ml/plot-data", body),
    dataSources: () => get("/data/sources"),
    dataAvailable: () => get("/data/available"),
    getConfig: () => get("/config"),
    putConfig: (config) => request("PUT", "/config", config),
    scene: (config) => post("/visualization/config", config),
  };
}

// Same origin by default. A page served elsewhere can set window.FUSIONML_API_BASE (the backend
// must then allow that origin with FUSIONML_CORS_ORIGINS).
export const api = createApi({ base: globalThis.FUSIONML_API_BASE ?? "" });
