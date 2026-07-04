import asyncio
import random
import re
from playwright.async_api import async_playwright
from supabase import create_client, Client
from datetime import datetime

# --- CONFIG ---
import os
from dotenv import load_dotenv
load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# 🔥 ADD YOUR AMAZON ASSOCIATE TAG HERE
AMAZON_TAG = os.getenv("AMAZON_TAG")

KEYWORDS = [
    "iPhone 15", "iPhone 15 Pro", "iPhone 14", "Samsung S24", "Samsung S23", 
    "OnePlus 12", "OnePlus Nord CE4", "Google Pixel 8", "Nothing Phone 2", 
    "Macbook M3", "Macbook Air M2", "Gaming Laptop", "ASUS ROG", "Dell XPS",
    "Sony WH-1000XM5", "Sony WF-1000XM5", "Bose QuietComfort", "Apple AirPods Pro",
    "Mechanical Keyboard", "Gaming Mouse", "Ultrawide Monitor", "Graphics Card",
    "Smart Watch", "Apple Watch Series 9", "Samsung Galaxy Watch 6",
    "iPad Air", "iPad Pro M2", "Samsung Galaxy Tab", "Kindle Paperwhite",
    "PS5 Console", "Nintendo Switch", "Xbox Series X", "Gaming Headset",
    "Dyson Vacuum", "Air Fryer", "Coffee Machine", "Smart Bulb", "Echo Dot",
    "Canon Camera", "Sony Alpha", "DJI Drone", "GoPro Hero 12",
    "Power Bank", "Fast Charger", "Hard Drive", "SSD", "Bluetooth Speaker"
]

# --- TURBO CONFIG ---
MAX_CONCURRENT_PAGES = 3 
semaphore = asyncio.Semaphore(MAX_CONCURRENT_PAGES)

def clean_product_name(raw_name):
    delimiters = [r'\(', r'\|', r'\-', r'\[', r',']
    pattern = '|'.join(delimiters)
    clean_name = re.split(pattern, raw_name)[0]
    return clean_name.strip()

