/* Tactics-Drive-Bench Leaderboard, Pareto Frontier & Scenario Diagnostics — vanilla JS (zero CDN) */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";

  const PALETTE = {
    DeepSeek: "#1d6fb8",
    MiniMax: "#d97706",
    Kimi: "#b03a77",
    Step: "#0d9488",
    TextDrive: "#d95f02",
    RiskPlan: "#0284c7",
    GameFormer: "#6d28d9",
    RuleBaseline: "#64748b",
    Reference: "#64748b",
    LocalPreview: "#7c3aed",
    default: "#4f46e5",
  };

  const METRICS_META = {
    cls: { label: "CLS* (20 s)", short: "CLS*", unit: "", pct: false, digits: 2, max: 100 },
    windows_3s_cls: { label: "3 s 滑窗 CLS* 均值", short: "3s CLS*", unit: "", pct: false, digits: 2, max: 100 },
    completed_rate: { label: "任务完成率", short: "完成率", unit: "%", pct: true, digits: 1, max: 1 },
    collision_free_rate: { label: "无碰撞场景比例", short: "无碰撞", unit: "%", pct: true, digits: 1, max: 1 },
    event_free_rate: { label: "无碰撞且无越廊比例", short: "零事件", unit: "%", pct: true, digits: 1, max: 1 },
    ds: { label: "平均沿线推进距离 Δs", short: "推进 Δs", unit: " m", pct: false, digits: 1, max: null },
  };

  const CHECK_LABELS = {
    source_overlap: "源数据车框重叠",
    initial_overlap: "接管起点重叠",
    check_boundary: "边界敏感",
    sparse_guide: "引导线稀疏",
    center_disagrees: "中心线差异",
    beyond_exit: "越过出口延伸",
    no_photo: "无航拍图对照",
    proxy_only: "仅代理几何",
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
    epCache: {},
    lastFrontierIds: new Set(),
  };

  /* -------------------- HELPERS -------------------- */
  function svgEl(tag, attrs, parent) {
    const node = document.createElementNS(NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) node.setAttribute(k, String(v));
      }
    }
    if (parent) parent.appendChild(node);
    return node;
  }

  function cssVar(name, fallback) {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }

  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  function num(v, d) {
    return v == null || !isFinite(Number(v)) ? "—" : Number(v).toFixed(d);
  }

  function fmtMetric(v, meta) {
    if (v == null || !isFinite(Number(v))) return "—";
    return meta.pct ? (Number(v) * 100).toFixed(meta.digits) + "%" : Number(v).toFixed(meta.digits) + (meta.unit || "");
  }

  function fmtDollar(v, digits) {
    if (v == null || !isFinite(Number(v))) return "—";
    const x = Number(v);
    if (digits != null) return "$" + x.toFixed(digits);
    if (x === 0) return "$0";
    if (x >= 100) return "$" + x.toFixed(0);
    if (x >= 10) return "$" + x.toFixed(2);
    if (x >= 1) return "$" + x.toFixed(2);
    if (x >= 0.01) return "$" + x.toFixed(3);
    return "$" + x.toFixed(4);
  }

  function fmtAxisDollar(v) {
    if (Math.abs(v) < 1e-9) return "$0";
    const av = Math.abs(v);
    if (av >= 100) return "$" + Math.round(v);
    if (av >= 1) return Number.isInteger(Number(v.toFixed(2))) ? "$" + Math.round(v) : "$" + Number(v.toFixed(1));
    if (av >= 0.1) return "$" + Number(v.toFixed(2));
    return "$" + Number(v.toFixed(3));
  }

  function familyOf(entry) {
    if (entry.local) return "LocalPreview";
    const fam = (entry.model && entry.model.family) || "";
    const name = (entry.model && entry.model.name) || "";
    const text = (fam + " " + name).toLowerCase();
    for (const key of ["DeepSeek", "MiniMax", "Kimi", "Step", "TextDrive", "RiskPlan", "GameFormer", "RuleBaseline"]) {
      if (text.includes(key.toLowerCase())) return key;
    }
    if (entry.model && entry.model.kind === "human_log") return "Reference";
    if (entry.model && entry.model.kind === "rule") return "RuleBaseline";
    return fam || "default";
  }

  function colorFor(entry) {
    const fam = familyOf(entry);
    return PALETTE[fam] || PALETTE.default;
  }

  function displayShort(entry) {
    if (entry.config && entry.config.short_label) return entry.config.short_label;
    if (entry.model && entry.model.kind === "human_log") return "Human Log";
    if ((entry.run_id || "").startsWith("rule-cv")) return "CV (C2)";
    if ((entry.model && entry.model.name || "").includes("TextDrive")) return "TextDrive v0.2.1";
    return (entry.model && entry.model.name) || entry.run_id;
  }

  function modelSubtext(entry) {
    if (entry.local) return "local preview · not verified";
    if (entry.model.kind === "llm_api") return entry.model.api_model_id || (entry.model.family + " API");
    if (entry.model.kind === "local_llm") return "Local LLM · offline inference";
    if (entry.model.kind === "rule") return "Rule baseline · constant velocity";
    if (entry.model.kind === "human_log") return "Measured replay · non-competing";
    return entry.model.family || "";
  }

  function kindLabel(entry) {
    if (entry.local) return "本地预览";
    if (entry.model.kind === "llm_api") return "云端 LLM";
    if (entry.model.kind === "local_llm") return "本地 LLM";
    if (entry.model.kind === "rule") return "规则基线";
    if (entry.model.kind === "human_log") return "实测参考";
    return entry.model.kind || "";
  }

  function allEntries() {
    return (state.data.entries || []).concat(state.localEntries);
  }

  function cohortMetrics(e) {
    if (e.cohorts && e.cohorts[state.cohort]) return e.cohorts[state.cohort];
    if (e.leaderboard_metrics) return e.leaderboard_metrics;
    return e.metrics || {};
  }

  function pointCost(e) {
    const m = cohortMetrics(e);
    const nTotal = (e.verification && e.verification.scenes_present) || m.n || 17;
    const totalCost = Number((e.cost && e.cost.total_usd) || 0);
    const nCohort = m.n || (state.cohort === "core" ? 7 : 17);
    let cTotal = totalCost;
    if (e.cohort_cost_usd && e.cohort_cost_usd[state.cohort] != null) {
      cTotal = Number(e.cohort_cost_usd[state.cohort]);
    } else if (totalCost > 0 && nCohort !== nTotal) {
      cTotal = totalCost * (nCohort / nTotal);
    }
    if (state.xCost === "per1k") return (cTotal / Math.max(1, nCohort)) * 1000;
    return cTotal;
  }

  function metricValue(m, key) {
    if (!m) return null;
    const v = key === "ds" ? m.ds : m[key];
    return v == null || !isFinite(Number(v)) ? null : Number(v);
  }

  function entryPoint(e) {
    const m = cohortMetrics(e);
    const mv = metricValue(m, state.yMetric);
    if (mv == null) return null;
    return {
      entry: e,
      id: (e.local ? "local:" : "") + e.run_id,
      label: (e.config && e.config.label) || e.model.name,
      shortLabel: displayShort(e),
      cost: pointCost(e),
      metric: mv,
    };
  }

  function filteredForPareto() {
    return allEntries().filter((e) => {
      if (e.model.kind === "human_log" && state.scope !== "all") return false;
      if (!e.verification || !e.verification.leaderboard_eligible) {
        if (!e.local) return false;
      }
      if (state.scope === "llm_api") return e.model.kind === "llm_api";
      if (state.scope === "llm_all") return e.model.kind === "llm_api" || e.model.kind === "local_llm";
      if (state.scope === "with_cv") return e.model.kind !== "human_log" && (e.model.kind !== "rule" || (e.run_id || "").startsWith("rule-cv"));
      return true;
    });
  }

  function computePareto(pts) {
    const byCost = new Map();
    for (const p of pts) {
      const key = p.cost.toFixed(7);
      if (!byCost.has(key) || p.metric > byCost.get(key).metric) byCost.set(key, p);
    }
    const unique = Array.from(byCost.values());
    const front = [];
    for (const p of unique) {
      let dom = false;
      for (const q of unique) {
        if (p === q) continue;
        if (q.cost <= p.cost + 1e-12 && q.metric >= p.metric - 1e-12 && (q.cost < p.cost - 1e-12 || q.metric > p.metric + 1e-12)) {
          dom = true;
          break;
        }
      }
      if (!dom) front.push(p);
    }
    front.sort((a, b) => a.cost - b.cost);
    const frontIds = new Set(front.map((f) => f.id));
    return { front, frontIds };
  }

  function niceTicks(min, max, count) {
    if (min === max) { min -= 1; max += 1; }
    const span = max - min;
    const rawStep = span / Math.max(1, count);
    const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const norm = rawStep / mag;
    let step = mag;
    if (norm >= 5) step = 10 * mag;
    else if (norm >= 2) step = 5 * mag;
    else if (norm >= 1.2) step = 2 * mag;
    const start = Math.ceil((min - 1e-9) / step) * step;
    const ticks = [];
    for (let v = start; v <= max + step * 0.001; v += step) {
      ticks.push(Math.abs(v) < 1e-9 ? 0 : Number(v.toFixed(8)));
    }
    return ticks;
  }

  function estimateTextW(str, fontSize) {
    let w = 0;
    for (const ch of String(str)) {
      w += ch.charCodeAt(0) > 255 ? fontSize * 1.02 : fontSize * 0.58;
    }
    return w;
  }

  /* -------------------- KPIs -------------------- */
  function updateKPIs(front) {
    const isCore = state.cohort === "core";
    const cohortText = isCore ? "7 景 core" : "17 景 permitted";
    $("heroCohortChip").textContent = `主榜 · ${cohortText}`;
    $("kpiCohortTag").textContent = isCore ? "7 景" : "17 景";
    $("lbCohortBadge").textContent = isCore ? "core · 7 景" : "permitted · 17 景";
    $("matrixCountBadge").textContent = state.showAllScenes ? "19 景 (含剔除)" : (isCore ? "7 景" : "17 景");
    $("cohortDesc").innerHTML = isCore
      ? "实测轨迹在矩形与原始四角双几何下均无接触行驶满 20 s 的 7 个 <code>paired</code> 场景"
      : "剔除起点已存在车框重叠的 <code>D1_L</code>、<code>E1_S</code>（固定准入门禁，不按成绩筛选）";

    const verifiedCompeting = allEntries().filter((e) => !e.local && e.model.kind !== "human_log" && e.verification && e.verification.leaderboard_eligible);
    const cloudRuns = verifiedCompeting.filter((e) => e.model.kind === "llm_api");

    const bestCls = [...verifiedCompeting].sort((a, b) => (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0))[0];
    const bestCloudCls = [...cloudRuns].sort((a, b) => (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0))[0];
    if (bestCls) {
      $("kpi-best-cls").textContent = num(cohortMetrics(bestCls).cls, 2);
      const shortBest = displayShort(bestCls).replace(/\s*\([^)]*\)$/, "").replace(/\s*v\d+\.\d+\.\d+$/, "");
      const cloudNote = bestCloudCls && bestCloudCls.run_id !== bestCls.run_id
        ? ` · 云端 ${displayShort(bestCloudCls).replace(/\s*\([^)]*\)$/, "")} ${num(cohortMetrics(bestCloudCls).cls, 2)}`
        : "";
      $("kpi-best-cls-sub").textContent = shortBest + cloudNote;
    }

    const best3s = [...verifiedCompeting].sort((a, b) => (cohortMetrics(b).windows_3s_cls || 0) - (cohortMetrics(a).windows_3s_cls || 0))[0];
    const logRef = allEntries().find((e) => e.model.kind === "human_log");
    if (best3s) {
      $("kpi-best-3s").textContent = num(cohortMetrics(best3s).windows_3s_cls, 2);
      const logNote = logRef ? ` · Log 参考 ${num(cohortMetrics(logRef).windows_3s_cls, 2)}` : "";
      $("kpi-best-3s-sub").textContent = displayShort(best3s) + logNote;
    }

    const scopePts = filteredForPareto().length;
    $("kpi-pareto").textContent = `${front.length} / ${scopePts}`;
    $("kpi-pareto-sub").textContent = front.length
      ? front.map((p) => p.shortLabel.replace(/\s*\([^)]*\)$/, "")).join(" → ")
      : "当前范围无可绘制节点";

    const verifiedAll = allEntries().filter((e) => !e.local && e.verification && e.verification.leaderboard_eligible);
    const localCount = verifiedAll.filter((e) => e.model.kind === "local_llm").length;
    const ruleCount = verifiedAll.filter((e) => e.model.kind === "rule").length;
    const refCount = verifiedAll.filter((e) => e.model.kind === "human_log").length;
    $("kpi-models").textContent = String(verifiedAll.length + state.localEntries.length);
    $("kpi-models-sub").textContent = `${cloudRuns.length} 云端 · ${localCount} 本地 · ${ruleCount} CV · ${refCount} Log` + (state.localEntries.length ? ` (+${state.localEntries.length} 预览)` : "");
  }

  /* -------------------- PARETO SVG -------------------- */
  function drawMarker(parent, kind, cx, cy, r, fill, stroke, strokeWidth) {
    if (kind === "local_llm") {
      const s = r * 1.65;
      return svgEl("rect", {
        x: cx - s / 2, y: cy - s / 2, width: s, height: s, rx: r * 0.42,
        fill, stroke, "stroke-width": strokeWidth,
      }, parent);
    }
    if (kind === "rule") {
      const rr = r * 1.22;
      const pts = [
        [cx, cy - rr],
        [cx + rr * 0.94, cy + rr * 0.72],
        [cx - rr * 0.94, cy + rr * 0.72],
      ].map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" ");
      return svgEl("polygon", {
        points: pts, fill, stroke, "stroke-width": strokeWidth, "stroke-linejoin": "round",
      }, parent);
    }
    if (kind === "human_log") {
      const rr = r * 1.28;
      const pts = [
        [cx, cy - rr], [cx + rr, cy], [cx, cy + rr], [cx - rr, cy],
      ].map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" ");
      return svgEl("polygon", {
        points: pts, fill: cssVar("--chart-bg", "#fcfdfe"), stroke: fill, "stroke-width": 2.4, "stroke-linejoin": "round",
      }, parent);
    }
    return svgEl("circle", { cx, cy, r, fill, stroke, "stroke-width": strokeWidth }, parent);
  }

  function renderPareto() {
    const svg = $("paretoSvg");
    while (svg.firstChild) svg.removeChild(svg.firstChild);

    const W = 1000, H = 480;
    const ml = 72, mr = 36, mt = 32, mb = 60;
    const pw = W - ml - mr, ph = H - mt - mb;

    const gridCol = cssVar("--chart-grid", "#e8ecf2");
    const axisCol = cssVar("--chart-axis", "#94a3b8");
    const tickCol = cssVar("--chart-tick", "#5b6778");
    const titleCol = cssVar("--chart-title", "#1e293b");
    const accent = cssVar("--accent-bright", "#0d9488");
    const accentText = cssVar("--accent", "#0f766e");
    const pillBg = cssVar("--chart-pill-bg", "rgba(255,255,255,0.94)");
    const pillBorder = cssVar("--chart-pill-border", "#d7dee8");
    const chartBg = cssVar("--chart-bg", "#fcfdfe");
    const haloCol = cssVar("--chart-halo", "#fcfdfe");

    const rawPts = [];
    for (const e of filteredForPareto()) {
      const p = entryPoint(e);
      if (p) rawPts.push(p);
    }
    const { front, frontIds } = computePareto(rawPts);
    state.lastFrontierIds = frontIds;
    updateKPIs(front);

    // Defs (gradient for dominated region + soft shadow for annotation pills)
    const defs = svgEl("defs", {}, svg);
    const grad = svgEl("linearGradient", { id: "frontierGrad", x1: "0", y1: "0", x2: "0", y2: "1" }, defs);
    svgEl("stop", { offset: "0%", "stop-color": accent, "stop-opacity": "0.14" }, grad);
    svgEl("stop", { offset: "100%", "stop-color": accent, "stop-opacity": "0.01" }, grad);

    const filt = svgEl("filter", { id: "pillShadow", x: "-10%", y: "-15%", width: "120%", height: "140%" }, defs);
    svgEl("feDropShadow", { dx: "0", dy: "1", stdDeviation: "2", "flood-color": "#0f172a", "flood-opacity": "0.08" }, filt);

    const clip = svgEl("clipPath", { id: "plotClip" }, defs);
    svgEl("rect", { x: ml, y: mt, width: pw, height: ph }, clip);

    const plotBg = svgEl("rect", { x: ml, y: mt, width: pw, height: ph, fill: chartBg, rx: 4 }, svg);
    void plotBg;

    // Scales
    const meta = METRICS_META[state.yMetric];
    const hasZeroOnLog = state.logX && rawPts.some((p) => p.cost <= 0);
    const zeroGutter = hasZeroOnLog ? 82 : 0;
    const xPlotStart = ml + zeroGutter;
    const xPlotW = pw - zeroGutter;

    let xmin, xmax;
    if (state.logX) {
      const posCosts = rawPts.filter((p) => p.cost > 0).map((p) => p.cost);
      if (posCosts.length) {
        const lo = Math.min(...posCosts), hi = Math.max(...posCosts);
        xmin = lo * 0.62;
        xmax = hi * 1.55;
        if (xmax / xmin < 3) { xmin = lo * 0.5; xmax = hi * 2; }
      } else {
        xmin = 0.1; xmax = 10;
      }
    } else {
      const xs = rawPts.map((p) => p.cost);
      const lo = xs.length ? Math.min(...xs) : 0;
      const hi = xs.length ? Math.max(...xs) : 10;
      const span = hi - lo || Math.max(1, hi);
      xmin = lo <= 0 ? -span * 0.06 : 0;
      xmax = hi + span * 0.14;
      if (hi === 0) { xmin = -0.2; xmax = 1.0; }
    }

    const ys = rawPts.map((p) => p.metric);
    const yLoRaw = ys.length ? Math.min(...ys) : 0;
    const yHiRaw = ys.length ? Math.max(...ys) : 10;
    const ySpan = yHiRaw - yLoRaw || (state.yMetric.endsWith("_rate") ? 0.2 : 5);
    let ymin = yLoRaw - ySpan * 0.18;
    let ymax = yHiRaw + ySpan * 0.24;
    if (yLoRaw >= 0 && state.yMetric.endsWith("_rate")) {
      ymin = Math.max(-0.08, ymin);
      ymax = Math.min(1.14, ymax);
    } else if (yLoRaw >= 0) {
      ymin = Math.min(ymin, yLoRaw - Math.max(1.2, ySpan * 0.22));
    }
    if (state.yMetric === "cls" || state.yMetric === "windows_3s_cls") {
      ymax = Math.min(108, Math.max(ymax, yHiRaw + Math.max(1.2, ySpan * 0.24)));
    }

    const xPos = (c) => {
      if (state.logX) {
        if (c <= 0) return ml + zeroGutter * 0.48;
        const lmin = Math.log10(xmin), lmax = Math.log10(xmax);
        return xPlotStart + ((Math.log10(c) - lmin) / (lmax - lmin)) * xPlotW;
      }
      return ml + ((c - xmin) / (xmax - xmin)) * pw;
    };
    const yPos = (m) => mt + (1 - (m - ymin) / (ymax - ymin)) * ph;

    // Optional $0 gutter band for log scale
    if (hasZeroOnLog) {
      svgEl("rect", {
        x: ml, y: mt, width: zeroGutter - 10, height: ph,
        fill: cssVar("--bg-subtle", "#f1f3f6"), opacity: "0.7",
      }, svg);
      svgEl("text", {
        x: ml + (zeroGutter - 10) / 2, y: mt + ph + 22,
        "text-anchor": "middle", fill: tickCol, "font-size": 11.5, "font-weight": 600,
      }, svg).textContent = "$0 (本地)";
      // Axis break slashes
      const bx = ml + zeroGutter - 5;
      svgEl("line", { x1: bx, y1: mt, x2: bx, y2: mt + ph, stroke: axisCol, "stroke-width": 1, "stroke-dasharray": "4 4", opacity: 0.45 }, svg);
      svgEl("path", {
        d: `M ${bx - 5} ${mt + ph + 5} L ${bx + 1} ${mt + ph - 5} M ${bx} ${mt + ph + 5} L ${bx + 6} ${mt + ph - 5}`,
        fill: "none", stroke: axisCol, "stroke-width": 1.3,
      }, svg);
    }

    // Horizontal grid & Y ticks
    const yTicks = niceTicks(ymin, ymax, 5);
    for (const t of yTicks) {
      if (t < ymin - 1e-9 || t > ymax + 1e-9) continue;
      const y = yPos(t);
      const isZero = Math.abs(t) < 1e-9;
      svgEl("line", {
        x1: ml, y1: y, x2: ml + pw, y2: y,
        stroke: isZero ? axisCol : gridCol,
        "stroke-width": isZero ? 1.1 : 1,
        "stroke-dasharray": isZero ? "none" : "3 3",
        opacity: isZero ? 0.5 : 1,
      }, svg);
      const lbl = meta.pct ? `${Math.round(t * 100)}%` : (t % 1 === 0 ? String(Math.round(t)) : Number(t.toFixed(1)).toString());
      const tx = svgEl("text", {
        x: ml - 11, y: y + 4, "text-anchor": "end", fill: tickCol, "font-size": 11.5, "font-weight": 500,
      }, svg);
      tx.textContent = lbl;
    }

    // Vertical grid & X ticks
    let xTicks = [];
    if (state.logX) {
      const a = Math.floor(Math.log10(xmin)), b = Math.ceil(Math.log10(xmax));
      for (let k = a; k <= b; k++) {
        for (const mult of [1, 2, 5]) {
          const val = mult * Math.pow(10, k);
          if (val >= xmin * 0.99 && val <= xmax * 1.01) xTicks.push(val);
        }
      }
      // Keep ticks comfortably spaced
      const spaced = [];
      let lastX = -999;
      for (const v of xTicks) {
        const px = xPos(v);
        if (px - lastX >= 68) { spaced.push(v); lastX = px; }
      }
      xTicks = spaced;
    } else {
      xTicks = niceTicks(Math.max(0, xmin), xmax, 6);
    }

    for (const t of xTicks) {
      const x = xPos(t);
      if (x < xPlotStart - 2 || x > ml + pw + 2) continue;
      svgEl("line", {
        x1: x, y1: mt, x2: x, y2: mt + ph,
        stroke: gridCol, "stroke-width": 1, "stroke-dasharray": "3 3",
      }, svg);
      const tx = svgEl("text", {
        x, y: mt + ph + 22, "text-anchor": "middle", fill: tickCol, "font-size": 11.5, "font-weight": 500,
      }, svg);
      tx.textContent = fmtAxisDollar(t);
    }

    // Directional sweet-spot watermark (top-left)
    const goalTag = svgEl("g", { opacity: "0.78" }, svg);
    svgEl("rect", {
      x: (hasZeroOnLog ? xPlotStart : ml) + 12, y: mt + 10, width: 158, height: 22, rx: 11,
      fill: cssVar("--accent-soft", "#e6f6f4"), stroke: cssVar("--accent-border", "#a7dfd8"), "stroke-width": 1,
    }, goalTag);
    const gt = svgEl("text", {
      x: (hasZeroOnLog ? xPlotStart : ml) + 91, y: mt + 25,
      "text-anchor": "middle", fill: accentText, "font-size": 11, "font-weight": 700,
    }, goalTag);
    gt.textContent = "↖ 更优 · 更高分更省钱";

    // Frontier shaded dominated zone & step envelope (drawn inside clip)
    if (state.showFrontier && front.length) {
      const fGroup = svgEl("g", { "clip-path": "url(#plotClip)" }, svg);
      const startX = front[0].cost <= 0 ? xPos(front[0].cost) : Math.max(ml, xPlotStart);
      let lineD = `M ${xPos(front[0].cost)} ${yPos(front[0].metric)}`;
      for (let i = 1; i < front.length; i++) {
        const py = yPos(front[i - 1].metric);
        const x = xPos(front[i].cost), y = yPos(front[i].metric);
        lineD += ` L ${x} ${py} L ${x} ${y}`;
      }
      // Subtle horizontal tail from last frontier point to right border
      const endY = yPos(front[front.length - 1].metric);
      const tailD = `${lineD} L ${ml + pw} ${endY}`;
      const areaD = `${tailD} L ${ml + pw} ${mt + ph} L ${xPos(front[0].cost)} ${mt + ph} Z`;
      svgEl("path", { d: areaD, fill: "url(#frontierGrad)" }, fGroup);
      // Horizontal lead-in dash from left to first frontier point if positive
      if (front[0].cost > 0 && xPos(front[0].cost) > startX) {
        svgEl("line", {
          x1: startX, y1: yPos(front[0].metric), x2: xPos(front[0].cost), y2: yPos(front[0].metric),
          stroke: accent, "stroke-width": 1.6, "stroke-dasharray": "4 5", opacity: 0.45,
        }, fGroup);
      }
      svgEl("path", {
        d: tailD, fill: "none", stroke: accent, "stroke-width": 2.3,
        "stroke-dasharray": "7 5", "stroke-linejoin": "round", opacity: 0.85,
      }, fGroup);
    }

    // Main axes border lines (bottom & left)
    svgEl("line", { x1: ml, y1: mt + ph, x2: ml + pw, y2: mt + ph, stroke: axisCol, "stroke-width": 1.3 }, svg);
    svgEl("line", { x1: ml, y1: mt, x2: ml, y2: mt + ph, stroke: axisCol, "stroke-width": 1.3 }, svg);

    // Axis titles
    const xTitle = (state.xCost === "per1k" ? "API 花费（USD / 每千场景）" : `API 花费（USD · ${state.cohort === "core" ? "7 景" : "17 景"}）`)
      + (state.logX ? " — 对数刻度" : "");
    const xTitleEl = svgEl("text", {
      x: ml + pw / 2, y: H - 15, "text-anchor": "middle", fill: titleCol, "font-size": 12.5, "font-weight": 650,
    }, svg);
    xTitleEl.textContent = xTitle + "  →";

    const yTitleEl = svgEl("text", {
      x: 20, y: mt + ph / 2, "text-anchor": "middle", fill: titleCol, "font-size": 12.5, "font-weight": 650,
      transform: `rotate(-90 20 ${mt + ph / 2})`,
    }, svg);
    yTitleEl.textContent = meta.label + "  ↑";

    // Empty state
    if (!rawPts.length) {
      svgEl("text", {
        x: ml + pw / 2, y: mt + ph / 2, "text-anchor": "middle", fill: tickCol, "font-size": 14,
      }, svg).textContent = "当前筛选条件下暂无可绘制点";
      renderFrontierStrip(front, rawPts);
      renderLegend(rawPts);
      return;
    }

    // Points & collision-free pill labels
    const sortedDraw = [...rawPts].sort((a, b) => (frontIds.has(a.id) ? 1 : 0) - (frontIds.has(b.id) ? 1 : 0));
    const pointCoords = sortedDraw.map((p) => ({ id: p.id, x: xPos(p.cost), y: yPos(p.metric) }));
    const placedBoxes = [];
    // Reserve watermark box so labels don't overlap it
    placedBoxes.push({ x: (hasZeroOnLog ? xPlotStart : ml) + 8, y: mt + 6, x2: (hasZeroOnLog ? xPlotStart : ml) + 176, y2: mt + 36 });

    function boxOverlaps(a, b, pad) {
      return !(a.x2 + pad < b.x || a.x - pad > b.x2 || a.y2 + pad < b.y || a.y - pad > b.y2);
    }

    const tooltip = $("tooltip");
    const wrap = $("chartWrap");
    const leaderLayer = svgEl("g", {}, svg);
    const pointLayer = svgEl("g", {}, svg);
    const labelLayer = svgEl("g", {}, svg);

    for (const p of sortedDraw) {
      const e = p.entry;
      const isF = frontIds.has(p.id);
      const col = colorFor(e);
      const cx = xPos(p.cost), cy = yPos(p.metric);
      const dim = state.dimDominated && !isF;
      const r = isF ? 8.5 : 6.8;

      // Label content: title + subtle value chip
      const titleTxt = p.shortLabel;
      const valTxt = `${fmtMetric(p.metric, meta)} · ${fmtDollar(p.cost, p.cost > 0 && p.cost < 10 ? 2 : null)}`;
      const pillW = Math.max(estimateTextW(titleTxt, 12) + 24, estimateTextW(valTxt, 10.5) + 24);
      const pillH = 38;

      // Candidate positions around point (dx, dy from point center to top-left of pill)
      const cands = [
        [18, -pillH - 8],
        [18, -pillH / 2],
        [-pillW - 18, -pillH - 8],
        [18, 12],
        [-pillW - 18, -pillH / 2],
        [-pillW - 18, 12],
        [-pillW / 2, -pillH - 18],
        [-pillW / 2, 18],
        [28, -pillH - 22],
        [-pillW - 28, -pillH - 22],
      ];

      let bestBox = null, bestScore = Infinity;
      for (let i = 0; i < cands.length; i++) {
        const [ox, oy] = cands[i];
        let bx = cx + ox, by = cy + oy;
        bx = Math.max(ml + 6, Math.min(ml + pw - pillW - 6, bx));
        by = Math.max(mt + 6, Math.min(mt + ph - pillH - 6, by));
        const box = { x: bx, y: by, w: pillW, h: pillH, x2: bx + pillW, y2: by + pillH };
        let score = i * 4;
        for (const other of placedBoxes) {
          if (boxOverlaps(box, other, 4)) score += 10000;
        }
        for (const qc of pointCoords) {
          const pad = qc.id === p.id ? r + 6 : 12;
          if (qc.x > box.x - pad && qc.x < box.x2 + pad && qc.y > box.y - pad && qc.y < box.y2 + pad) {
            score += 6000;
          }
        }
        // Slight penalty if heavily clamped away from preferred offset
        const nearestX = Math.max(box.x, Math.min(cx, box.x2));
        const nearestY = Math.max(box.y, Math.min(cy, box.y2));
        score += Math.hypot(nearestX - cx, nearestY - cy) * 0.4;
        if (score < bestScore) { bestScore = score; bestBox = box; }
      }
      placedBoxes.push(bestBox);

      // Exact nearest-edge leader line (never shoots past or inside the pill!)
      const nearX = Math.max(bestBox.x, Math.min(cx, bestBox.x2));
      const nearY = Math.max(bestBox.y, Math.min(cy, bestBox.y2));
      const dist = Math.hypot(nearX - cx, nearY - cy);
      if (dist > r + 4) {
        const ux = (nearX - cx) / dist, uy = (nearY - cy) / dist;
        const lx1 = cx + ux * (r + (isF && state.showFrontier ? 6 : 2));
        const ly1 = cy + uy * (r + (isF && state.showFrontier ? 6 : 2));
        svgEl("line", {
          x1: lx1.toFixed(1), y1: ly1.toFixed(1),
          x2: nearX.toFixed(1), y2: nearY.toFixed(1),
          stroke: isF ? accent : axisCol, "stroke-width": 1.15, opacity: dim ? 0.2 : 0.65,
        }, leaderLayer);
      }

      // Marker group
      const pg = svgEl("g", { style: "cursor:pointer;", opacity: dim ? 0.25 : 1 }, pointLayer);
      if (isF && state.showFrontier) {
        svgEl("circle", { cx, cy, r: r + 7, fill: accent, opacity: 0.14 }, pg);
        svgEl("circle", { cx, cy, r: r + 4, fill: "none", stroke: accent, "stroke-width": 1.5, opacity: 0.72 }, pg);
      }
      drawMarker(
        pg, e.model.kind, cx, cy, r,
        e.local ? haloCol : col,
        e.local ? col : haloCol,
        e.local ? 2.5 : 2
      );

      // Pill label group
      const lg = svgEl("g", { style: "cursor:pointer;", opacity: dim ? 0.3 : 1 }, labelLayer);
      svgEl("rect", {
        x: bestBox.x.toFixed(1), y: bestBox.y.toFixed(1),
        width: bestBox.w.toFixed(1), height: bestBox.h.toFixed(1), rx: 7,
        fill: pillBg,
        stroke: isF ? accent : pillBorder,
        "stroke-width": isF ? 1.25 : 1,
        filter: "url(#pillShadow)",
      }, lg);
      svgEl("circle", {
        cx: (bestBox.x + 11).toFixed(1), cy: (bestBox.y + 13).toFixed(1), r: 3.6, fill: col,
      }, lg);
      const tTitle = svgEl("text", {
        x: (bestBox.x + 20).toFixed(1), y: (bestBox.y + 17).toFixed(1),
        fill: isF ? accentText : titleCol,
        "font-size": 11.5, "font-weight": 700,
      }, lg);
      tTitle.textContent = titleTxt;
      const tVal = svgEl("text", {
        x: (bestBox.x + 20).toFixed(1), y: (bestBox.y + 30.5).toFixed(1),
        fill: tickCol,
        "font-size": 10.2, "font-weight": 600,
        "font-family": "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
      }, lg);
      tVal.textContent = valTxt;

      // Measure actual rendered text after append and widen pill if browser font is wider
      try {
        const w1 = tTitle.getComputedTextLength ? tTitle.getComputedTextLength() : 0;
        const w2 = tVal.getComputedTextLength ? tVal.getComputedTextLength() : 0;
        const neededW = Math.max(bestBox.w, Math.max(w1, w2) + 30);
        if (neededW > bestBox.w + 1) {
          const rect = lg.firstChild;
          const clampedX = Math.max(ml + 6, Math.min(ml + pw - neededW - 6, bestBox.x));
          rect.setAttribute("x", clampedX.toFixed(1));
          rect.setAttribute("width", neededW.toFixed(1));
          lg.children[1].setAttribute("cx", (clampedX + 11).toFixed(1));
          tTitle.setAttribute("x", (clampedX + 20).toFixed(1));
          tVal.setAttribute("x", (clampedX + 20).toFixed(1));
        }
      } catch (_) {}

      const bindTip = (node) => {
        node.addEventListener("mouseenter", (ev) => showParetoTip(ev, p, isF, col, meta, tooltip, wrap));
        node.addEventListener("mousemove", (ev) => moveTip(ev, tooltip, wrap));
        node.addEventListener("mouseleave", () => tooltip.classList.add("hidden"));
        node.addEventListener("click", () => {
          if (e.local) return;
          state.expanded.add(e.run_id);
          renderTable();
          const rowEl = document.querySelector(`tr[data-run="${e.run_id}"]`);
          if (rowEl) rowEl.scrollIntoView({ behavior: "smooth", block: "center" });
        });
      };
      bindTip(pg);
      bindTip(lg);
    }

    renderFrontierStrip(front, rawPts);
    renderLegend(rawPts);
  }

  function showParetoTip(ev, p, isF, col, meta, tooltip, wrap) {
    const e = p.entry;
    const m = cohortMetrics(e);
    const gw = state.cohort === "permitted" && e.cost && e.cost.gateway_recorded_usd != null
      ? `<span class="tip-k">网关实计</span><span class="tip-v">$${num(e.cost.gateway_recorded_usd, 3)}</span>`
      : "";
    const lat = e.latency && e.latency.median_s != null
      ? `<span class="tip-k">延迟 P50 / P95</span><span class="tip-v">${num(e.latency.median_s, 2)} / ${num(e.latency.p95_s, 2)} s</span>`
      : "";
    tooltip.innerHTML =
      `<div class="tip-head"><span class="tip-dot" style="background:${col}"></span>${escapeHtml(e.model.name)}<span style="margin-left:auto;font-size:10.5px;color:#94a3b8;font-weight:500">${escapeHtml(e.config.reasoning_effort || kindLabel(e))}</span></div>` +
      `<div class="tip-grid">` +
      `<span class="tip-k">${escapeHtml(meta.short)}</span><span class="tip-v tip-v-acc">${fmtMetric(p.metric, meta)}</span>` +
      `<span class="tip-k">CLS* (20 s) / 3s</span><span class="tip-v">${num(m.cls, 2)} / ${num(m.windows_3s_cls, 2)}</span>` +
      `<span class="tip-k">Formula 成本</span><span class="tip-v">${fmtDollar(p.cost, p.cost < 10 ? 3 : 2)}</span>` +
      gw +
      `<span class="tip-k">碰撞 / 越廊</span><span class="tip-v">${num(m.collision_rate * 100, 1)}% / ${num(m.off_corridor_rate * 100, 1)}%</span>` +
      `<span class="tip-k">完成率 / 推进</span><span class="tip-v">${num(m.completed_rate * 100, 1)}% / ${num(m.ds, 1)} m</span>` +
      lat +
      `</div>` +
      `<div class="tip-foot">${isF ? "★ 帕累托非支配前沿 · " : ""}${e.local ? "本地导入预览" : "点击展开下方逐景详情"}</div>`;
    tooltip.classList.remove("hidden");
    moveTip(ev, tooltip, wrap);
  }

  function moveTip(ev, tooltip, wrap) {
    const r = wrap.getBoundingClientRect();
    const tw = tooltip.offsetWidth || 260;
    const th = tooltip.offsetHeight || 160;
    let x = ev.clientX - r.left + 16;
    let y = ev.clientY - r.top + 14;
    if (x + tw + 8 > r.width) x = ev.clientX - r.left - tw - 16;
    if (y + th + 8 > r.height) y = Math.max(8, ev.clientY - r.top - th - 12);
    tooltip.style.left = Math.max(8, x) + "px";
    tooltip.style.top = Math.max(8, y) + "px";
  }

  function renderFrontierStrip(front, rawPts) {
    const strip = $("frontierStrip");
    if (!front.length) {
      strip.innerHTML = `<span class="ins-label">Pareto Frontier</span><span>当前范围暂无数据点，可切换“方法范围”。</span>`;
      return;
    }
    const meta = METRICS_META[state.yMetric];
    const chain = front.map((p) =>
      `<span class="ins-pill"><span class="ins-dot" style="background:${colorFor(p.entry)}"></span>${escapeHtml(p.shortLabel)} · ${fmtMetric(p.metric, meta)} · ${fmtDollar(p.cost, p.cost > 0 && p.cost < 10 ? 2 : null)}</span>`
    ).join(`<span class="ins-arrow">→</span>`);

    // Compare dominated point against cheapest dominating point
    const doms = rawPts.filter((p) => !front.some((f) => f.id === p.id));
    let note = "";
    if (doms.length) {
      const d = doms[0];
      const better = front.filter((f) => f.cost <= d.cost + 1e-9 && f.metric >= d.metric - 1e-9).sort((a, b) => b.metric - a.metric)[0];
      if (better && better.cost > 0) {
        const ratio = d.cost / better.cost;
        const diff = d.metric - better.metric;
        note = `非前沿：${d.shortLabel} 成本为 ${better.shortLabel} 的 ${ratio.toFixed(1)}×（${diff >= 0 ? "+" : ""}${fmtMetric(diff, meta)}）`;
      } else if (better) {
        note = `非前沿 ${doms.length} 个（已由 ${better.shortLabel} 支配）`;
      }
    } else {
      note = "当前范围内全部节点均位于非支配前沿";
    }
    strip.innerHTML = `<span class="ins-label">前沿链</span>${chain}<span class="ins-note">${escapeHtml(note)}</span>`;
  }

  function renderLegend(rawPts) {
    const fams = new Map();
    for (const p of rawPts) {
      const col = colorFor(p.entry);
      const label = familyOf(p.entry) === "RuleBaseline" ? "Rule (CV)" : familyOf(p.entry);
      fams.set(label, col);
    }
    const leg = $("familyLegend");
    leg.innerHTML = Array.from(fams.entries()).map(([name, col]) =>
      `<span class="legend-item"><span class="legend-dot" style="background:${col}"></span>${escapeHtml(name)}</span>`
    ).join("");
  }

  /* -------------------- MULTI-METRIC PROFILE TAB -------------------- */
  function renderProfile() {
    const grid = $("profileGrid");
    const entries = allEntries().filter((e) => state.showRef || e.model.kind !== "human_log");
    const ordered = [...entries].sort((a, b) => {
      const ar = a.model.kind === "human_log" ? 1 : 0, br = b.model.kind === "human_log" ? 1 : 0;
      if (ar !== br) return ar - br;
      return (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0);
    });

    const cards = [
      { key: "cls", title: "CLS* 全程综合分", dir: "越高越优 ↑", max: Math.max(20, ...ordered.map((e) => cohortMetrics(e).cls || 0)) * 1.08, fmt: (v) => num(v, 2) },
      { key: "windows_3s_cls", title: "3s 滑窗 CLS* 均值", dir: "越高越优 ↑", max: Math.max(60, ...ordered.map((e) => cohortMetrics(e).windows_3s_cls || 0)) * 1.05, fmt: (v) => num(v, 2) },
      { key: "completed_rate", title: "任务完成率 (出口穿过)", dir: "越高越优 ↑", max: 1, fmt: (v) => num(v * 100, 1) + "%" },
      { key: "off_corridor_rate", title: "越廊场景比例 (3.5 m)", dir: "越低越优 ↓", max: 1, fmt: (v) => num(v * 100, 1) + "%", invert: true },
      { key: "collision_rate", title: "碰撞场景比例", dir: "越低越优 ↓", max: 1, fmt: (v) => num(v * 100, 1) + "%", invert: true },
      { key: "ds", title: "平均沿线推进 Δs", dir: "参考实测 Log", max: Math.max(150, ...ordered.map((e) => cohortMetrics(e).ds || 0)) * 1.05, fmt: (v) => num(v, 1) + " m" },
    ];

    grid.innerHTML = cards.map((c) => {
      const rows = ordered.map((e) => {
        const val = Number(cohortMetrics(e)[c.key] || 0);
        const pct = Math.max(1.5, Math.min(100, (val / c.max) * 100));
        const col = e.model.kind === "human_log" ? cssVar("--muted-2", "#8a97a8") : (c.invert && val > 0.7 ? "#e11d48" : colorFor(e));
        const isRef = e.model.kind === "human_log";
        return `<div class="prof-row">
          <div class="prof-name${isRef ? " is-ref" : ""}" title="${escapeHtml(e.model.name)}">
            <span class="ins-dot" style="background:${col}"></span>${escapeHtml(displayShort(e))}
          </div>
          <div class="prof-track"><div class="prof-fill" style="width:${pct.toFixed(1)}%;background:${col}"></div></div>
          <div class="prof-val">${c.fmt(val)}</div>
        </div>`;
      }).join("");
      return `<div class="prof-card">
        <div class="prof-head"><span class="prof-title">${c.title}</span><span class="prof-dir">${c.dir}</span></div>
        <div class="prof-rows">${rows}</div>
      </div>`;
    }).join("");
  }

  /* -------------------- LEADERBOARD TABLE -------------------- */
  function visibleTableEntries() {
    return allEntries().filter((e) => {
      if (!state.showRef && e.model.kind === "human_log") return false;
      if (state.kindFilter === "llm_api") return e.model.kind === "llm_api";
      if (state.kindFilter === "local_llm") return e.model.kind === "local_llm";
      if (state.kindFilter === "cv") return (e.run_id || "").startsWith("rule-cv") || e.model.kind === "rule";
      return true;
    }).filter((e) => {
      if (!state.search) return true;
      const hay = [e.model.name, e.model.api_model_id, e.config.label, e.config.short_label, e.model.family].join(" ").toLowerCase();
      return hay.includes(state.search.toLowerCase());
    });
  }

  function sortVal(e) {
    const m = cohortMetrics(e);
    switch (state.sortKey) {
      case "rank": return m.cls ?? -1;
      case "name": return e.model.name;
      case "cls": return m.cls ?? -1;
      case "windows_3s_cls": return m.windows_3s_cls ?? -1;
      case "collision_rate": return m.collision_rate ?? 99;
      case "off_corridor_rate": return m.off_corridor_rate ?? 99;
      case "completed_rate": return m.completed_rate ?? -1;
      case "ds": return m.ds ?? -999;
      case "jerk": return m.jerk ?? 999;
      case "cost": return e.model.kind === "human_log" ? 1e9 : pointCost(e);
      case "latency": return (e.latency && e.latency.median_s != null) ? e.latency.median_s : 1e9;
      case "verify": return e.local ? 0 : 1;
      default: return m.cls || 0;
    }
  }

  function rateClass(r) {
    if (r <= 0.35) return "rate-good";
    if (r <= 0.65) return "rate-warn";
    return "rate-bad";
  }

  function renderTable() {
    const rows = visibleTableEntries();
    rows.sort((a, b) => {
      const ar = a.model.kind === "human_log" ? 1 : 0, br = b.model.kind === "human_log" ? 1 : 0;
      if (ar !== br) return ar - br;
      const va = sortVal(a), vb = sortVal(b);
      if (typeof va === "string") return va.localeCompare(vb) * state.sortDir;
      return (va - vb) * state.sortDir;
    });

    const competing = rows.filter((e) => e.model.kind !== "human_log");
    const ranked = [...competing].sort((a, b) => (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0));
    const rankMap = new Map(ranked.map((e, i) => [e.run_id, i + 1]));
    const maxCls = Math.max(10, ...rows.map((e) => cohortMetrics(e).cls || 0));
    const max3s = Math.max(30, ...rows.map((e) => cohortMetrics(e).windows_3s_cls || 0));
    const maxDs = Math.max(100, ...rows.map((e) => cohortMetrics(e).ds || 0));

    // Sync sort indicator on headers
    document.querySelectorAll("#lbTable thead th").forEach((th) => {
      const k = th.getAttribute("data-key");
      if (k === state.sortKey) {
        th.classList.add("is-sorted");
        th.setAttribute("data-dir", String(state.sortDir));
      } else {
        th.classList.remove("is-sorted");
        th.removeAttribute("data-dir");
      }
    });

    const body = $("lbBody");
    body.innerHTML = "";
    let refDividerAdded = false;

    rows.forEach((e) => {
      const m = cohortMetrics(e);
      const isRef = e.model.kind === "human_log";
      if (isRef && !refDividerAdded && competing.length) {
        const divTr = document.createElement("tr");
        divTr.className = "ref-divider";
        const td = document.createElement("td");
        td.colSpan = 12;
        td.textContent = "非参赛实测参考 · Non-competing Reference";
        divTr.appendChild(td);
        body.appendChild(divTr);
        refDividerAdded = true;
      }

      const rank = rankMap.get(e.run_id);
      const rankHtml = isRef
        ? `<span class="rank-badge rank-ref">REF</span>`
        : `<span class="rank-badge${rank <= 3 ? " rank-" + rank : ""}">${rank || "—"}</span>`;

      const expKey = (e.local ? "local:" : "") + e.run_id;
      const isExp = state.expanded.has(expKey);
      const isPareto = state.lastFrontierIds.has(expKey);
      const col = colorFor(e);

      const effortChip = e.config.reasoning_effort
        ? `<span class="chip chip-effort">${escapeHtml(e.config.reasoning_effort)}</span>`
        : (e.model.kind === "local_llm" ? `<span class="chip chip-kind">local</span>` : "");
      const paretoChip = isPareto ? `<span class="chip chip-pareto">★ Pareto</span>` : "";
      const previewChip = e.local ? `<span class="chip chip-local">预览</span>` : "";

      const cCost = pointCost(e);
      let costHtml = `<span class="metric-val-muted">—</span>`;
      if (isRef) {
        costHtml = `<span class="metric-val-muted">—</span>`;
      } else if (e.model.kind === "llm_api") {
        const gwSub = (state.cohort === "permitted" && e.cost && e.cost.gateway_recorded_usd != null)
          ? `<span class="cost-sub">实计 $${num(e.cost.gateway_recorded_usd, 3)}</span>`
          : (state.cohort === "core" ? `<span class="cost-sub">7 景子集</span>` : "");
        costHtml = `<span class="cost-cell"><span class="metric-val">$${num(cCost, 3)}</span>${gwSub}</span>`;
      } else {
        costHtml = `<span class="cost-cell"><span class="metric-val">$0</span><span class="cost-sub">本地</span></span>`;
      }

      let latHtml = `<span class="metric-val-muted">—</span>`;
      if (e.latency && e.latency.median_s != null) {
        const med = e.latency.median_s;
        const lCol = med < 1.5 ? "#059669" : (med < 6 ? "#0d9488" : "#d97706");
        const lPct = Math.max(8, Math.min(100, (med / 16) * 100));
        latHtml = `<span class="metric-cell"><span class="metric-val">${num(med, 2)} s</span><span class="mini-bar"><span class="mini-bar-fill" style="width:${lPct.toFixed(0)}%;background:${lCol}"></span></span></span>`;
      }

      const verifyHtml = e.local
        ? `<span class="verify-local">未核验</span>`
        : `<span class="verify-ok">✓ 已重放</span>`;

      const clsPct = Math.max(m.cls > 0 ? 4 : 0, Math.min(100, ((m.cls || 0) / maxCls) * 100));
      const w3sPct = Math.max(m.windows_3s_cls > 0 ? 4 : 0, Math.min(100, ((m.windows_3s_cls || 0) / max3s) * 100));
      const compPct = Math.max(m.completed_rate > 0 ? 4 : 0, Math.min(100, (m.completed_rate || 0) * 100));
      const dsPct = Math.max(4, Math.min(100, ((m.ds || 0) / maxDs) * 100));

      const tr = document.createElement("tr");
      tr.className = "data-row" + (isRef ? " ref-row" : "") + (isExp ? " is-expanded" : "");
      tr.setAttribute("data-run", e.run_id);
      tr.innerHTML =
        `<td class="td-rank">${rankHtml}</td>` +
        `<td><div class="model-wrap">
          <span class="model-swatch" style="background:${isRef ? cssVar("--muted-2", "#8a97a8") : col}"></span>
          <div class="model-main">
            <div class="model-line"><span class="model-name">${escapeHtml(e.model.name)}</span>${effortChip}${paretoChip}${previewChip}<span class="expand-caret">▸</span></div>
            <div class="model-sub">${escapeHtml(modelSubtext(e))}</div>
          </div>
        </div></td>` +
        `<td class="td-num"><span class="metric-cell"><span class="metric-val metric-val-lg">${num(m.cls, 2)}</span><span class="mini-bar"><span class="mini-bar-fill" style="width:${clsPct.toFixed(1)}%;background:${col}"></span></span></span></td>` +
        `<td class="td-num"><span class="metric-cell"><span class="metric-val">${num(m.windows_3s_cls, 2)}</span><span class="mini-bar"><span class="mini-bar-fill" style="width:${w3sPct.toFixed(1)}%;background:${isRef ? "#94a3b8" : "#2563eb"}"></span></span></span></td>` +
        `<td class="td-num"><span class="rate-pill ${rateClass(m.collision_rate)}">${num(m.collision_rate * 100, 1)}%</span></td>` +
        `<td class="td-num"><span class="rate-pill ${rateClass(m.off_corridor_rate)}">${num(m.off_corridor_rate * 100, 1)}%</span></td>` +
        `<td class="td-num"><span class="metric-cell"><span class="metric-val">${num(m.completed_rate * 100, 1)}%</span><span class="mini-bar"><span class="mini-bar-fill" style="width:${compPct.toFixed(1)}%;background:#0d9488"></span></span></span></td>` +
        `<td class="td-num"><span class="metric-cell"><span class="metric-val">${num(m.ds, 1)}</span><span class="mini-bar"><span class="mini-bar-fill" style="width:${dsPct.toFixed(1)}%;background:#64748b"></span></span></span></td>` +
        `<td class="td-num"><span class="metric-val">${num(m.jerk, 2)}</span></td>` +
        `<td class="td-num">${costHtml}</td>` +
        `<td class="td-num">${latHtml}</td>` +
        `<td class="td-verify">${verifyHtml}</td>`;

      tr.addEventListener("click", () => {
        if (state.expanded.has(expKey)) state.expanded.delete(expKey);
        else state.expanded.add(expKey);
        renderTable();
      });
      body.appendChild(tr);

      if (isExp) {
        const dtr = document.createElement("tr");
        dtr.className = "detail-row";
        const td = document.createElement("td");
        td.colSpan = 12;
        td.innerHTML = buildDetailHtml(e);
        dtr.appendChild(td);
        body.appendChild(dtr);
      }
    });
  }

  function orderedScenesForList(list, admission) {
    const isCore = (s) => admission[s] && admission[s].eligibility === "paired";
    const isPerm = (s) => admission[s] && admission[s].permitted;
    return [...list].sort((a, b) => {
      const ga = isCore(a.scene) ? 0 : (isPerm(a.scene) ? 1 : 2);
      const gb = isCore(b.scene) ? 0 : (isPerm(b.scene) ? 1 : 2);
      return ga - gb || a.scene.localeCompare(b.scene);
    });
  }

  function buildDetailHtml(e) {
    const m = cohortMetrics(e);
    const u = e.cost && e.cost.usage;
    const pr = e.cost && e.cost.pricing;
    const gw = e.cost && e.cost.gateway_recorded_usd;
    const formulaFull = e.cost ? Number(e.cost.total_usd || 0) : 0;
    const diffHtml = (gw != null && formulaFull > 0)
      ? ` (${gw >= formulaFull ? "+" : ""}${(((gw - formulaFull) / formulaFull) * 100).toFixed(1)}%)`
      : "";

    // Card 1: Cost reconciliation
    const costCard = `<div class="drawer-card">
      <div class="drawer-card-title">成本对账 (USD)</div>
      <div class="kv-list">
        <div class="kv"><span class="kv-k">当前样本组 (${m.n || "—"} 景)</span><span class="kv-v">${e.model.kind === "human_log" ? "—" : "$" + num(pointCost(e), 4)}</span></div>
        <div class="kv"><span class="kv-k">Formula 全量</span><span class="kv-v">${e.model.kind === "llm_api" ? "$" + num(formulaFull, 4) : (e.model.kind === "human_log" ? "—" : "$0 (本地)")}</span></div>
        ${gw != null ? `<div class="kv"><span class="kv-k">网关实计 (17 景)</span><span class="kv-v">$${num(gw, 4)}${diffHtml}</span></div>` : ""}
        ${e.cost && e.cost.cost_per_1000_episodes_usd != null ? `<div class="kv"><span class="kv-k">折合每千场景</span><span class="kv-v">$${num(e.cost.cost_per_1000_episodes_usd, 2)}</span></div>` : ""}
        ${pr ? `<div class="kv"><span class="kv-k">单价 $/M (入/缓/出)</span><span class="kv-v">${num(pr.input_per_million, 2)} / ${num(pr.cached_input_per_million, 2)} / ${num(pr.output_per_million, 2)}</span></div>` : ""}
      </div>
    </div>`;

    // Card 2: Token breakdown stacked bar
    let tokenCard = `<div class="drawer-card"><div class="drawer-card-title">Token 用量构成</div><div class="kv-list"><div class="kv"><span class="kv-k">类型</span><span class="kv-v">${kindLabel(e)}</span></div><div class="kv"><span class="kv-k">API Token</span><span class="kv-v">无（离线/参考）</span></div></div></div>`;
    if (u) {
      const cached = Number(u.cached_tokens || 0);
      const nonCached = Math.max(0, Number(u.prompt_tokens || 0) - cached);
      const reasoning = Number(u.reasoning_tokens || 0);
      const answer = Math.max(0, Number(u.completion_tokens || 0) - reasoning);
      const tot = Math.max(1, cached + nonCached + reasoning + answer);
      tokenCard = `<div class="drawer-card">
        <div class="drawer-card-title">Token 用量构成 (${Number(e.cost.requests || 680)} 次请求)</div>
        <div class="token-bar" aria-hidden="true">
          <div class="tk-seg tk-in" style="width:${(nonCached / tot * 100).toFixed(2)}%"></div>
          <div class="tk-seg tk-cache" style="width:${(cached / tot * 100).toFixed(2)}%"></div>
          <div class="tk-seg tk-out" style="width:${(answer / tot * 100).toFixed(2)}%"></div>
          <div class="tk-seg tk-reason" style="width:${(reasoning / tot * 100).toFixed(2)}%"></div>
        </div>
        <div class="token-leg">
          <span><span class="tk-dot tk-in"></span>输入 ${(nonCached / 1e6).toFixed(2)}M</span>
          <span><span class="tk-dot tk-cache"></span>缓存 ${(cached / 1e3).toFixed(0)}k</span>
          <span><span class="tk-dot tk-out"></span>正文 ${(answer / 1e3).toFixed(0)}k</span>
          <span><span class="tk-dot tk-reason"></span>推理 ${(reasoning / 1e3).toFixed(0)}k</span>
        </div>
      </div>`;
    }

    // Card 3: Latency & protocol
    let latBlock = `<div class="kv"><span class="kv-k">重规划 / 时域</span><span class="kv-v">${e.config.replan_period_s || 0.5} s / ${e.config.horizon_s || 20} s</span></div>
      <div class="kv"><span class="kv-k">跟踪器</span><span class="kv-v">C2KinematicSmooth</span></div>`;
    if (e.latency && e.latency.median_s != null) {
      const cap = Math.max(10, e.latency.p95_s || 10, 60);
      const medPct = Math.min(100, (e.latency.median_s / cap) * 100);
      const meanPct = Math.min(100, (e.latency.mean_s / cap) * 100);
      const p95Pct = Math.min(100, (e.latency.p95_s / cap) * 100);
      latBlock = `<div class="lat-track" title="中位数 P50 / 均值 / P95">
        <div class="lat-range" style="left:0;width:${p95Pct.toFixed(1)}%"></div>
        <div class="lat-med" style="left:${medPct.toFixed(1)}%"></div>
        <div class="lat-mean" style="left:${meanPct.toFixed(1)}%"></div>
      </div>` +
      `<div class="kv-list">
        <div class="kv"><span class="kv-k">P50 / Mean / P95</span><span class="kv-v">${num(e.latency.median_s, 2)} / ${num(e.latency.mean_s, 2)} / ${num(e.latency.p95_s, 2)} s</span></div>
        <div class="kv"><span class="kv-k">并发 / 总耗时</span><span class="kv-v">${e.source.client_concurrency || "—"} / ${e.source.parallel_wall_s ? num(e.source.parallel_wall_s / 60, 1) + " min" : "—"}</span></div>
        <div class="kv"><span class="kv-k">API 错误 / 回退</span><span class="kv-v">${e.source.api_errors ?? 0} / ${m.cv_fallbacks_total || 0}</span></div>
      </div>`;
    } else {
      latBlock = `<div class="kv-list">${latBlock}<div class="kv"><span class="kv-k">回退次数</span><span class="kv-v">${m.cv_fallbacks_total || 0}</span></div></div>`;
    }
    const protoCard = `<div class="drawer-card"><div class="drawer-card-title">运行效率与协议</div>${latBlock}</div>`;

    // Card 4: Safety & kinematics
    const safetyCard = `<div class="drawer-card">
      <div class="drawer-card-title">安全与运动学补充</div>
      <div class="kv-list">
        <div class="kv"><span class="kv-k">最小净距 cmin</span><span class="kv-v">${num(m.cmin, 3)} m</span></div>
        <div class="kv"><span class="kv-k">最小 TTC</span><span class="kv-v">${num(m.ttc, 3)} s</span></div>
        <div class="kv"><span class="kv-k">低速 (&lt;0.5m/s)</span><span class="kv-v">${num(m.stop, 2)} s</span></div>
        <div class="kv"><span class="kv-k">平均碰撞 / 越廊帧</span><span class="kv-v">${num(m.nc, 1)} / ${num(m.no, 1)}</span></div>
      </div>
    </div>`;

    // Per-scene tiles
    const admission = state.data.admission || {};
    const eps = e.episodes_compact || state.epCache[e.run_id] || [];
    const sortedEps = orderedScenesForList(eps, admission);
    const repoBase = "https://github.com/xiaoan17/Tactics-Drive-Bench/tree/main";
    const linksHtml = e.local ? "" : `<span class="drawer-links">
      <a href="${repoBase}/results/${encodeURIComponent(e.run_id)}" target="_blank" rel="noopener">results/${escapeHtml(e.run_id)}</a>
      ${e.model.kind === "llm_api" ? `<a href="${repoBase}/outputs/${encodeURIComponent(e.run_id)}" target="_blank" rel="noopener">原始回执 outputs/</a>` : ""}
    </span>`;

    const tilesHtml = sortedEps.length
      ? `<div class="scene-tiles">` + sortedEps.map((ep) => {
          const adm = admission[ep.scene] || {};
          const inCohort = state.cohort === "core" ? adm.eligibility === "paired" : adm.permitted;
          const st = ep.col && ep.off ? "st-both" : (ep.col ? "st-col" : (ep.off ? "st-off" : "st-pass"));
          const tag = [ep.col ? "碰" : "", ep.off ? "越廊" : "", ep.completed ? "✓完成" : ""].filter(Boolean).join("·") || "无事件";
          return `<div class="scene-tile ${st}${inCohort ? "" : " is-out"}" title="${escapeHtml(ep.scene)}: CLS*=${num(ep.cls, 2)}, Δs=${num(ep.ds, 1)}m, jerk=${num(ep.jerk, 2)}">
            <div class="st-id"><span>${escapeHtml(ep.scene)}</span><span>${adm.eligibility === "paired" ? "★" : ""}</span></div>
            <div class="st-score">${num(ep.cls, 1)}</div>
            <div class="st-tag">${tag}</div>
          </div>`;
        }).join("") + `</div>`
      : `<div style="font-size:12px;color:var(--muted)">此条目未附逐场景摘要。</div>`;

    return `<div class="drawer-grid">${costCard}${tokenCard}${protoCard}${safetyCard}</div>
      <div class="scene-strip-head"><span>逐场景 CLS*（★ 表示 <code>core</code> 子集；灰色为当前样本组外场景）</span>${linksHtml}</div>
      ${tilesHtml}`;
  }

  /* -------------------- SCENARIO × MODEL MATRIX -------------------- */
  function renderMatrix() {
    const host = $("scenarioMatrix");
    const admission = state.data.admission || {};
    const allScenes = Object.keys(admission);
    const coreScenes = allScenes.filter((s) => admission[s].eligibility === "paired").sort();
    const otherPerm = allScenes.filter((s) => admission[s].permitted && admission[s].eligibility !== "paired").sort();
    const blockedScenes = allScenes.filter((s) => !admission[s].permitted).sort();

    let groups = [];
    if (state.showAllScenes) {
      groups = [
        { key: "core", label: `core · paired (${coreScenes.length})`, cls: "mx-group-core", scenes: coreScenes },
        { key: "other", label: `其余 permitted (${otherPerm.length})`, cls: "", scenes: otherPerm },
        { key: "blocked", label: `起点重叠剔除 (${blockedScenes.length})`, cls: "mx-group-blk", scenes: blockedScenes },
      ];
    } else if (state.cohort === "core") {
      groups = [{ key: "core", label: `core · paired 核心子集 (${coreScenes.length})`, cls: "mx-group-core", scenes: coreScenes }];
    } else {
      groups = [
        { key: "core", label: `core · paired (${coreScenes.length})`, cls: "mx-group-core", scenes: coreScenes },
        { key: "other", label: `其余 permitted (${otherPerm.length})`, cls: "", scenes: otherPerm },
      ];
    }
    const flatScenes = [];
    groups.forEach((g, gi) => {
      g.scenes.forEach((sc, si) => flatScenes.push({ scene: sc, sep: gi > 0 && si === 0 }));
    });

    const entries = allEntries().filter((e) => state.showRef || e.model.kind !== "human_log");
    entries.sort((a, b) => {
      const ar = a.model.kind === "human_log" ? 1 : 0, br = b.model.kind === "human_log" ? 1 : 0;
      if (ar !== br) return ar - br;
      return (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0);
    });

    let thead1 = `<tr><th class="mx-row-label" rowspan="2">模型 / 场景</th>`;
    for (let gi = 0; gi < groups.length; gi++) {
      const g = groups[gi];
      if (!g.scenes.length) continue;
      thead1 += `<th colspan="${g.scenes.length}" class="mx-group-head ${g.cls}${gi > 0 ? " mx-sep" : ""}">${g.label}</th>`;
    }
    thead1 += `</tr>`;

    let thead2 = `<tr>`;
    for (const item of flatScenes) {
      thead2 += `<th class="mx-scene-col${item.sep ? " mx-sep" : ""}">${escapeHtml(item.scene)}</th>`;
    }
    thead2 += `</tr>`;

    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    let tbody = "";
    entries.forEach((e) => {
      const epMap = new Map((e.episodes_compact || []).map((ep) => [ep.scene, ep]));
      const isRef = e.model.kind === "human_log";
      const col = colorFor(e);
      tbody += `<tr><th class="mx-row-label"><span class="mx-row-wrap${isRef ? " mx-row-ref" : ""}"><span class="mx-row-dot" style="background:${isRef ? "#94a3b8" : col}"></span>${escapeHtml(displayShort(e))}</span></th>`;
      for (const item of flatScenes) {
        const ep = epMap.get(item.scene);
        const sepCls = item.sep ? " mx-sep" : "";
        if (!ep) {
          const blk = !admission[item.scene].permitted;
          tbody += `<td class="${sepCls}"><div class="mx-cell is-empty" data-scene="${escapeHtml(item.scene)}" data-empty="${blk ? "起点重叠剔除" : "未运行"}">${blk ? "×" : "—"}</div></td>`;
          continue;
        }
        let cls = "is-pass", style = "", text = num(ep.cls, 0);
        if (ep.col && ep.off) {
          cls = "is-both"; text = "C+O";
        } else if (ep.col) {
          cls = "is-col"; text = "Col";
        } else if (ep.off) {
          cls = "is-off"; text = "Off";
        } else {
          const t = Math.max(0.22, Math.min(1, Number(ep.cls || 0) / 85));
          const bg = isDark
            ? `rgba(16, 185, 129, ${(0.22 + t * 0.65).toFixed(2)})`
            : `rgba(13, 148, 136, ${(0.18 + t * 0.72).toFixed(2)})`;
          const fg = (t > 0.55 || isDark) ? "#ffffff" : "#064e3b";
          style = `style="background:${bg};color:${fg};border-color:rgba(13,148,136,${(0.35 + t * 0.45).toFixed(2)})"`;
        }
        const dot = ep.completed ? `<span class="mx-comp-dot" title="完成"></span>` : "";
        const payload = escapeHtml(JSON.stringify({
          model: e.model.name,
          short: displayShort(e),
          run_id: e.run_id,
          color: col,
          scene: ep.scene,
          cls: ep.cls,
          col: ep.col,
          off: ep.off,
          ds: ep.ds,
          jerk: ep.jerk,
          completed: ep.completed,
          completed_s: ep.completed_s,
          elig: admission[ep.scene].eligibility,
          checks: admission[ep.scene].checks || [],
          local: !!e.local,
        }));
        tbody += `<td class="${sepCls}"><div class="mx-cell ${cls}" ${style} data-ep="${payload}">${text}${dot}</div></td>`;
      }
      tbody += `</tr>`;
    });

    host.innerHTML = `<table class="mx-table"><thead>${thead1}${thead2}</thead><tbody>${tbody}</tbody></table>`;

    const tip = $("matrixTooltip");
    host.querySelectorAll(".mx-cell[data-ep]").forEach((cell) => {
      cell.addEventListener("mouseenter", (ev) => {
        const d = JSON.parse(cell.getAttribute("data-ep"));
        const status = d.col && d.off ? "碰撞 + 越廊" : (d.col ? "碰撞" : (d.off ? "越廊" : "无事件"));
        const checksTxt = d.checks.length
          ? d.checks.map((c) => CHECK_LABELS[c] || c).join(" · ")
          : "无额外风险标记";
        tip.innerHTML =
          `<div class="tip-head"><span class="tip-dot" style="background:${d.color}"></span>${escapeHtml(d.short)} · ${escapeHtml(d.scene)}</div>` +
          `<div class="tip-grid">` +
          `<span class="tip-k">状态</span><span class="tip-v${!d.col && !d.off ? " tip-v-acc" : ""}">${status}</span>` +
          `<span class="tip-k">CLS*</span><span class="tip-v">${num(d.cls, 2)}</span>` +
          `<span class="tip-k">推进 Δs</span><span class="tip-v">${num(d.ds, 1)} m</span>` +
          `<span class="tip-k">Jerk</span><span class="tip-v">${num(d.jerk, 2)} m/s³</span>` +
          `<span class="tip-k">出口完成</span><span class="tip-v">${d.completed ? `✓ ${num(d.completed_s, 1)} s` : "未完成"}</span>` +
          `<span class="tip-k">准入分级</span><span class="tip-v">${escapeHtml(d.elig)}</span>` +
          `</div>` +
          `<div class="tip-foot" style="color:#cbd5e1">${escapeHtml(checksTxt)}</div>`;
        tip.classList.remove("hidden");
        positionFixedTip(ev, tip);
      });
      cell.addEventListener("mousemove", (ev) => positionFixedTip(ev, tip));
      cell.addEventListener("mouseleave", () => tip.classList.add("hidden"));
      cell.addEventListener("click", () => {
        const d = JSON.parse(cell.getAttribute("data-ep"));
        if (d.local) return;
        state.expanded.add(d.run_id);
        renderTable();
        const rowEl = document.querySelector(`tr[data-run="${d.run_id}"]`);
        if (rowEl) rowEl.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
  }

  function positionFixedTip(ev, tip) {
    tip.style.position = "fixed";
    const tw = tip.offsetWidth || 250;
    const th = tip.offsetHeight || 160;
    let x = ev.clientX + 14;
    let y = ev.clientY + 14;
    if (x + tw + 12 > window.innerWidth) x = ev.clientX - tw - 14;
    if (y + th + 12 > window.innerHeight) y = ev.clientY - th - 12;
    tip.style.left = Math.max(8, x) + "px";
    tip.style.top = Math.max(8, y) + "px";
  }

  /* -------------------- LOCAL JSON IMPORT -------------------- */
  function importJsonText(text, filename) {
    text = text.trim();
    if (!text) return;
    const entriesToAdd = [];
    if (filename.endsWith(".jsonl") || (!text.startsWith("{") && !text.startsWith("["))) {
      const lines = text.split(/\r?\n/).filter(Boolean).map((l) => JSON.parse(l));
      entriesToAdd.push(buildLocalFromEpisodes(lines, filename.replace(/\.jsonl$/, "")));
    } else {
      const obj = JSON.parse(text);
      if (Array.isArray(obj)) entriesToAdd.push(buildLocalFromEpisodes(obj, filename.replace(/\.json$/, "")));
      else if (obj.entries && Array.isArray(obj.entries)) obj.entries.forEach((e) => entriesToAdd.push(makeLocalEntry(e)));
      else if (obj.episodes && Array.isArray(obj.episodes)) entriesToAdd.push(buildLocalFromEpisodes(obj.episodes, obj.run_id || filename));
      else entriesToAdd.push(makeLocalEntry(obj));
    }
    state.localEntries.push(...entriesToAdd);
  }

  function makeLocalEntry(obj) {
    const e = JSON.parse(JSON.stringify(obj));
    e.local = true;
    e.run_id = e.run_id || ("local-" + Math.random().toString(36).slice(2, 8));
    e.model = e.model || { name: e.run_id, family: "LocalPreview", kind: "llm_api" };
    if (!e.model.kind) e.model.kind = "llm_api";
    e.config = e.config || { label: e.model.name };
    e.cost = e.cost || { total_usd: 0 };
    e.cohorts = e.cohorts || {};
    if (!e.cohorts.permitted) {
      const m = e.leaderboard_metrics || e.metrics || {};
      e.cohorts.permitted = m;
      if (!e.cohorts.core) e.cohorts.core = m;
    }
    return e;
  }

  function buildLocalFromEpisodes(eps, name) {
    const clip01 = (x) => Math.max(0, Math.min(1, Number(x) || 0));
    const calc = (list) => {
      if (!list.length) return {};
      const mean = (f) => list.reduce((a, r) => a + Number(f(r) || 0), 0) / list.length;
      return {
        cls: mean((r) => r.col || r.off ? 0 : (45 * clip01(r.ds / Math.max(2, r.logged || 2)) + 35 * clip01(r.cmin / 1.5) + 20 * clip01(1 - r.jerk / 4.1))),
        windows_3s_cls: mean((r) => r.windows_3s_mean_cls ?? r.cls),
        collision_rate: mean((r) => r.col),
        off_corridor_rate: mean((r) => r.off),
        collision_free_rate: mean((r) => r.col ? 0 : 1),
        event_free_rate: mean((r) => (r.col || r.off) ? 0 : 1),
        completed_rate: mean((r) => r.completed ? 1 : 0),
        ds: mean((r) => r.ds),
        jerk: mean((r) => r.jerk),
        cmin: mean((r) => r.cmin),
        ttc: mean((r) => r.ttc),
        nc: mean((r) => r.nc || 0),
        no: mean((r) => r.no || 0),
        stop: mean((r) => r.stop || 0),
        n: list.length,
      };
    };
    const m = calc(eps);
    return makeLocalEntry({
      run_id: name.replace(/[^A-Za-z0-9_-]/g, "_"),
      model: { name: name + " (预览)", family: "LocalPreview", kind: "llm_api" },
      config: { label: "导入 episodes 预览", short_label: name },
      cost: { total_usd: 0 },
      metrics: m,
      cohorts: { permitted: m, core: m },
      episodes_compact: eps.map((r) => ({
        scene: r.scene, cls: r.cls || 0, col: r.col ? 1 : 0, off: r.off ? 1 : 0,
        ds: r.ds || 0, jerk: r.jerk || 0, completed: r.completed ? 1 : 0, completed_s: r.completed_s || null,
      })),
    });
  }

  async function handleFiles(fileList) {
    let ok = 0;
    const errs = [];
    for (const f of fileList) {
      try { importJsonText(await f.text(), f.name); ok++; }
      catch (err) { errs.push(`${f.name}: 解析失败 (${err.message})`); }
    }
    if (ok) {
      state.scope = "all";
      $("scopeSel").value = "all";
      state.showRef = true;
      $("showRefChk").checked = true;
      refreshAll();
    }
    const parts = [`已导入 ${ok} 个本地预览文件（共 ${state.localEntries.length} 条预览），已在榜单、Pareto 图与场景矩阵中标出。`].concat(errs);
    $("importMsg").textContent = parts.join(" ｜ ");
    $("importStatus").classList.remove("hidden");
  }

  /* -------------------- EXPORTS -------------------- */
  function buildSerializedSvg() {
    const svg = $("paretoSvg").cloneNode(true);
    svg.setAttribute("xmlns", NS);
    svg.setAttribute("width", "1000");
    svg.setAttribute("height", "480");
    const bgRect = document.createElementNS(NS, "rect");
    bgRect.setAttribute("x", "0");
    bgRect.setAttribute("y", "0");
    bgRect.setAttribute("width", "1000");
    bgRect.setAttribute("height", "480");
    bgRect.setAttribute("fill", cssVar("--chart-bg", "#fcfdfe"));
    svg.insertBefore(bgRect, svg.firstChild);
    const style = document.createElementNS(NS, "style");
    style.textContent = `text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif;}`;
    svg.insertBefore(style, svg.firstChild);
    return new XMLSerializer().serializeToString(svg);
  }

  function exportSvg() {
    const blob = new Blob([buildSerializedSvg()], { type: "image/svg+xml;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `tactics-drive-bench-pareto-${state.cohort}-${state.yMetric}.svg`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }

  function exportPng() {
    const svgStr = buildSerializedSvg();
    const img = new Image();
    const svgUrl = URL.createObjectURL(new Blob([svgStr], { type: "image/svg+xml;charset=utf-8" }));
    img.onload = () => {
      const scale = 2;
      const canvas = document.createElement("canvas");
      canvas.width = 1000 * scale;
      canvas.height = 480 * scale;
      const ctx = canvas.getContext("2d");
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0);
      URL.revokeObjectURL(svgUrl);
      canvas.toBlob((blob) => {
        if (!blob) return;
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `tactics-drive-bench-pareto-${state.cohort}-${state.yMetric}.png`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      }, "image/png");
    };
    img.src = svgUrl;
  }

  function exportCurrentJson() {
    const data = Object.assign({}, state.data, { entries: allEntries() });
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "tactics-drive-bench-leaderboard.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }

  /* -------------------- RENDER & EVENTS -------------------- */
  function refreshAll() {
    renderPareto();
    if (state.viewTab === "profile") renderProfile();
    renderTable();
    renderMatrix();
  }

  function setCohort(val) {
    state.cohort = val;
    $("cohortSel").value = val;
    document.querySelectorAll("#cohortSeg .seg-btn").forEach((b) => {
      const active = b.getAttribute("data-cohort") === val;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", String(active));
    });
    refreshAll();
  }

  function setYMetric(val) {
    state.yMetric = val;
    $("yMetricSel").value = val;
    document.querySelectorAll("#yMetricPills .mpill").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-val") === val);
    });
    renderPareto();
  }

  function setViewTab(tab) {
    state.viewTab = tab;
    document.querySelectorAll("#chartViewTabs .vtab").forEach((b) => {
      const active = b.getAttribute("data-view") === tab;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", String(active));
    });
    $("paretoPane").classList.toggle("hidden", tab !== "pareto");
    $("profilePane").classList.toggle("hidden", tab !== "profile");
    if (tab === "profile") renderProfile();
  }

  function setKindFilter(val) {
    state.kindFilter = val;
    $("kindFilter").value = val;
    document.querySelectorAll("#kindSeg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-kind") === val);
    });
    renderTable();
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("tdb-theme", next); } catch (_) {}
    refreshAll();
  }

  function bindEvents() {
    $("themeToggleBtn").addEventListener("click", toggleTheme);

    document.querySelectorAll("#cohortSeg .seg-btn").forEach((b) => {
      b.addEventListener("click", () => setCohort(b.getAttribute("data-cohort")));
    });
    $("cohortSel").addEventListener("change", (e) => setCohort(e.target.value));

    document.querySelectorAll("#chartViewTabs .vtab").forEach((b) => {
      b.addEventListener("click", () => setViewTab(b.getAttribute("data-view")));
    });

    document.querySelectorAll("#yMetricPills .mpill").forEach((b) => {
      b.addEventListener("click", () => setYMetric(b.getAttribute("data-val")));
    });
    $("yMetricSel").addEventListener("change", (e) => setYMetric(e.target.value));

    $("xCostSel").addEventListener("change", (e) => { state.xCost = e.target.value; renderPareto(); });
    $("scopeSel").addEventListener("change", (e) => { state.scope = e.target.value; refreshAll(); });
    $("showFrontierChk").addEventListener("change", (e) => { state.showFrontier = e.target.checked; renderPareto(); });
    $("dimDominatedChk").addEventListener("change", (e) => { state.dimDominated = e.target.checked; renderPareto(); });
    $("logXChk").addEventListener("change", (e) => { state.logX = e.target.checked; renderPareto(); });

    $("exportSvgBtn").addEventListener("click", exportSvg);
    $("exportPngBtn").addEventListener("click", exportPng);
    $("downloadJsonBtn").addEventListener("click", exportCurrentJson);

    $("searchInput").addEventListener("input", (e) => { state.search = e.target.value; renderTable(); });
    document.querySelectorAll("#kindSeg .seg-btn").forEach((b) => {
      b.addEventListener("click", () => setKindFilter(b.getAttribute("data-kind")));
    });
    $("kindFilter").addEventListener("change", (e) => setKindFilter(e.target.value));
    $("showRefChk").addEventListener("change", (e) => {
      state.showRef = e.target.checked;
      renderTable();
      renderMatrix();
      if (state.viewTab === "profile") renderProfile();
    });
    $("showAllScenesChk").addEventListener("change", (e) => {
      state.showAllScenes = e.target.checked;
      updateKPIs(computePareto(filteredForPareto().map(entryPoint).filter(Boolean)).front);
      renderMatrix();
    });

    document.querySelectorAll("#lbTable thead th").forEach((th) => {
      th.addEventListener("click", () => {
        const k = th.getAttribute("data-key");
        if (state.sortKey === k) state.sortDir = -state.sortDir;
        else {
          state.sortKey = k;
          state.sortDir = (k === "collision_rate" || k === "off_corridor_rate" || k === "jerk" || k === "cost" || k === "latency" || k === "name") ? 1 : -1;
        }
        renderTable();
      });
    });

    const dz = $("dropzone"), fi = $("fileInput");
    dz.addEventListener("click", () => fi.click());
    dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fi.click(); } });
    fi.addEventListener("change", () => handleFiles(fi.files));
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("dragover"); handleFiles(e.dataTransfer.files); });
    $("clearLocalBtn").addEventListener("click", () => {
      state.localEntries = [];
      fi.value = "";
      $("importStatus").classList.add("hidden");
      refreshAll();
    });

    const copyText = async (text, btn, doneLabel) => {
      const orig = btn.innerHTML;
      try {
        await navigator.clipboard.writeText(text);
      } catch (_) {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      btn.classList.add("is-copied");
      btn.textContent = doneLabel;
      setTimeout(() => { btn.classList.remove("is-copied"); btn.innerHTML = orig; }, 1600);
    };

    document.querySelectorAll("[data-copy-target]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pre = $(btn.getAttribute("data-copy-target"));
        if (pre) copyText(pre.textContent.trim(), btn, "✓ 已复制");
      });
    });

    const copyAllBtn = $("copyAllBibBtn");
    if (copyAllBtn) {
      copyAllBtn.addEventListener("click", () => {
        const b1 = $("bib-han2026"), b2 = $("bib-ji2026");
        if (b1 && b2) copyText(b1.textContent.trim() + "\n\n" + b2.textContent.trim(), copyAllBtn, "✓ 已复制全部");
      });
    }
  }

  async function init() {
    const params = new URLSearchParams(location.search);
    const em = params.get("embed");
    if (em === "pareto" || em === "table") document.body.classList.add("embed-" + em);
    const theme = params.get("theme");
    if (theme === "dark" || theme === "light") document.documentElement.setAttribute("data-theme", theme);
    const initView = params.get("view");
    const initScope = params.get("scope");
    if (initScope && ["llm_api", "llm_all", "with_cv", "all"].includes(initScope)) {
      state.scope = initScope;
      $("scopeSel").value = initScope;
    }
    if (params.get("logx") === "1") {
      state.logX = true;
      $("logXChk").checked = true;
    }
    bindEvents();
    if (window.TDB_LEADERBOARD) {
      state.data = window.TDB_LEADERBOARD;
    } else {
      const r = await fetch("data/leaderboard.json");
      state.data = await r.json();
    }
    refreshAll();
    if (initView === "profile") setViewTab("profile");
    if (params.get("expand")) {
      const ex = params.get("expand");
      state.expanded.add(ex);
      renderTable();
    }
  }

  init();
})();
