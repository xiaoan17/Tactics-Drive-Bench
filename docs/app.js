/* Tactics-Drive-Bench Leaderboard & Pareto — dependency-free vanilla JS */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";

  const PALETTE = {
    "DeepSeek": "#0072B2",
    "MiniMax": "#E69F00",
    "Kimi": "#CC79A7",
    "Step": "#009E73",
    "TextDrive": "#D55E00",
    "RiskPlan": "#56B4E9",
    "GameFormer": "#7570b3",
    "RuleBaseline": "#7f8c99",
    "Reference": "#9aa5b1",
    "default": "#5c6bc0",
  };

  const METRICS_META = {
    cls: { label: "CLS* (20 s)", unit: "分", pct: false, digits: 2 },
    windows_3s_cls: { label: "3 s 滑窗 CLS* 均值", unit: "分", pct: false, digits: 2 },
    completed_rate: { label: "任务完成率", unit: "%", pct: true, digits: 1 },
    collision_free_rate: { label: "无碰撞场景比例", unit: "%", pct: true, digits: 1 },
    event_free_rate: { label: "无碰撞且无越廊比例", unit: "%", pct: true, digits: 1 },
    ds: { label: "平均沿线推进距离 Δs", unit: "m", pct: false, digits: 2 },
  };

  const state = {
    data: null,
    localEntries: [],
    cohort: "permitted",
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
    expanded: new Set(),
    epCache: {},
    lastFrontierIds: new Set(),
  };

  function el(tag, attrs, parent) {
    const node = document.createElementNS(NS, tag);
    if (attrs) for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    if (parent) parent.appendChild(node);
    return node;
  }

  function familyOf(entry) {
    const fam = (entry.model && entry.model.family) || "";
    const name = (entry.model && entry.model.name) || "";
    const text = fam + " " + name;
    for (const key of ["DeepSeek", "MiniMax", "Kimi", "Step", "TextDrive", "RiskPlan", "GameFormer", "RuleBaseline"]) {
      if (text.toLowerCase().includes(key.toLowerCase())) return key === "RuleBaseline" ? "RuleBaseline" : (entry.model.family || key);
    }
    if (entry.model && entry.model.kind === "human_log") return "Reference";
    if (entry.model && entry.model.kind === "rule") return "RuleBaseline";
    return entry.model && entry.model.family ? entry.model.family : "default";
  }
  function colorFor(entry) {
    const fam = familyOf(entry);
    if (PALETTE[fam]) return PALETTE[fam];
    if (fam.includes("DeepSeek")) return PALETTE.DeepSeek;
    if (fam.includes("Step")) return PALETTE.Step;
    return PALETTE.default;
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
    const totalCost = Number(e.cost && e.cost.total_usd || 0);
    const nCohort = m.n || (state.cohort === "core" ? 7 : 17);
    // Exact cohort cost when provided; otherwise proportional to scene count for non-API (zero) or scaled estimate.
    let cTotal = totalCost;
    if (e.cohort_cost_usd && e.cohort_cost_usd[state.cohort] != null) {
      cTotal = Number(e.cohort_cost_usd[state.cohort]);
    } else if (totalCost > 0 && nCohort !== nTotal) {
      cTotal = totalCost * (nCohort / nTotal);
    }
    if (state.xCost === "per1k") return (cTotal / Math.max(1, nCohort)) * 1000;
    return cTotal;
  }

  function entryPoint(e) {
    const m = cohortMetrics(e);
    const mv = state.yMetric === "ds" ? m.ds : m[state.yMetric];
    if (mv == null || !isFinite(Number(mv))) return null;
    return {
      entry: e,
      id: (e.local ? "local:" : "") + e.run_id,
      label: (e.config && (e.config.short_label || e.config.label)) || e.model.name,
      shortLabel: (e.config && e.config.short_label) || e.model.name,
      cost: pointCost(e),
      metric: Number(mv),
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
      if (state.scope === "with_cv") return e.model.kind !== "human_log" && e.model.kind !== "rule" || (e.run_id || "").startsWith("rule-cv");
      return true;
    });
  }

  function computePareto(pts) {
    // Non-dominated: minimize cost, maximize metric; at identical cost keep highest metric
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
          dom = true; break;
        }
      }
      if (!dom) front.push(p);
    }
    front.sort((a, b) => a.cost - b.cost);
    const frontIds = new Set();
    // Include all points tied on frontier segment endpoints (same cost best metric)
    for (const f of front) frontIds.add(f.id);
    return { front, frontIds };
  }

  function niceTicks(min, max, count) {
    if (min === max) { min -= 1; max += 1; }
    const span = max - min;
    const rawStep = span / Math.max(1, count);
    const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const norm = rawStep / mag;
    let step = mag;
    if (norm >= 5) step = 10 * mag; else if (norm >= 2) step = 5 * mag; else if (norm >= 1) step = 2 * mag;
    const start = Math.floor(min / step) * step;
    const ticks = [];
    for (let v = start; v <= max + step * 0.001; v += step) {
      if (v >= min - step * 0.001) ticks.push(Number(v.toFixed(8)));
    }
    return ticks;
  }

  function renderPareto() {
    const svg = $("paretoSvg");
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    const W = 1000, H = 560, ml = 74, mr = 34, mt = 28, mb = 68;
    const pw = W - ml - mr, ph = H - mt - mb;

    const rawPts = [];
    for (const e of filteredForPareto()) {
      const p = entryPoint(e);
      if (p) rawPts.push(p);
    }
    const { front, frontIds } = computePareto(rawPts);
    state.lastFrontierIds = frontIds;

    // KPIs
    const allMain = allEntries().filter(e => e.verification && e.verification.leaderboard_eligible && !e.local);
    $("kpi-models").textContent = String(allMain.length + state.localEntries.length);
    const bestCls = Math.max(0, ...allMain.map(e => Number((cohortMetrics(e) || {}).cls || 0)));
    $("kpi-best-cls").textContent = bestCls.toFixed(2);
    $("kpi-pareto").textContent = String(front.length);
    $("kpi-llms").textContent = String(allMain.filter(e => e.model.kind === "llm_api").length);
    $("paretoSummary").textContent = front.length
      ? "当前前沿（按成本升序）：" + front.map(p => `${p.shortLabel} ($${p.cost.toFixed(p.cost < 10 ? 2 : 1)})`).join(" → ")
      : "当前筛选条件下暂无可绘制点（可切换上方方法范围）。";

    const showFrontIds = new Set(front.map(p => p.id));
    const displayPts = rawPts;
    let xs = displayPts.map(p => p.cost);
    let ys = displayPts.map(p => p.metric);
    if (!xs.length) { xs = [0, 1]; ys = [0, 100]; }
    let xmin = Math.min(...xs), xmax = Math.max(...xs);
    let ymin = Math.min(...ys), ymax = Math.max(...ys);

    if (state.logX) {
      const pos = displayPts.map(p => Math.max(1e-3, p.cost));
      xmin = Math.min(...pos) * 0.85;
      xmax = Math.max(...pos) * 1.18;
    } else {
      const padX = (xmax - xmin) * 0.12 || 1;
      if (xmin === 0) xmin = -padX * 0.5; else xmin = Math.max(0, xmin - padX);
      xmax = xmax + padX * 1.25;
    }
    const padY = (ymax - ymin) * 0.18 || 2;
    ymin = Math.max(state.yMetric.endsWith("_rate") ? -5 : -Math.max(2, padY), ymin - padY);
    ymax = Math.min(105, ymax + padY);

    const xPos = (c) => {
      const cc = state.logX ? Math.max(1e-3, c) : c;
      const lo = state.logX ? Math.log10(xmin) : xmin;
      const hi = state.logX ? Math.log10(xmax) : xmax;
      return ml + ((Math.log10(Math.max(1e-3, cc)) * (state.logX ? 1 : 0) + (state.logX ? 0 : cc)) - lo) / (hi - lo) * pw;
    };
    const yPos = (m) => mt + (1 - (m - ymin) / (ymax - ymin)) * ph;

    // Grid & axes
    const xTicks = state.logX
      ? (() => { const t = []; const a = Math.floor(Math.log10(xmin)), b = Math.ceil(Math.log10(xmax)); for (let k = a; k <= b; k++) t.push(Math.pow(10, k)); return t.filter(v => v >= xmin * 0.99 && v <= xmax * 1.01); })()
      : niceTicks(xmin, xmax, 6);
    for (const t of xTicks) {
      const x = xPos(t);
      el("line", { x1: x, y1: mt, x2: x, y2: mt + ph, stroke: "#e8eef6", "stroke-width": 1 }, svg);
      const lbl = t >= 100 ? t.toFixed(0) : t >= 1 ? t.toFixed(t % 1 === 0 ? 0 : 1) : t.toFixed(2);
      const tx = el("text", { x, y: mt + ph + 22, "text-anchor": "middle", fill: "#5a6b82", "font-size": 12 }, svg);
      tx.textContent = lbl;
    }
    const yTicks = niceTicks(ymin, ymax, 6);
    for (const t of yTicks) {
      const y = yPos(t);
      el("line", { x1: ml, y1: y, x2: ml + pw, y2: y, stroke: "#e8eef6", "stroke-width": 1 }, svg);
      const tx = el("text", { x: ml - 10, y: y + 4, "text-anchor": "end", fill: "#5a6b82", "font-size": 12 }, svg);
      tx.textContent = t.toFixed(state.yMetric.endsWith("_rate") || t >= 20 ? 0 : 1);
    }
    el("line", { x1: ml, y1: mt + ph, x2: ml + pw, y2: mt + ph, stroke: "#9fb0c7", "stroke-width": 1.2 }, svg);
    el("line", { x1: ml, y1: mt, x2: ml, y2: mt + ph, stroke: "#9fb0c7", "stroke-width": 1.2 }, svg);

    const meta = METRICS_META[state.yMetric];
    const xTitle = state.xCost === "per1k" ? "API 花费（USD / 每千场景） →" : `API 花费（USD，当前样本组） →`;
    const xTitleEl = el("text", { x: ml + pw / 2, y: H - 16, "text-anchor": "middle", fill: "#263b56", "font-size": 14, "font-weight": 600 }, svg);
    xTitleEl.textContent = xTitle + (state.logX ? "（对数刻度）" : "");
    const yTitleEl = el("text", { x: 20, y: mt + ph / 2, "text-anchor": "middle", fill: "#263b56", "font-size": 14, "font-weight": 600, transform: `rotate(-90 20 ${mt + ph / 2})` }, svg);
    yTitleEl.textContent = meta.label + " ↑";

    // Pareto envelope (max metric, min cost): horizontal run then vertical step up as cost increases
    if (state.showFrontier && front.length) {
      let d = `M ${ml} ${yPos(front[0].metric)} L ${xPos(front[0].cost)} ${yPos(front[0].metric)}`;
      for (let i = 1; i < front.length; i++) {
        const px = xPos(front[i - 1].cost), py = yPos(front[i - 1].metric);
        const x = xPos(front[i].cost), y = yPos(front[i].metric);
        d += ` L ${x} ${py} L ${x} ${y}`;
      }
      el("path", { d, fill: "none", stroke: "#0e8a72", "stroke-width": 2.4, "stroke-dasharray": "7 5", "stroke-linejoin": "round" }, svg);
    }

    // Non-dominated points first (draw dominated first so frontier points sit on top)
    const sortedDraw = [...displayPts].sort((a, b) => (showFrontIds.has(a.id) ? 1 : 0) - (showFrontIds.has(b.id) ? 1 : 0));
    const labelBoxes = [];
    const placedPointCoords = displayPts.map(p => ({ x: xPos(p.cost), y: yPos(p.metric) }));
    const tooltip = $("tooltip");
    const wrap = $("chartWrap");

    function overlaps(b, others) {
      return others.some(o => !(b.x2 < o.x || b.x < o.x2 || b.y2 < o.y || b.y < o.y2));
    }

    for (const p of sortedDraw) {
      const isF = showFrontIds.has(p.id);
      const e = p.entry;
      const cx = xPos(p.cost), cy = yPos(p.metric);
      const col = colorFor(e);
      const dim = state.dimDominated && !isF;

      // Labels (short label; add small tag if duplicate labels exist)
      const textLabel = p.shortLabel || p.label;
      const fs = 12;
      const estW = Math.min(220, textLabel.length * 6.9 + 10);
      const candOffsets = [
        [12, -12], [12, 20], [-estW - 12, -12], [-estW - 12, 20],
        [12, -30], [12, 38], [-estW - 12, -30], [-estW - 12, 38],
        [0 - estW / 2, -26], [0 - estW / 2, 36], [16, -4], [-estW - 16, 4],
      ];
      let bestBox = null, bestScore = Infinity;
      for (const [ox, oy] of candOffsets) {
        const bx = Math.max(ml + 2, Math.min(ml + pw - estW - 2, cx + ox));
        const by = Math.max(mt + 4, Math.min(mt + ph - 20, cy + oy));
        const box = { x: bx, y: by, w: estW, h: 19, x2: bx + estW, y2: by + 19 };
        let score = overlaps(box, labelBoxes) * 10000;
        for (const q of placedPointCoords) {
          if (q.x > box.x - 4 && q.x < box.x2 + 4 && q.y > box.y - 4 && q.y < box.y2 + 4) score += 2500;
        }
        score += Math.hypot(bx - cx, by - cy) * 0.2;
        if (score < bestScore) { bestScore = score; bestBox = box; }
      }
      labelBoxes.push(bestBox);

      if (bestScore > 1 || Math.hypot(bestBox.x - (cx + 12), bestBox.y - (cy - 12)) > 4) {
        const lx = (bestBox.x > cx) ? bestBox.x - 3 : bestBox.x + bestBox.w + 3;
        const ly = bestBox.y + 12;
        el("line", { x1: cx, y1: cy, x2: lx, y2: ly, stroke: isF ? "#0e8a72" : "#c4cfdd", "stroke-width": 0.9, opacity: dim ? 0.25 : 0.85 }, svg);
      }

      const g = el("g", { style: "cursor: pointer;", opacity: dim ? 0.25 : 1 }, svg);
      if (isF && state.showFrontier) {
        el("circle", { cx, cy, r: 13, fill: "none", stroke: "#0e8a72", "stroke-width": 1.4, opacity: 0.55 }, g);
      }
      const c = el("circle", {
        cx, cy, r: isF ? 8.5 : 6.5,
        fill: e.local ? "#fff" : col,
        stroke: e.local ? col : "#ffffff",
        "stroke-width": e.local ? 2.5 : 1.6,
      }, g);
      const tx = el("text", {
        x: bestBox.x, y: bestBox.y + 14, "font-size": fs,
        fill: isF ? "#0b5f4e" : "#263b56", "font-weight": isF ? 700 : 500,
        "paint-order": "stroke", stroke: "#fcfdff", "stroke-width": 3.5, "stroke-linejoin": "round",
      }, g);
      tx.textContent = textLabel;

      const showTip = (ev) => {
        const m = cohortMetrics(e);
        tooltip.innerHTML =
          `<b>${escapeHtml(e.model.name)}</b> · ${escapeHtml(e.config.label || "")}<br>` +
          `CLS* (20s): <b>${num(m.cls, 2)}</b> ｜ 3s CLS*: ${num(m.windows_3s_cls, 2)}<br>` +
          `所选纵轴指标: <b>${meta.label}: ${fmtMetric(mvOf(m), meta)}</b><br>` +
          `API 花费: <b>$${num(e.cost.total_usd, 3)}</b>（当前口径 $${num(pointCost(e), 3)}）<br>` +
          `碰撞率 ${num(m.collision_rate * 100, 1)}% ｜ 越廊率 ${num(m.off_corridor_rate * 100, 1)}% ｜ 完成率 ${num(m.completed_rate * 100, 1)}%<br>` +
          `平均推进 ${num(m.ds, 1)} m ｜ Jerk ${num(m.jerk, 2)} m/s³<br>` +
          (e.latency && e.latency.median_s != null ? `单次调用延迟中位 ${num(e.latency.median_s, 2)} s ｜ CV 回退 ${m.cv_fallbacks_total || 0} 次<br>` : "") +
          `<span style="color:#9fd8cf">${isF ? "★ 帕累托非支配点" : "点击在下方展开逐场景详情"}${e.local ? "（本地导入预览）" : ""}</span>`;
        tooltip.classList.remove("hidden");
        moveTip(ev);
      };
      const moveTip = (ev) => {
        const r = wrap.getBoundingClientRect();
        let x = ev.clientX - r.left + 14, y = ev.clientY - r.top + 14;
        if (x + 310 > r.width) x = ev.clientX - r.left - 315;
        if (y + 170 > r.height) y = Math.max(4, ev.clientY - r.top - 170);
        tooltip.style.left = Math.max(4, x) + "px";
        tooltip.style.top = Math.max(4, y) + "px";
      };
      g.addEventListener("mouseenter", showTip);
      g.addEventListener("mousemove", moveTip);
      g.addEventListener("mouseleave", () => tooltip.classList.add("hidden"));
      g.addEventListener("click", () => {
        if (!e.local) {
          state.expanded.add(e.run_id);
          renderTable();
          loadEpisodeDetail(e.run_id);
          const rowEl = document.querySelector(`tr[data-run="${e.run_id}"]`);
          if (rowEl) rowEl.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      });

      function mvOf(m) { return state.yMetric === "ds" ? m.ds : m[state.yMetric]; }
    }

    // Legend of families present
    const fams = new Map();
    for (const p of displayPts) fams.set(colorFor(p.entry), p.entry.model.family || familyOf(p.entry));
    const leg = $("familyLegend");
    leg.innerHTML = "";
    for (const [col, name] of fams) {
      const s = document.createElement("span");
      s.className = "legend-item";
      s.innerHTML = `<span class="legend-dot" style="background:${col}"></span>${escapeHtml(name)}`;
      leg.appendChild(s);
    }
    const fNote = document.createElement("span");
    fNote.className = "muted-small";
    fNote.textContent = "（外圈圆环与虚线：当前选择下的帕累托非支配前沿；本地导入为空心点）";
    leg.appendChild(fNote);
  }

  function fmtMetric(v, meta) {
    if (v == null || !isFinite(v)) return "—";
    return (meta.pct ? (v * 100).toFixed(meta.digits) + "%" : Number(v).toFixed(meta.digits));
  }
  function num(v, d) { return v == null || !isFinite(Number(v)) ? "—" : Number(v).toFixed(d); }
  function escapeHtml(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

  function visibleTableEntries() {
    return allEntries().filter((e) => {
      if (!state.showRef && e.model.kind === "human_log") return false;
      if (state.kindFilter === "llm_api") return e.model.kind === "llm_api";
      if (state.kindFilter === "local_llm") return e.model.kind === "local_llm";
      if (state.kindFilter === "cv") return (e.run_id || "").startsWith("rule-cv") || (e.config.label || "").includes("CV");
      return true;
    }).filter((e) => {
      if (!state.search) return true;
      const hay = JSON.stringify([e.model.name, e.config.label, e.config.short_label, e.model.family]).toLowerCase();
      return hay.includes(state.search.toLowerCase());
    });
  }

  function sortVal(e) {
    const m = cohortMetrics(e);
    switch (state.sortKey) {
      case "rank": return cohortMetrics(e).cls || 0;
      case "name": return e.model.name;
      case "cls": return m.cls ?? -1;
      case "windows_3s_cls": return m.windows_3s_cls ?? -1;
      case "collision_rate": return m.collision_rate ?? 99;
      case "off_corridor_rate": return m.off_corridor_rate ?? 99;
      case "completed_rate": return m.completed_rate ?? -1;
      case "ds": return m.ds ?? -999;
      case "jerk": return m.jerk ?? 999;
      case "cost": return e.cost.total_usd ?? 0;
      case "latency": return (e.latency && e.latency.median_s != null) ? e.latency.median_s : 1e9;
      case "verify": return e.local ? 0 : 1;
      default: return m.cls || 0;
    }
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
    // Rank by CLS* desc within visible non-reference rows so ranks are contiguous
    const rankedByCls = [...rows].filter(e => e.model.kind !== "human_log")
      .sort((a, b) => (cohortMetrics(b).cls || 0) - (cohortMetrics(a).cls || 0));
    const rankMap = new Map(rankedByCls.map((e, i) => [e.run_id, i + 1]));

    const body = $("lbBody");
    body.innerHTML = "";
    rows.forEach((e) => {
      const m = cohortMetrics(e);
      const tr = document.createElement("tr");
      tr.className = "data-row" + (state.lastFrontierIds.has(e.run_id) ? " pareto-row" : "");
      tr.setAttribute("data-run", e.run_id);
      const badge = e.local ? `<span class="pill pill-local">本地预览</span>` :
        (e.model.kind === "human_log" ? `<span class="pill pill-kind">参考</span>` : `<span class="pill pill-verify">✓ 复算</span>`);
      const pBadge = state.lastFrontierIds.has(e.run_id) ? `<span class="pill pill-pareto">Pareto</span>` : "";
      const costTxt = e.model.kind === "llm_api" ? `$${num(e.cost.total_usd, 3)}` : `$0 <span class="sub-text">(本地)</span>`;
      const verifyTxt = e.local ? `<span class="pill pill-local">未核验</span>` : `<span class="pill pill-verify">✓ 轨迹重放</span>`;
      tr.innerHTML =
        `<td>${e.model.kind === "human_log" ? "参考" : (rankMap.get(e.run_id) || "—")}</td>` +
        `<td><div class="model-cell">${escapeHtml(e.model.name)}${pBadge}${badge}</div><div class="sub-text">${escapeHtml(e.config.short_label || e.config.label || "")} · ${escapeHtml(e.model.family || "")}</div></td>` +
        `<td><strong>${num(m.cls, 2)}</strong></td>` +
        `<td>${num(m.windows_3s_cls, 2)}</td>` +
        `<td>${num(m.collision_rate * 100, 1)}%</td>` +
        `<td>${num(m.off_corridor_rate * 100, 1)}%</td>` +
        `<td>${num(m.completed_rate * 100, 1)}%</td>` +
        `<td>${num(m.ds, 1)}</td>` +
        `<td>${num(m.jerk, 2)}</td>` +
        `<td>${costTxt}</td>` +
        `<td>${e.latency && e.latency.median_s != null ? num(e.latency.median_s, 2) : "—"}</td>` +
        `<td>${verifyTxt}</td>`;
      tr.addEventListener("click", () => {
        const key = e.local ? "local:" + e.run_id : e.run_id;
        if (state.expanded.has(key)) state.expanded.delete(key);
        else { state.expanded.add(key); loadEpisodeDetail(e.run_id, key); }
        renderTable();
      });
      body.appendChild(tr);

      const expKey = e.local ? "local:" + e.run_id : e.run_id;
      if (state.expanded.has(expKey)) {
        const dtr = document.createElement("tr");
        dtr.className = "detail-row";
        const td = document.createElement("td");
        td.colSpan = 12;
        td.innerHTML = buildDetailHtml(e);
        dtr.appendChild(td);
        body.appendChild(dtr);
        loadEpisodeDetail(e.run_id, expKey);
      }
    });
  }

  function buildDetailHtml(e) {
    const m = cohortMetrics(e);
    const u = e.cost && e.cost.usage;
    const pr = e.cost && e.cost.pricing;
    const epBoxId = "eps-" + e.run_id.replace(/[^A-Za-z0-9_-]/g, "_");
    return `<div class="detail-cols">
      <div>
        <strong>协议与成本</strong><br>
        样本数：${m.n || "—"} ｜ 重规划周期：${e.config.replan_period_s || 0.5} s ｜ 时域：${e.config.horizon_s || 20} s<br>
        跟踪器：${escapeHtml(e.config.tracker || "C2KinematicSmoothTracker")}<br>
        推理档位：${escapeHtml(e.config.reasoning_effort || "—")}<br>
        API 总成本：$${num(e.cost.total_usd, 4)}（每千场景约 $${num((e.cost.total_usd / Math.max(1, m.n || 17)) * 1000, 2)}）<br>
        ${e.cost.api_cost_note || ""}
      </div>
      <div>
        <strong>Token 用量与单价</strong><br>
        ${u ? `Prompt: ${Number(u.prompt_tokens || 0).toLocaleString()}（缓存 ${Number(u.cached_tokens || 0).toLocaleString()}）<br>Completion: ${Number(u.completion_tokens || 0).toLocaleString()}（reasoning ${Number(u.reasoning_tokens || 0).toLocaleString()}）<br>请求数：${e.cost.requests || "—"}` : "本地模型 / 规则策略：无 API Token 用量"}
        ${pr ? `<br>单价 ($/M tok)：输入 ${num(pr.input_per_million, 3)}，缓存 ${num(pr.cached_input_per_million, 3)}，输出 ${num(pr.output_per_million, 3)}` : ""}
      </div>
      <div>
        <strong>安全与效率补充指标</strong><br>
        平均最小净距 cmin：${num(m.cmin, 3)} m ｜ 最小 TTC：${num(m.ttc, 3)} s<br>
        平均加速度绝对值：${num(m.acc, 3)} m/s² ｜ 低速(<0.5m/s)时长：${num(m.stop, 2)} s<br>
        CV 回退场景数：${m.cv_fallback_episodes || 0} ｜ 回退总次数：${m.cv_fallbacks_total || 0}<br>
        平均 jerk：${num(m.jerk, 3)} m/s³ ｜ 平均推进：${num(m.ds, 2)} m
      </div>
    </div>
    <div id="${epBoxId}"><div class="muted-small" style="margin-top:10px">逐场景数据加载中（file:// 模式下若无预载数据，请通过本地 HTTP 服务或 GitHub Pages 查看逐景条形图）…</div></div>`;
  }

  async function loadEpisodeDetail(runId, expKey) {
    const e = allEntries().find(x => x.run_id === runId);
    if (!e) return;
    if (!state.epCache[runId] && e.episodes_compact) state.epCache[runId] = e.episodes_compact;
    if (!state.epCache[runId] && !e.local) {
      try {
        const resp = await fetch("data/episodes/" + encodeURIComponent(runId) + ".json");
        if (resp.ok) state.epCache[runId] = await resp.json();
      } catch (_) { return; }
    }
    const list = state.epCache[runId];
    if (!list) {
      const b0 = document.getElementById("eps-" + runId.replace(/[^A-Za-z0-9_-]/g, "_"));
      if (b0) b0.innerHTML = `<div class="muted-small" style="margin-top:10px">本地预览条目未附逐场景列表。</div>`;
      return;
    }
    const boxId = "eps-" + runId.replace(/[^A-Za-z0-9_-]/g, "_");
    const box = document.getElementById(boxId);
    if (!box) return;
    box.innerHTML = `<div class="muted-small" style="margin-top:12px"><strong>逐场景 CLS* 与事件</strong>（当前样本组 <code>${state.cohort}</code> 内的场景；红色角标表示该场景发生碰撞或越廊）：</div>` +
      `<div class="scene-bars">` + list.map(ep => {
        const adm = (state.data.admission && state.data.admission[ep.scene]) || {};
        const inCohort = state.cohort === "core" ? adm.eligibility === "paired" : adm.permitted;
        const opacity = inCohort ? 1 : 0.38;
        return `<div class="scene-bar" style="opacity:${opacity}" title="${ep.scene}: CLS*=${num(ep.cls, 2)}, 碰撞=${ep.col}, 越廊=${ep.off}, Δs=${num(ep.ds, 1)}m">
          <div><strong>${ep.scene}</strong> · <b>${num(ep.cls, 1)}</b></div>
          <div class="sub-text">${ep.col ? "碰" : ""}${ep.off ? " 越廊" : ""}${ep.completed ? " 完成" : ""}</div>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, Math.min(100, ep.cls))}%"></div></div>
        </div>`;
      }).join("") + `</div>`;
  }

  function importJsonText(text, filename) {
    text = text.trim();
    if (!text) return;
    let entriesToAdd = [];
    if (filename.endsWith(".jsonl") || (!text.startsWith("{") && !text.startsWith("["))) {
      const lines = text.split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l));
      entriesToAdd.push(buildLocalFromEpisodes(lines, filename.replace(/\.jsonl$/, "")));
    } else {
      const obj = JSON.parse(text);
      if (Array.isArray(obj)) {
        // array of episode rows
        entriesToAdd.push(buildLocalFromEpisodes(obj, filename.replace(/\.json$/, "")));
      } else if (obj.entries && Array.isArray(obj.entries)) {
        for (const e of obj.entries) entriesToAdd.push(makeLocalEntry(e));
      } else if (obj.episodes && Array.isArray(obj.episodes)) {
        entriesToAdd.push(buildLocalFromEpisodes(obj.episodes, obj.run_id || filename));
      } else {
        entriesToAdd.push(makeLocalEntry(obj));
      }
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
    const calc = (list) => {
      if (!list.length) return {};
      const mean = (f) => list.reduce((a, r) => a + Number(f(r) || 0), 0) / list.length;
      return {
        cls: mean(r => r.col || r.off ? 0 : (45 * clip01(r.ds / Math.max(2, r.logged || 2)) + 35 * clip01(r.cmin / 1.5) + 20 * clip01(1 - r.jerk / 4.1))),
        windows_3s_cls: mean(r => r.windows_3s_mean_cls ?? r.cls),
        collision_rate: mean(r => r.col), off_corridor_rate: mean(r => r.off),
        completed_rate: mean(r => r.completed ? 1 : 0), ds: mean(r => r.ds), jerk: mean(r => r.jerk),
        cmin: mean(r => r.cmin), ttc: mean(r => r.ttc), nc: mean(r => r.nc || 0), no: mean(r => r.no || 0),
        acc: mean(r => r.acc || 0), stop: mean(r => r.stop || 0), speed: mean(r => r.speed || 0),
        n: list.length,
      };
    };
    function clip01(x) { return Math.max(0, Math.min(1, Number(x) || 0)); }
    return makeLocalEntry({
      run_id: name.replace(/[^A-Za-z0-9_-]/g, "_"),
      model: { name: name + " (本地预览)", family: "LocalPreview", kind: "llm_api" },
      config: { label: "导入 episodes 预览" },
      cost: { total_usd: 0 },
      metrics: calc(eps),
      cohorts: { permitted: calc(eps), core: calc(eps) },
    });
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

  function exportSvg() {
    const svg = $("paretoSvg").cloneNode(true);
    svg.setAttribute("xmlns", NS);
    const style = document.createElementNS(NS, "style");
    style.textContent = `text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif;}`;
    svg.insertBefore(style, svg.firstChild);
    const ser = new XMLSerializer().serializeToString(svg);
    const blob = new Blob([ser], { type: "image/svg+xml;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `pareto-${state.cohort}-${state.yMetric}.svg`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }

  function refreshAll() {
    renderPareto();
    renderTable();
  }

  function bindEvents() {
    $("cohortSel").addEventListener("change", (e) => { state.cohort = e.target.value; refreshAll(); });
    $("yMetricSel").addEventListener("change", (e) => { state.yMetric = e.target.value; renderPareto(); });
    $("xCostSel").addEventListener("change", (e) => { state.xCost = e.target.value; renderPareto(); });
    $("scopeSel").addEventListener("change", (e) => { state.scope = e.target.value; refreshAll(); });
    $("showFrontierChk").addEventListener("change", (e) => { state.showFrontier = e.target.checked; renderPareto(); });
    $("dimDominatedChk").addEventListener("change", (e) => { state.dimDominated = e.target.checked; renderPareto(); });
    $("logXChk").addEventListener("change", (e) => { state.logX = e.target.checked; renderPareto(); });
    $("searchInput").addEventListener("input", (e) => { state.search = e.target.value; renderTable(); });
    $("kindFilter").addEventListener("change", (e) => { state.kindFilter = e.target.value; renderTable(); });
    $("showRefChk").addEventListener("change", (e) => { state.showRef = e.target.checked; renderTable(); });
    $("downloadJsonBtn").addEventListener("click", exportCurrentJson);
    $("exportPngBtn").addEventListener("click", exportSvg);

    document.querySelectorAll("#lbTable th").forEach((th) => {
      th.addEventListener("click", () => {
        const k = th.getAttribute("data-key");
        if (state.sortKey === k) state.sortDir = -state.sortDir;
        else {
          state.sortKey = k;
          state.sortDir = (k === "collision_rate" || k === "off_corridor_rate" || k === "jerk" || k === "cost" || k === "latency") ? 1 : -1;
        }
        renderTable();
      });
    });

    const dz = $("dropzone"), fi = $("fileInput");
    dz.addEventListener("click", () => fi.click());
    fi.addEventListener("change", () => handleFiles(fi.files));
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("dragover"); handleFiles(e.dataTransfer.files); });
  }

  async function handleFiles(fileList) {
    let ok = 0;
    const msgs = [];
    for (const f of fileList) {
      try { importJsonText(await f.text(), f.name); ok++; }
      catch (err) { msgs.push(`${f.name}: 解析失败 (${err.message})`); }
    }
    if (ok) {
      // Switch scope to all so local previews always appear on Pareto regardless of model.kind
      $("scopeSel").value = "all"; state.scope = "all";
      $("showRefChk").checked = true; state.showRef = true;
      refreshAll();
    }
    msgs.unshift(`成功导入 ${ok} 个文件，已在榜单和帕累托图中标记为“本地预览”。`);
    $("importMsg").textContent = msgs.join(" ｜ ");
  }

  async function init() {
    const em = new URLSearchParams(location.search).get("embed");
    if (em === "pareto" || em === "table") document.body.classList.add("embed-" + em);
    bindEvents();
    if (window.TDB_LEADERBOARD) {
      state.data = window.TDB_LEADERBOARD;
    } else {
      const r = await fetch("data/leaderboard.json");
      state.data = await r.json();
    }
    refreshAll();
  }
  init();
})();
