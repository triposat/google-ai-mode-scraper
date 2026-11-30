"""Track brand mentions and cited sources in Google AI Mode answers.

Reads prompts, brands, countries and runs from config.json, appends one
JSON line per answer to a monthly file in data/ (for example
data/ai_mode_runs-2026-11.jsonl), and prints a summary.
"""
import asyncio
import hashlib
import json
import os
import pathlib
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

import httpx

from ai_mode_helpers import (answer_tables, clean_text, domain_of,
                             normalize_url, resolve_goto, source_urls)

API_URL = "https://app.scrapingbee.com/api/v1/google"
API_KEY = os.environ.get("SCRAPINGBEE_API_KEY", "").strip()
if not API_KEY:
    raise SystemExit("SCRAPINGBEE_API_KEY is empty, so set it "
                     "or check the repository secret")
CONFIG = json.loads(pathlib.Path("config.json").read_text(encoding="utf-8"))
DATA = pathlib.Path("data")
OUTPUT = DATA / f"ai_mode_runs-{datetime.now(timezone.utc):%Y-%m}.jsonl"
CACHE_FILE = DATA / "goto_cache.json"  # resolved links, reused across runs
CACHE_MAX = 20_000  # newest entries kept, about 5 MB
SPENT = []  # credits of every answered request, empty answers included


def mention_sentences(text, brand):
    """Return every sentence that names the brand, so you can read the tone."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return [s for s in sentences
            if re.search(rf"\b{re.escape(brand)}\b", s, re.IGNORECASE)]


async def ask_ai_mode(client, prompt, country, retries=3):
    params = {"search": prompt, "search_type": "ai_mode",
              "country_code": country, "device": "desktop",
              "light_request": "true",  # set explicitly, same mode every run
              # answer tables, 1-2 MB per answer; set "add_html": false to skip
              "add_html": "true" if CONFIG.get("add_html", True) else "false"}
    for attempt in range(retries + 1):
        try:
            resp = await client.get(API_URL, params=params, timeout=150)
        except httpx.TransportError:  # timeouts and dropped connections
            resp = None
        if resp is not None and resp.status_code == 200:
            cost = int(resp.headers.get("spb-cost", 0))
            SPENT.append(cost)
            return resp.json(), cost
        if resp is not None and resp.status_code in (400, 401, 403):
            raise RuntimeError(f"{prompt!r} [{country}] {resp.text[:150]}")
        if attempt < retries:
            await asyncio.sleep(2 ** attempt * 5)  # 429, 5xx, or timeout
    raise RuntimeError(f"{prompt!r} [{country}] no answer after retries")


async def collect_one(api, web, sem, prompt, country, run, cache):
    async with sem:
        data, cost = await ask_ai_mode(api, prompt, country)
    answer = data.get("ai_mode_answer") or {}
    text = clean_text(answer.get("response_text"))
    if not text:  # exclude empty answers from the brand rates
        raise RuntimeError(f"{prompt!r} [{country}] empty answer ({cost} credits)")
    urls = {normalize_url(await resolve_goto(web, u, cache))
            for u in source_urls(answer)}
    mentions = {b: found for b in CONFIG["brands"]
                if (found := mention_sentences(text, b))}
    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "prompt": prompt, "country": country, "run": run, "credits": cost,
        "answer_hash": hashlib.sha256(text.encode()).hexdigest()[:12],
        "brands": list(mentions),
        "mentions": mentions,  # brand -> sentences that name it
        "tables": answer_tables(data.get("html")),
        "domains": sorted({domain_of(u) for u in urls}),
        "urls": sorted(urls),
        "answer": text,
    }


def report(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["prompt"], row["country"])].append(row)
    for (prompt, country), runs in groups.items():
        n = len(runs)
        texts = len({r["answer_hash"] for r in runs})
        brands = Counter(b for r in runs for b in r["brands"])
        domains = Counter(d for r in runs for d in r["domains"])
        print(f"\n{prompt!r} [{country}] {n} runs, {texts} distinct texts")
        print("  brands :", ", ".join(
            f"{b} {k}/{n}" for b, k in brands.most_common()))
        print("  sources:", ", ".join(
            f"{d} {k}/{n}" for d, k in domains.most_common(5)))


async def main():
    DATA.mkdir(exist_ok=True)
    sem = asyncio.Semaphore(CONFIG["concurrency"])
    cache = json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}
    rows, failed = [], []
    headers = {"Authorization": f"Bearer {API_KEY}"}
    async with httpx.AsyncClient(headers=headers) as api, \
            httpx.AsyncClient() as web:
        jobs = [collect_one(api, web, sem, p, c, r, cache)
                for p in CONFIG["prompts"] for c in CONFIG["countries"]
                for r in range(CONFIG["runs"])]
        with open(OUTPUT, "a", encoding="utf-8") as f:
            for job in asyncio.as_completed(jobs):
                try:
                    row = await job
                except Exception as err:  # one bad answer never stops the others
                    failed.append(str(err))
                    print("failed:", err, flush=True)  # logged even on a timeout
                    continue
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()  # every paid answer is on disk immediately
                rows.append(row)
    newest = dict(list(cache.items())[-CACHE_MAX:])
    CACHE_FILE.write_text(json.dumps(newest), encoding="utf-8")
    print(f"{len(rows)} answers, {sum(SPENT)} credits, "
          f"{len(failed)} failed")
    report(rows)
    if failed:
        raise SystemExit(1)  # let the scheduler mark the run as failed


if __name__ == "__main__":
    asyncio.run(main())
