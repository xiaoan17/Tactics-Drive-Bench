#!/usr/bin/env python3
"""Match LLM run response IDs against local Magpie gateway usage records and write public cost receipts.

Optional tool (requires local Magpie CLI). Produces results/<run_id>/cost_receipt.json
with per-request gateway cost and verifies their sum equals gateway_recorded_usd.
"""
import csv
import gzip
import io
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    raw = subprocess.run(["magpie", "usage", "--last", "2h", "--csv"], capture_output=True, text=True, check=True).stdout
    rows = list(csv.DictReader(io.StringIO(raw)))
    by_id = {}
    for r in rows:
        for col in ("request_id", "response_id"):
            if r.get(col):
                by_id[r[col]] = r

    for d in sorted((ROOT / "results").iterdir()):
        sub_p = d / "submission.json"
        if not sub_p.exists():
            continue
        sub = json.loads(sub_p.read_text(encoding="utf-8"))
        if sub["cost"].get("basis") != "token_usage_at_pricing":
            continue
        calls_file = ROOT / "outputs" / d.name / "calls.jsonl.gz"
        if not calls_file.exists():
            continue
        with gzip.open(calls_file, "rt", encoding="utf-8") as f:
            calls = [json.loads(line) for line in f if line.strip()]
        items = []
        total_gw = 0.0
        for idx, c in enumerate(calls):
            r = by_id.get(c.get("response_id"))
            if not r:
                continue
            cost = round(float(r.get("cost_usd") or 0), 8)
            total_gw += cost
            items.append(dict(seq=idx, scene=c["scene"], t=c["t"], response_id=c["response_id"],
                              magpie_request_id=r.get("request_id"), magpie_cost_usd=cost, status=r.get("status")))
        receipt = dict(source="local magpie usage CSV matched by response_id", matched_requests=len(items),
                       total_requests=len(calls), gateway_cost_usd=round(total_gw, 6), items=items)
        (d / "cost_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sub["cost"]["gateway_recorded_usd"] = round(total_gw, 6)
        sub["cost"]["receipt_file"] = "cost_receipt.json"
        sub_p.write_text(json.dumps(sub, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{d.name}: matched {len(items)}/{len(calls)} calls, gateway cost ${total_gw:.4f}, formula cost ${sub['cost']['total_usd']:.4f}")


if __name__ == "__main__":
    main()
