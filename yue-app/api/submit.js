const { BASE, fal } = require("./_fal");
module.exports = async (req, res) => {
  if (req.method !== "POST") return res.status(405).json({ error: "POST only" });
  const { genres, lyrics } = req.body || {};
  if (!genres || !lyrics) return res.status(400).json({ error: "Genres and lyrics required" });
  const out = await fal(req, BASE, { method: "POST", body: JSON.stringify({ genres, lyrics }) });
  res.status(out.status).json(out.body);
};
