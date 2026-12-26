// Standalone Academic Matrix Calculator — Connected to backend/matrix_engine.py
import { api, escapeHtml, showToast } from "../api.js";
import { ICONS } from "../icons.js";
import { fmtNum, renderMatrixBracket } from "../matrix-ui.js";

const OPERATIONS = [
  { id: "add", label: "Addition (A + B)", needsB: true },
  { id: "subtract", label: "Subtraction (A − B)", needsB: true },
  { id: "multiply", label: "Multiplication (A × B)", needsB: true },
  { id: "scalar", label: "Scalar Multiplication (α·A)", needsScalar: true },
  { id: "transpose", label: "Transpose (Aᵀ)" },
  { id: "determinant", label: "Determinant det(A)" },
  { id: "cofactor_adjoint", label: "Minors, Cofactors & Adjoint" },
  { id: "inverse_adjoint", label: "Inverse (Adjoint Method)" },
  { id: "inverse", label: "Inverse (Gauss-Jordan)" },
];

export async function renderMatrixCalculator(container) {
  let rowsA = 3, colsA = 3, rowsB = 3, colsB = 3;
  let matA = [[2, 1, -1], [-3, -1, 2], [-2, 1, 2]];
  let matB = [[1, 0, 2], [0, 1, -1], [2, 1, 0]];
  let op = "determinant";
  let scalar = 2;

  function resize(mat, r, c, fillIdentity = false) {
    const out = [];
    for (let i = 0; i < r; i++) {
      const row = [];
      for (let j = 0; j < c; j++) {
        if (fillIdentity) row.push(i === j ? 1 : 0);
        else row.push(mat[i]?.[j] ?? 0);
      }
      out.push(row);
    }
    return out;
  }

  function renderGrid(mat, prefix) {
    const cols = mat[0].length;
    return `
      <div style="display:grid;grid-template-columns:repeat(${cols}, minmax(52px, 1fr));gap:6px;">
        ${mat.map((row, r) => row.map((val, c) => `
          <input type="number" step="any" class="input mono" data-mat="${prefix}" data-r="${r}" data-c="${c}" value="${val}" style="text-align:center;padding:7px 4px;font-size:13px;" />
        `).join("")).join("")}
      </div>
    `;
  }

  function renderResult(res) {
    const props = res.properties || {};
    const stepList = (res.steps || []).map((s) => `<li style="margin-bottom:4px;">${escapeHtml(s)}</li>`).join("");
    let bodyHtml = "";

    if (res.scalar_result != null) {
      bodyHtml += `<div style="padding:14px;border-radius:12px;background:var(--blue-soft);border:1px solid rgba(38,117,245,0.25);margin-bottom:12px;display:flex;align-items:center;justify-content:space-between;">
        <span style="font-weight:700;color:var(--text-secondary);">det(A)</span>
        <span class="mono" style="font-size:24px;font-weight:800;color:var(--blue);">${fmtNum(res.scalar_result)}</span>
      </div>`;
      if (res.singular) {
        bodyHtml += `<div class="auth-status error" style="margin-bottom:12px;">${ICONS.alert} <span>Matrix is <strong>SINGULAR</strong> (det(A) = 0) — not invertible.</span></div>`;
      }
    } else if (res.invertible === false) {
      bodyHtml += `<div class="auth-status error" style="margin-bottom:12px;">${ICONS.alert} <span>Matrix is <strong>SINGULAR</strong> (det(A) = 0) — inverse does not exist.</span></div>`;
    } else if (Array.isArray(res.result)) {
      bodyHtml += `<div style="margin-bottom:12px;overflow-x:auto;">${renderMatrixBracket(res.result, { highlightDiag: true })}</div>`;
    }

    if (res.minors) {
      bodyHtml += `<div class="grid grid-2" style="margin-bottom:12px;">
        <div style="padding:10px;border-radius:10px;background:var(--bg-soft);border:1px solid var(--border);overflow-x:auto;">
          <div style="font-size:11px;font-weight:700;color:var(--text-muted);margin-bottom:6px;">MINORS (M)</div>${renderMatrixBracket(res.minors)}
        </div>
        <div style="padding:10px;border-radius:10px;background:var(--bg-soft);border:1px solid var(--border);overflow-x:auto;">
          <div style="font-size:11px;font-weight:700;color:var(--text-muted);margin-bottom:6px;">COFACTORS (C)</div>${renderMatrixBracket(res.cofactors)}
        </div>
      </div>`;
    }
    if (res.adjoint) {
      bodyHtml += `<div style="padding:10px;border-radius:10px;background:var(--bg-soft);border:1px solid var(--border);margin-bottom:12px;overflow-x:auto;">
        <div style="font-size:11px;font-weight:700;color:var(--text-muted);margin-bottom:6px;">ADJOINT adj(A) = Cᵀ</div>${renderMatrixBracket(res.adjoint)}
      </div>`;
    }
    if (res.gauss_jordan_steps?.length) {
      bodyHtml += `<div style="margin-bottom:12px;">
        <div style="font-size:11px;font-weight:700;color:var(--text-muted);margin-bottom:6px;">GAUSS-JORDAN STEPS ([A | I] → [I | A⁻¹])</div>
        <div style="display:flex;flex-direction:column;gap:8px;max-height:240px;overflow-y:auto;">
          ${res.gauss_jordan_steps.map((st, idx) => `
            <div style="padding:8px 10px;border-radius:10px;background:var(--bg-soft);border:1px solid var(--border);overflow-x:auto;">
              <div style="font-size:11.5px;font-weight:700;margin-bottom:4px;">${idx === 0 ? "Start" : `Step ${idx}`}: ${escapeHtml(st.label || st.description || "")}</div>
              ${st.matrix ? renderMatrixBracket(st.matrix, { augmentedSplit: matA.length }) : ""}
            </div>
          `).join("")}
        </div>
      </div>`;
    }

    const propTags = [
      props.shape ? `${props.shape}` : null,
      props.rank != null ? `Rank: ${props.rank}` : null,
      props.trace != null ? `Trace: ${fmtNum(props.trace)}` : null,
      props.is_identity ? "Identity Matrix" : null,
      props.is_symmetric ? "Symmetric" : null,
    ].filter(Boolean);

    return `
      <div style="margin-bottom:8px;">
        <div style="font-weight:800;font-size:15px;">${escapeHtml(res.operation || "")}</div>
        <div class="mono text-muted" style="font-size:12px;margin-top:2px;">${escapeHtml(res.formula || "")}</div>
      </div>
      ${bodyHtml}
      ${propTags.length ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px;">${propTags.map((t) => `<span class="badge badge-cyan">${escapeHtml(t)}</span>`).join("")}</div>` : ""}
      ${stepList ? `<div style="padding:12px;border-radius:10px;background:var(--bg-soft);border:1px solid var(--border);font-size:12.5px;color:var(--text-secondary);">
        <div style="font-weight:700;margin-bottom:6px;color:var(--text-primary);">Step-by-Step Explanation</div>
        <ol style="margin:0;padding-left:18px;">${stepList}</ol>
      </div>` : ""}
    `;
  }

  function render() {
    const meta = OPERATIONS.find((o) => o.id === op) || OPERATIONS[0];
    container.innerHTML = `
      <div class="grid grid-sidebar-split">
        <div style="display:flex;flex-direction:column;gap:16px;">
          <div class="card">
            <div class="card-header">
              <div>
                <div class="card-title">${ICONS.calc} Matrix Calculator</div>
                <div class="card-subtitle">Standalone academic tool — supports matrices up to 6×6 with step-by-step explanations.</div>
              </div>
              <select id="mc-op" class="select" style="width:240px;">
                ${OPERATIONS.map((o) => `<option value="${o.id}" ${o.id === op ? "selected" : ""}>${escapeHtml(o.label)}</option>`).join("")}
              </select>
            </div>

            <div class="grid grid-2" style="gap:16px;margin-bottom:14px;">
              <div>
                <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;flex-wrap:wrap;gap:6px;">
                  <strong>Matrix A</strong>
                  <div style="display:flex;gap:4px;align-items:center;">
                    <select id="mc-ra" class="select" style="width:58px;padding:4px 6px;">${[1, 2, 3, 4, 5, 6].map((n) => `<option value="${n}" ${rowsA === n ? "selected" : ""}>${n}</option>`).join("")}</select>
                    <span class="text-muted">×</span>
                    <select id="mc-ca" class="select" style="width:58px;padding:4px 6px;">${[1, 2, 3, 4, 5, 6].map((n) => `<option value="${n}" ${colsA === n ? "selected" : ""}>${n}</option>`).join("")}</select>
                    <button class="btn btn-sm" id="mc-id-a" title="Fill Identity">I</button>
                  </div>
                </div>
                ${renderGrid(matA, "A")}
              </div>

              ${meta.needsB ? `
                <div>
                  <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;flex-wrap:wrap;gap:6px;">
                    <strong>Matrix B</strong>
                    <div style="display:flex;gap:4px;align-items:center;">
                      <select id="mc-rb" class="select" style="width:58px;padding:4px 6px;">${[1, 2, 3, 4, 5, 6].map((n) => `<option value="${n}" ${rowsB === n ? "selected" : ""}>${n}</option>`).join("")}</select>
                      <span class="text-muted">×</span>
                      <select id="mc-cb" class="select" style="width:58px;padding:4px 6px;">${[1, 2, 3, 4, 5, 6].map((n) => `<option value="${n}" ${colsB === n ? "selected" : ""}>${n}</option>`).join("")}</select>
                      <button class="btn btn-sm" id="mc-id-b" title="Fill Identity">I</button>
                    </div>
                  </div>
                  ${renderGrid(matB, "B")}
                </div>
              ` : meta.needsScalar ? `
                <div class="field" style="justify-content:center;">
                  <label>Scalar Value (α)</label>
                  <input id="mc-scalar" type="number" step="any" class="input mono" value="${scalar}" style="max-width:160px;font-size:16px;" />
                </div>
              ` : `<div style="display:flex;align-items:center;justify-content:center;padding:18px;border-radius:12px;background:var(--bg-soft);border:1px dashed var(--border);font-size:12.5px;color:var(--text-muted);text-align:center;">Single-matrix operation — edit Matrix A and click Calculate.</div>`}
            </div>

            <div style="display:flex;justify-content:flex-end;gap:10px;">
              <button class="btn" id="mc-singular-preset">Load Singular Example</button>
              <button class="btn btn-primary" id="mc-calc-btn">${ICONS.calc} Calculate</button>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><div class="card-title">Result &amp; Derivation</div></div>
          <div id="mc-result" class="text-muted" style="font-size:13px;">Choose an operation and click <strong>Calculate</strong> to see the result and step-by-step mathematical explanation.</div>
        </div>
      </div>
    `;

    container.querySelectorAll("[data-mat]").forEach((inp) => {
      inp.oninput = (e) => {
        const target = e.target.dataset.mat === "A" ? matA : matB;
        target[Number(e.target.dataset.r)][Number(e.target.dataset.c)] = Number(e.target.value) || 0;
      };
    });

    container.querySelector("#mc-op").onchange = (e) => { op = e.target.value; render(); };
    container.querySelector("#mc-ra").onchange = (e) => { rowsA = Number(e.target.value); matA = resize(matA, rowsA, colsA); render(); };
    container.querySelector("#mc-ca").onchange = (e) => { colsA = Number(e.target.value); matA = resize(matA, rowsA, colsA); render(); };
    container.querySelector("#mc-id-a").onclick = () => { matA = resize(matA, rowsA, colsA, true); render(); };
    const rb = container.querySelector("#mc-rb"); if (rb) rb.onchange = (e) => { rowsB = Number(e.target.value); matB = resize(matB, rowsB, colsB); render(); };
    const cb = container.querySelector("#mc-cb"); if (cb) cb.onchange = (e) => { colsB = Number(e.target.value); matB = resize(matB, rowsB, colsB); render(); };
    const idb = container.querySelector("#mc-id-b"); if (idb) idb.onclick = () => { matB = resize(matB, rowsB, colsB, true); render(); };
    const sc = container.querySelector("#mc-scalar"); if (sc) sc.oninput = (e) => { scalar = Number(e.target.value) || 0; };
    container.querySelector("#mc-singular-preset").onclick = () => {
      rowsA = 3; colsA = 3;
      matA = [[1, 2, 3], [2, 4, 6], [1, 1, 1]];
      render();
    };

    container.querySelector("#mc-calc-btn").onclick = async () => {
      const box = container.querySelector("#mc-result");
      box.innerHTML = `<span class="spinner"></span> Computing...`;
      try {
        const res = await api("/api/matrix/calculate", {
          method: "POST",
          body: {
            operation: op,
            matrix_a: matA,
            matrix_b: meta.needsB ? matB : null,
            scalar,
          },
        });
        box.innerHTML = renderResult(res);
      } catch (err) {
        box.innerHTML = `<div class="auth-status error">${ICONS.xCircle} <span>${escapeHtml(err.message)}</span></div>`;
        showToast(err.message, "error");
      }
    };
  }

  render();
}
