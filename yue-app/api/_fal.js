const BASE = "https://queue.fal.run/fal-ai/yue";
function key(req) {
  return req.headers["x-fal-key"] || process.env.FAL_KEY || "";
}
async function fal(req, url, opts = {}) {
  const k = key(req);
  if (!k) return { status: 401, body: { error: "No fal.ai key. Paste one in the app or set FAL_KEY on Vercel." } };
  const r = await fetch(url, { ...opts, headers: { "Content-Type": "application/json", Authorization: "Key " + k } });
  const text = await r.text();
  let body; try { body = JSON.parse(text); } catch { body = { error: text }; }
  return { status: r.status, body };
}
module.exports = { BASE, fal };
