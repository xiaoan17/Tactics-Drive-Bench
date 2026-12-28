#!/usr/bin/env python3
"""Run any OpenAI-compatible LLM on the Tactics-Drive-Bench 20 s closed-loop arena.

Produces a verifiable public submission directory (results/<run_id>/) and the
complete raw request/response log (outputs/<run_id>/calls.jsonl.gz).
Uses Python standard library only.
"""
import argparse
import concurrent.futures
import datetime
import gzip
import hashlib
import io
import json
import math
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tactics_bench.pack import BenchPack
from tactics_bench.arena import track_c2, score_trajectory
from tactics_bench.pack import make_observation
from tactics_bench.stabilize import Traffic
from tactics_bench.prompt import load_system_prompt, render_user_prompt, parse_llm_xy, cv_local_xy6, local_xy6_to_world30
from tactics_bench.scoring import compute_cost_usd, public_episode_record, write_episodes_jsonl, cohorts_for_episodes

_print_lock = threading.Lock()


def log(*args):
    with _print_lock:
        print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}]", *args, flush=True)


def fetch_pricing(models_url, model_id):
    try:
        with urllib.request.urlopen(models_url, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
        for m in data.get("data", []):
            if m.get("id") == model_id and m.get("pricing"):
                p = m["pricing"]
                if p.get("prompt") is not None and p.get("completion") is not None:
                    return dict(
                        input_per_million=float(p["prompt"]) * 1e6,
                        cached_input_per_million=float(p.get("input_cache_read") or 0) * 1e6,
                        output_per_million=float(p["completion"]) * 1e6,
                        source_note=f"From {models_url} model pricing metadata at run time",
                    )
    except Exception as e:
        log("pricing fetch failed:", e)
    return None


class LLMPlanner:
    def __init__(self, endpoint, model, effort, pricing, max_tokens=4096, timeout=180, retries=4):
        self.endpoint = endpoint
        self.model = model
        self.effort = effort
        self.pricing = pricing
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.retries = retries
        self.system_prompt = load_system_prompt()

    def call_api(self, body_text):
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": body_text},
        ]
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "max_tokens": self.max_tokens,
        }
        if self.effort and self.effort != "default":
            payload["reasoning_effort"] = self.effort
        headers = {"Content-Type": "application/json"}
        key = os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or os.environ.get("MAGPIE_GATEWAY_KEY")
        if key:
            headers["Authorization"] = "Bearer " + key
        last_err = None
        for attempt in range(self.retries + 1):
            t0 = time.monotonic()
            try:
                req = urllib.request.Request(self.endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw_bytes = resp.read()
                dt = time.monotonic() - t0
                d = json.loads(raw_bytes.decode("utf-8"))
                if d.get("error"):
                    raise RuntimeError(str(d["error"])[:300])
                choice = (d.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                content = msg.get("content")
                if isinstance(content, list):
                    content = "".join(c.get("text", "") if isinstance(c, dict) else str(c) for c in content)
                return dict(ok=True, latency_s=round(dt, 3), content=content or "",
                            finish_reason=choice.get("finish_reason"), usage=d.get("usage") or {},
                            response_id=d.get("id"), served_model=d.get("model"), error=None)
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, RuntimeError, ValueError) as e:
                dt = time.monotonic() - t0
                code = getattr(e, "code", None)
                last_err = f"{type(e).__name__}:{str(e)[:200]}"
                retryable = code in (408, 409, 429, 500, 502, 503, 504) or code is None
                if attempt < self.retries and retryable:
                    time.sleep(min(20.0, (2.0 ** attempt) + 0.5 * (time.time() % 1)))
                    continue
                return dict(ok=False, latency_s=round(dt, 3), content="", finish_reason=None, usage={}, response_id=None,
                            served_model=None, error=last_err)
        return dict(ok=False, latency_s=0.0, content="", finish_reason=None, usage={}, response_id=None, served_model=None, error=last_err)

    def plan(self, obs):
        body_text = render_user_prompt(obs)
        r = self.call_api(body_text)
        xy6, perr = (None, "api_error") if not r["ok"] else parse_llm_xy(r["content"], obs["ego"])
        cv_fb = xy6 is None
        if cv_fb:
            xy6 = cv_local_xy6(obs["ego"])
        world30 = local_xy6_to_world30(xy6, obs["ego"][-1])
        u = r["usage"] or {}
        cached = u.get("cached_tokens")
        if cached is None:
            cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or u.get("prompt_cache_hit_tokens") or 0
        rtok = (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
        audit = dict(
            t=obs["step"],
            prompt_sha256=hashlib.sha256((self.system_prompt + "\n" + body_text).encode()).hexdigest(),
            prompt_text=body_text,
            raw_response=r["content"],
            response_sha256=hashlib.sha256((r["content"] or "").encode()).hexdigest(),
            response_id=r["response_id"],
            served_model=r["served_model"],
            finish_reason=r["finish_reason"],
            usage=dict(prompt_tokens=int(u.get("prompt_tokens") or 0), cached_tokens=int(cached or 0),
                       completion_tokens=int(u.get("completion_tokens") or 0), reasoning_tokens=int(rtok or 0)),
            latency_s=r["latency_s"],
            api_ok=r["ok"],
            api_error=r["error"],
            cv_fallback=cv_fb,
            parse_error=perr,
        )
        return dict(preview=world30, audit=audit)


def run_one_scene(pack, scene, planner):
    data = pack.referee(scene)
    bg = data["background"]
    hist = [list(z) for z in data["history"]]
    fcache = Traffic()
    previews, executed_calls, audits = [], [], []
    cv_fbs = 0
    for j in range(40):
        t = j * 5
        fv = fcache.until(bg, t + 9)
        obs = make_observation(pack, scene, hist, bg, fv, t)
        ret = planner.plan(obs)
        xy = ret["preview"]
        st, _ = track_c2(hist, xy)
        hist.extend(st)
        previews.append(xy)
        executed_calls.append(st)
        audits.append(ret["audit"])
        cv_fbs += int(ret["audit"]["cv_fallback"])
    executed = hist[9:]
    return dict(scene=scene, executed=executed, previews=previews, calls_audit=audits, cv_fallbacks=cv_fbs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="Model route id, e.g. deepseek/deepseek-flash")
    ap.add_argument("--name", required=True, help="Clean LLM model name displayed on chart, e.g. DeepSeek V4.1 Flash")
    ap.add_argument("--short-label", default=None)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--effort", default="low")
    ap.add_argument("--cohort", default="permitted", choices=["permitted", "core", "all", "medium_jitter"])
    ap.add_argument("--pack", default=None, help="Path to benchmark pack (defaults to DEFAULT_PACK)")
    ap.add_argument("--concurrency", type=int, default=5)
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--endpoint", default="http://127.0.0.1:3425/v1/chat/completions")
    ap.add_argument("--models-url", default=None)
    ap.add_argument("--input-price", type=float, default=None, help="USD per 1M input tokens override")
    ap.add_argument("--cached-price", type=float, default=None)
    ap.add_argument("--output-price", type=float, default=None)
    ap.add_argument("--scenes-limit", type=int, default=0, help="Debug smoke test only: limit scenes (makes entry ineligible)")
    a = ap.parse_args()

    pack = BenchPack(a.pack)
    scenes = pack.eligible_scenes(a.cohort)
    if a.scenes_limit:
        scenes = scenes[:a.scenes_limit]
    models_url = a.models_url or a.endpoint.replace("/chat/completions", "/models")
    pricing = fetch_pricing(models_url, a.model)
    if a.input_price is not None:
        pricing = dict(input_per_million=a.input_price, cached_input_per_million=a.cached_price or 0.1 * a.input_price,
                       output_per_million=a.output_price or 5 * a.input_price, source_note="CLI override unit prices")
    assert pricing is not None, "Pricing unavailable: pass --input-price and --output-price explicitly"
    assert float(pricing["input_per_million"]) > 0 and float(pricing["output_per_million"]) > 0

    work = ROOT / "runs_local" / f"{pack.manifest['track']}__{a.run_id}"
    sdir = work / "scenes"
    sdir.mkdir(parents=True, exist_ok=True)
    planner = LLMPlanner(a.endpoint, a.model, a.effort, pricing, max_tokens=a.max_tokens)

    todo = [s for s in scenes if not (sdir / f"{s}.json").exists()]
    log(f"Run {a.run_id}: model={a.model} effort={a.effort} scenes={len(scenes)} already_done={len(scenes)-len(todo)} conc={a.concurrency}")

    t_start = time.monotonic()

    def worker(scene):
        t0 = time.monotonic()
        res = run_one_scene(pack, scene, planner)
        tmp = sdir / f".{scene}.json.tmp"
        tmp.write_text(json.dumps(res, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(sdir / f"{scene}.json")
        ntok = sum(c["usage"]["completion_tokens"] for c in res["calls_audit"])
        log(f"  scene {scene} done in {time.monotonic()-t0:.1f}s | cv_fb={res['cv_fallbacks']}/40 | comp_tokens={ntok}")
        return scene

    if todo:
        with concurrent.futures.ThreadPoolExecutor(max_workers=a.concurrency) as ex:
            futs = [ex.submit(worker, s) for s in todo]
            for f in concurrent.futures.as_completed(futs):
                f.result()

    wall_s = time.monotonic() - t_start
    # Aggregate and score
    total_usage = dict(prompt_tokens=0, cached_tokens=0, completion_tokens=0, reasoning_tokens=0)
    total_requests = 0
    api_errors = 0
    latencies = []
    eps, traces = [], {}
    raw_calls_for_public = []
    for s in scenes:
        res = json.loads((sdir / f"{s}.json").read_text())
        sc = score_trajectory(pack, s, res["executed"])
        eps.append(public_episode_record(s, sc, res["cv_fallbacks"]))
        traces[s] = dict(executed=res["executed"], previews=res["previews"])
        for c in res["calls_audit"]:
            total_requests += 1
            for k in total_usage:
                total_usage[k] += int(c["usage"].get(k) or 0)
            if not c["api_ok"]:
                api_errors += 1
            latencies.append(float(c["latency_s"]))
            raw_calls_for_public.append(dict(scene=s, **c))
    cost_usd = compute_cost_usd(total_usage, pricing)
    latencies.sort()
    median_lat = latencies[len(latencies) // 2] if latencies else None
    p95_lat = latencies[int(0.95 * (len(latencies) - 1))] if latencies else None

    out = ROOT / "results" / a.run_id
    out.mkdir(parents=True, exist_ok=True)
    write_episodes_jsonl(out / "episodes.jsonl", eps)
    raw_tr = json.dumps(traces, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(out / "traces.json.gz", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as gz:
            gz.write(raw_tr)

    odir = ROOT / "outputs" / a.run_id
    odir.mkdir(parents=True, exist_ok=True)
    raw_log = b"".join((json.dumps(r, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8") for r in raw_calls_for_public)
    with open(odir / "calls.jsonl.gz", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as gz:
            gz.write(raw_log)

    label = f"{a.name} ({a.effort})"
    sub = dict(
        schema_version="1.0",
        track=pack.manifest["track"],
        run_id=a.run_id,
        model=dict(name=a.name, family=a.name.split(" ")[0], kind="llm_api", api_model_id=a.model),
        config=dict(
            label=label,
            short_label=a.short_label or label,
            reasoning_effort=a.effort,
            input_mode="统一结构化文本 (ego + guide + neighbors)",
            protocol_group=f"{pack.manifest['track']}_C2_combined",
            prompt_version="llm_prompt_ego_frame_v2",
            tracker="C2KinematicSmoothTracker",
            replan_period_s=0.5,
            horizon_s=20.0,
            cycles=40,
            max_tokens=a.max_tokens,
            temperature="server_default",
            cohort=a.cohort,
        ),
        cost=dict(
            basis="token_usage_at_pricing",
            currency="USD",
            total_usd=round(cost_usd, 6),
            cost_per_1000_episodes_usd=round(cost_usd / len(scenes) * 1000.0, 4),
            requests=total_requests,
            usage=total_usage,
            pricing=pricing,
        ),
        latency=dict(mean_s=round(sum(latencies) / len(latencies), 3) if latencies else None,
                     median_s=median_lat, p95_s=round(p95_lat, 3) if p95_lat else None),
        episodes_file="episodes.jsonl",
        traces_file="traces.json.gz",
        raw_calls_file=f"../../outputs/{a.run_id}/calls.jsonl.gz",
        source=dict(
            kind="public_llm_run",
            completed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            parallel_wall_s=round(wall_s, 1),
            client_concurrency=a.concurrency,
            api_errors=api_errors,
            raw_calls_sha256=hashlib.sha256((odir / "calls.jsonl.gz").read_bytes()).hexdigest(),
            system_prompt=load_system_prompt(),
            notes="全部请求原始提示与响应保存在 outputs/<run_id>/calls.jsonl.gz。成本由总 token usage 乘以 pricing 字段计算；本地本地模型 API 费用为 $0 另列。",
        ),
    )
    # compute cohorts after write_episodes
    from tactics_bench.scoring import load_episodes_jsonl
    eps_loaded = load_episodes_jsonl(out / "episodes.jsonl")
    sub["cohorts"] = cohorts_for_episodes(eps_loaded, pack.manifest["admission"])
    sub["metrics"] = sub["cohorts"].get("permitted") or sub["cohorts"]["all_in_run"]
    (out / "submission.json").write_text(json.dumps(sub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"COMPLETED {a.run_id}: n={len(eps)} CLS*={sub['metrics']['cls']:.3f} col={sub['metrics']['collision_rate']:.3f} "
        f"off={sub['metrics']['off_corridor_rate']:.3f} cost=${cost_usd:.4f} med_lat={median_lat}s cv_fb={sub['metrics'].get('cv_fallbacks_total')}")


if __name__ == "__main__":
    main()
