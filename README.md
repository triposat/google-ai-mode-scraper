# Google AI Mode scraper

Scrape Google AI Mode answers, citations, and real source URLs as JSON with the [ScrapingBee Google API](https://www.scrapingbee.com/scrapers/google-ai-mode-api/), then track which brands and pages AI Mode mentions across runs and countries.

This repository has 3 parts:

- **A first request** that returns one AI Mode answer as JSON (`first_request.py`).
- **A visibility tracker** that samples each prompt several times per country and records brand mentions and cited domains (`ai_mode_tracker.py`, `report.py`).
- **A GitHub Actions workflow** that runs the tracker on a daily schedule and commits a Markdown report to your repository, with no server to manage.

## Why a plain HTTP request doesn't work

A request to `google.com/search?q=...&udm=50` returns HTTP 200 with a JavaScript interstitial, not an answer. The answer appears only after a browser runs the page's JavaScript. The ScrapingBee Google API handles proxies and headless browsers for you and returns the AI Mode answer as structured JSON for the country and device you choose.

## Quickstart

You need Python 3.11 or later, Git, and a ScrapingBee API key. [Create an account](https://dashboard.scrapingbee.com/account/register) to get free API credits, no credit card required, and confirm your email address. Check Python with `python3 --version`, or `py --version` on Windows. The `python3` included with macOS is older, so install a current Python from python.org or Homebrew if it reports 3.10 or earlier. On Debian or Ubuntu, also install the `python3-venv` package with `sudo apt install python3-venv`.

```bash
git clone https://github.com/triposat/google-ai-mode-scraper.git
cd google-ai-mode-scraper
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "httpx==0.29.0" "selectolax==1.0.2"
export SCRAPINGBEE_API_KEY="YOUR_API_KEY"
python first_request.py
```

On Windows PowerShell, run these commands instead:

```powershell
git clone https://github.com/triposat/google-ai-mode-scraper.git
cd google-ai-mode-scraper
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install "httpx==0.29.0" "selectolax==1.0.2"
$env:SCRAPINGBEE_API_KEY="YOUR_API_KEY"
python first_request.py
```

If PowerShell's execution policy blocks the activation script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. The activation and the environment variable last only for the current terminal session, so in a new terminal, activate `.venv` and set the variable again.

If `first_request.py` raises `KeyError: 'SCRAPINGBEE_API_KEY'`, the environment variable isn't set in this terminal. An HTTP 401 error means the key is invalid or the account needs more credits. An HTTP 500 error means that request failed and wasn't charged, so run it again.

The request sends one prompt to the [Google API endpoint](https://www.scrapingbee.com/documentation/google-api/) with `search_type=ai_mode`:

```python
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
answer = response.json().get("ai_mode_answer") or {}
```

| Parameter | Notes |
|---|---|
| `search` | The prompt |
| `search_type` | `ai_mode` |
| `country_code` | ISO 3166-1 code, `us` by default |
| `device` | `desktop` (default) or `mobile` |
| `light_request` | `true` (the default, faster and uses fewer credits than `false`, though the docs note some content may be missing) or `false`. The [Google API docs](https://www.scrapingbee.com/documentation/google-api/) list the credit cost of both |
| `add_html` | `true` adds the full page, with the answer tables, in the `html` field |

Authentication is the `Authorization: Bearer` header. Every response includes an `spb-cost` header with the credits that the request used.

## What the API returns

Read `ai_mode_answer` for AI Mode results. Classic searches use other keys, such as `organic_results` and `ai_overviews`. [`output-sample.json`](output-sample.json) is a shortened real response.

| Field | What it holds |
|---|---|
| `ai_mode_answer.response_text` | The answer text, with `[Highlight start]` and `[Highlight end]` markers and sometimes inline source labels, which `clean_text()` removes |
| `ai_mode_answer.citations` | Passages from the answer, each with its source URLs |
| `ai_mode_answer.links` | Source cards with a `publisher` name, a `text` title, and a `url` |
| `ai_mode_answer.prompt` | The prompt that Google answered |
| `meta_data.url` | The Google search URL that returned the answer |

Read `links` and `citations` with `.get()`, because some answers lack one of these keys, and merge both. Each list can hold URLs that the other lacks.

## Resolve google.com/goto links

The API returns source links exactly as Google serves them, and most URLs in `links` are `https://www.google.com/goto?url=...` redirects. A `GET` request that doesn't follow redirects returns the destination in the `Location` header. A `HEAD` request returns HTTP 200 with no `Location` header, so it can't resolve them. [ScrapingBee's guide to Google's /goto redirect URLs](https://www.scrapingbee.com/blog/google-goto-redirect-urls/) covers the token format. Each lookup is a direct request to Google, so keep the lookups to the links you actually need, and stop when Google starts returning its `/sorry` page.

`ai_mode_helpers.resolve_goto()` resolves each unique link once, caches the result, and sends at most 5 concurrently, because each one is a request from your machine to Google. It resolves only google.com/goto links and returns any other URL unchanged. After the first `/sorry` page, it sends no more lookups in that run. A link that doesn't resolve is kept and labeled `unresolved`, so a timeout never appears as a `google.com` citation. Each unresolved link hides a real domain, so if `unresolved` appears in the report, the other domain counts may be slightly low.

## Track brand visibility

AI Mode can return a different answer to the same request, so one sample shows you one possible answer. In 5 identical requests for a headphones prompt, AI Mode returned 3 different answer texts, and no domain was cited in all 5. The tracker treats visibility as a rate, such as "mentioned in 3 of 5 runs" per prompt and country.

Edit [`config.json`](config.json) with your prompts, the brands to look for, the countries, and `runs`, the number of answers per prompt and country each time the tracker runs:

```json
{
  "prompts": ["best crm for a 10 person sales team"],
  "brands": ["HubSpot", "Pipedrive", "Zoho", "Salesforce"],
  "countries": ["us", "gb"],
  "runs": 3,
  "concurrency": 5,
  "add_html": true
}
```

If the tracker stops with a `JSONDecodeError`, `config.json` has a typo, often a comma after the last item in a list.

The tracker sends every prompt to every country in `countries`. To track prompts in another language, such as German, run a second copy of the repository folder with German prompts and `"countries": ["de"]`. For the daily workflow, push that copy to a second private repository.

Brands are matched without case in the answer text, so give common-word brands a longer name, such as "Close CRM" or "monday.com" instead. In one answer, the phrase "expected close date" would have matched the brand "Close" by itself.

The tracker records brands when it collects each answer, so a brand you add later counts as not mentioned in the earlier answers. Wait 7 days before you report a new brand's rate, and in `weekly_rates.py`, leave out the week you added or removed a brand.

Mix "best X" prompts with prompts that describe the problem in your customers' words, without naming a category, because the two kinds can surface different brands.

Then collect answers and build the report. The tracker prints failures as they happen and a summary after the last answer arrives, which took about 75 seconds for the 12 answers of the included `config.json`:

```bash
python ai_mode_tracker.py
python report.py
```

The tracker appends each answer as one line to a monthly JSON Lines file, such as `data/ai_mode_runs-2026-11.jsonl`, so you can show the exact answers that produced any rate. Each row holds the full answer, the resolved URLs, the brands found, every sentence that names each brand (`mentions`), and the credits used. Each answer is written as soon as it arrives, so one failed request never discards answers you already paid for. If Google returns no answer text, the tracker counts it as a failure and excludes it from the brand rates.

A mention isn't a recommendation. Across 2 tracker runs, Salesforce was named in all 12 CRM answers (5 distinct texts), and 11 of them advised against it for a 10-person team, for example "Avoid massive enterprise suites like Salesforce at this size." Read the `mentions` sentences before you report a rate. `read_mentions.py` prints them for one brand, with each answer's country and time.

Shopping and software answers can include a comparison table, sometimes with prices. The tracker requests `add_html=true` and stores each table in a `tables` field, separate from the answer text in `response_text`. Each response is then 1 to 2 MB, so set `"add_html": false` in `config.json` if your prompts don't produce tables.

A rate from 3 answers has a wide confidence interval (2 of 3 is 21% to 94% at 95% confidence). Run the tracker daily and read rates per week. Identical answers often repeat, so check the distinct-text count in the report before you trust a narrow interval. When there are far fewer distinct texts than answers, the real interval can be wider than the one shown.

`report.py` writes `data/REPORT.md` for the last 7 days, with a confidence interval for each rate. A brand that appears in no answer doesn't appear in the brand table. That's a result, not an error, and the domain table still shows which sites AI Mode cited, up to the 8 most cited for each prompt and country. Each data row lists all of its domains in the `domains` field. `google-shopping` means Google's own product cards, not a publisher. Domains are grouped by hostname, so uk.jbl.com and jbl.com count separately. A section of a real report looks like this:

```text
## best crm for a 10 person sales team [gb]

6 answers, 3 distinct texts.

| Brand | Mentioned in |
|---|---|
| HubSpot | 6/6 (100%, likely 61% to 100%) |
| Pipedrive | 6/6 (100%, likely 61% to 100%) |
| Zoho | 4/6 (67%, likely 30% to 90%) |
| Salesforce | 6/6 (100%, likely 61% to 100%) |

| Most cited domains | Cited in |
|---|---|
| reddit.com | 5/6 (83%, likely 44% to 97%) |
| aicrm.co.uk | 4/6 (67%, likely 30% to 90%) |
| interakt.shop | 4/6 (67%, likely 30% to 90%) |
```

`weekly_rates.py` gives mention rates per calendar week across all history, with one DuckDB query (`python -m pip install "duckdb==2.0.1"`). Weeks start on Monday in UTC. It shows no confidence intervals, a week in which a brand wasn't mentioned has no row for that brand, and the current week counts only the days so far.

## Run it daily on GitHub Actions

The workflow in [`.github/workflows/track-ai-mode.yml`](.github/workflows/track-ai-mode.yml) runs the tracker on a daily schedule, at 06:17 UTC, and commits `data/` back to your repository. GitHub renders `data/REPORT.md` as a table.

Run it in a private repository. A fork of a public repository is public, so your `config.json`, `data/`, and Actions logs would be visible to anyone.

1. Create an empty private repository on GitHub, without a README.
2. Copy this repository into it. If you already cloned it for the quickstart, run the last 2 commands in that folder.

   ```bash
   git clone https://github.com/triposat/google-ai-mode-scraper.git
   cd google-ai-mode-scraper
   git remote set-url origin https://github.com/YOUR_ACCOUNT/YOUR_PRIVATE_REPO.git
   git push -u origin main
   ```

3. In your repository, open **Settings** > **Secrets and variables** > **Actions** and add a repository secret named `SCRAPINGBEE_API_KEY`.
4. Edit `config.json` with your prompts and brands, then commit and push it. Later, edit it on GitHub, or run `git pull` before you edit it locally, because the workflow commits to the repository every day.
5. Open the **Actions** tab and run **Track Google AI Mode visibility** once with **Run workflow** to check the setup.

Runs in a private repository use your account's included GitHub Actions minutes. To read the data or run `weekly_rates.py` on your machine, run `git pull` first. Run the tracker on your machine only in a separate clone, because it writes the same files in `data/` that the workflow commits.

The workflow stops after 30 minutes (`timeout-minutes`). With `concurrency` set to 5, the tracker collected 12 answers in about 75 seconds, so at that pace, a 30-minute run fits about 290 answers. That's fewer than the 300 answers a day of the 50-prompt setup in the cost table below, so for that setup or a larger one, raise `concurrency` toward your plan's limit, or raise `timeout-minutes`. A run that hits the timeout is cancelled before the commit step, so that day's answers are lost.

When any request fails, the tracker exits with an error, so the run shows as failed in the **Actions** tab. The report and commit steps still run, so the answers that did arrive are kept. A 401 error means the API key needs checking or the account needs more credits. GitHub emails a failed scheduled run to whoever last changed the `cron` line in the workflow file.

The tracker starts a new data file each month because GitHub rejects files over 100 MB. Each answer adds about 6 KB, so the 50-prompt setup in the cost table below writes about 55 MB a month. Above about 16K answers a month, one month's file passes 100 MB, so store `data/` outside git, for example in a database or object storage. Move old months out of the repository when you no longer need them in the report. The link cache, `data/goto_cache.json`, keeps the newest 20K links, about 5 MB.

To pick up fixes from this repository later, run these commands in your copy, and keep your own `config.json` if it conflicts:

```bash
git remote add upstream https://github.com/triposat/google-ai-mode-scraper.git
git pull upstream main
git push
```

## Plan the cost

Your credit use scales linearly with the answers you collect. Answers per run = prompts × countries × runs. Every response includes an `spb-cost` header, and the tracker logs it in the `credits` field of each row.

| Tracking setup | Answers per 30-day month |
|---|---|
| 10 prompts, 2 countries, 3 runs per day | 1.8K |
| 50 prompts, 2 countries, 3 runs per day | 9K |
| 200 prompts, 3 countries, 3 runs per day | 54K |

Multiply the answers by the `spb-cost` value from your test run, and match the monthly total to a plan on the [ScrapingBee pricing page](https://www.scrapingbee.com/pricing/). Keep `concurrency` below your plan's concurrent-request limit, which the pricing page lists and the `/usage` endpoint returns as `max_concurrency`.

## Compare AI Mode with Google's organic results and ChatGPT

Set `PROMPT` in `compare_engines.py` and run `python compare_engines.py`. It sends the prompt to AI Mode, a classic Google search, and ChatGPT through the [ScrapingBee ChatGPT API](https://www.scrapingbee.com/documentation/chatgpt/), and prints AI Mode's cited domains, plus which of them also appear in the organic top 10 and in ChatGPT's citations.

## Files

| File | Purpose |
|---|---|
| `first_request.py` | One AI Mode request, printed |
| `ai_mode_helpers.py` | Text cleaning, source merging, URL normalization, `/goto` resolution |
| `ai_mode_tracker.py` | Repeated sampling per prompt and country, written to monthly files in `data/` |
| `report.py` | 7-day Markdown report in `data/REPORT.md`, with confidence intervals |
| `weekly_rates.py` | Weekly mention rates per prompt, country, and brand with DuckDB |
| `read_mentions.py` | Every sentence that names one brand, from all monthly files |
| `compare_engines.py` | AI Mode vs classic results vs ChatGPT for one prompt |
| `config.json` | Prompts, brands, countries, runs, concurrency |
| `pyproject.toml` | Python version and dependencies |
| `output-sample.json` | A shortened real AI Mode response |

## FAQ

### Is there a Google AI Mode API?

Google doesn't document a public API that returns AI Mode answers. With grounding, the Gemini API can base its responses on Google Search results, but those responses aren't the answers AI Mode shows. The ScrapingBee Google API with `search_type=ai_mode` returns the AI Mode answer and its citations as JSON.

### How do I track local answers?

Include the location in the prompt, as in "best pizza in Austin, TX" for Austin results. `country_code` sets the country of the request, and the prompt sets the answer's language, so write the prompt in your customers' language. A German prompt with `country_code=de` got a German answer, and English prompts got English answers.

### Is it legal to scrape data from Google?

The rules depend on your country, how you use the data, and the terms that apply to you. Collect logged-out, public answers, and avoid personal data. The [ScrapingBee terms and conditions](https://www.scrapingbee.com/terms-and-conditions/) apply to your use of the API.

## License

MIT
