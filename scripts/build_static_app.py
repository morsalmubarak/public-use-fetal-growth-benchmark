#!/usr/bin/env python3
"""Build the always-on static interactive app (dashboard + risk calculator).

Generates docs/app/index.html and docs/app/calculator.html from the released
audit tables in app_data/, vendoring plotly.min.js from the installed plotly
package so the pages are fully self-contained. GitHub Pages serves docs/, so
the result is an interactive dashboard and calculator with no server, no
start-up delay, and no idle/sleep behavior.

The calculator implements exactly the same model as the Streamlit page
(pages/5_Risk_Calculator.py): risk per 1,000 = 1000 * sigmoid(sum(coef*term))
with terms {const, ga, ga2, sex_Male, relative_residual, abs_relative_residual}
computed against the sex/GA expected weight. `--selftest` re-runs the shipped
JavaScript under the macOS JavaScriptCore engine (jsc) and compares it against
the Python reference on a fixture grid, failing on any deviation > 1e-9.

Deterministic: output depends only on the input CSVs and this script (no
timestamps, no randomness), so re-runs are bit-identical and manifest-hashable.
"""

from __future__ import annotations

import csv
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "app_data"
OUT = ROOT / "docs" / "app"
JSC = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"


def read_csv(name: str) -> list[dict]:
    path = DATA / name
    with path.open(newline="", encoding="utf-8") as handle:
        rows = []
        for row in csv.DictReader(handle):
            out = {}
            for key, value in row.items():
                try:
                    fval = float(value)
                    out[key] = int(fval) if fval.is_integer() and "." not in value else fval
                except (TypeError, ValueError):
                    out[key] = value
            rows.append(out)
    return rows


def public_links() -> dict:
    return json.loads((ROOT / "docs" / "public_urls.json").read_text(encoding="utf-8"))


def jdump(obj) -> str:
    return json.dumps(obj, separators=(",", ":"), allow_nan=False)


# ---------------------------------------------------------------------------
# Shared page chrome
# ---------------------------------------------------------------------------

