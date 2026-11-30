import os

import httpx

response = httpx.get(
    "https://app.scrapingbee.com/api/v1/google",
    params={
        "search": "how to fix a leaking kitchen faucet",
        "search_type": "ai_mode",
        "country_code": "us",
        "device": "desktop",
        "light_request": "true",
    },
    headers={"Authorization": f"Bearer {os.environ['SCRAPINGBEE_API_KEY']}"},
    timeout=150,
)
response.raise_for_status()

answer = response.json().get("ai_mode_answer") or {}
if not answer.get("response_text"):
    raise SystemExit("AI Mode returned no answer, so run it again")
print("credits:", response.headers["spb-cost"])
print(answer["response_text"][:300], "...\n")
for link in answer.get("links", [])[:3]:
    print(f"{link['publisher']:18} {link['url'][:60]}...")
print("citations:", len(answer.get("citations", [])))