async def scrape_query(context, query):
    """Parallel worker to scrape a single keyword."""
    async with semaphore:
        # 🟢 IMPROVISATION: Sequential Jitter
        # Prevents the simultaneous burst that flags Amazon's bot detection
        await asyncio.sleep(random.uniform(1.5, 4.5))
        
        page = await context.new_page()
        
        q_low = query.lower()
        if any(x in q_low for x in ["iphone", "samsung", "oneplus", "pixel", "phone","ipad","mobile"]):
            category_tag = "Mobiles"
        elif any(x in q_low for x in ["macbook", "laptop", "keyboard", "mouse", "monitor", "ssd", "graphics card", "asus", "dell", "rog", "xps"]):
            category_tag = "Laptops"
        elif any(x in q_low for x in ["sony", "bose", "airpods", "headset", "speaker", "headphones", "audio"]):
            category_tag = "Audio"
        elif any(x in q_low for x in ["dyson", "fryer", "coffee", "bulb", "echo", "ps5", "xbox", "switch", "kindle", "camera"]):
            category_tag = "Appliances"
        else:
            category_tag = "Electronics"

        print(f"\n🔎 Lane Active: Searching {query} | Category: {category_tag}")
        
        try:
            # 🟢 IMPROVISATION: Use domcontentloaded and 60s timeout to survive slow connections
            await page.goto(f"https://www.amazon.in/s?k={query.replace(' ', '+')}", wait_until="domcontentloaded", timeout=60000)
            
            # 🟢 IMPROVISATION: Increased selector timeout to 20s
            await page.wait_for_selector('div[data-component-type="s-search-result"]', timeout=20000)
            products = await page.locator('div[data-component-type="s-search-result"]').all()
            print(f"📦 Found {len(products)} products for '{query}'.")

            for product in products[:20]:
                try:
                    # --- 1. FILTER: SKIP SPONSORED ADS ---
                    is_sponsored = await product.locator('span:has-text("Sponsored")').count() > 0
                    if is_sponsored:
                        continue 

                    asin = await product.get_attribute('data-asin')
                    if not asin: continue 

                    name = ""
                    name_locator = product.locator('h2 span').first
                    if await name_locator.count() > 0:
                        name = (await name_locator.inner_text()).strip()

                    if len(name) < 15:
                        img_el = product.locator('img.s-image').first
                        if await img_el.count() > 0:
                            alt_text = await img_el.get_attribute('alt')
                            if alt_text and len(alt_text) > len(name):
                                name = alt_text.strip()

                    # --- 2. FILTER: SKIP IF NAME IS "SPONSORED AD" ---
                    if not name or "sponsored ad" in name.lower():
                        continue

                    # --- 3. FILTER: THE "ANTI-CASE" GUARD ---
                    junk_keywords = ["case", "cover", "glass", "screen protector", "tempered", "silicone"]
                    if category_tag == "Mobiles" and any(x in name.lower() for x in junk_keywords):
                        print(f"   ⏭️ Skipping Accessory: {name[:30]}...")
                        continue

                    display_name = clean_product_name(name)
                    brand_name = name.split()[0] if name else "Unknown"

                    price_val = 0
                    box_text = await product.inner_text()
                    price_match = re.search(r'₹([\d,]+)', box_text)
                    if price_match:
                        price_val = int(price_match.group(1).replace(',', ''))

                    img_locator = product.locator('img.s-image').first
                    img_url = await img_locator.get_attribute('src') if await img_locator.count() > 0 else ""
                    
                    amazon_url = f"https://www.amazon.in/dp/{asin}?tag={AMAZON_TAG}" 

                    trust_score = 0.0
                    review_count = 0

                    # Give the DOM a tiny fraction of a second to settle
                    await asyncio.sleep(0.1) 

                    try:
                        star_selectors = ['[aria-label*="out of 5 stars"]', 'i.a-icon-star-small span.a-icon-alt', 'i.a-icon-star span']
                        for selector in star_selectors:
                            rating_locator = product.locator(selector).first
                            if await rating_locator.count() > 0:
                                raw_rating = await rating_locator.get_attribute('aria-label') or await rating_locator.text_content()
                                if raw_rating:
                                    match = re.search(r'(\d+\.\d+|\d+)', str(raw_rating))
                                    if match:
                                        trust_score = float(match.group(1))
                                        break

                        count_selectors = ['span.s-underline-text', 'span.a-size-base.s-underline-text', 'a.a-link-normal .a-size-base']
                        for selector in count_selectors:
                            count_locator = product.locator(selector).first
                            if await count_locator.count() > 0:
                                raw_count = await count_locator.inner_text()
                                count_clean = re.sub(r'[^\d]', '', raw_count)
                                if count_clean:
                                    review_count = int(count_clean)
                                    break
                                    
                    except Exception as e:
                        print(f"  ⚠️ Review Data Skip: {e}")

                    if name and price_val > 0:
                        # --- 4. CALCULATE DEALX GLOBAL SCORE ---
                        total_score = trust_score
                        total_reviews = review_count

                        try:
                            # Fetch existing Flipkart data to merge scores
                            existing = supabase.table("products").select("flipkartTrustScore, flipkartReviewCount").eq("name", display_name).execute()
                            
                            if existing.data:
                                fk_s = existing.data[0].get('flipkartTrustScore') or 0.0
                                fk_c = existing.data[0].get('flipkartReviewCount') or 0
                                
                                if fk_c > 0 and review_count > 0:
                                    total_score = ((trust_score * review_count) + (fk_s * fk_c)) / (review_count + fk_c)
                                    total_reviews = review_count + fk_c
                                elif fk_c > 0 and review_count == 0:
                                    total_score = fk_s
                                    total_reviews = fk_c
                        except Exception as db_err:
                            print(f"  ⚠️ Could not fetch FK data for DealX score: {db_err}")

                        data = {
                            "name": display_name, 
                            "brand": brand_name,
                            "amazonPrice": price_val,
                            "amazonLink": amazon_url, 
                            "category": category_tag, 
                            "image": img_url,
                            "previousPrice": price_val,
                            "lastUpdated": datetime.now().strftime("%I:%M %p"),
                            "asin": asin,
                            "trustScore": trust_score,
                            "reviewCount": review_count,
                            "hasHighNegatives": trust_score < 3.5 if review_count > 50 else False,
                            "dealxScore": round(total_score, 1),             
                            "totalCommunityReviews": total_reviews           
                        }
                        
                        try:
                            res = supabase.table("products").upsert(data, on_conflict="name").execute()
                            if res.data:
                                print(f"  ✅ SYNC: {display_name[:20]}... | DealX Score: {round(total_score,1)} ({total_reviews} total revs)") 
                        except Exception as db_err:
                            print(f"  ❌ DB ERROR: {db_err}")

                except Exception:
                    continue

        except Exception as e:
            print(f" ❌ Search Error for '{query}': {e}")
        finally:
            await page.close()
            # Random delay to appear human before this lane picks up the next task
            await asyncio.sleep(random.uniform(2, 5)) 

async def main():
    async with async_playwright() as p:
        print(f"🚀 DEALX ENGINE: Syncing with Parallel Headless Mode (3 Lanes Active)...") 
        
        # HEADLESS IS NOW TRUE
        browser = await p.chromium.launch(headless=True) 
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )

        # Create tasks for all keywords
        tasks = [scrape_query(context, query) for query in KEYWORDS]
        
        # Gather executes them concurrently, managed by the Semaphore
        await asyncio.gather(*tasks)

        await browser.close()
        print("\n✨ MASTER TURBO SYNC COMPLETE!")

if __name__ == "__main__":
    asyncio.run(main())