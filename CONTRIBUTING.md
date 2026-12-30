# Contributing to Tactics-Drive-Bench

Welcome to contribute new planners, LLM agents, baselines, and benchmark improvements!

> Maintainers and AI agents taking over this project should also read **[MAINTAINING.md](MAINTAINING.md)** first.

## 1. Quick local run with your own policy

Implement `plan(obs)` in a Python file (or `make_policy()` factory). It receives only causal observations and must return 30 global `[x, y]` positions at 10 Hz (next 3.0 s):

```python
# my_policy.py
def plan(obs):
    x, y = obs["ego"][-1][:2]
    vx, vy = obs["ego"][-1][3:5]
    return [[x + i * vx * 0.1, y + i * vy * 0.1] for i in range(1, 31)]
```

Run and generate a standard submission directory (pure Python stdlib, no `pip install` required):

```bash
python3 -m tactics_bench run --policy my_policy.py --scene all --out results/my-method --model-name "My Method" --model-kind rule
python3 -m tactics_bench score results/my-method
python3 -m tactics_bench build-leaderboard
```

`build-leaderboard` rebuilds `docs/data/leaderboard.json`, `leaderboard.js` and per-scene files under `docs/data/episodes/`. Open `docs/index.html` in a browser to preview your row and the updated Pareto curve.

## 2. Run an LLM planner via an OpenAI-compatible API

```bash
python3 tools/run_llm_arena.py \
  --endpoint https://api.openai.com/v1/chat/completions \
  --models-url https://api.openai.com/v1/models \
  --model <model-id> --name "My LLM Model" --effort low \
  --run-id llm-my-model --cohort permitted --concurrency 6 \
  --input-price <usd-per-1M-input-tokens> --output-price <usd-per-1M-output-tokens>
```

Set `OPENAI_API_KEY` (or `LLM_API_KEY`) in your environment. Never commit API keys. The script writes:

- `results/<run_id>/submission.json` — model, protocol, token usage, unit prices, cost, cohorts;
- `results/<run_id>/episodes.jsonl` — per-scenario metrics and CLS*;
- `results/<run_id>/traces.json.gz` — 40 planning `preview` arrays and executed ego poses;
- `outputs/<run_id>/calls.jsonl.gz` — raw prompt text, raw model response, usage, latency, response ID, and SHA-256 per request (public audit evidence).

If you run without API or offline local weights, use `--model-kind local_llm` with `python3 -m tactics_bench run` and document inference hardware and timing in `source.notes`.

## 3. Rules for main leaderboard acceptance

1. **Fixed protocol** uses a 20 s horizon, 0.5 s replanning, C2KinematicSmoothTracker, causal traffic filtering and non-reactive background replay. The observation includes a 3.5 m corridor half-width. The referee checks departures using road polygons.
2. **Admission** requires all 30 `permitted` scenes in `hurong-30-v2026.1228` (`cohort = permitted` or `all`). Do not drop individual failure scenes.
3. **No future leakage**: policies must only read `obs` passed by `arena.run_closed_loop` (ego history and past/current neighbor observations). Reading `referee/` inside a policy is disqualifying.
4. **Reproducible scores**: CI runs `tools/verify_public_pack.py`, which replays `previews` through the public C2 executor, recomputes CLS* from trajectories with the referee pack, and checks `cost.total_usd` against `usage × pricing`.
5. **Data attribution**: respect SWIFTraj CC BY 4.0 attribution (`DATA_LICENSE.md`).

## 4. Pull request checklist

- [ ] `python3 -m unittest discover -s tests -v` passes
- [ ] `python3 tools/verify_public_pack.py` passes
- [ ] `python3 -m tactics_bench build-leaderboard` has been run and `docs/data/` changes are committed
- [ ] No API keys, private tokens, `.env` files, or personal credentials are included
