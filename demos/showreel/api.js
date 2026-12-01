// The showreel's ramen ai calls. Payloads come from payloads.json; serve.py makes the real
// call (POST /api/evaluate) so the API key never reaches the page. When live calls are off,
// fail, time out, or disagree with the scene, the page shows the recorded real response for
// that chapter and labels it "recorded".

const TIMEOUT_MS = 12000;

let payloads = null;
let recorded = {};
let live = false;

export async function loadCalls() {
  payloads = await (await fetch("payloads.json")).json();
  try {
    recorded = await (await fetch("recorded.json")).json();
  } catch {
    recorded = {};
  }
  const forceRecorded = new URLSearchParams(location.search).has("recorded");
  if (!forceRecorded) {
    try {
      const status = await (await fetch("api/status")).json();
      live = status.live === true;
    } catch {
      live = false;
    }
  }
  return { live };
}

export function callFor(id) {
  const call = payloads?.calls?.[id];
  if (!call) return null;
  return { id, ...call, bundleInfo: payloads.bundles[call.bundle] };
}

function fallback(id, why) {
  const r = recorded[id];
  if (!r) return { id, source: "missing", allowed: callFor(id)?.expect === "allow", policies: [], steering: [], why };
  return { ...r, source: "recorded", why };
}

// Never rejects: always resolves to a result the scene can show.
export async function evaluate(id) {
  if (!live) return fallback(id, "live calls off");
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
  try {
    const res = await fetch("api/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
      signal: ctl.signal,
    });
    const body = await res.json();
    if (!body.ok) return fallback(id, body.error || `HTTP ${res.status}`);
    const expected = callFor(id).expect === "allow";
    if (body.result.allowed !== expected) {
      console.warn(`live verdict for ${id} differs from the scene; showing the recorded one`, body.result);
      return fallback(id, "live verdict differed from the scene");
    }
    return body.result;
  } catch (e) {
    return fallback(id, e.name === "AbortError" ? "timed out" : String(e));
  } finally {
    clearTimeout(timer);
  }
}