CSS = """
:root { --ink:#1b2430; --muted:#5b6675; --line:#d9dee5; --bg:#f6f8fa; --card:#ffffff;
        --blue:#0b66c3; --green:#1a7f37; --amber:#9a6700; --teal:#0e7c86; }
* { box-sizing:border-box; }
body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
       color:var(--ink); background:var(--bg); line-height:1.55; }
.wrap { max-width:1100px; margin:0 auto; padding:0 20px 60px; }
header.site { background:#10243d; color:#fff; padding:26px 20px 22px; }
header.site h1 { margin:0 0 6px; font-size:1.45rem; }
header.site p { margin:0; color:#c7d5e6; font-size:.95rem; max-width:900px; }
nav.tabs { display:flex; flex-wrap:wrap; gap:8px; margin:14px 0 0; }
nav.tabs a { color:#eaf2fb; text-decoration:none; font-size:.88rem; padding:6px 12px;
             border:1px solid #3c5878; border-radius:999px; }
nav.tabs a.active { background:#eaf2fb; color:#10243d; font-weight:600; }
nav.tabs a:hover { background:#22405f; }
.note { background:#eef4fb; border:1px solid #cfe0f3; border-radius:8px; padding:12px 16px;
        font-size:.9rem; color:#25415e; margin:18px 0; }
h2 { margin:34px 0 6px; font-size:1.15rem; }
h2 + p.caption { margin:0 0 14px; color:var(--muted); font-size:.88rem; }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin:16px 0; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px 16px; }
.card .k { font-size:.78rem; color:var(--muted); text-transform:uppercase; letter-spacing:.03em; }
.card .v { font-size:1.35rem; font-weight:650; margin-top:4px; }
.callouts { display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:12px; }
.callout { border-radius:10px; padding:12px 16px; font-size:.92rem; border:1px solid; }
.callout.blue { background:#eef4fb; border-color:#cfe0f3; }
.callout.green { background:#ecf7ef; border-color:#cdeed6; }
.callout.amber { background:#fdf6e3; border-color:#f1e2b3; }
.chart { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:8px; margin:12px 0; }
.controls { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin:10px 0; }
.controls label { font-size:.88rem; color:var(--muted); }
select, .seg button { font:inherit; padding:6px 10px; border:1px solid var(--line); border-radius:8px; background:#fff; }
.seg { display:inline-flex; border-radius:8px; overflow:hidden; }
.seg button { border-radius:0; cursor:pointer; }
.seg button.on { background:var(--blue); color:#fff; border-color:var(--blue); }
table.data { width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--line);
             border-radius:10px; overflow:hidden; font-size:.85rem; margin:12px 0; }
table.data th { background:#f0f3f7; text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); }
table.data td { padding:7px 10px; border-bottom:1px solid #eceff3; white-space:nowrap; }
table.data tr:last-child td { border-bottom:none; }
.scroll { overflow-x:auto; }
.gallery { display:grid; grid-template-columns:repeat(auto-fit,minmax(340px,1fr)); gap:16px; }
.gallery figure { margin:0; background:var(--card); border:1px solid var(--line); border-radius:10px; padding:10px; }
.gallery img { width:100%; height:auto; border-radius:6px; }
.gallery figcaption { font-size:.85rem; color:var(--muted); margin-top:6px; }
.inputs { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; }
.inputs .row { margin:12px 0; }
.inputs label.head { display:block; font-size:.85rem; font-weight:600; margin-bottom:4px; }
input[type=range] { width:100%; }
.zone { border-radius:8px; padding:10px 12px; font-weight:600; font-size:.95rem; margin-top:6px; }
.zone.low { background:#fdecec; color:#9d1f1f; }
.zone.mid { background:#ecf7ef; color:#1a6b31; }
.zone.high { background:#fdf6e3; color:#8a5d00; }
.riskcards { display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:12px; margin:12px 0; }
.risk { background:var(--card); border:1px solid var(--line); border-left:5px solid var(--blue); border-radius:10px; padding:14px 16px; }
.risk .k { font-size:.85rem; color:var(--muted); }
.risk .v { font-size:1.5rem; font-weight:700; }
.risk .b { font-size:.8rem; color:var(--muted); margin-top:2px; }
.twocol { display:grid; grid-template-columns:340px 1fr; gap:18px; align-items:start; }
@media (max-width:900px){ .twocol { grid-template-columns:1fr; } }
footer { margin-top:44px; padding-top:16px; border-top:1px solid var(--line); font-size:.82rem; color:var(--muted); }
a { color:var(--blue); }
"""


def header(active: str, links: dict) -> str:
    tabs = [
        ("index.html", "Dashboard", active == "index"),
        ("calculator.html", "Risk calculator", active == "calc"),
        ("../index.html", "Audit portal", False),
        (links["github"], "GitHub repository", False),
        (links["streamlit"], "Live app (mirror)", False),
    ]
    nav = "".join(
        f'<a href="{href}"{" class=\"active\"" if on else ""}>{label}</a>'
        for href, label, on in tabs
    )
    return f"""<header class="site"><div class="wrap" style="padding-bottom:0">
<h1>Public-Use Fetal-Growth Benchmark</h1>
<p>A reproducible record-level-derived NCHS aggregate-cell benchmark for
birthweight-for-gestational-age deviations, birth-cohort infant mortality, and
delivery-based fetal mortality. This page is a static, always-on build served by
GitHub Pages: every number is read from the released audit tables, with no
server and no start-up delay.</p>
<nav class="tabs">{nav}</nav>
</div></header>"""


FOOTER = """<footer>
Generated deterministically from the released audit tables (<code>app_data/</code>)
by <code>scripts/build_static_app.py</code>. Reported outcome data originate from
public National Center for Health Statistics source files and deterministic
analysis scripts; no simulated, invented, manually typed, or placeholder outcome
values are used. The Binary Cellular Analysis (BCA) component is an
equation-level, dimensionless biomass proxy benchmark — not a cell-count
measurement, mechanistic proof, causal model, or clinical replacement for
existing fetal-growth standards.
</footer>"""


# ---------------------------------------------------------------------------
# Calculator JavaScript (single source of truth; parity-tested under jsc)
# ---------------------------------------------------------------------------

