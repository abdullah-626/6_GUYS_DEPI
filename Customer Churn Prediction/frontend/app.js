"use strict";

const API = ""; // same origin as the FastAPI app
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const pct = (p) => `${Math.round(p * 100)}%`;
const nice = (s) => String(s).replace(/_/g, " ");
const kpi = (l, v, cls = "") => `<div class="kpi"><div class="kpi-label">${l}</div><div class="kpi-value ${cls}">${v}</div></div>`;

/* ---------- Tabs ---------- */
document.querySelectorAll(".tab").forEach((btn) =>
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab, .panel").forEach((el) => el.classList.remove("active"));
    btn.classList.add("active");
    $(`#tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "model") loadModelInfo();
    if (btn.dataset.tab === "drift") loadDrift();
  })
);

/* ---------- API helper ---------- */
async function api(path, options = {}) {
  const res = await fetch(API + path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    throw new Error(Array.isArray(d) ? d.map((e) => `${e.loc?.slice(-1)[0] ?? ""}: ${e.msg}`).join("; ") : d || `Error ${res.status}`);
  }
  return data;
}
const postJson = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

/* ---------- Health ---------- */
let THRESHOLD = 0.5;
async function checkHealth() {
  const el = $("#status");
  try {
    const h = await api("/health");
    THRESHOLD = h.threshold;
    el.className = h.status === "ok" ? "status ok" : "status down";
    el.lastElementChild.textContent = h.status === "ok" ? `Online · ${nice(h.model_name)}` : "Model missing";
  } catch {
    el.className = "status down";
    el.lastElementChild.textContent = "API offline";
  }
}
checkHealth();
setInterval(checkHealth, 30000);

/* ---------- Form ---------- */
const form = $("#customer-form");
const addonOptions = ["No", "Yes", "No internet service"];
document.querySelectorAll(".addon").forEach((s) => (s.innerHTML = addonOptions.map((o) => `<option>${o}</option>`).join("")));

function syncDependentFields() {
  const noNet = form.InternetService.value === "No";
  document.querySelectorAll(".addon").forEach((s) => {
    s.disabled = noNet;
    if (noNet) s.value = "No internet service";
    else if (s.value === "No internet service") s.value = "No";
  });
  const noPhone = form.PhoneService.value === "No";
  form.MultipleLines.disabled = noPhone;
  if (noPhone) form.MultipleLines.value = "No phone service";
  else if (form.MultipleLines.value === "No phone service") form.MultipleLines.value = "No";
}
form.InternetService.addEventListener("change", syncDependentFields);
form.PhoneService.addEventListener("change", syncDependentFields);
$("#calc-total").addEventListener("click", () => {
  form.TotalCharges.value = (Number(form.MonthlyCharges.value) * Math.max(Number(form.tenure.value), 0)).toFixed(2);
});

const PRESETS = {
  risky: { gender: "Female", SeniorCitizen: "1", Partner: "No", Dependents: "No", tenure: 2, PhoneService: "Yes",
    MultipleLines: "No", InternetService: "Fiber optic", OnlineSecurity: "No", OnlineBackup: "No", DeviceProtection: "No",
    TechSupport: "No", StreamingTV: "Yes", StreamingMovies: "Yes", Contract: "Month-to-month", PaperlessBilling: "Yes",
    PaymentMethod: "Electronic check", MonthlyCharges: 95.5, TotalCharges: 191 },
  loyal: { gender: "Male", SeniorCitizen: "0", Partner: "Yes", Dependents: "Yes", tenure: 60, PhoneService: "Yes",
    MultipleLines: "Yes", InternetService: "DSL", OnlineSecurity: "Yes", OnlineBackup: "Yes", DeviceProtection: "Yes",
    TechSupport: "Yes", StreamingTV: "No", StreamingMovies: "No", Contract: "Two year", PaperlessBilling: "No",
    PaymentMethod: "Credit card (automatic)", MonthlyCharges: 65, TotalCharges: 3900 },
};
document.querySelectorAll("[data-preset]").forEach((b) =>
  b.addEventListener("click", () => {
    Object.entries(PRESETS[b.dataset.preset]).forEach(([k, v]) => (form[k].value = v));
    syncDependentFields();
    form.requestSubmit();
  })
);

const FIELDS = ["gender", "SeniorCitizen", "Partner", "Dependents", "tenure", "PhoneService", "MultipleLines",
  "InternetService", "OnlineSecurity", "OnlineBackup", "DeviceProtection", "TechSupport", "StreamingTV",
  "StreamingMovies", "Contract", "PaperlessBilling", "PaymentMethod", "MonthlyCharges", "TotalCharges"];
const INTS = ["SeniorCitizen", "tenure"];
const FLOATS = ["MonthlyCharges", "TotalCharges"];
const cast = (k, v) => (INTS.includes(k) ? parseInt(v, 10) || 0 : FLOATS.includes(k) ? parseFloat(String(v).trim()) || 0 : String(v).trim());

function readForm() {
  const data = {};
  for (const el of form.elements) if (el.name) data[el.name] = cast(el.name, el.value);
  return data;
}

/* ---------- Single prediction ---------- */
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#form-error").textContent = "";
  if (!form.checkValidity()) { form.reportValidity(); return; }
  const btn = $("#predict-btn");
  btn.disabled = true; btn.textContent = "Predicting…";
  try {
    renderResult(await postJson("/predict", readForm()));
  } catch (err) {
    $("#form-error").textContent = err.message;
  } finally {
    btn.disabled = false; btn.textContent = "Predict churn risk";
  }
});

function renderResult(r) {
  const color = { High: "var(--high)", Medium: "var(--med)", Low: "var(--low)" }[r.risk_level];
  const p = r.churn_probability, t = r.threshold_used;
  $("#result").innerHTML = `
    <div class="gauge" style="--p:${p * 100};--c:${color}">
      <div class="gauge-inner"><div><div class="gauge-num">${pct(p)}</div><div class="gauge-label">churn probability</div></div></div>
    </div>
    <div class="verdict">
      <span class="badge ${r.risk_level}">${r.risk_level} risk</span>
      <p>${r.churn_prediction ? "This customer is likely to leave — act now." : "This customer is likely to stay."}</p>
    </div>
    <div class="reasons"><h4>Probability vs. decision threshold</h4>
      <div class="thr"><span style="width:${p * 100}%;background:${color}"></span><i style="left:${t * 100}%" data-l="threshold ${t}"></i></div>
    </div>
    <div class="facts">
      <div class="fact">Predicted class<b>${r.churn_prediction ? "Churn (1)" : "Retain (0)"}</b></div>
      <div class="fact">Model<b>${esc(nice(r.model_name))}</b></div>
    </div>`;
}

/* ---------- Batch (CSV parsed in the browser, scored via /predict/batch) ---------- */
let batchRows = [];
const drop = $("#drop");
["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("over")));
drop.addEventListener("drop", (e) => { e.preventDefault(); if (e.dataTransfer.files[0]) uploadCsv(e.dataTransfer.files[0]); });
$("#csv-input").addEventListener("change", (e) => e.target.files[0] && uploadCsv(e.target.files[0]));
$("#risk-filter").addEventListener("change", renderTable);

function parseCsv(text) {
  const rows = []; let row = [], cur = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) { if (c === '"' && text[i + 1] === '"') { cur += '"'; i++; } else if (c === '"') q = false; else cur += c; }
    else if (c === '"') q = true;
    else if (c === ",") { row.push(cur); cur = ""; }
    else if (c === "\n" || c === "\r") { if (c === "\r" && text[i + 1] === "\n") i++; row.push(cur); rows.push(row); row = []; cur = ""; }
    else cur += c;
  }
  if (cur || row.length) { row.push(cur); rows.push(row); }
  return rows.filter((r) => r.some((v) => v.trim() !== ""));
}

async function uploadCsv(file) {
  $("#batch-error").textContent = "";
  $("#drop-text").textContent = `Scoring ${file.name}…`;
  try {
    const [header, ...lines] = parseCsv(await file.text());
    const missing = FIELDS.filter((f) => !header.includes(f));
    if (missing.length) throw new Error(`Missing columns: ${missing.join(", ")}`);
    const raw = lines.map((l) => Object.fromEntries(header.map((h, i) => [h, l[i] ?? ""])));
    const customers = raw.map((r) => Object.fromEntries(FIELDS.map((f) => [f, cast(f, r[f])])));
    const predictions = [];
    for (let i = 0; i < customers.length; i += 1000) {
      $("#drop-text").textContent = `Scoring ${file.name}… ${Math.min(i + 1000, customers.length)} / ${customers.length}`;
      predictions.push(...(await postJson("/predict/batch", { customers: customers.slice(i, i + 1000) })).predictions);
    }
    const res = { count: predictions.length, predictions };
    batchRows = res.predictions.map((p, i) => ({ row: i + 1, id: raw[i].customerID || "", contract: raw[i].Contract, tenure: raw[i].tenure, ...p }))
      .sort((a, b) => b.churn_probability - a.churn_probability);
    const churners = batchRows.filter((r) => r.churn_prediction === 1).length;
    const high = batchRows.filter((r) => r.risk_level === "High").length;
    const avg = batchRows.reduce((s, r) => s + r.churn_probability, 0) / batchRows.length;
    $("#batch-kpis").innerHTML = kpi("Customers scored", res.count) + kpi("Predicted to churn", churners) + kpi("High risk", high) + kpi("Average risk", pct(avg));
    renderTable();
    $("#batch-result").hidden = false;
  } catch (err) {
    $("#batch-error").textContent = err.message;
  } finally {
    $("#drop-text").innerHTML = "Drop a CSV here or <u>browse</u>";
    $("#csv-input").value = "";
  }
}

function renderTable() {
  const f = $("#risk-filter").value;
  const rows = batchRows.filter((r) => !f || r.risk_level === f);
  $("#batch-table").innerHTML = `
    <thead><tr><th>Row</th><th>Customer ID</th><th>Contract</th><th>Tenure</th><th>Probability</th><th>Risk</th><th>Prediction</th></tr></thead>
    <tbody>${rows.map((r) => `<tr>
      <td>${r.row}</td><td>${esc(r.id || "—")}</td><td>${esc(r.contract)}</td><td>${esc(r.tenure)}</td><td>${pct(r.churn_probability)}</td>
      <td><span class="badge ${r.risk_level}">${r.risk_level}</span></td><td>${r.churn_prediction ? "Churn" : "Retain"}</td></tr>`).join("")}</tbody>`;
}

$("#download").addEventListener("click", () => {
  const q = (s) => `"${String(s ?? "").replace(/"/g, '""')}"`;
  const lines = batchRows.map((r) => [r.row, q(r.id), r.churn_probability, r.churn_prediction, r.risk_level].join(","));
  const url = URL.createObjectURL(new Blob([["row,customerID,churn_probability,churn_prediction,risk_level", ...lines].join("\n")], { type: "text/csv" }));
  Object.assign(document.createElement("a"), { href: url, download: "churn_predictions.csv" }).click();
  URL.revokeObjectURL(url);
});

