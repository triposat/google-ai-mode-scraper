"""Compare the domains that AI Mode, Google results and ChatGPT cite."""
import asyncio
import os

import httpx

from ai_mode_helpers import domain_of, normalize_url, resolve_goto, source_urls

BASE = "https://app.scrapingbee.com/api/v1"
PROMPT = "best crm for a 10 person sales team"
GOOGLE = {"search": PROMPT, "country_code": "us", "device": "desktop",
          "light_request": "true"}


async def main():
    headers = {"Authorization": f"Bearer {os.environ['SCRAPINGBEE_API_KEY']}"}
    async with httpx.AsyncClient(headers=headers, timeout=150) as api, \
            httpx.AsyncClient() as web:
        ai_mode, classic, chatgpt = await asyncio.gather(
            api.get(f"{BASE}/google",
                    params={**GOOGLE, "search_type": "ai_mode"}),
            api.get(f"{BASE}/google", params=GOOGLE),
            api.get(f"{BASE}/chatgpt",
                    params={"prompt": PROMPT, "search": "true",
                            "country_code": "us"}),
        )
        for resp in (ai_mode, classic, chatgpt):
            resp.raise_for_status()  # a 401 or 500 is not "no overlap"
        answer = ai_mode.json().get("ai_mode_answer") or {}
        if not answer.get("response_text"):
            raise SystemExit("AI Mode returned no answer, so run it again")
        cache = {}
        ai_domains = {
            domain_of(normalize_url(await resolve_goto(web, u, cache)))
            for u in source_urls(answer)
        }

    organic = {domain_of(r["url"])
               for r in classic.json()["organic_results"][:10]}
    gpt = chatgpt.json()
    gpt_domains = {domain_of(normalize_url(c["url"]))
                   for c in gpt.get("citations", [])}
    if not gpt_domains:
        print("ChatGPT cited no sources in this run, so its overlap is empty")

    print("AI Mode cites    :", sorted(ai_domains))
    print("also in top 10   :", sorted(ai_domains & organic))
    print("also cited by GPT:", sorted(ai_domains & gpt_domains))


asyncio.run(main())