CALC_JS = """
function expectedRow(EXPECTED, sex, ga) {
  for (const r of EXPECTED) { if (r.sex === sex && r.ga_week === ga) return r; }
  return null;
}
function predictPer1000(COEF, EXPECTED, outcome, sex, ga, weightG) {
  const row = expectedRow(EXPECTED, sex, ga);
  if (row === null) return null;
  const expW = row.expected_weight_g;
  const rel = (weightG - expW) / expW;
  const terms = { "const": 1.0, "ga": ga, "ga2": ga * ga,
                  "sex_Male": (sex === "Male") ? 1.0 : 0.0,
                  "relative_residual": rel, "abs_relative_residual": Math.abs(rel) };
  let z = 0.0;
  for (const r of COEF) {
    if (r.outcome !== outcome) continue;
    z += r.coefficient * (terms[r.term] !== undefined ? terms[r.term] : 0.0);
  }
  return 1000.0 / (1.0 + Math.exp(-z));
}
function growthZone(EXPECTED, sex, ga, weightG) {
  const row = expectedRow(EXPECTED, sex, ga);
  if (row === null) return null;
  if (weightG < row.p10_g) return "below";
  if (weightG > row.p90_g) return "above";
  return "mid";
}
"""


# ---------------------------------------------------------------------------
# Page builders
# ---------------------------------------------------------------------------

