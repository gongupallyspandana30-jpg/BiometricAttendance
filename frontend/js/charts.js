// High-DPI vibrant light-theme animated Canvas charts (zero external CDN deps)
function prepCanvas(canvas) {
  const rect = canvas.parentElement.getBoundingClientRect();
  const w = Math.max(200, Math.floor(rect.width));
  const h = Math.max(150, Math.floor(rect.height));
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  canvas.style.width = `${w}px`;
  canvas.style.height = `${h}px`;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w, h };
}

function animate(duration, renderFn) {
  const start = performance.now();
  const tick = (now) => {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3); // easeOutCubic
    renderFn(eased);
    if (t < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

export function drawLineChart(canvas, labels, values, opts = {}) {
  if (!canvas) return;
  const { ctx, w, h } = prepCanvas(canvas);
  const pad = { top: 22, right: 18, bottom: 32, left: 42 };
  const pw = w - pad.left - pad.right;
  const ph = h - pad.top - pad.bottom;
  const color = opts.color || "#2675F5";
  const maxVal = opts.max ?? Math.max(100, ...(values.length ? values : [100]));
  const minVal = opts.min ?? 0;
  const range = Math.max(1, maxVal - minVal);
  const suffix = opts.suffix ?? "%";

  animate(650, (p) => {
    ctx.clearRect(0, 0, w, h);

    // Light crisp grid lines
    ctx.strokeStyle = "rgba(38,59,89,0.08)";
    ctx.lineWidth = 1;
    ctx.font = "600 11px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#71839D";
    ctx.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const val = minVal + (range * i) / 4;
      const y = pad.top + ph - (ph * i) / 4;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillText(`${Math.round(val)}${suffix}`, pad.left - 8, y + 4);
    }

    if (!values.length) {
      ctx.fillStyle = "#71839D";
      ctx.textAlign = "center";
      ctx.font = "600 12px 'Plus Jakarta Sans', sans-serif";
      ctx.fillText("No attendance data yet", w / 2, h / 2);
      return;
    }

    const pts = values.map((v, i) => ({
      x: pad.left + (values.length === 1 ? pw / 2 : (i / (values.length - 1)) * pw),
      y: pad.top + ph - (((v - minVal) / range) * ph) * p,
      v,
      label: labels[i] ?? "",
    }));

    // Gradient area fill
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + ph);
    grad.addColorStop(0, opts.fillStart || "rgba(38,117,245,0.22)");
    grad.addColorStop(0.7, "rgba(18,203,234,0.06)");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pad.top + ph);
    pts.forEach((pt, idx) => {
      if (idx === 0) ctx.lineTo(pt.x, pt.y);
      else {
        const prev = pts[idx - 1];
        const cx = (prev.x + pt.x) / 2;
        ctx.bezierCurveTo(cx, prev.y, cx, pt.y, pt.x, pt.y);
      }
    });
    ctx.lineTo(pts[pts.length - 1].x, pad.top + ph);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // Smooth vibrant line
    ctx.strokeStyle = color;
    ctx.lineWidth = 3;
    ctx.lineCap = "round";
    ctx.beginPath();
    pts.forEach((pt, idx) => {
      if (idx === 0) ctx.moveTo(pt.x, pt.y);
      else {
        const prev = pts[idx - 1];
        const cx = (prev.x + pt.x) / 2;
        ctx.bezierCurveTo(cx, prev.y, cx, pt.y, pt.x, pt.y);
      }
    });
    ctx.stroke();

    // Dots & x labels
    ctx.textAlign = "center";
    const step = Math.max(1, Math.ceil(labels.length / 7));
    pts.forEach((pt, i) => {
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 4, 0, Math.PI * 2);
      ctx.fillStyle = "#FFFFFF";
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = color;
      ctx.stroke();
      if (i % step === 0 || i === pts.length - 1) {
        ctx.fillStyle = "#71839D";
        ctx.font = "600 11px 'Plus Jakarta Sans', sans-serif";
        ctx.fillText(pt.label, pt.x, h - 10);
      }
    });
  });
}

