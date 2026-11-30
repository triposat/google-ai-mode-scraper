"""Turn the monthly data/ai_mode_runs-*.jsonl files into data/REPORT.md.

For every prompt and country, the report shows how often each brand was
mentioned and which domains were cited, over the last WINDOW_DAYS days.
"""
import json
import math
import pathlib
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

WINDOW_DAYS = 7
DATA = pathlib.Path("data")
CONFIG = json.loads(pathlib.Path("config.json").read_text(encoding="utf-8"))


def load_rows():
    # The last WINDOW_DAYS whole UTC days, today included.
    cutoff = str((datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)).date())
    rows = [json.loads(line)
            for path in sorted(DATA.glob("ai_mode_runs*.jsonl"))
            for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [r for r in rows if r["ts"][:10] > cutoff]


def wilson(k, n, z=1.96):
    """95% confidence interval for a rate of k out of n answers."""
    p, d = k / n, 1 + z * z / n
    center = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, center - half), min(1.0, center + half)


def rate(k, n):
    if not n:
        return "-"
    low, high = wilson(k, n)
    return f"{k}/{n} ({k / n:.0%}, likely {low:.0%} to {high:.0%})"


def build(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["prompt"], row["country"])].append(row)
    days = sorted({r["ts"][:10] for r in rows})
    lines = [
        "# Google AI Mode visibility report",
        "",
        f"{len(rows)} answers from {days[0]} to {days[-1]} "
        f"(last {WINDOW_DAYS} days), {sum(r['credits'] for r in rows)} "
        "credits. A rate is the share of answers that mention the brand, "
        "with its 95% confidence interval.",
        "",
    ]
    for (prompt, country), runs in sorted(groups.items()):
        n = len(runs)
        brands = Counter(b for r in runs for b in r["brands"])
        domains = Counter(d for r in runs for d in r["domains"])
        texts = len({r["answer_hash"] for r in runs})
        lines += [f"## {prompt} [{country}]", "",
                  f"{n} answers, {texts} distinct texts.", "",
                  "| Brand | Mentioned in |", "|---|---|"]
        for brand in CONFIG["brands"]:
            if brands[brand]:
                lines.append(f"| {brand} | {rate(brands[brand], n)} |")
        lines += ["", "| Most cited domains | Cited in |", "|---|---|"]
        for domain, k in domains.most_common(8):
            lines.append(f"| {domain} | {rate(k, n)} |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    rows = load_rows()
    if rows:
        (DATA / "REPORT.md").write_text(build(rows), encoding="utf-8")
        print(f"wrote data/REPORT.md from {len(rows)} answers")
    else:
        print("no answers in the window yet")