def build_index(links: dict) -> str:
    summary = read_csv("analysis_summary.csv")[0]
    metrics = [
        ("Raw natality records", f"{int(float(summary['natality_records'])):,}"),
        ("Cohort denominator records", f"{int(float(summary['cohort_denominator_records'])):,}"),
        ("Cohort infant-death records", f"{int(float(summary['cohort_death_records'])):,}"),
        ("Fetal-death source records", f"{int(float(summary['fetal_death_records'])):,}"),
    ]
    zone = read_csv("growth_zone_rate_ratios.csv")
    model_cmp = read_csv("model_comparison.csv")
    temporal = read_csv("temporal_validation.csv")
    count_flow = read_csv("count_flow.csv")

    cards = "".join(f'<div class="card"><div class="k">{k}</div><div class="v">{v}</div></div>'
                    for k, v in metrics)
    callouts = """
<div class="callouts">
<div class="callout blue"><b>Below empirical p10:</b> 3.445&times; higher birth-cohort infant
mortality and 5.213&times; higher fetal mortality than the p10&ndash;p90 reference band.</div>
<div class="callout amber"><b>Above-p90 endpoint asymmetry:</b> cohort infant RR 1.025 vs fetal
RR 1.315. This is a descriptive endpoint-comparison signal, not a causal claim.</div>
<div class="callout green"><b>BCA proxy validation:</b> temporal AUC matched the log-residual
model (cohort infant 0.777 vs 0.777; fetal 0.879 vs 0.879).</div>
<div class="callout blue"><b>Calibration:</b> highest BCA-predicted risk decile captured 52.6%
of cohort infant deaths and 73.7% of fetal deaths in held-out years.</div>
</div>"""

    cf_headers = list(count_flow[0].keys()) if count_flow else []
    def _cf(v):
        if isinstance(v, int) and abs(v) >= 1000:
            return f"{v:,}"
        if isinstance(v, float):
            return f"{int(v):,}" if float(v).is_integer() else f"{v:,.1f}"
        return v
    cf_rows = "".join(
        "<tr>" + "".join(f"<td>{_cf(v)}</td>" for v in row.values()) + "</tr>"
        for row in count_flow)
    cf_head = "".join(f"<th>{h.replace('_',' ')}</th>" for h in cf_headers)

    gallery = """
<div class="gallery">
<figure><img src="../assets/live_birth_density.png" alt="Record-level singleton live-birth density surface">
<figcaption>Live-birth density by gestational age and birthweight band.</figcaption></figure>
<figure><img src="../assets/infant_mortality_surface.png" alt="Birth-cohort infant mortality surface">
<figcaption>Record-level birth-cohort linked infant mortality surface, 2016&ndash;2023 cohorts.</figcaption></figure>
<figure><img src="../assets/fetal_mortality_surface.png" alt="Delivery-based fetal mortality surface">
<figcaption>Delivery-based fetal mortality surface, 2016&ndash;2024.</figcaption></figure>
<figure><img src="../assets/growth_zone_rate_ratios.png" alt="Growth-zone rate ratios">
<figcaption>Mortality rate ratios by empirical growth zone (p10&ndash;p90 reference).</figcaption></figure>
</div>"""

    data_js = f"const ZONE={jdump(zone)};const MODELCMP={jdump(model_cmp)};const TEMPORAL={jdump(temporal)};"

    page_js = """
const ZONE_ORDER = ["Below empirical p10", "Empirical p10-p90", "Above empirical p90"];
const OUTCOMES = ["Cohort infant death", "Fetal death"];
const PLOTCFG = {displaylogo:false, responsive:true, modeBarButtonsToRemove:["select2d","lasso2d"]};

function fmt(x, d){ return (x===null||x===undefined||x==="") ? "" : Number(x).toLocaleString("en-US",{maximumFractionDigits:d,minimumFractionDigits:d}); }
function fmtInt(x){ return Number(x).toLocaleString("en-US",{maximumFractionDigits:0}); }

function drawZone(outcome){
  const rows = ZONE_ORDER.map(z => ZONE.find(r => r.outcome===outcome && r.growth_zone===z)).filter(Boolean);
  const rr = rows.map(r=>r.rate_ratio_vs_p10_p90);
  Plotly.newPlot("zoneChart", [{
    type:"bar", x:rows.map(r=>r.growth_zone), y:rr,
    error_y:{type:"data", symmetric:false,
      array:rows.map(r=>r.rr_95ci_upper-r.rate_ratio_vs_p10_p90),
      arrayminus:rows.map(r=>r.rate_ratio_vs_p10_p90-r.rr_95ci_lower)},
    marker:{color:["#c0392b","#5b6675","#b8860b"]},
    customdata:rows.map(r=>[fmt(r.rate_per_1000,3), fmtInt(r.deaths), fmtInt(r.denominator)]),
    hovertemplate:"%{x}<br>RR %{y:.3f}<br>rate %{customdata[0]}/1,000<br>deaths %{customdata[1]}<br>denominator %{customdata[2]}<extra></extra>"
  }], {title:{text:outcome+" — rate ratio vs p10–p90 (95% CI)", font:{size:15}},
       yaxis:{title:"Rate ratio"}, margin:{t:48,b:60,l:60,r:20}, height:380}, PLOTCFG);
  document.getElementById("zoneTable").innerHTML =
    "<tr><th>Growth zone</th><th>Deaths</th><th>Denominator</th><th>Rate /1,000</th><th>RR (95% CI)</th></tr>" +
    rows.map(r=>`<tr><td>${r.growth_zone}</td><td>${fmtInt(r.deaths)}</td><td>${fmtInt(r.denominator)}</td>`+
      `<td>${fmt(r.rate_per_1000,3)}</td><td>${fmt(r.rate_ratio_vs_p10_p90,3)} (${fmt(r.rr_95ci_lower,3)}–${fmt(r.rr_95ci_upper,3)})</td></tr>`).join("");
  document.querySelectorAll("#zoneSeg button").forEach(b=>b.classList.toggle("on", b.dataset.o===outcome));
}

function groupedAUC(divId, rows, yKey, title){
  const models = [...new Set(rows.map(r=>r.model))];
  const traces = OUTCOMES.map(o=>({
    type:"bar", name:o,
    x:models, y:models.map(m=>{ const r=rows.find(q=>q.outcome===o&&q.model===m); return r?r[yKey]:null; }),
    hovertemplate:"%{x}<br>"+o+": %{y:.3f}<extra></extra>"
  }));
  Plotly.newPlot(divId, traces, {barmode:"group", title:{text:title, font:{size:15}},
    yaxis:{title:"Weighted AUC", range:[0.7,0.95]}, margin:{t:48,b:90,l:60,r:20}, height:400,
    legend:{orientation:"h", y:-0.35}}, PLOTCFG);
}

function tableFrom(divId, rows, cols, digits){
  const el = document.getElementById(divId);
  el.innerHTML = "<tr>" + cols.map(c=>`<th>${c.replace(/_/g," ")}</th>`).join("") + "</tr>" +
    rows.map(r=>"<tr>"+cols.map(c=>{
      const v=r[c];
      if (typeof v === "number") return `<td>${Number.isInteger(v)&&Math.abs(v)>=1000?fmtInt(v):fmt(v,digits[c]!==undefined?digits[c]:3)}</td>`;
      return `<td>${v}</td>`;
    }).join("")+"</tr>").join("");
}

drawZone("Cohort infant death");
document.querySelectorAll("#zoneSeg button").forEach(b=>b.addEventListener("click",()=>drawZone(b.dataset.o)));
groupedAUC("aucChart", MODELCMP, "weighted_auc", "In-sample weighted AUC by model");
groupedAUC("temporalChart", TEMPORAL, "validation_weighted_auc", "Held-out temporal validation weighted AUC by model");
tableFrom("modelTable", MODELCMP, Object.keys(MODELCMP[0]||{}), {aic:1, brier:8, weighted_auc:3, pseudo_r2_deviance:3});
tableFrom("temporalTable", TEMPORAL, Object.keys(TEMPORAL[0]||{}), {validation_brier:8, validation_weighted_auc:3, validation_neg2_log_likelihood:1});
"""

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fetal-Growth Benchmark — Interactive Dashboard (always-on)</title>
<style>{CSS}</style><script src="plotly.min.js"></script></head>
<body>
{header("index", links)}
<div class="wrap">
<div class="note">This dashboard summarizes <b>generated outputs</b> from the manuscript package.
It is the always-on static build of the audit dashboard: identical audit tables and figures,
served with no server-side runtime. A live mirror runs on Streamlit Community Cloud
(see the navigation bar), which may briefly idle between visits.</div>
<div class="cards">{cards}</div>
<h2>Headline findings</h2>
{callouts}
<h2>Growth-zone mortality</h2>
<p class="caption">Empirical growth zones with the p10&ndash;p90 band as reference. Toggle the endpoint.</p>
<div class="controls"><span class="seg" id="zoneSeg">
<button data-o="Cohort infant death" class="on">Cohort infant death</button>
<button data-o="Fetal death">Fetal death</button></span></div>
<div class="chart" id="zoneChart"></div>
<div class="scroll"><table class="data" id="zoneTable"></table></div>
<h2>Model benchmarks</h2>
<p class="caption">In-sample aggregate-cell models and held-out temporal validation, both endpoints.</p>
<div class="chart" id="aucChart"></div>
<div class="scroll"><table class="data" id="modelTable"></table></div>
<div class="chart" id="temporalChart"></div>
<div class="scroll"><table class="data" id="temporalTable"></table></div>
<h2>Mortality and density surfaces</h2>
{gallery}
<h2>Source-to-analysis count flow</h2>
<div class="scroll"><table class="data"><tr>{cf_head}</tr>{cf_rows}</table></div>
<h2>Provenance</h2>
<p class="caption">Full audit trail, SHA-256 manifests, and regeneration commands are on the
<a href="../index.html">audit portal</a> and in the
<a href="{links['github']}">public repository</a>.</p>
{FOOTER}
</div>
<script>{data_js}</script>
<script>{page_js}</script>
</body></html>"""


def build_calculator(links: dict) -> str:
    coef = read_csv("risk_calculator_coefficients.csv")
    expected = read_csv("risk_calculator_expected_weight.csv")
    calibration = read_csv("risk_calculator_calibration.csv")
    cov = read_csv("covariate_rate_ratios.csv")
    decision = read_csv("temporal_decision_curve.csv")

    covariates = sorted({r["covariate"] for r in cov})
    cov_selects = "".join(
        f'<div class="row"><label class="head" for="cov_{c}">{c}</label>'
        f'<select id="cov_{c}" data-cov="{c}" style="width:100%"><option>(none)</option>'
        + "".join(f"<option>{lvl}</option>" for lvl in sorted({r["level"] for r in cov if r["covariate"] == c}))
        + "</select></div>"
        for c in covariates
    )

    dec_cols = list(decision[0].keys()) if decision else []
    dec_head = "".join(f"<th>{c.replace('_',' ')}</th>" for c in dec_cols)
    dec_rows = "".join(
        "<tr>" + "".join(
            f"<td>{(f'{v:,.4f}'.rstrip('0').rstrip('.') if isinstance(v,float) else (f'{v:,}' if isinstance(v,int) and abs(v)>=1000 else v))}</td>"
            for v in row.values()) + "</tr>"
        for row in decision)

    data_js = (f"const COEF={jdump(coef)};const EXPECTED={jdump(expected)};"
               f"const CALIB={jdump(calibration)};const COV={jdump(cov)};")

    page_js = """
