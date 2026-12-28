#!/usr/bin/env python3
"""Build a single self-contained offline HTML leaderboard with embedded JSON/CSS/JS."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    docs = ROOT / "docs"
    html = (docs / "index.html").read_text(encoding="utf-8")
    css = (docs / "styles.css").read_text(encoding="utf-8")
    js = (docs / "app.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    data_json = (docs / "data" / "leaderboard.json").read_text(encoding="utf-8").strip()

    html = html.replace('<link rel="stylesheet" href="styles.css">', f"<style>\n{css}\n</style>")
    block = (
        f'<script>window.TDB_LEADERBOARD = {data_json};</script>\n'
        f"<script>\n{js}\n</script>"
    )
    html = html.replace('<script src="data/leaderboard.js"></script>\n<script src="app.js"></script>', block)
    out = docs / "TacticsDriveBench-Standalone.html"
    out.write_text(html, encoding="utf-8")
    print(f"Wrote standalone HTML ({out.stat().st_size/1024:.1f} KB): {out}")


if __name__ == "__main__":
    main()