/* ---------- Model tab (artifacts/evaluation_metrics.json) ---------- */
let modelLoaded = false;
async function loadModelInfo() {
  if (modelLoaded) return;
  try {
    const m = await api("/model-info");
    const b = m.models[m.best_model];
    $("#model-kpis").innerHTML = kpi("ROC-AUC", b.roc_auc) + kpi("PR-AUC", b.pr_auc) +
      kpi("Recall", pct(b.tuned_recall ?? b.default_recall)) + kpi("Precision", pct(b.tuned_precision ?? b.default_precision));
    $("#cv-bars").innerHTML = Object.entries(m.models).map(([name, v]) => `
      <div class="cv-row ${name === m.best_model ? "best" : ""}"><span>${esc(nice(name))}</span>
      <div class="bar"><span style="width:${v.pr_auc * 100}%"></span></div><span>${v.pr_auc.toFixed(3)}</span></div>`).join("") +
      `<table style="margin-top:14px"><thead><tr><th>Model</th><th>ROC-AUC</th><th>F1 @0.50</th><th>Best F1</th><th>Threshold</th></tr></thead><tbody>${
        Object.entries(m.models).map(([n, v]) => `<tr><td>${esc(nice(n))}</td><td>${v.roc_auc}</td><td>${v.default_f1}</td><td>${v.best_f1_at_threshold}</td><td>${v.best_threshold}</td></tr>`).join("")}</tbody></table>
      <p class="muted">Selected: <b>${esc(nice(m.best_model))}</b> · decision threshold <b>${m.best_threshold}</b> (tuned for best F1)</p>`;
    const [[tn, fp], [fn, tp]] = b.confusion_matrix_tuned || b.confusion_matrix_default;
    $("#cm").innerHTML = `<div class="cm">
      <div class="h"></div><div class="h">Predicted stay</div><div class="h">Predicted churn</div>
      <div class="h">Actually stayed</div><div class="good">${tn}</div><div class="bad">${fp}</div>
      <div class="h">Actually churned</div><div class="bad">${fn}</div><div class="good">${tp}</div></div>`;
    modelLoaded = true;
  } catch (err) {
    $("#model-kpis").innerHTML = `<p class="error">${esc(err.message)}</p>`;
  }
}

