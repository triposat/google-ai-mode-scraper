"""Print every sentence that names one brand, with its country and time."""
import json
import pathlib

BRAND = "Salesforce"

for path in sorted(pathlib.Path("data").glob("ai_mode_runs*.jsonl")):
    with path.open(encoding="utf-8") as f:
        for row in map(json.loads, f):
            for sentence in row["mentions"].get(BRAND, []):
                print(f"[{row['country']}] {row['ts']}  {sentence}")
