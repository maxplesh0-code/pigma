const { BASE, fal } = require("./_fal");
module.exports = async (req, res) => {
  const id = String(req.query.id || "").replace(/[^a-zA-Z0-9-]/g, "");
  if (!id) return res.status(400).json({ error: "id required" });
  const s = await fal(req, `${BASE}/requests/${id}/status`);
  if (s.status >= 400) return res.status(s.status).json(s.body);
  if (s.body.status !== "COMPLETED") return res.json({ status: s.body.status, position: s.body.queue_position });
  const r = await fal(req, `${BASE}/requests/${id}`);
  res.status(r.status).json({ status: "COMPLETED", result: r.body });
};