export function drawDoughnutChart(canvas, segments, centerText = "", centerSub = "") {
  if (!canvas) return;
  const { ctx, w, h } = prepCanvas(canvas);
  const cx = w * 0.40;
  const cy = h * 0.5;
  const r = Math.min(w * 0.32, h * 0.38);
  const thickness = Math.max(18, r * 0.32);
  const total = segments.reduce((acc, s) => acc + Math.max(0, s.value), 0) || 1;

  animate(700, (p) => {
    ctx.clearRect(0, 0, w, h);

    // Soft track
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.strokeStyle = "#EAF2FE";
    ctx.lineWidth = thickness;
    ctx.stroke();

    let angle = -Math.PI / 2;
    segments.forEach((seg) => {
      if (seg.value <= 0) return;
      const sweep = (seg.value / total) * Math.PI * 2 * p;
      ctx.beginPath();
      ctx.arc(cx, cy, r, angle + 0.02, angle + Math.max(0.03, sweep - 0.02));
      ctx.strokeStyle = seg.color;
      ctx.lineWidth = thickness;
      ctx.lineCap = "round";
      ctx.stroke();
      angle += (seg.value / total) * Math.PI * 2 * p;
    });

    // Center label
    ctx.textAlign = "center";
    ctx.fillStyle = "#263B59";
    ctx.font = "800 22px 'JetBrains Mono', monospace";
    ctx.fillText(centerText, cx, cy + 5);
    ctx.fillStyle = "#71839D";
    ctx.font = "600 11px 'Plus Jakarta Sans', sans-serif";
    ctx.fillText(centerSub, cx, cy + 22);

    // Right legend
    const lx = w * 0.70;
    let ly = cy - (segments.length * 30) / 2 + 12;
    ctx.textAlign = "left";
    segments.forEach((seg) => {
      ctx.fillStyle = seg.color;
      ctx.beginPath();
      ctx.arc(lx, ly - 4, 5.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#263B59";
      ctx.font = "700 12px 'Plus Jakarta Sans', sans-serif";
      ctx.fillText(`${seg.label}`, lx + 13, ly);
      ctx.fillStyle = "#71839D";
      ctx.font = "600 11px 'JetBrains Mono', monospace";
      ctx.fillText(`${seg.value}`, lx + 13, ly + 14);
      ly += 34;
    });
  });
}

export function drawBarChart(canvas, labels, values, opts = {}) {
  if (!canvas) return;
  const { ctx, w, h } = prepCanvas(canvas);
  const pad = { top: 24, right: 16, bottom: 36, left: 40 };
  const pw = w - pad.left - pad.right;
  const ph = h - pad.top - pad.bottom;
  const maxVal = opts.max ?? Math.max(10, ...(values.length ? values : [10]));
  const suffix = opts.suffix ?? "";
  const colors = opts.colors || ["#2675F5", "#12CBEA", "#8055F5", "#16BD85", "#FFB547", "#F45F83"];

  animate(650, (p) => {
    ctx.clearRect(0, 0, w, h);

    ctx.strokeStyle = "rgba(38,59,89,0.08)";
    ctx.lineWidth = 1;
    ctx.font = "600 11px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#71839D";
    ctx.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const val = (maxVal * i) / 4;
      const y = pad.top + ph - (ph * i) / 4;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillText(`${Math.round(val)}${suffix}`, pad.left - 8, y + 4);
    }

    if (!values.length) {
      ctx.fillStyle = "#71839D";
      ctx.textAlign = "center";
      ctx.font = "600 12px 'Plus Jakarta Sans', sans-serif";
      ctx.fillText("No data yet", w / 2, h / 2);
      return;
    }

    const slot = pw / values.length;
    const barW = Math.min(46, slot * 0.56);

    values.forEach((v, i) => {
      const bh = Math.max(3, ((v / maxVal) * ph) * p);
      const x = pad.left + i * slot + (slot - barW) / 2;
      const y = pad.top + ph - bh;
      const c = colors[i % colors.length];
      ctx.fillStyle = c;
      const r = Math.min(8, barW / 3);
      ctx.beginPath();
      ctx.roundRect(x, y, barW, bh, [r, r, 0, 0]);
      ctx.fill();

      ctx.fillStyle = "#263B59";
      ctx.font = "700 10.5px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.fillText(`${Math.round(v)}${suffix}`, x + barW / 2, y - 6);

      ctx.fillStyle = "#71839D";
      ctx.font = "600 11px 'Plus Jakarta Sans', sans-serif";
      ctx.fillText(labels[i] ?? "", x + barW / 2, h - 12);
    });
  });
}