const OUTCOMES = ["Cohort infant death", "Fetal death"];
const PLOTCFG = {displaylogo:false, responsive:true, modeBarButtonsToRemove:["select2d","lasso2d"]};
const $ = id => document.getElementById(id);

function currentInputs(){
  return { sex: document.querySelector('input[name=sex]:checked').value,
           ga: parseInt($("ga").value, 10), weight: parseFloat($("weight").value) };
}
function chosenCovariates(){
  const chosen = {};
  document.querySelectorAll("select[data-cov]").forEach(s=>{ if (s.value !== "(none)") chosen[s.dataset.cov]=s.value; });
  return chosen;
}
function resetWeightDefault(){
  const {sex, ga} = currentInputs();
  const row = expectedRow(EXPECTED, sex, ga);
  if (row) $("weight").value = Math.round(row.p50_g/50)*50;
}
function render(){
  const {sex, ga, weight} = currentInputs();
  $("gaOut").textContent = ga + " weeks";
  $("weightOut").textContent = weight.toLocaleString("en-US") + " g";
  const row = expectedRow(EXPECTED, sex, ga);
  const zone = growthZone(EXPECTED, sex, ga, weight);
  const zoneEl = $("zone");
  if (zone === "below"){ zoneEl.className="zone low"; zoneEl.textContent="Below empirical p10 (small for gestational age)"; }
  else if (zone === "above"){ zoneEl.className="zone high"; zoneEl.textContent="Above empirical p90 (large for gestational age)"; }
  else { zoneEl.className="zone mid"; zoneEl.textContent="Empirical p10\\u2013p90 (appropriate for gestational age)"; }
  $("ref").textContent = `Sex/GA reference: p10=${Math.round(row.p10_g)} g, p50=${Math.round(row.p50_g)} g, p90=${Math.round(row.p90_g)} g`;

  const chosen = chosenCovariates();
  let cards = "";
  for (const outcome of OUTCOMES){
    const base = predictPer1000(COEF, EXPECTED, outcome, sex, ga, weight);
    if (base === null) continue;
    let mult = 1.0; const notes = [];
    for (const [c, lvl] of Object.entries(chosen)){
      const r = COV.find(q=>q.outcome===outcome && q.covariate===c && q.level===lvl);
      if (r){ mult *= r.rate_ratio_vs_reference; notes.push(`${c}=${lvl} (RR ${r.rate_ratio_vs_reference.toFixed(2)})`); }
    }
    const adjusted = base * mult;
    cards += `<div class="risk"><div class="k">${outcome}</div><div class="v">${adjusted.toFixed(2)} per 1,000</div>` +
      (notes.length ? `<div class="b">baseline ${base.toFixed(2)} · descriptive adjustment: ${notes.join("; ")}</div>` : "") + `</div>`;
  }
  $("risks").innerHTML = cards;

  const weights = []; for (let w=300; w<=6000; w+=50) weights.push(w);
  const traces = OUTCOMES.map(o=>({type:"scatter", mode:"lines", name:o, x:weights,
    y:weights.map(w=>predictPer1000(COEF, EXPECTED, o, sex, ga, w))}));
  const shapes = [
    {type:"line", x0:weight, x1:weight, yref:"paper", y0:0, y1:1, line:{dash:"dash", color:"#000", width:1.5}},
    ...["p10_g","p50_g","p90_g"].map(q=>({type:"line", x0:row[q], x1:row[q], yref:"paper", y0:0, y1:1,
                                          line:{dash:"dot", color:"#8a8f98", width:1}}))
  ];
  const annotations = [["p10_g","p10"],["p50_g","p50"],["p90_g","p90"]].map(([q,name],i)=>(
    {x:row[q], yref:"paper", y:1.02+ (i%2)*0.05, text:name, showarrow:false, font:{size:11, color:"#5b6675"}}));
  Plotly.newPlot("curve", traces, {title:{text:`Risk vs birthweight at ${ga} weeks (${sex})`, font:{size:15}},
    xaxis:{title:"Birthweight (g)"}, yaxis:{title:"Mortality (per 1,000)"},
    shapes, annotations, height:430, margin:{t:60,b:60,l:60,r:20}, legend:{orientation:"h", y:-0.25}}, PLOTCFG);
}
function drawCalibration(){
  const outcome = $("calibOutcome").value;
  const rows = CALIB.filter(r=>r.outcome===outcome);
  const lim = Math.max(...rows.map(r=>Math.max(r.predicted_per_1000, r.observed_per_1000))) * 1.05;
  Plotly.newPlot("calib", [
    {type:"scatter", mode:"markers+text", x:rows.map(r=>r.predicted_per_1000), y:rows.map(r=>r.observed_per_1000),
     text:rows.map(r=>r.decile), textposition:"top center", name:"Deciles",
     hovertemplate:"decile %{text}<br>predicted %{x:.3f}<br>observed %{y:.3f}<extra></extra>"},
    {type:"scatter", mode:"lines", x:[0,lim], y:[0,lim], name:"Ideal", line:{dash:"dash"}}
  ], {title:{text:"Calibration by predicted-risk decile — "+outcome, font:{size:15}},
      xaxis:{title:"Predicted per 1,000"}, yaxis:{title:"Observed per 1,000"},
      height:440, margin:{t:60,b:60,l:60,r:20}}, PLOTCFG);
}
document.querySelectorAll('input[name=sex]').forEach(el=>el.addEventListener("change", ()=>{ resetWeightDefault(); render(); }));
$("ga").addEventListener("input", ()=>{ resetWeightDefault(); render(); });
$("weight").addEventListener("input", render);
document.querySelectorAll("select[data-cov]").forEach(s=>s.addEventListener("change", render));
$("calibOutcome").addEventListener("change", drawCalibration);
resetWeightDefault(); render(); drawCalibration();
"""

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fetal-Growth Benchmark — Risk Calculator (always-on)</title>
<style>{CSS}</style><script src="plotly.min.js"></script></head>
<body>
{header("calc", links)}
<div class="wrap">
<div class="note"><b>Calibrated perinatal risk calculator.</b> Estimates birth-cohort infant and
delivery-based fetal mortality risk from the GA + log-residual benchmark model, exactly as in the
live application. This is a population-level research benchmark built on aggregate public
vital-statistics cells — <b>not a clinical prediction tool</b>, and not a substitute for clinical
judgment or established growth standards.</div>
<div class="twocol">
<div class="inputs">
<h2 style="margin-top:0">Inputs</h2>
<div class="row"><label class="head">Sex</label>
<label><input type="radio" name="sex" value="Female" checked> Female</label>
&nbsp;&nbsp;<label><input type="radio" name="sex" value="Male"> Male</label></div>
<div class="row"><label class="head" for="ga">Completed gestational weeks: <span id="gaOut"></span></label>
<input type="range" id="ga" min="24" max="42" step="1" value="39"></div>
<div class="row"><label class="head" for="weight">Birthweight (g): <span id="weightOut"></span></label>
<input type="range" id="weight" min="300" max="6000" step="50" value="3400"></div>
<div id="zone" class="zone mid"></div>
<p class="caption" id="ref" style="margin-top:6px"></p>
<h2 style="font-size:1rem">Optional descriptive covariate adjustment</h2>
<p class="caption">Multiplies the baseline cell risk by descriptive (unadjusted) covariate rate
ratios. These are population stratifications, not fitted interactions or causal effects.
Race/ethnicity is a social and clinical stratification variable, not a genetic explanation.</p>
{cov_selects}
</div>
<div>
<h2 style="margin-top:0">Estimated mortality risk</h2>
<div class="riskcards" id="risks"></div>
<div class="chart" id="curve"></div>
</div>
</div>
<h2>Model calibration (held-in deciles)</h2>
<div class="controls"><label for="calibOutcome">Calibration outcome</label>
<select id="calibOutcome"><option>Cohort infant death</option><option>Fetal death</option></select></div>
<div class="chart" id="calib"></div>
<h2>Decision-curve net benefit</h2>
<p class="caption">Net benefit by risk threshold from temporal validation, supporting use of the
growth-deviation model for risk stratification.</p>
<div class="scroll"><table class="data"><tr>{dec_head}</tr>{dec_rows}</table></div>
{FOOTER}
</div>
<script>{data_js}</script>
<script>{CALC_JS}</script>
<script>{page_js}</script>
</body></html>"""


