/* Tactics-Drive-Bench v6 — Neutral Zinc Nested-Card Interactive Logic */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";

  const PALETTE = {
    GPT: "#18181b",
    GPTDark: "#e4e4e7",
    DeepSeek: "#2563eb",
    MiniMax: "#d97706",
    KimiPro: "#5b5bd6",
    KimiFlash: "#0e7490",
    Kimi: "#5b5bd6",
    Step: "#15803d",
    TextDrive: "#c2410c",
    HLDrive: "#a21caf",
    RiskPlan: "#0369a1",
    GameFormer: "#6d28d9",
    RuleBaseline: "#71717a",
    Reference: "#a1a1aa",
    LocalPreview: "#ea580c",
    default: "#52525b",
  };

  const METRICS_META = {
    cls: { label: "CLS*", short: "CLS*", unit: "", pct: false, digits: 2 },
    windows_3s_cls: { label: "3s CLS*", short: "3s CLS*", unit: "", pct: false, digits: 2 },
    completed_rate: { label: "完成率", short: "完成率", unit: "%", pct: true, digits: 1 },
    collision_free_rate: { label: "无碰撞比例", short: "无碰撞", unit: "%", pct: true, digits: 1 },
    event_free_rate: { label: "零事件比例", short: "零事件", unit: "%", pct: true, digits: 1 },
    ds: { label: "推进 Δs", short: "推进 Δs", unit: " m", pct: false, digits: 1 },
  };

  const state = {
    data: null,
    localEntries: [],
    cohort: "permitted",
    viewTab: "pareto",
    yMetric: "cls",
    xCost: "total",
    scope: "llm_api",
    showFrontier: true,
    dimDominated: false,
    logX: false,
    sortKey: "cls",
    sortDir: -1,
    search: "",
    kindFilter: "all",
    showRef: true,
    showAllScenes: false,
    expanded: new Set(),
    lastFrontierIds: new Set(),
  };

  function svgEl(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    if (attrs) for (const [k, v] of Object.entries(attrs)) if (v != null) n.setAttribute(k, String(v));
    if (parent) parent.appendChild(n);
    return n;
  }
  function cssVar(name, fb) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fb;
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function num(v, d) { return v == null || !isFinite(Number(v)) ? "—" : Number(v).toFixed(d); }
  function medianLatency(latency) {
    return latency.scope === "policy_call" ? num(latency.median_s * 1000, 2) + " ms" : num(latency.median_s, 2) + " s";
  }
  function fmtMetric(v, meta) {
    if (v == null || !isFinite(Number(v))) return "—";
    return meta.pct ? (Number(v) * 100).toFixed(meta.digits) + "%" : Number(v).toFixed(meta.digits) + (meta.unit || "");
  }
  function fmtDollar(v, d) {
    if (v == null || !isFinite(Number(v))) return "—";
    const x = Number(v);
    if (d != null) return "$" + x.toFixed(d);
    if (x === 0) return "$0";
    if (x >= 100) return "$" + x.toFixed(0);
    if (x >= 1) return "$" + x.toFixed(2);
    return "$" + x.toFixed(3);
  }
  function fmtAxisDollar(v) {
    if (Math.abs(v) < 1e-9) return "$0";
    const av = Math.abs(v);
    if (av >= 100) return "$" + Math.round(v);
    if (av >= 1) return Number.isInteger(Number(v.toFixed(2))) ? "$" + Math.round(v) : "$" + Number(v.toFixed(1));
    return "$" + Number(v.toFixed(2));
  }
  function familyOf(e) {
    if (e.local) return "LocalPreview";
    const t = ((e.model.family || "") + " " + (e.model.name || "")).toLowerCase();
    if (t.includes("gpt") || t.includes("astra")) return "GPT";
    if (t.includes("kimi") && t.includes("flash")) return "KimiFlash";
    if (t.includes("kimi") && t.includes("pro")) return "KimiPro";
    if (t.includes("hl-drive")) return "HLDrive";
    for (const k of ["DeepSeek", "MiniMax", "Kimi", "Step", "TextDrive", "RiskPlan", "GameFormer", "RuleBaseline"]) {
      if (t.includes(k.toLowerCase())) return k;
    }
    return e.model.kind === "human_log" ? "Reference" : (e.model.kind === "rule" ? "RuleBaseline" : (e.model.family || "default"));
  }
  function colorFor(e) {
    const fam = familyOf(e);
    if (fam === "GPT" && document.documentElement.getAttribute("data-theme") === "dark") return PALETTE.GPTDark;
    return PALETTE[fam] || PALETTE.default;
  }
  function displayShort(e) {
    if ((e.run_id || "").startsWith("rule-cv")) return "CV (C2)";
    if (e.config && e.config.short_label) return e.config.short_label;
    if (e.model.kind === "human_log") return "Human Log";
    if ((e.model.name || "").includes("TextDrive")) return "TextDrive v0.2.1";
    return e.model.name || e.run_id;
  }
  function allEntries() { return (state.data.entries || []).concat(state.localEntries); }
  function cohortMetrics(e) { return (e.cohorts && e.cohorts[state.cohort]) || e.leaderboard_metrics || e.metrics || {}; }
  function pointCost(e, unit = "total") {
    const m = cohortMetrics(e);
    const nPerm = Object.values((state.data && state.data.admission) || {}).filter((a) => a.permitted).length || 30;
    const nTotal = (e.verification && e.verification.scenes_present) || m.n || nPerm;
    const total = Number((e.cost && e.cost.total_usd) || 0);
    const nC = m.n || (state.cohort === "core" ? 7 : nPerm);
    let c = total;
    if (e.cohort_cost_usd && e.cohort_cost_usd[state.cohort] != null) c = Number(e.cohort_cost_usd[state.cohort]);
    else if (total > 0 && nC !== nTotal) c = total * (nC / nTotal);
    return unit === "per1k" ? (c / Math.max(1, nC)) * 1000 : c;
  }
  function entryPoint(e) {
    const m = cohortMetrics(e);
    const mv = state.yMetric === "ds" ? m.ds : m[state.yMetric];
    if (mv == null || !isFinite(Number(mv))) return null;
    return { entry: e, id: (e.local ? "local:" : "") + e.run_id, shortLabel: displayShort(e), cost: pointCost(e, state.xCost), metric: Number(mv) };
  }
  function isCompetitor(e) {
    return !e.local && e.model.kind !== "human_log" && e.verification?.status === "verified" && e.verification.leaderboard_eligible;
  }
  function filteredForPareto() {
    return allEntries().filter((e) => {
      if (!isCompetitor(e)) return state.scope === "all" && (e.local || e.model.kind === "human_log");
      if (state.scope === "llm_api") return e.model.kind === "llm_api";
      if (state.scope === "llm_all") return e.model.kind === "llm_api" || e.model.kind === "local_llm";
      if (state.scope === "with_cv") return ["llm_api", "local_llm"].includes(e.model.kind) || (e.run_id || "").startsWith("rule-cv");
      return true;
    });
  }
  function computePareto(pts) {
    const front = pts.filter((p) => !pts.some((q) => q.cost <= p.cost + 1e-12 && q.metric >= p.metric - 1e-12 && (q.cost < p.cost - 1e-12 || q.metric > p.metric + 1e-12)));
    front.sort((a, b) => a.cost - b.cost);
    return { front, frontIds: new Set(front.map((f) => f.id)) };
  }
  function niceTicks(min, max, count) {
    if (min === max) { min -= 1; max += 1; }
    const raw = (max - min) / Math.max(1, count);
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const norm = raw / mag;
    const step = norm >= 5 ? 10 * mag : (norm >= 2 ? 5 * mag : (norm >= 1.2 ? 2 * mag : mag));
    const start = Math.ceil((min - 1e-9) / step) * step;
    const out = [];
    for (let v = start; v <= max + step * 0.001; v += step) out.push(Math.abs(v) < 1e-9 ? 0 : Number(v.toFixed(8)));
    return out;
  }
  function estW(str, fs) {
    let w = 0;
    for (const ch of String(str)) w += ch.charCodeAt(0) > 255 ? fs * 1.02 : fs * 0.59;
    return w;
  }

  /* -------------------- DOT-MATRIX MICRO-CHARTS -------------------- */
  function renderDotMatrix(container, cols, rows, heights, toneFn) {
    if (!container) return;
    container.innerHTML = "";
    const w = Math.max(120, cols * 10);
    const h = rows * 6 - 2;
    const svg = svgEl("svg", { viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none" }, container);
    const offCol = cssVar("--dot-off", "#e4e4e7");
    const stepX = w / cols;
    const dotW = Math.min(5.2, stepX * 0.56);
    const dotH = 3.8;
    const gapY = (h - rows * dotH) / Math.max(1, rows - 1);
    for (let c = 0; c < cols; c++) {
      const lv = Math.max(0, Math.min(rows, heights[c] || 0));
      const x = c * stepX + (stepX - dotW) / 2;
      for (let r = 0; r < rows; r++) {
        const fromBottom = rows - 1 - r;
        const y = r * (dotH + gapY);
        const active = fromBottom < lv;
        const fill = active ? toneFn(c, fromBottom, lv) : offCol;
        svgEl("rect", { x: x.toFixed(1), y: y.toFixed(1), width: dotW.toFixed(1), height: dotH.toFixed(1), rx: 1.4, fill }, svg);
      }
    }
  }

  function sceneDotHeights(entry, maxVal, rows) {
    const adm = state.data.admission || {};
    const scenes = Object.keys(adm).filter((s) => adm[s].permitted).sort();
    const map = new Map((entry && entry.episodes_compact ? entry.episodes_compact : []).map((x) => [x.scene, x]));
    return scenes.map((sc) => {
      const ep = map.get(sc);
      if (!ep || ep.col || ep.off) return 0;
      const v = Number(ep.cls || 0);
      if (v <= 0) return 0;
      return Math.max(1, Math.min(rows, Math.round((v / Math.max(1, maxVal)) * rows)));
    });
  }

  /* -------------------- HERO KPIs -------------------- */
  function updateKPIs(front) {
    const nPermBadge = Object.values((state.data && state.data.admission) || {}).filter((a) => a.permitted).length || 30;
    $("lbCohortBadge").textContent = `${nPermBadge} 景 · v2026.1228`;
    $("matrixCountBadge").textContent = `${nPermBadge} 景`;

    const sig = cssVar("--signal", "#ea580c");
    const sigMid = cssVar("--signal-mid", "#f97316");
    const sigLight = cssVar("--signal-light", "#fdba74");
    const passDot = cssVar("--pass-dot", "#16a34a");
    const passLight = cssVar("--pass-dot-light", "#86efac");
    const mutedDot = cssVar("--muted-2", "#a1a1aa");
    const inkDot = cssVar("--ink-2", "#3f3f46");

    const comp = allEntries().filter(isCompetitor);
    const cloud = comp.filter((e) => e.model.kind === "llm_api");
    const refEntry = allEntries().find((e) => e.model.kind === "human_log");

    const top = [...comp].sort((a, b) => (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0))[0];
    if (top) {
      const tm = cohortMetrics(top);
      $("kpi-best-cls").textContent = num(tm.cls, 2);
      $("kpi-best-cls-sub").textContent = displayShort(top);
      const refCls = refEntry ? Number(cohortMetrics(refEntry).cls || 0) : 0;
      $("kpi-best-cls-badge").textContent = refCls > 0 ? `达人类 ${((tm.cls / refCls) * 100).toFixed(1)}%` : `完成 ${num((tm.completed_rate || 0) * 100, 0)}%`;
      const h1 = sceneDotHeights(top, 85, 5);
      renderDotMatrix($("kpi-dots-best"), Math.max(1, h1.length), 5, h1, (_c, fb, lv) => (fb === lv - 1 && lv >= 4 ? sig : (lv >= 3 ? sigMid : sigLight)));
    }

    if (refEntry) {
      const rm = cohortMetrics(refEntry);
      $("kpi-ref-title").textContent = "人类参考 · CLS*";
      $("kpi-best-cloud").textContent = num(rm.cls, 2);
      $("kpi-best-cloud-sub").textContent = `Human Log · ${nPermBadge} 景基线`;
      const b = $("kpi-best-cloud-badge");
      b.className = "kpi-badge kpi-badge-pass";
      b.textContent = `${Math.round((rm.collision_rate || 0) * 100)} 碰 · ${Math.round((rm.off_corridor_rate || 0) * 100)} 越`;
      const h2 = sceneDotHeights(refEntry, 85, 5);
      renderDotMatrix($("kpi-dots-ref"), Math.max(1, h2.length), 5, h2, (_c, fb, lv) => (fb === lv - 1 && lv >= 4 ? passDot : passLight));
    } else {
      const topCloud = [...cloud].sort((a, b) => (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0))[0];
      if (topCloud) {
        $("kpi-ref-title").textContent = "云端第一 · CLS*";
        $("kpi-best-cloud").textContent = num(cohortMetrics(topCloud).cls, 2);
        $("kpi-best-cloud-sub").textContent = displayShort(topCloud);
        const b = $("kpi-best-cloud-badge");
        b.className = "kpi-badge";
        b.textContent = `${num((cohortMetrics(topCloud).completed_rate || 0) * 100, 0)}% 完成`;
        const h2 = sceneDotHeights(topCloud, 85, 5);
        renderDotMatrix($("kpi-dots-ref"), Math.max(1, h2.length), 5, h2, (_c, fb, lv) => (fb === lv - 1 ? sig : sigLight));
      }
    }

    const cloudPts = cloud.map((e) => ({ entry: e, id: e.run_id, cost: pointCost(e), metric: cohortMetrics(e).cls || 0, shortLabel: displayShort(e) }));
    const cloudFront = computePareto(cloudPts);
    $("kpi-pareto").textContent = `${cloudFront.front.length} / ${cloud.length}`;
    const compactNames = cloudFront.front.map((p) => p.shortLabel.replace(/\s*\([^)]*\)$/, "").replace(/^(DeepSeek|Kimi|GPT-[0-9.]+)\s+.*$/, (m, g) => m.includes("Astra") ? "Astra" : (m.includes("K3.2") ? "K3.2" : (m.includes("K3.1") ? "K3.1" : g))));
    $("kpi-pareto-sub").textContent = compactNames.join(" → ") || "—";
    const costs = cloudFront.front.map((p) => p.cost).filter((c) => c > 0);
    $("kpi-pareto-badge").textContent = costs.length ? `${fmtDollar(Math.min(...costs), 2)} 起` : "—";

    const ranked = [...comp].sort((a, b) => (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0));
    const maxC = Math.max(10, ...ranked.map((e) => cohortMetrics(e).cls || 0));
    const pCols = [];
    const pIsFront = [];
    ranked.forEach((e, idx) => {
      const lv = Math.max(1, Math.min(5, Math.round(((cohortMetrics(e).cls || 0) / maxC) * 5)));
      const onF = cloudFront.frontIds.has(e.run_id);
      for (let k = 0; k < 3; k++) { pCols.push(lv); pIsFront.push(onF); }
      if (idx < ranked.length - 1) { pCols.push(0); pIsFront.push(false); }
    });
    renderDotMatrix($("kpi-dots-pareto"), Math.max(1, pCols.length), 5, pCols, (c, fb, lv) => (pIsFront[c] ? (fb === lv - 1 ? sig : sigMid) : (fb === lv - 1 ? inkDot : mutedDot)));
    void front;
  }

  /* -------------------- PARETO SVG -------------------- */
  function drawMarker(parent, kind, cx, cy, r, fill, stroke, sw) {
    if (kind === "local_llm") {
      const s = r * 1.7;
      return svgEl("rect", { x: cx - s / 2, y: cy - s / 2, width: s, height: s, rx: r * 0.4, fill, stroke, "stroke-width": sw }, parent);
    }
    if (kind === "rule") {
      const rr = r * 1.25;
      const pts = `${cx},${cy - rr} ${cx + rr * 0.94},${cy + rr * 0.72} ${cx - rr * 0.94},${cy + rr * 0.72}`;
      return svgEl("polygon", { points: pts, fill, stroke, "stroke-width": sw, "stroke-linejoin": "round" }, parent);
    }
    if (kind === "human_log") {
      const rr = r * 1.3;
      const pts = `${cx},${cy - rr} ${cx + rr},${cy} ${cx},${cy + rr} ${cx - rr},${cy}`;
      return svgEl("polygon", { points: pts, fill: cssVar("--chart-bg", "#fafcfe"), stroke: fill, "stroke-width": 2.6, "stroke-linejoin": "round" }, parent);
    }
    return svgEl("circle", { cx, cy, r, fill, stroke, "stroke-width": sw }, parent);
  }

  function renderPareto() {
    const svg = $("paretoSvg");
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    const W = 1000, H = 432, ml = 64, mr = 32, mt = 26, mb = 54;
    const pw = W - ml - mr, ph = H - mt - mb;

    const gridCol = cssVar("--chart-grid", "#ececef");
    const axisCol = cssVar("--chart-axis", "#a1a1aa");
    const tickCol = cssVar("--chart-tick", "#71717a");
    const inkCol = cssVar("--ink", "#18181b");
    const signal = cssVar("--signal", "#ea580c");
    const pillBg = cssVar("--chart-pill-bg", "#ffffff");
    const pillBorder = cssVar("--chart-pill-border", "#e4e4e7");
    const borderStrong = cssVar("--border-strong", "#d4d4d8");
    const haloCol = cssVar("--chart-halo", "#ffffff");

    const rawPts = filteredForPareto().map(entryPoint).filter(Boolean);
    const competitors = rawPts.filter((p) => isCompetitor(p.entry));
    const { front, frontIds } = computePareto(competitors);
    $("compareAllLink").hidden = state.scope === "competitors";
    state.lastFrontierIds = frontIds;
    updateKPIs(front);

    const defs = svgEl("defs", {}, svg);
    const grad = svgEl("linearGradient", { id: "frGrad", x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    svgEl("stop", { offset: "0%", "stop-color": signal, "stop-opacity": "0.08" }, grad);
    svgEl("stop", { offset: "100%", "stop-color": signal, "stop-opacity": "0.005" }, grad);
    const filt = svgEl("filter", { id: "pSh", x: "-8%", y: "-12%", width: "116%", height: "136%" }, defs);
    svgEl("feDropShadow", { dx: 0, dy: 1, stdDeviation: 2, "flood-color": "#18181b", "flood-opacity": "0.05" }, filt);
    const clip = svgEl("clipPath", { id: "pClip" }, defs);
    svgEl("rect", { x: ml, y: mt, width: pw, height: ph }, clip);

    const meta = METRICS_META[state.yMetric];
    const hasZeroLog = state.logX && rawPts.some((p) => p.cost <= 0);
    const gutter = hasZeroLog ? 80 : 0;
    const xStart = ml + gutter, xW = pw - gutter;

    let xmin, xmax;
    if (state.logX) {
      const pos = rawPts.filter((p) => p.cost > 0).map((p) => p.cost);
      xmin = pos.length ? Math.min(...pos) * 0.62 : 0.1;
      xmax = pos.length ? Math.max(...pos) * 1.55 : 10;
      if (xmax / xmin < 3) { xmin *= 0.7; xmax *= 1.4; }
    } else {
      const xs = rawPts.map((p) => p.cost);
      const lo = xs.length ? Math.min(...xs) : 0, hi = xs.length ? Math.max(...xs) : 10;
      const span = hi - lo || Math.max(1, hi);
      xmin = lo <= 0 ? -span * 0.06 : 0;
      xmax = hi === 0 ? 1 : hi + span * 0.14;
    }

    const ys = rawPts.map((p) => p.metric);
    const yLo = ys.length ? Math.min(...ys) : 0, yHi = ys.length ? Math.max(...ys) : 10;
    const ySpan = yHi - yLo || (meta.pct ? 0.2 : 5);
    let ymin = yLo - (meta.pct ? Math.max(0.08, ySpan * 0.22) : Math.max(1.2, ySpan * 0.22));
    let ymax = yHi + (meta.pct ? Math.max(0.1, ySpan * 0.25) : Math.max(1.2, ySpan * 0.25));
    if (meta.pct) ymax = Math.min(1.14, ymax);

    const xPos = (c) => state.logX
      ? (c <= 0 ? ml + gutter * 0.46 : xStart + ((Math.log10(c) - Math.log10(xmin)) / (Math.log10(xmax) - Math.log10(xmin))) * xW)
      : ml + ((c - xmin) / (xmax - xmin)) * pw;
    const yPos = (m) => mt + (1 - (m - ymin) / (ymax - ymin)) * ph;

    if (hasZeroLog) {
      svgEl("rect", { x: ml, y: mt, width: gutter - 8, height: ph, fill: cssVar("--surface-2", "#f4f6f9"), opacity: 0.85 }, svg);
      svgEl("text", { x: ml + (gutter - 8) / 2, y: mt + ph + 22, "text-anchor": "middle", fill: tickCol, "font-size": 11.5, "font-weight": 700 }, svg).textContent = "$0 (本地)";
      const bx = ml + gutter - 4;
      svgEl("line", { x1: bx, y1: mt, x2: bx, y2: mt + ph, stroke: axisCol, "stroke-width": 1, "stroke-dasharray": "4 4", opacity: 0.5 }, svg);
      svgEl("path", { d: `M ${bx - 5} ${mt + ph + 5} L ${bx + 1} ${mt + ph - 5} M ${bx} ${mt + ph + 5} L ${bx + 6} ${mt + ph - 5}`, fill: "none", stroke: axisCol, "stroke-width": 1.4 }, svg);
    }

    for (const t of niceTicks(ymin, ymax, 5)) {
      if (t < ymin - 1e-9 || t > ymax + 1e-9) continue;
      const y = yPos(t), z = Math.abs(t) < 1e-9;
      svgEl("line", { x1: ml, y1: y, x2: ml + pw, y2: y, stroke: z ? axisCol : gridCol, "stroke-width": z ? 1 : 1, "stroke-dasharray": z ? "none" : "2 3", opacity: z ? 0.55 : 1 }, svg);
      svgEl("text", { x: ml - 10, y: y + 4, "text-anchor": "end", fill: tickCol, "font-size": 11.5, "font-weight": 500 }, svg).textContent = meta.pct ? `${Math.round(t * 100)}%` : String(t % 1 === 0 ? Math.round(t) : Number(t.toFixed(1)));
    }

    let xTicks = [];
    if (state.logX) {
      for (let k = Math.floor(Math.log10(xmin)); k <= Math.ceil(Math.log10(xmax)); k++) {
        for (const mult of [1, 2, 5]) {
          const v = mult * Math.pow(10, k);
          if (v >= xmin * 0.99 && v <= xmax * 1.01) xTicks.push(v);
        }
      }
      const sp = []; let lastX = -999;
      for (const v of xTicks) if (xPos(v) - lastX >= 70) { sp.push(v); lastX = xPos(v); }
      xTicks = sp;
    } else xTicks = niceTicks(Math.max(0, xmin), xmax, 6);

    for (const t of xTicks) {
      const x = xPos(t);
      if (x < xStart - 2 || x > ml + pw + 2) continue;
      svgEl("line", { x1: x, y1: mt, x2: x, y2: mt + ph, stroke: gridCol, "stroke-width": 1, "stroke-dasharray": "2 3" }, svg);
      svgEl("text", { x, y: mt + ph + 21, "text-anchor": "middle", fill: tickCol, "font-size": 11.5, "font-weight": 500 }, svg).textContent = fmtAxisDollar(t);
    }

    // Restrained directional hint
    const gx = (hasZeroLog ? xStart : ml) + 12;
    svgEl("rect", { x: gx, y: mt + 10, width: 96, height: 22, rx: 6, fill: cssVar("--tray", "#fafafa"), stroke: pillBorder, "stroke-width": 1 }, svg);
    svgEl("circle", { cx: gx + 12, cy: mt + 21, r: 3, fill: signal }, svg);
    svgEl("text", { x: gx + 21, y: mt + 24.5, "text-anchor": "start", fill: tickCol, "font-size": 11, "font-weight": 500 }, svg).textContent = "↖ 更优前沿";

    if (state.showFrontier && front.length) {
      const fg = svgEl("g", { "clip-path": "url(#pClip)" }, svg);
      let d = `M ${xPos(front[0].cost)} ${yPos(front[0].metric)}`;
      for (let i = 1; i < front.length; i++) d += ` L ${xPos(front[i].cost)} ${yPos(front[i - 1].metric)} L ${xPos(front[i].cost)} ${yPos(front[i].metric)}`;
      const tail = `${d} L ${ml + pw} ${yPos(front[front.length - 1].metric)}`;
      svgEl("path", { d: `${tail} L ${ml + pw} ${mt + ph} L ${xPos(front[0].cost)} ${mt + ph} Z`, fill: "url(#frGrad)" }, fg);
      svgEl("path", { d: tail, fill: "none", stroke: signal, "stroke-width": 1.8, "stroke-dasharray": "5 4", "stroke-linejoin": "round", opacity: 0.9 }, fg);
    }

    svgEl("line", { x1: ml, y1: mt + ph, x2: ml + pw, y2: mt + ph, stroke: axisCol, "stroke-width": 1.2 }, svg);
    svgEl("line", { x1: ml, y1: mt, x2: ml, y2: mt + ph, stroke: axisCol, "stroke-width": 1.2 }, svg);
    const nAxis = Object.values((state.data && state.data.admission) || {}).filter((a) => a.permitted).length || 30;
    svgEl("text", { x: ml + pw / 2, y: H - 14, "text-anchor": "middle", fill: tickCol, "font-size": 11.5, "font-weight": 500 }, svg).textContent =
      (state.xCost === "per1k" ? "USD / 千景" : `API 花费 (USD · ${state.cohort === "core" ? "7景" : nAxis + "景"})`) + (state.logX ? " · 对数" : "") + " →";
    svgEl("text", { x: 18, y: mt + ph / 2, "text-anchor": "middle", fill: tickCol, "font-size": 11.5, "font-weight": 500, transform: `rotate(-90 18 ${mt + ph / 2})` }, svg).textContent = meta.label + " ↑";

    // Place the shared $0 column top down, before positioning nearby paid entries.
    const sorted = [...rawPts].sort((a, b) => {
      if (a.cost === 0 || b.cost === 0) return a.cost - b.cost || b.metric - a.metric;
      return Number(frontIds.has(a.id)) - Number(frontIds.has(b.id));
    });
    const coords = sorted.map((p) => ({ id: p.id, x: xPos(p.cost), y: yPos(p.metric) }));
    const placed = [{ x: gx - 4, y: mt + 6, x2: gx + 104, y2: mt + 36 }];
    const overlap = (a, b, pad) => !(a.x2 + pad < b.x || a.x - pad > b.x2 || a.y2 + pad < b.y || a.y - pad > b.y2);

    const leadLayer = svgEl("g", {}, svg), ptLayer = svgEl("g", {}, svg), lbLayer = svgEl("g", {}, svg);
    const tip = $("tooltip"), wrap = $("chartWrap");

    for (const p of sorted) {
      const e = p.entry, isF = frontIds.has(p.id), col = colorFor(e);
      const cx = xPos(p.cost), cy = yPos(p.metric), dim = state.dimDominated && isCompetitor(e) && !isF;
      const r = isF ? 7.5 : 6;
      const title = p.shortLabel;
      const sub = `${fmtMetric(p.metric, meta)} · ${fmtDollar(p.cost, p.cost > 0 && p.cost < 10 ? 2 : null)}`;
      const pwPill = Math.max(estW(title, 11.5) + 30, estW(sub, 10.2) + 30);
      const phPill = 38;
      const cands = [
        [18, -phPill - 8], [18, -phPill / 2], [-pwPill - 18, -phPill - 8], [18, 12],
        [-pwPill - 18, -phPill / 2], [-pwPill - 18, 12], [-pwPill / 2, -phPill - 18], [-pwPill / 2, 18],
        [18, -phPill - 54], [18, -phPill - 102], [pwPill * 0.65, -phPill - 8], [pwPill + 32, -phPill / 2],
        [18, phPill + 24], [pwPill + 32, 12], [-pwPill - 18, -phPill - 54], [18, -phPill - 150],
        [pwPill + 32, -phPill - 8], [pwPill + 32, -phPill - 54], [pwPill * 1.1, 12], [18, -phPill - 198],
      ];
      let best = null, bestS = Infinity;
      for (let i = 0; i < cands.length; i++) {
        const bx = Math.max(ml + 6, Math.min(ml + pw - pwPill - 6, cx + cands[i][0]));
        const by = Math.max(mt + 6, Math.min(mt + ph - phPill - 6, cy + cands[i][1]));
        const box = { x: bx, y: by, w: pwPill, h: phPill, x2: bx + pwPill, y2: by + phPill };
        let s = i * 4;
        for (const o of placed) if (overlap(box, o, 4)) s += 10000;
        for (const q of coords) { const pad = q.id === p.id ? r + 8 : 11; if (q.x > box.x - pad && q.x < box.x2 + pad && q.y > box.y - pad && q.y < box.y2 + pad) s += 6000; }
        const nx = Math.max(box.x, Math.min(cx, box.x2)), ny = Math.max(box.y, Math.min(cy, box.y2));
        s += Math.hypot(nx - cx, ny - cy) * 0.4;
        if (s < bestS) { bestS = s; best = box; }
      }
      placed.push(best);
      const nx = Math.max(best.x, Math.min(cx, best.x2)), ny = Math.max(best.y, Math.min(cy, best.y2));
      const dist = Math.hypot(nx - cx, ny - cy);
      if (dist > r + 4) {
        const ux = (nx - cx) / dist, uy = (ny - cy) / dist;
        svgEl("line", { x1: (cx + ux * (r + (isF && state.showFrontier ? 5 : 2))).toFixed(1), y1: (cy + uy * (r + (isF && state.showFrontier ? 5 : 2))).toFixed(1), x2: nx.toFixed(1), y2: ny.toFixed(1), stroke: isF ? borderStrong : gridCol, "stroke-width": 1.1, opacity: dim ? 0.25 : 0.9 }, leadLayer);
      }

      const pg = svgEl("g", { style: "cursor:pointer;", opacity: dim ? 0.25 : 1 }, ptLayer);
      if (isF && state.showFrontier) {
        svgEl("circle", { cx, cy, r: r + 5.5, fill: signal, opacity: 0.14 }, pg);
        svgEl("circle", { cx, cy, r: r + 3.2, fill: "none", stroke: signal, "stroke-width": 1.4, opacity: 0.85 }, pg);
      }
      drawMarker(pg, e.model.kind, cx, cy, r, e.local ? haloCol : col, e.local ? col : haloCol, 1.8);

      const lg = svgEl("g", { style: "cursor:pointer;", opacity: dim ? 0.32 : 1 }, lbLayer);
      const rect = svgEl("rect", { x: best.x.toFixed(1), y: best.y.toFixed(1), width: best.w.toFixed(1), height: best.h.toFixed(1), rx: 7, fill: pillBg, stroke: isF ? borderStrong : pillBorder, "stroke-width": 1, filter: "url(#pSh)" }, lg);
      const dot = svgEl("circle", { cx: (best.x + 11).toFixed(1), cy: (best.y + 13.5).toFixed(1), r: 3.3, fill: col }, lg);
      const tt = svgEl("text", { x: (best.x + 20).toFixed(1), y: (best.y + 17).toFixed(1), fill: inkCol, "font-size": 11.5, "font-weight": 600 }, lg);
      tt.textContent = title;
      const tv = svgEl("text", { x: (best.x + 20).toFixed(1), y: (best.y + 30.5).toFixed(1), fill: tickCol, "font-size": 10.2, "font-weight": 500, "font-family": "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" }, lg);
      tv.textContent = sub;
      try {
        const tight = Math.max(tt.getComputedTextLength(), tv.getComputedTextLength()) + 30;
        if (Math.abs(tight - best.w) > 1) {
          const cx0 = Math.max(ml + 6, Math.min(ml + pw - tight - 6, best.x));
          rect.setAttribute("x", cx0.toFixed(1));
          rect.setAttribute("width", tight.toFixed(1));
          dot.setAttribute("cx", (cx0 + 11).toFixed(1));
          tt.setAttribute("x", (cx0 + 20).toFixed(1));
          tv.setAttribute("x", (cx0 + 20).toFixed(1));
        }
      } catch (_) {}

      const bind = (node) => {
        node.addEventListener("mouseenter", (ev) => {
          const m = cohortMetrics(e);
          tip.innerHTML =
            `<div class="tip-head"><span class="tip-dot" style="background:${col}"></span>${esc(e.model.name)}</div>` +
            `<div class="tip-grid">` +
            `<span class="tip-k">${esc(meta.short)}</span><span class="tip-v tip-v-acc">${fmtMetric(p.metric, meta)}</span>` +
            `<span class="tip-k">${state.xCost === "per1k" ? "每千景 API 费用" : "API 总费用"}</span><span class="tip-v">${fmtDollar(p.cost, p.cost < 10 ? 3 : 2)}</span>` +
            (state.cohort === "permitted" && state.xCost === "total" && e.cost.gateway_recorded_usd != null ? `<span class="tip-k">网关实计</span><span class="tip-v">$${num(e.cost.gateway_recorded_usd, 3)}</span>` : "") +
            `<span class="tip-k">碰撞 / 越界</span><span class="tip-v">${num(m.collision_rate * 100, 1)}% / ${num(m.off_corridor_rate * 100, 1)}%</span>` +
            `<span class="tip-k">完成率</span><span class="tip-v">${num(m.completed_rate * 100, 1)}%</span>` +
            (e.latency?.median_s != null ? `<span class="tip-k">${e.latency.scope === "policy_call" ? "本地策略" : "API 请求"} P50</span><span class="tip-v">${medianLatency(e.latency)}</span>` : "") +
            `</div>` +
            `<div class="tip-foot">${isF ? "★ 前沿解 · " : ""}点击展开详情</div>`;
          tip.classList.remove("hidden");
          moveTip(ev, tip, wrap);
        });
        node.addEventListener("mousemove", (ev) => moveTip(ev, tip, wrap));
        node.addEventListener("mouseleave", () => tip.classList.add("hidden"));
        node.addEventListener("click", () => {
          if (e.local) return;
          state.expanded.add(e.run_id);
          renderTable();
          const row = document.querySelector(`tr[data-run="${e.run_id}"]`);
          if (row) row.scrollIntoView({ behavior: "smooth", block: "center" });
        });
      };
      bind(pg); bind(lg);
    }

    // Compact frontier chain (no orphaned trailing arrow)
    const fr = $("frontierStrip");
    if (!front.length) { fr.innerHTML = `<span class="fr-label">前沿</span><span>当前无节点</span>`; return; }
    const chain = front.map((p, i) => {
      const short = p.shortLabel.replace(/\s*\([^)]*\)$/, "");
      const arr = i > 0 ? `<span class="fr-arr">→</span>` : "";
      return `<span class="fr-step">${arr}<span class="fr-pill"><span class="fr-dot" style="background:${colorFor(p.entry)}"></span>${esc(short)} · ${fmtMetric(p.metric, meta)} · ${fmtDollar(p.cost, p.cost > 0 && p.cost < 10 ? 2 : null)}</span></span>`;
    }).join("");
    fr.innerHTML = `<span class="fr-label">前沿</span>${chain}<span class="fr-note">${front.length} / ${competitors.length} 个参赛方法位于前沿</span>`;
  }

  function moveTip(ev, tip, wrap) {
    const r = wrap.getBoundingClientRect();
    const tw = tip.offsetWidth || 240, th = tip.offsetHeight || 140;
    let x = ev.clientX - r.left + 16, y = ev.clientY - r.top + 14;
    if (x + tw + 8 > r.width) x = ev.clientX - r.left - tw - 16;
    if (y + th + 8 > r.height) y = Math.max(8, ev.clientY - r.top - th - 12);
    tip.style.left = wrap.scrollLeft + Math.max(8, x) + "px";
    tip.style.top = Math.max(8, y) + "px";
  }

  /* -------------------- PROFILE TAB -------------------- */
  function renderProfile() {
    const list = allEntries().filter((e) => state.showRef || e.model.kind !== "human_log")
      .sort((a, b) => (a.model.kind === "human_log") - (b.model.kind === "human_log") || (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0));
    const cards = [
      { k: "cls", t: "CLS*", d: "↑", max: Math.max(20, ...list.map((e) => cohortMetrics(e).cls || 0)) * 1.08, f: (v) => num(v, 2) },
      { k: "windows_3s_cls", t: "3s CLS*", d: "↑", max: Math.max(55, ...list.map((e) => cohortMetrics(e).windows_3s_cls || 0)) * 1.05, f: (v) => num(v, 2) },
      { k: "completed_rate", t: "完成率", d: "↑", max: 1, f: (v) => num(v * 100, 1) + "%" },
      { k: "off_corridor_rate", t: "越界率", d: "↓", max: 1, f: (v) => num(v * 100, 1) + "%", inv: true },
      { k: "collision_rate", t: "碰撞率", d: "↓", max: 1, f: (v) => num(v * 100, 1) + "%", inv: true },
      { k: "ds", t: "推进 Δs", d: "m", max: Math.max(150, ...list.map((e) => cohortMetrics(e).ds || 0)) * 1.05, f: (v) => num(v, 1) + " m" },
    ];
    $("profileGrid").innerHTML = cards.map((c) => `<div class="prof-card"><div class="prof-head"><span class="prof-title">${c.t}</span><span class="prof-dir">${c.d}</span></div><div class="prof-rows">` +
      list.map((e) => {
        const v = Number(cohortMetrics(e)[c.k] || 0);
        const pct = Math.max(2, Math.min(100, (v / c.max) * 100));
        const col = e.model.kind === "human_log" ? "#94a3b8" : (c.inv && v > 0.7 ? "#e11d48" : colorFor(e));
        return `<div class="prof-row"><div class="prof-name${e.model.kind === "human_log" ? " is-ref" : ""}"><span class="fr-dot" style="background:${col}"></span>${esc(displayShort(e))}</div><div class="prof-track"><div class="prof-fill" style="width:${pct.toFixed(1)}%;background:${col}"></div></div><div class="prof-val">${c.f(v)}</div></div>`;
      }).join("") + `</div></div>`).join("");
  }

  /* -------------------- LEADERBOARD TABLE -------------------- */
  function visibleRows() {
    return allEntries().filter((e) => {
      if (!state.showRef && e.model.kind === "human_log") return false;
      if (state.kindFilter === "llm_api") return e.model.kind === "llm_api";
      if (state.kindFilter === "local_llm") return e.model.kind === "local_llm";
      if (state.kindFilter === "rule") return e.model.kind === "rule";
      return true;
    }).filter((e) => !state.search || [e.model.name, e.model.api_model_id, e.config.short_label, e.model.family].join(" ").toLowerCase().includes(state.search.toLowerCase()));
  }
  function sortVal(e) {
    const m = cohortMetrics(e);
    switch (state.sortKey) {
      case "name": return e.model.name;
      case "windows_3s_cls": return m.windows_3s_cls ?? -1;
      case "collision_rate": return m.collision_rate ?? 99;
      case "off_corridor_rate": return m.off_corridor_rate ?? 99;
      case "completed_rate": return m.completed_rate ?? -1;
      case "ds": return m.ds ?? -999;
      case "jerk": return m.jerk ?? 999;
      case "cost": return e.model.kind === "human_log" ? 1e9 : pointCost(e);
      case "latency": return (e.latency && e.latency.median_s != null) ? e.latency.median_s : 1e9;
      case "verify": return e.local ? 0 : 1;
      default: return m.cls ?? -1;
    }
  }
  function rateCls(r) { return r <= 0.35 ? "rate-good" : (r <= 0.65 ? "rate-warn" : "rate-bad"); }

  function renderTable() {
    const rows = visibleRows().sort((a, b) => {
      const ar = a.model.kind === "human_log" ? 1 : 0, br = b.model.kind === "human_log" ? 1 : 0;
      if (ar !== br) return ar - br;
      const va = sortVal(a), vb = sortVal(b);
      return typeof va === "string" ? va.localeCompare(vb) * state.sortDir : (va - vb) * state.sortDir;
    });
    const comp = rows.filter((e) => e.model.kind !== "human_log");
    const rankMap = new Map([...comp].sort((a, b) => (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0)).map((e, i) => [e.run_id, i + 1]));
    const maxCls = Math.max(10, ...rows.map((e) => cohortMetrics(e).cls || 0));
    const minCol = Math.min(...comp.map((e) => cohortMetrics(e).collision_rate ?? 1));
    const minOff = Math.min(...comp.map((e) => cohortMetrics(e).off_corridor_rate ?? 1));
    const maxComp = Math.max(...comp.map((e) => cohortMetrics(e).completed_rate ?? 0));
    const minJerk = Math.min(...comp.map((e) => cohortMetrics(e).jerk ?? 999));

    document.querySelectorAll("#lbTable thead th").forEach((th) => {
      const k = th.getAttribute("data-key");
      th.classList.toggle("is-sorted", k === state.sortKey);
      if (k === state.sortKey) th.setAttribute("data-dir", String(state.sortDir));
      else th.removeAttribute("data-dir");
    });

    const body = $("lbBody");
    body.innerHTML = "";
    let divDone = false;
    for (const e of rows) {
      const m = cohortMetrics(e), isRef = e.model.kind === "human_log";
      if (isRef && !divDone && comp.length) {
        const dtr = document.createElement("tr"); dtr.className = "ref-divider";
        dtr.innerHTML = `<td colspan="12">参考轨迹 · 非参赛</td>`;
        body.appendChild(dtr); divDone = true;
      }
      const rank = rankMap.get(e.run_id);
      const rankHtml = isRef
        ? `<span class="rank-num rank-ref">REF</span>`
        : `<span class="rank-num${rank <= 3 ? " rank-top" : ""}">${rank}</span>`;
      const expKey = (e.local ? "local:" : "") + e.run_id;
      const isExp = state.expanded.has(expKey), isP = state.lastFrontierIds.has(expKey), col = colorFor(e);

      const effort = e.config.reasoning_effort
        ? `<span class="tag-quiet">${esc(e.config.reasoning_effort)}</span>`
        : (e.model.kind === "local_llm" ? `<span class="tag-quiet">local</span>` : "");
      const pChip = isP ? `<span class="tag-pareto" title="${esc($("scopeSel").selectedOptions[0].textContent)} · API 费用与 ${METRICS_META[state.yMetric].label} 前沿">Pareto</span>` : "";
      const lChip = e.local ? `<span class="tag-local">预览</span>` : "";

      let costHtml = `<span class="mv-muted">—</span>`;
      if (!isRef) {
        if (e.model.kind === "llm_api") {
          const gw = state.cohort === "permitted" && e.cost.gateway_recorded_usd != null ? `<span class="cost-sub">实计 $${num(e.cost.gateway_recorded_usd, 3)}</span>` : "";
          costHtml = `<span class="cost-cell"><span class="mv">$${num(pointCost(e), 3)}</span>${gw}</span>`;
        } else {
          costHtml = `<span class="cost-cell"><span class="mv-muted">$0</span><span class="cost-sub">本地</span></span>`;
        }
      }
      const latHtml = e.latency?.median_s != null ? `<span class="mv" title="${e.latency.scope === "policy_call" ? "本地 plan(obs)" : "API 请求"}">${medianLatency(e.latency)}</span>` : `<span class="mv-muted">—</span>`;
      const verHtml = e.local ? `<span class="verify-local">未验</span>` : `<span class="verify-ok" title="已通过轨迹重放校验">✓</span>`;

      const colCls = !isRef && m.collision_rate === minCol ? "mv-best" : (m.collision_rate >= 0.85 ? "mv-high-err" : "mv");
      const offCls = !isRef && m.off_corridor_rate === minOff ? "mv-best" : (m.off_corridor_rate >= 0.8 ? "mv-high-err" : "mv");
      const cmpCls = !isRef && m.completed_rate === maxComp ? "mv-strong" : "mv";
      const jrkCls = !isRef && m.jerk === minJerk ? "mv-best" : "mv";

      const tr = document.createElement("tr");
      tr.className = "data-row" + (isRef ? " ref-row" : "") + (isExp ? " is-expanded" : "");
      tr.setAttribute("data-run", e.run_id);
      tr.innerHTML =
        `<td class="td-rank">${rankHtml}</td>` +
        `<td><div class="model-wrap"><span class="model-dot" style="background:${isRef ? "#a1a1aa" : col}"></span><div class="model-line"><span class="model-name">${esc(e.model.name)}</span>${effort}${pChip}${lChip}</div></div></td>` +
        `<td class="td-num"><span class="cls-cell"><span class="mv-hero">${num(m.cls, 2)}</span><span class="bar${isRef ? " bar-ref" : (rank === 1 ? " bar-leader" : "")}"><i style="width:${Math.max(m.cls > 0 ? 6 : 0, Math.min(100, (m.cls || 0) / maxCls * 100)).toFixed(1)}%"></i></span></span></td>` +
        `<td class="td-num"><span class="mv${!isRef && rank === 1 ? " mv-strong" : ""}">${num(m.windows_3s_cls, 2)}</span></td>` +
        `<td class="td-num"><span class="${colCls}">${num(m.collision_rate * 100, 1)}%</span></td>` +
        `<td class="td-num"><span class="${offCls}">${num(m.off_corridor_rate * 100, 1)}%</span></td>` +
        `<td class="td-num"><span class="${cmpCls}">${num(m.completed_rate * 100, 1)}%</span></td>` +
        `<td class="td-num"><span class="mv">${num(m.ds, 1)}</span></td>` +
        `<td class="td-num"><span class="${jrkCls}">${num(m.jerk, 2)}</span></td>` +
        `<td class="td-num">${costHtml}</td>` +
        `<td class="td-num">${latHtml}</td>` +
        `<td class="td-verify">${verHtml}</td>`;
      tr.addEventListener("click", () => {
        if (state.expanded.has(expKey)) state.expanded.delete(expKey);
        else state.expanded.add(expKey);
        renderTable();
      });
      body.appendChild(tr);

      if (isExp) {
        const dtr = document.createElement("tr"); dtr.className = "detail-row";
        const td = document.createElement("td"); td.colSpan = 12;
        td.innerHTML = buildDrawer(e);
        dtr.appendChild(td); body.appendChild(dtr);
      }
    }
  }

  function buildDrawer(e) {
    const m = cohortMetrics(e), u = e.cost.usage, pr = e.cost.pricing, gw = e.cost.gateway_recorded_usd;
    const fFull = Number(e.cost.total_usd || 0);
    const costCard = `<div class="drawer-card"><div class="dc-title">成本对账</div>
      <div class="kv"><span>当前组 (${m.n} 景)</span><b>${e.model.kind === "human_log" ? "—" : "$" + num(pointCost(e), 4)}</b></div>
      ${gw != null ? `<div class="kv"><span>网关实计 (${m.n || 30} 景)</span><b>$${num(gw, 4)} (${gw >= fFull ? "+" : ""}${(((gw - fFull) / fFull) * 100).toFixed(1)}%)</b></div>` : ""}
      ${e.cost.cost_per_1000_episodes_usd != null ? `<div class="kv"><span>每千景</span><b>$${num(e.cost.cost_per_1000_episodes_usd, 2)}</b></div>` : ""}
      ${pr ? `<div class="kv"><span>单价 $/M</span><b>${num(pr.input_per_million, 2)} / ${num(pr.cached_input_per_million, 2)} / ${num(pr.output_per_million, 2)}</b></div>` : ""}
    </div>`;

    let tkCard = `<div class="drawer-card"><div class="dc-title">TOKEN</div><div class="kv"><span>用量</span><b>无 (离线/参考)</b></div></div>`;
    if (u) {
      const ca = Number(u.cached_tokens || 0), ni = Math.max(0, Number(u.prompt_tokens || 0) - ca);
      const re = Number(u.reasoning_tokens || 0), an = Math.max(0, Number(u.completion_tokens || 0) - re);
      const tot = Math.max(1, ca + ni + re + an);
      tkCard = `<div class="drawer-card"><div class="dc-title">TOKEN · ${e.cost.requests || 680} 次</div>
        <div class="token-bar"><div class="tk-in" style="width:${(ni / tot * 100).toFixed(1)}%"></div><div class="tk-cache" style="width:${(ca / tot * 100).toFixed(1)}%"></div><div class="tk-out" style="width:${(an / tot * 100).toFixed(1)}%"></div><div class="tk-reason" style="width:${(re / tot * 100).toFixed(1)}%"></div></div>
        <div class="tk-leg"><span><i class="tk-dot tk-in"></i>入 ${(ni / 1e6).toFixed(2)}M</span><span><i class="tk-dot tk-cache"></i>缓 ${(ca / 1e3).toFixed(0)}k</span><span><i class="tk-dot tk-out"></i>答 ${(an / 1e3).toFixed(0)}k</span><span><i class="tk-dot tk-reason"></i>推 ${(re / 1e3).toFixed(0)}k</span></div>
      </div>`;
    }

    let latCard = `<div class="drawer-card"><div class="dc-title">协议与回退</div><div class="kv"><span>周期 / 时域</span><b>0.5 s / 20 s</b></div><div class="kv"><span>CV 回退</span><b>${m.cv_fallbacks_total || 0}</b></div></div>`;
    if (e.latency && e.latency.median_s != null) {
      const local = e.latency.scope === "policy_call";
      const cap = Math.max(local ? 0.001 : 60, e.latency.p95_s || 0);
      const values = [e.latency.median_s, e.latency.mean_s, e.latency.p95_s].map(s => s == null ? "—" : num(local ? 1000 * s : s, local ? 3 : 2));
      latCard = `<div class="drawer-card"><div class="dc-title">${local ? "本地 plan(obs) · " + num(e.latency.samples, 0) + " 次" : "API 请求延迟"}</div>
        <div class="lat-track"><div class="lat-range" style="left:0;width:${Math.min(100, e.latency.p95_s / cap * 100).toFixed(1)}%"></div><div class="lat-med" style="left:${Math.min(100, e.latency.median_s / cap * 100).toFixed(1)}%"></div><div class="lat-mean" style="left:${Math.min(100, e.latency.mean_s / cap * 100).toFixed(1)}%"></div></div>
        <div class="kv"><span>P50 / 均值 / P95</span><b>${values.join(" / ")} ${local ? "ms" : "s"}</b></div>
        ${local ? '<div class="kv">含坐标转换，排除观测构造、跟踪与评分</div>' : `<div class="kv"><span>错误 / 回退</span><b>${e.source.api_errors ?? 0} / ${m.cv_fallbacks_total || 0}</b></div>`}
      </div>`;
    }

    const safCard = `<div class="drawer-card"><div class="dc-title">安全补充</div>
      ${m.clean_completed_rate != null ? `<div class="kv"><span>完成且无碰撞、越界</span><b>${Math.round(m.clean_completed_rate * m.n)} / ${m.n} 景</b></div>` : ""}
      <div class="kv"><span>cmin / TTC</span><b>${num(m.cmin, 3)} m / ${num(m.ttc, 3)} s</b></div>
      <div class="kv"><span>低速时长</span><b>${num(m.stop, 2)} s</b></div>
      <div class="kv"><span>碰 / 越帧</span><b>${num(m.nc, 1)} / ${num(m.no, 1)}</b></div>
    </div>`;

    const adm = state.data.admission || {};
    const eps = (e.episodes_compact || []).filter((ep) => adm[ep.scene] && adm[ep.scene].permitted)
      .sort((a, b) => a.scene.localeCompare(b.scene));
    const repo = "https://github.com/xiaoan17/Tactics-Drive-Bench/tree/main";
    const sourceLink = e.run_id === "rule-hl-drive-v14" ? `<a href="${repo}/examples/hl_drive_v14" target="_blank" rel="noopener">策略源码</a>` : "";
    const links = e.local ? "" : `<span class="drawer-links">${sourceLink}<a href="${repo}/results/${encodeURIComponent(e.run_id)}" target="_blank" rel="noopener">results/</a>${e.model.kind === "llm_api" ? `<a href="${repo}/outputs/${encodeURIComponent(e.run_id)}" target="_blank" rel="noopener">outputs/</a>` : ""}</span>`;
    const tiles = eps.map((ep) => {
      const st = ep.col && ep.off ? "st-both" : (ep.col ? "st-col" : (ep.off ? "st-off" : "st-pass"));
      const tag = [ep.col ? "碰" : "", ep.off ? "越界" : "", ep.completed ? "✓完成" : ""].filter(Boolean).join("·") || "无事件";
      return `<div class="scene-tile ${st}"><div class="st-id"><span>${esc(ep.scene)}</span></div><div class="st-score">${num(ep.cls, 1)}</div><div class="st-tag">${tag}</div></div>`;
    }).join("");
    return `<div class="drawer-grid">${costCard}${tkCard}${latCard}${safCard}</div><div class="scene-strip-head"><span>逐场景结果（${eps.length} 景）</span>${links}</div><div class="scene-tiles">${tiles}</div>`;
  }

  /* -------------------- SCENARIO MATRIX -------------------- */
  function renderMatrix() {
    const adm = state.data.admission || {};
    const scenes = Object.keys(adm).filter((s) => adm[s].permitted).sort();
    const entries = allEntries().filter((e) => state.showRef || e.model.kind !== "human_log")
      .sort((a, b) => (a.model.kind === "human_log") - (b.model.kind === "human_log") || (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0));

    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    const scLabel = (sc) => {
      const idx = sc.indexOf("_");
      if (idx > 0) return `<span class="mx-sc-site">${esc(sc.slice(0, idx))}</span><span class="mx-sc-id">${esc(sc.slice(idx + 1))}</span>`;
      return esc(sc);
    };
    let html = `<table class="mx-table"><thead><tr><th class="mx-row-label">模型</th>` +
      scenes.map((sc) => `<th class="mx-scene-col" title="${esc(sc)}">${scLabel(sc)}</th>`).join("") + `</tr></thead><tbody>`;

    for (const e of entries) {
      const em = new Map((e.episodes_compact || []).map((x) => [x.scene, x]));
      const isRef = e.model.kind === "human_log", col = colorFor(e);
      const mxLabel = displayShort(e).replace(/\s*\([^)]*\)$/, "");
      html += `<tr><th class="mx-row-label" title="${esc(displayShort(e))}"><span class="mx-row-wrap${isRef ? " mx-row-ref" : ""}"><span class="mx-row-dot" style="background:${isRef ? "#a1a1aa" : col}"></span>${esc(mxLabel)}</span></th>`;
      for (const sc of scenes) {
        const ep = em.get(sc);
        if (!ep) { html += `<td><div class="mx-cell is-empty">—</div></td>`; continue; }
        let cls = "is-pass", st = "", txt = num(ep.cls, 0);
        if (ep.col && ep.off) { cls = "is-both"; txt = "C+O"; }
        else if (ep.col) { cls = "is-col"; txt = "碰"; }
        else if (ep.off) { cls = "is-off"; txt = "越"; }
        else {
          const t = Math.max(0.24, Math.min(1, Number(ep.cls || 0) / 80));
          const bg = isDark ? `rgba(34,197,94,${(0.22 + t * 0.56).toFixed(2)})` : `rgba(21,128,61,${(0.14 + t * 0.68).toFixed(2)})`;
          st = `style="background:${bg};color:${t > 0.52 || isDark ? "#fff" : "#14532d"};border-color:rgba(21,128,61,${isDark ? "0.35" : "0.28"})"`;
        }
        const dot = ep.completed ? `<span class="mx-comp-dot"></span>` : "";
        const payload = esc(JSON.stringify({ s: displayShort(e), sc, col, cls: ep.cls, hit: ep.col, off: ep.off, ds: ep.ds, j: ep.jerk, done: ep.completed, ds_: ep.completed_s, run: e.run_id, local: !!e.local }));
        html += `<td><div class="mx-cell ${cls}" ${st} data-ep="${payload}">${txt}${dot}</div></td>`;
      }
      html += `</tr>`;
    }
    $("scenarioMatrix").innerHTML = html + `</tbody></table>`;

    const tip = $("matrixTooltip");
    $("scenarioMatrix").querySelectorAll(".mx-cell[data-ep]").forEach((cell) => {
      cell.addEventListener("mouseenter", (ev) => {
        const d = JSON.parse(cell.getAttribute("data-ep"));
        const status = d.hit && d.off ? "碰撞 + 越界" : (d.hit ? "碰撞" : (d.off ? "越界" : "无事件"));
        tip.innerHTML = `<div class="tip-head"><span class="tip-dot" style="background:${d.col}"></span>${esc(d.s)} · ${esc(d.sc)}</div>` +
          `<div class="tip-grid"><span class="tip-k">状态</span><span class="tip-v${!d.hit && !d.off ? " tip-v-acc" : ""}">${status}</span>` +
          `<span class="tip-k">CLS*</span><span class="tip-v">${num(d.cls, 2)}</span>` +
          `<span class="tip-k">推进 Δs</span><span class="tip-v">${num(d.ds, 1)} m</span>` +
          `<span class="tip-k">Jerk</span><span class="tip-v">${num(d.j, 2)}</span>` +
          `<span class="tip-k">出口</span><span class="tip-v">${d.done ? `✓ ${num(d.ds_, 1)} s` : "—"}</span></div>`;
        tip.classList.remove("hidden");
        posFixed(ev, tip);
      });
      cell.addEventListener("mousemove", (ev) => posFixed(ev, tip));
      cell.addEventListener("mouseleave", () => tip.classList.add("hidden"));
      cell.addEventListener("click", () => {
        const d = JSON.parse(cell.getAttribute("data-ep"));
        if (d.local) return;
        state.expanded.add(d.run);
        renderTable();
        const r = document.querySelector(`tr[data-run="${d.run}"]`);
        if (r) r.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
  }
  function posFixed(ev, tip) {
    tip.style.position = "fixed";
    const tw = tip.offsetWidth || 220, th = tip.offsetHeight || 130;
    tip.style.left = Math.max(8, ev.clientX + tw + 20 > window.innerWidth ? ev.clientX - tw - 12 : ev.clientX + 12) + "px";
    tip.style.top = Math.max(8, ev.clientY + th + 20 > window.innerHeight ? ev.clientY - th - 12 : ev.clientY + 12) + "px";
  }

  /* -------------------- LOCAL JSON IMPORT -------------------- */
  function makeLocal(obj) {
    const e = JSON.parse(JSON.stringify(obj));
    e.local = true;
    e.run_id = e.run_id || ("local-" + Math.random().toString(36).slice(2, 7));
    e.model = e.model || { name: e.run_id, family: "LocalPreview", kind: "llm_api" };
    if (!e.model.kind) e.model.kind = "llm_api";
    e.config = e.config || { label: e.model.name };
    e.cost = e.cost || { total_usd: 0 };
    e.cohorts = e.cohorts || {};
    if (!e.cohorts.permitted) { const m = e.leaderboard_metrics || e.metrics || {}; e.cohorts.permitted = m; e.cohorts.core = e.cohorts.core || m; }
    return e;
  }
  function fromEpisodes(eps, name) {
    const c = (x) => Math.max(0, Math.min(1, Number(x) || 0));
    const avg = (f) => eps.length ? eps.reduce((a, r) => a + Number(f(r) || 0), 0) / eps.length : 0;
    const m = {
      cls: avg((r) => r.col || r.off ? 0 : (45 * c(r.ds / Math.max(2, r.logged || 2)) + 35 * c(r.cmin / 1.5) + 20 * c(1 - r.jerk / 4.1))),
      windows_3s_cls: avg((r) => r.windows_3s_mean_cls ?? r.cls),
      collision_rate: avg((r) => r.col), off_corridor_rate: avg((r) => r.off),
      collision_free_rate: avg((r) => r.col ? 0 : 1), event_free_rate: avg((r) => r.col || r.off ? 0 : 1),
      completed_rate: avg((r) => r.completed ? 1 : 0), ds: avg((r) => r.ds), jerk: avg((r) => r.jerk),
      cmin: avg((r) => r.cmin), ttc: avg((r) => r.ttc), nc: avg((r) => r.nc), no: avg((r) => r.no), stop: avg((r) => r.stop), n: eps.length,
    };
    return makeLocal({ run_id: name.replace(/[^A-Za-z0-9_-]/g, "_"), model: { name: name + " (预览)", family: "LocalPreview", kind: "llm_api" }, config: { short_label: name }, cost: { total_usd: 0 }, metrics: m, cohorts: { permitted: m, core: m }, episodes_compact: eps.map((r) => ({ scene: r.scene, cls: r.cls || 0, col: r.col ? 1 : 0, off: r.off ? 1 : 0, ds: r.ds || 0, jerk: r.jerk || 0, completed: r.completed ? 1 : 0, completed_s: r.completed_s || null })) });
  }
  async function handleFiles(files) {
    let ok = 0; const errs = [];
    for (const f of files) {
      try {
        const txt = (await f.text()).trim();
        if (!txt) continue;
        if (f.name.endsWith(".jsonl") || (!txt.startsWith("{") && !txt.startsWith("["))) {
          state.localEntries.push(fromEpisodes(txt.split(/\r?\n/).filter(Boolean).map((l) => JSON.parse(l)), f.name.replace(/\.jsonl$/, "")));
        } else {
          const obj = JSON.parse(txt);
          if (Array.isArray(obj)) state.localEntries.push(fromEpisodes(obj, f.name.replace(/\.json$/, "")));
          else if (obj.entries) obj.entries.forEach((x) => state.localEntries.push(makeLocal(x)));
          else if (obj.episodes) state.localEntries.push(fromEpisodes(obj.episodes, obj.run_id || f.name));
          else state.localEntries.push(makeLocal(obj));
        }
        ok++;
      } catch (err) { errs.push(`${f.name}: ${err.message}`); }
    }
    if (ok) { state.scope = "all"; $("scopeSel").value = "all"; refreshAll(); }
    $("importMsg").textContent = [`已导入 ${ok} 个预览`, ...errs].join(" · ");
    $("importStatus").classList.remove("hidden");
  }

  /* -------------------- EXPORTS -------------------- */
  function buildSvgStr() {
    const s = $("paretoSvg").cloneNode(true);
    s.setAttribute("xmlns", NS); s.setAttribute("width", "1000"); s.setAttribute("height", "432");
    const bg = document.createElementNS(NS, "rect");
    bg.setAttribute("x", 0); bg.setAttribute("y", 0); bg.setAttribute("width", 1000); bg.setAttribute("height", 432);
    bg.setAttribute("fill", cssVar("--chart-bg", "#ffffff"));
    s.insertBefore(bg, s.firstChild);
    const st = document.createElementNS(NS, "style");
    st.textContent = `text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif;}`;
    s.insertBefore(st, s.firstChild);
    return new XMLSerializer().serializeToString(s);
  }
  function dlBlob(blob, name) {
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  /* -------------------- STATE & EVENTS -------------------- */
  function refreshAll() {
    renderPareto();
    if (state.viewTab === "profile") renderProfile();
    renderTable();
    renderMatrix();
  }
  function setCohort(v) {
    state.cohort = v; $("cohortSel").value = v;
    document.querySelectorAll("#cohortSeg .cs-btn").forEach((b) => { const a = b.getAttribute("data-cohort") === v; b.classList.toggle("active", a); b.setAttribute("aria-selected", String(a)); });
    refreshAll();
  }
  function setY(v) {
    state.yMetric = v; $("yMetricSel").value = v;
    document.querySelectorAll("#yMetricPills .mpill").forEach((b) => b.classList.toggle("active", b.getAttribute("data-val") === v));
    renderPareto();
    renderTable();
  }
  function setTab(v) {
    state.viewTab = v;
    document.querySelectorAll("#chartViewTabs .seg-btn").forEach((b) => { const a = b.getAttribute("data-view") === v; b.classList.toggle("active", a); b.setAttribute("aria-selected", String(a)); });
    $("paretoPane").classList.toggle("hidden", v !== "pareto");
    $("profilePane").classList.toggle("hidden", v !== "profile");
    if (v === "profile") renderProfile();
  }
  function setKind(v) {
    state.kindFilter = v; $("kindFilter").value = v;
    document.querySelectorAll("#kindSeg .seg-btn").forEach((b) => b.classList.toggle("active", b.getAttribute("data-kind") === v));
    renderTable();
  }

  function bindEvents() {
    $("themeToggleBtn").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("tdb-theme", next); } catch (_) {}
      refreshAll();
    });
    document.querySelectorAll("#chartViewTabs .seg-btn").forEach((b) => b.addEventListener("click", () => setTab(b.getAttribute("data-view"))));
    document.querySelectorAll("#yMetricPills .mpill").forEach((b) => b.addEventListener("click", () => setY(b.getAttribute("data-val"))));
    document.querySelectorAll("#kindSeg .seg-btn").forEach((b) => b.addEventListener("click", () => setKind(b.getAttribute("data-kind"))));

    $("yMetricSel").addEventListener("change", (e) => setY(e.target.value));
    $("kindFilter").addEventListener("change", (e) => setKind(e.target.value));
    $("scopeSel").addEventListener("change", (e) => { state.scope = e.target.value; refreshAll(); });
    $("xCostSel").addEventListener("change", (e) => { state.xCost = e.target.value; renderPareto(); });
    $("logXChk").addEventListener("change", (e) => { state.logX = e.target.checked; renderPareto(); });
    $("showFrontierChk").addEventListener("change", (e) => { state.showFrontier = e.target.checked; renderPareto(); });
    $("dimDominatedChk").addEventListener("change", (e) => { state.dimDominated = e.target.checked; renderPareto(); });
    $("searchInput").addEventListener("input", (e) => { state.search = e.target.value; renderTable(); });
    $("showRefChk").addEventListener("change", (e) => { state.showRef = e.target.checked; renderTable(); renderMatrix(); if (state.viewTab === "profile") renderProfile(); });

    $("exportSvgBtn").addEventListener("click", () => dlBlob(new Blob([buildSvgStr()], { type: "image/svg+xml;charset=utf-8" }), `pareto-${state.cohort}-${state.yMetric}.svg`));
    $("exportPngBtn").addEventListener("click", () => {
      const img = new Image(), url = URL.createObjectURL(new Blob([buildSvgStr()], { type: "image/svg+xml;charset=utf-8" }));
      img.onload = () => {
        const cv = document.createElement("canvas"); cv.width = 2000; cv.height = 864;
        const ctx = cv.getContext("2d"); ctx.scale(2, 2); ctx.drawImage(img, 0, 0); URL.revokeObjectURL(url);
        cv.toBlob((b) => b && dlBlob(b, `pareto-${state.cohort}-${state.yMetric}.png`), "image/png");
      };
      img.src = url;
    });
    $("downloadJsonBtn").addEventListener("click", () => dlBlob(new Blob([JSON.stringify(Object.assign({}, state.data, { entries: allEntries() }), null, 2)], { type: "application/json" }), "tactics-drive-bench-leaderboard.json"));

    document.querySelectorAll("#lbTable thead th").forEach((th) => th.addEventListener("click", () => {
      const k = th.getAttribute("data-key");
      if (state.sortKey === k) state.sortDir = -state.sortDir;
      else { state.sortKey = k; state.sortDir = ["collision_rate", "off_corridor_rate", "jerk", "cost", "latency", "name"].includes(k) ? 1 : -1; }
      renderTable();
    }));

    const dz = $("dropzone"), fi = $("fileInput");
    dz.addEventListener("click", () => fi.click());
    dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fi.click(); } });
    fi.addEventListener("change", () => handleFiles(fi.files));
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("dragover"); handleFiles(e.dataTransfer.files); });
    $("clearLocalBtn").addEventListener("click", () => { state.localEntries = []; fi.value = ""; $("importStatus").classList.add("hidden"); refreshAll(); });

    const copyTxt = async (text, btn, okLbl) => {
      const orig = btn.innerHTML;
      try { await navigator.clipboard.writeText(text); } catch (_) {
        const ta = document.createElement("textarea"); ta.value = text; ta.style.cssText = "position:fixed;opacity:0";
        document.body.appendChild(ta); ta.select(); document.execCommand("copy"); document.body.removeChild(ta);
      }
      btn.classList.add("is-copied"); btn.textContent = okLbl;
      setTimeout(() => { btn.classList.remove("is-copied"); btn.innerHTML = orig; }, 1500);
    };
    document.querySelectorAll("[data-copy-target]").forEach((btn) => btn.addEventListener("click", () => {
      const el = $(btn.getAttribute("data-copy-target"));
      if (el) copyTxt(el.textContent.trim(), btn, "✓ 已复制");
    }));
    $("copyAllBibBtn").addEventListener("click", () => {
      copyTxt($("bib-han2026").textContent.trim() + "\n\n" + $("bib-ji2026").textContent.trim(), $("copyAllBibBtn"), "✓ 已复制全部");
    });
  }

  async function init() {
    const p = new URLSearchParams(location.search);
    const em = p.get("embed");
    if (em === "pareto" || em === "table") document.body.classList.add("embed-" + em);
    const sc = p.get("scope");
    if (sc && ["llm_api", "llm_all", "with_cv", "competitors", "all"].includes(sc)) { state.scope = sc; $("scopeSel").value = sc; }
    if (p.get("logx") === "1") { state.logX = true; $("logXChk").checked = true; }
    bindEvents();
    state.data = window.TDB_LEADERBOARD || await (await fetch("data/leaderboard.json")).json();
    refreshAll();
    if (p.get("view") === "profile") setTab("profile");
    if (p.get("expand")) { state.expanded.add(p.get("expand")); renderTable(); }
  }
  init();
})();
