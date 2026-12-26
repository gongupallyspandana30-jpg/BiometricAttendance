// Reusable Matrix bracket, heatmap, and step-by-step rendering helpers
import { escapeHtml } from "./api.js";

export function fmtNum(v) {
  const n = Number(v);
  if (!isFinite(n)) return "—";
  if (Math.abs(n) < 1e-8) return "0";
  if (Math.abs(n - Math.round(n)) < 1e-5) return String(Math.round(n));
  return n.toFixed(3).replace(/\.?0+$/, "");
}

export function renderMatrixBracket(mat, opts = {}) {
  if (!mat || !mat.length) return `<span class="text-muted">[empty]</span>`;
  const rows = mat.length;
  const cols = mat[0].length;
  const splitAt = opts.augmentedSplit ?? -1;
  const cells = [];

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const cls = [];
      if (opts.highlightDiag && r === c) cls.push("pivot");
      if (splitAt > 0 && c === splitAt) cls.push("matrix-divider");
      cells.push(`<span class="${cls.join(" ")}">${fmtNum(mat[r][c])}</span>`);
    }
  }

  return `
    <div class="matrix-block">
      <div class="matrix-bracket-l"></div>
      <div class="matrix-grid" style="grid-template-columns:repeat(${cols}, auto);">${cells.join("")}</div>
      <div class="matrix-bracket-r"></div>
    </div>
  `;
}

export function renderHeatmapTable(mat, rowLabels = [], colLabels = [], mode = "signed") {
  if (!mat || !mat.length) return `<div class="text-muted">No matrix values.</div>`;
  const cols = mat[0].length;

  const head = colLabels.length
    ? `<thead><tr><th></th>${colLabels.map((l) => `<th>${escapeHtml(String(l).slice(-6))}</th>`).join("")}</tr></thead>`
    : "";

  const body = mat
    .map((row, r) => {
      const rl = rowLabels[r] ? `<th>${escapeHtml(String(rowLabels[r]).slice(-7))}</th>` : "";
      const tds = row
        .map((v) => {
          const n = Number(v);
          let bg = "rgba(0,229,255,0.08)";
          let color = "#F3F6FF";
          if (mode === "binary") {
            bg = n >= 1 ? "rgba(32,214,162,0.45)" : "rgba(255,92,124,0.22)";
            color = n >= 1 ? "#E9FFF8" : "#FF9EB0";
          } else if (mode === "gram") {
            const clamped = Math.max(-1, Math.min(1, n));
            if (clamped >= 0) {
              bg = `rgba(0,229,255,${(0.08 + clamped * 0.56).toFixed(2)})`;
            } else {
              bg = `rgba(155,92,255,${(0.08 + Math.abs(clamped) * 0.5).toFixed(2)})`;
            }
          } else {
            const clamped = Math.max(-1, Math.min(1, n * 3.0));
            bg = clamped >= 0
              ? `rgba(0,229,255,${(0.06 + clamped * 0.5).toFixed(2)})`
              : `rgba(155,92,255,${(0.06 + Math.abs(clamped) * 0.48).toFixed(2)})`;
          }
          return `<td style="background:${bg};color:${color}">${mode === "binary" ? n : n.toFixed(2)}</td>`;
        })
        .join("");
      return `<tr>${rl}${tds}</tr>`;
    })
    .join("");

  return `<div class="heatmap-wrap"><table class="heatmap-table">${head}<tbody>${body}</tbody></table></div>`;
}
