"""Turn the Locust CSV files into one Markdown table: results/load_summary.md

    python scripts/summarize_load.py
"""
import csv
from pathlib import Path

rows = ["| Users | Requests | Failures | Requests/s | Median (ms) | 95th percentile (ms) |", "|---|---|---|---|---|---|"]
for users in (1, 5, 10):
    path = Path(f"results/load_u{users}_stats.csv")
    if not path.exists():
        continue
    with path.open() as f:
        ask = next(r for r in csv.DictReader(f) if r["Name"] == "/ask")
    rows.append(f"| {users} | {ask['Request Count']} | {ask['Failure Count']} | {float(ask['Requests/s']):.2f} "
                f"| {float(ask['Median Response Time']):.0f} | {float(ask['95%']):.0f} |")

table = "\n".join(rows)
Path("results/load_summary.md").write_text(table + "\n")
print(table)
