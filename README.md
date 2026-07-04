# DealX Scrapers

> Parallel stealth scrapers that sync live Amazon & Flipkart prices into the DealX database — with anti-bot evasion and a unified cross-platform trust score.

---

## What it does

- **`update_prices.py`** — Scrapes Amazon.in for 45+ product categories (mobiles, laptops, audio, appliances), filters out sponsored listings and accessories, and upserts live prices + ratings into Supabase
- **`FLIPKAR_PRICE.py`** — Scrapes Flipkart for every product already in the database, matches variants by model number and specs (GB/RAM), and updates Flipkart-specific pricing
- **DealX Score** — Both scrapers merge Amazon + Flipkart ratings into a single weighted community score (`dealxScore`) stored in Supabase

---

## How the anti-bot system works

Both scrapers run 3 parallel headless browser lanes simultaneously, each with:

- Random viewport sizes (1280–1920px) per lane
- Sequential jitter delays (1.5–6s) to desync lane starts
- `webdriver` flag hidden via `page.add_init_script`
- Realistic Chrome user-agent headers
- Random cooldown (2–8s) between requests per lane
- 60s page load timeout for slow/throttled connections

---

## Tech stack

| Tool | Purpose |
|---|---|
| Playwright (async) | Headless browser automation |
| Supabase | PostgreSQL database for product data |
| asyncio + Semaphore | 3-lane parallel scraping with concurrency control |
| python-dotenv | Secure environment variable management |

---

## Getting started

### Prerequisites
- Python 3.10+
- Playwright browsers installed

### Installation

```bash
git clone https://github.com/pratham231207/dealx-scrapers.git
cd dealx-scrapers

pip install -r requirements.txt
playwright install chromium

cp .env.example .env
# Fill in your actual keys in .env
```

### Environment variables

```
SUPABASE_URL        — Your Supabase project URL
SUPABASE_KEY        — Your Supabase anon key
AMAZON_TAG          — Amazon Associates tag (for affiliate links)
FLIPKART_AFFID      — Flipkart affiliate ID (for affiliate links)
```

### Run

```bash
# Sync Amazon prices
python update_prices.py

# Sync Flipkart prices
python FLIPKAR_PRICE.py
```

---

## Supabase schema (products table)

| Column | Type | Description |
|---|---|---|
| `name` | text | Product name (unique key) |
| `amazonPrice` | int | Live Amazon price (₹) |
| `flipkartPrice` | int | Live Flipkart price (₹) |
| `amazonLink` | text | Affiliate link |
| `flipkartLink` | text | Affiliate link |
| `trustScore` | float | Amazon rating |
| `flipkartTrustScore` | float | Flipkart rating |
| `dealxScore` | float | Weighted cross-platform score |
| `totalCommunityReviews` | int | Amazon + Flipkart review count combined |
| `lastUpdated` | text | Last sync timestamp |

---

## Part of the DealX ecosystem

These scrapers power the backend data pipeline for the DealX affiliate platform. The frontend reads directly from the same Supabase table.

---

## Built by

Pratham — [GitHub](https://github.com/pratham231207)
