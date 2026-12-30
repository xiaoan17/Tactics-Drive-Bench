# HL-Drive v14

[All competing planners](https://xiaoan17.github.io/Tactics-Drive-Bench/?scope=competitors&logx=1#pareto-card) · [Submission and traces](../../results/rule-hl-drive-v14/) · [Adapter](plan.py) · [Policy entry](policies/v14.py)

HL-Drive is a CPU planner built from executable heuristics. The modules in `policies/` are the frozen v14 snapshot (upstream revision `9fd7473`). They combine path following, longitudinal control and geometric conflict checks. The policy was frozen before this transfer and was not tuned on Hurong-30. Inference uses no neural network, learned trajectory predictor, LLM, API or GPU.

The adapter reads the last ten ego states, visible neighbor histories, the route guide, corridor half-width, navigation action and current step. It converts them to ego coordinates, calls the policy and returns 30 global XY points at 10 Hz. The guide provides a single route lane. The policy does not access scenario identifiers, future traffic, the logged ego trajectory or the referee road polygons. The benchmark uses those polygons for scoring.

## Reproduce the run

Run from the repository root in a fresh Python 3.10 environment. Only this example requires NumPy. The benchmark and replay verifier use the Python standard library.

```bash
python3 -m pip install numpy==1.26.4
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
python3 -m tactics_bench run --policy examples/hl_drive_v14/plan.py \
  --pack benchmarks/hurong-30-v2026.1228 --scene all \
  --model-name "HL-Drive v14" --model-kind rule --time-policy \
  --run-id rule-hl-drive-v14 --out runs_local/hl-drive-v14
python3 -m tactics_bench score runs_local/hl-drive-v14
```

The submitted run used Python 3.10.19 and NumPy 1.26.4 on an Intel Xeon W-2255, pinned to one logical CPU with `taskset -c 6`. The public [timing record](../../results/rule-hl-drive-v14/submission.json) covers all 1,200 calls to `plan(obs)`, including coordinate conversion. It excludes imports, observation assembly, tracking and scoring. The CLI measures elapsed wall time with `perf_counter_ns` and reports the median, arithmetic mean and nearest-rank 95th percentile in seconds. Timings depend on the machine and are reported by the runner. CI verifies the trajectories and scores.

## Interpreting the result

The comparison minimizes API fees and maximizes full-episode CLS*. Local compute, electricity and development time are outside the cost axis. On these 30 non-reactive, 20-second simulations, 16 episodes had a collision and 9 had a road departure. Events may overlap. Of 16 completed missions, only 7 finished without either event. A favorable cost point does not establish safe driving or transfer to reactive traffic.

Code is available under the [MIT license](../../LICENSE). The benchmark uses [SWIFTraj-derived data under CC BY 4.0](../../DATA_LICENSE.md).