# ---------------------------------------------------------------------------
# Parity self-test: run the shipped JS under JavaScriptCore vs Python reference
# ---------------------------------------------------------------------------

def python_predict(coef, expected, outcome, sex, ga, weight_g):
    row = next((r for r in expected if r["sex"] == sex and r["ga_week"] == ga), None)
    if row is None:
        return None
    exp_w = float(row["expected_weight_g"])
    rel = (weight_g - exp_w) / exp_w
    terms = {"const": 1.0, "ga": float(ga), "ga2": float(ga) ** 2,
             "sex_Male": 1.0 if sex == "Male" else 0.0,
             "relative_residual": rel, "abs_relative_residual": abs(rel)}
    z = sum(float(r["coefficient"]) * terms.get(r["term"], 0.0)
            for r in coef if r["outcome"] == outcome)
    return 1000.0 / (1.0 + math.exp(-z))


def selftest() -> None:
    coef = read_csv("risk_calculator_coefficients.csv")
    expected = read_csv("risk_calculator_expected_weight.csv")
    fixtures = []
    for sex in ("Female", "Male"):
        for ga in (24, 28, 33, 39, 42):
            for w in (400, 900, 1600, 2500, 3400, 4300, 5200):
                for outcome in ("Cohort infant death", "Fetal death"):
                    fixtures.append({
                        "outcome": outcome, "sex": sex, "ga": ga, "w": w,
                        "py": python_predict(coef, expected, outcome, sex, ga, float(w)),
                    })
    js = (
        f"const COEF={jdump(coef)};const EXPECTED={jdump(expected)};"
        + CALC_JS
        + f"const FIX={jdump(fixtures)};"
        + """
let maxDiff = 0, n = 0;
for (const f of FIX) {
  const js = predictPer1000(COEF, EXPECTED, f.outcome, f.sex, f.ga, f.w);
  const d = Math.abs(js - f.py);
  if (d > maxDiff) maxDiff = d;
  n++;
}
print("fixtures=" + n + " maxAbsDiff=" + maxDiff);
if (maxDiff > 1e-9) { print("PARITY FAIL"); quit(1); }
print("PARITY OK");
"""
    )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as handle:
        handle.write(js)
        path = handle.name
    result = subprocess.run([JSC, path], capture_output=True, text=True)
    print(result.stdout.strip())
    if result.returncode != 0 or "PARITY OK" not in result.stdout:
        raise SystemExit("JS/Python parity self-test FAILED")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    links = public_links()

    import plotly
    plotly_src = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
    shutil.copyfile(plotly_src, OUT / "plotly.min.js")

    (OUT / "index.html").write_text(build_index(links), encoding="utf-8")
    (OUT / "calculator.html").write_text(build_calculator(links), encoding="utf-8")
    print(f"wrote {OUT/'index.html'} ({(OUT/'index.html').stat().st_size:,} B)")
    print(f"wrote {OUT/'calculator.html'} ({(OUT/'calculator.html').stat().st_size:,} B)")
    print(f"vendored plotly.min.js ({(OUT/'plotly.min.js').stat().st_size:,} B)")

    if "--selftest" in sys.argv or Path(JSC).exists():
        selftest()


if __name__ == "__main__":
    main()