export function drawMultiBarChart(canvas, labels, seriesA, seriesB, labelA = "Present", labelB = "Absent") {
  if (!canvas) return;
  const { ctx, w, h } = prepCanvas(canvas);
  const pad = { top: 28, right: 16, bottom: 34, left: 36 };
  const pw = w - pad.left - pad.right;
  const ph = h - pad.top - pad.bottom;
  const maxVal = Math.max(10, ...seriesA, ...seriesB);

  animate(650, (p) => {
    ctx.clearRect(0, 0, w, h);

    // Legend
    ctx.font = "700 11px 'Plus Jakarta Sans', sans-serif";
    ctx.textAlign = "left";
    ctx.fillStyle = "#2675F5";
    ctx.beginPath(); ctx.roundRect(pad.left, 5, 11, 11, 3); ctx.fill();
    ctx.fillStyle = "#263B59";
    ctx.fillText(labelA, pad.left + 16, 14);
    ctx.fillStyle = "#F45F83";
    ctx.beginPath(); ctx.roundRect(pad.left + 86, 5, 11, 11, 3); ctx.fill();
    ctx.fillStyle = "#263B59";
    ctx.fillText(labelB, pad.left + 102, 14);

    ctx.strokeStyle = "rgba(38,59,89,0.08)";
    ctx.font = "600 11px 'JetBrains Mono', monospace";
    ctx.fillStyle = "#71839D";
    ctx.textAlign = "right";
    for (let i = 0; i <= 4; i++) {
      const val = (maxVal * i) / 4;
      const y = pad.top + ph - (ph * i) / 4;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillText(`${Math.round(val)}`, pad.left - 8, y + 4);
    }

    if (!labels.length) {
      ctx.fillStyle = "#71839D";
      ctx.textAlign = "center";
      ctx.font = "600 12px 'Plus Jakarta Sans', sans-serif";
      ctx.fillText("No data yet", w / 2, h / 2);
      return;
    }

    const slot = pw / labels.length;
    const bw = Math.min(20, slot * 0.34);

    labels.forEach((lbl, i) => {
      const cx = pad.left + i * slot + slot / 2;
      const hA = Math.max(2, ((seriesA[i] / maxVal) * ph) * p);
      const hB = Math.max(2, ((seriesB[i] / maxVal) * ph) * p);
      ctx.fillStyle = "#2675F5";
      ctx.beginPath();
      ctx.roundRect(cx - bw - 2, pad.top + ph - hA, bw, hA, [5, 5, 0, 0]);
      ctx.fill();
      ctx.fillStyle = "#F45F83";
      ctx.beginPath();
      ctx.roundRect(cx + 2, pad.top + ph - hB, bw, hB, [5, 5, 0, 0]);
      ctx.fill();
      ctx.fillStyle = "#71839D";
      ctx.font = "600 10.5px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.fillText(lbl, cx, h - 12);
    });
  });
}

export function drawPixelMatrixCanvas(canvas, matrix16) {
  if (!canvas || !matrix16 || !matrix16.length) return;
  const rows = matrix16.length;
  const cols = matrix16[0].length;
  const size = Math.min(canvas.width, canvas.height);
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const cw = size / cols;
  const ch = size / rows;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const v = Math.max(0, Math.min(255, matrix16[r][c]));
      const ratio = v / 255;
      // Vibrant light-to-blue-to-cyan heatmap
      const red = Math.round(235 - ratio * 197);
      const green = Math.round(244 - ratio * 127);
      const blue = Math.round(255 - ratio * 10);
      ctx.fillStyle = `rgb(${red},${green},${blue})`;
      ctx.fillRect(c * cw, r * ch, cw + 0.5, ch + 0.5);
    }
  }
}