/* ---------- Drift tab (artifacts/drift_report.json) ---------- */
async function loadDrift() {
  try {
    const d = await api("/drift");
    const s = d.drift_summary;
    $("#drift-kpis").innerHTML =
      kpi("Drift detected", s.drift_detected ? "Yes" : "No", s.drift_detected ? "bad" : "ok") +
      kpi("Mean drift score", s.mean_drift_score) +
      kpi("Drifted features", `${s.drifted_feature_count} / ${Object.keys(s.feature_scores).length}`) +
      kpi("Retrained / promoted", `${d.retrained ? "Yes" : "No"} / ${d.promoted ? "Yes" : "No"}`);
    const scores = Object.entries(s.feature_scores).sort((a, b) => b[1] - a[1]);
    const max = Math.max(s.drift_threshold, ...scores.map((x) => x[1]));
    $("#drift-bars").innerHTML = scores.map(([f, v]) => `
      <div class="cv-row drift-row ${v >= s.drift_threshold ? "hot" : ""}"><span>${esc(f)}</span>
      <div class="bar"><span style="width:${(v / max) * 100}%"></span></div><span>${v.toFixed(3)}</span></div>`).join("") +
      `<p class="muted">Drift threshold <b>${s.drift_threshold}</b> · PR-AUC ${d.old_pr_auc} → ${d.new_pr_auc} · ROC-AUC ${d.old_roc_auc} → ${d.new_roc_auc} · ${esc(new Date(d.timestamp_utc).toLocaleString())}</p>`;
  } catch (err) {
    $("#drift-kpis").innerHTML = `<p class="error">${esc(err.message)}</p>`;
  }
}

syncDependentFields();
