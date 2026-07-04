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

# 🔥 ADD YOUR FLIPKART AFFILIATE ID HERE
FLIPKART_AFFID = "your_fk_affid_here" 

# --- TURBO CONFIG ---
MAX_CONCURRENT_PAGES = 3 
semaphore = asyncio.Semaphore(MAX_CONCURRENT_PAGES)

def verify_model(target_name, found_title):
    """Ensures the product found on Flipkart actually matches the target product."""
    target_name = target_name.lower().strip()
    found_title = found_title.lower().strip()
    
    found_title = found_title.replace("add to compare", "").replace("bestseller", "").strip()

    brand = target_name.split()[0]
    if not found_title.startswith(brand):
        return False

    numbers = re.findall(r'\d+', target_name)
    if not numbers: return False
    
    model_num = numbers[0]
    if model_num not in found_title:
        return False

    specs = re.findall(r'(\d+)\s*(gb|tb|ram|storage)', target_name)
    for val, unit in specs:
        if val not in found_title:
            return False 

    return True

async def scrape_flipkart_product(context, item):
    """Parallel worker to scrape a single product from Flipkart with anti-bot stealth."""
    async with semaphore:
        # 🟢 IMPROVISATION: Heavy Jitter to desync lane starts
        await asyncio.sleep(random.uniform(2.0, 6.0))
        
        page = await context.new_page()
        
        # 🟢 IMPROVISATION: Random Viewport sizes for each lane
        await page.set_viewport_size({"width": random.randint(1280, 1920), "height": random.randint(720, 1080)})
        
        # Hide Webdriver flag
        await page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        original_name = item['name']
        clean_name = re.sub(r'[″″"():]', '', original_name)
        clean_name = re.sub(r'(?i)(2024|2025|with|original|genuine|latest|compatible|jgd|artistque|products)', '', clean_name)
        words = clean_name.split()
        
        if not words:
            await page.close()
            return
            
        search_query = " ".join(words[:3]).strip()
        print(f"🔎 Lane Active: Syncing {search_query}...")

        try:
            search_url = f"https://www.flipkart.com/search?q={original_name.replace(' ', '%20')}"
            
            # 🟢 IMPROVISATION: Extended timeout to 60s for stability
            await page.goto(search_url, wait_until="domcontentloaded", timeout=60000)

            await page.mouse.wheel(0, 600)
            await asyncio.sleep(4) 

            found_title = ""
            matched_product_element = None
            
            product_containers = page.locator('div[data-id], div._1AtVbE, div._4ddWXP')
            
            count = await product_containers.count()
            for i in range(min(count, 15)):
                container = product_containers.nth(i)
                title_el = container.locator('a[class*="title"], div[class*="name"], a[href*="/p/"]').first
                if await title_el.count() == 0: continue
                
                text = (await title_el.inner_text()).strip()
                if len(text) < 15: continue
                    
                if verify_model(original_name, text):
                    found_title = text
                    matched_product_element = container 
                    break

            if not found_title or not matched_product_element:
                print(f"   ⏭️ Skip: Product or Variant (GB/RAM) not found on Flipkart ({search_query})")
            else:
                price_locator = matched_product_element.locator('div:text-matches("₹[0-9,]+", "i")').first
                fk_trust_score = 0.0
                fk_review_count = 0

                if await price_locator.count() > 0:
                    raw_price = await price_locator.inner_text()
                    price_match = re.search(r'₹([\d,]+)', raw_price)
                    
                    if price_match:
                        price_val = int(price_match.group(1).replace(',', ''))

                        try:
                            rating_selectors = ['div[class*="_3LWZlK"]', 'span[id*="productRating"]', 'div.gUqY6-']
                            for sel in rating_selectors:
                                rating_el = matched_product_element.locator(sel).first 
                                if await rating_el.count() > 0:
                                    r_text = await rating_el.text_content()
                                    r_match = re.search(r'(\d+\.\d+|\d+)', r_text)
                                    if r_match:
                                        fk_trust_score = float(r_match.group(1))
                                        break

                            count_selectors = ['span._2_R_oP', 'span._13v9tW', 'span:has-text("Ratings")']
                            for sel in count_selectors:
                                count_el = matched_product_element.locator(sel).first 
                                if await count_el.count() > 0:
                                    c_text = await count_el.text_content()
                                    c_match = re.search(r'([\d,]+)\s*(?:Ratings|ratings)', c_text)
                                    if c_match:
                                        fk_review_count = int(c_match.group(1).replace(',', ''))
                                        break
                        except Exception as trust_err:
                            print(f"      ⚠️ Flipkart Trust Data Skip: {trust_err}")

                        href_el = matched_product_element.locator('a[href*="/p/"]').first
                        href = await href_el.get_attribute('href')
                        fk_url = f"https://www.flipkart.com{href.split('?')[0]}?affid={FLIPKART_AFFID}" if href else ""

                        total_score = fk_trust_score
                        total_reviews = fk_review_count

                        try:
                            existing = supabase.table("products").select("trustScore, reviewCount").eq("name", original_name).execute()
                            
                            if existing.data:
                                amz_s = existing.data[0].get('trustScore') or 0.0
                                amz_c = existing.data[0].get('reviewCount') or 0
                                
                                if amz_c > 0 and fk_review_count > 0:
                                    total_score = ((amz_s * amz_c) + (fk_trust_score * fk_review_count)) / (amz_c + fk_review_count)
                                    total_reviews = amz_c + fk_review_count
                                elif amz_c > 0 and fk_review_count == 0:
                                    total_score = amz_s
                                    total_reviews = amz_c
                        except Exception as db_err:
                            print(f"  ⚠️ Could not fetch AMZ data for DealX score: {db_err}")

                        # Sync with Supabase
                        supabase.table("products").update({
                            "flipkartPrice": price_val,
                            "flipkartLink": fk_url,
                            "flipkartTrustScore": fk_trust_score,
                            "flipkartReviewCount": fk_review_count,
                            "dealxScore": round(total_score, 1),
                            "totalCommunityReviews": total_reviews,
                            "lastUpdated": datetime.now().strftime("%I:%M %p")
                        }).eq("name", original_name).execute()
                        
                        print(f"   ✅ MATCHED: {search_query} | ₹{price_val} | Global DealX Score Updated: {round(total_score, 1)} ({total_reviews} total revs)")
                else:
                    print(f"   ⏭️ Skip: No price found for match ({search_query})")

        except Exception as e:
            print(f"   ❌ Search Error for '{search_query}': High Latency/Bot-Check.")
        finally:
            await page.close()
            # Lane cooldown to maintain "Human" profile
            await asyncio.sleep(random.uniform(4, 8))

async def main():
    async with async_playwright() as p:
        print("🚀 DEALX ENGINE: Flipkart Deep-Sync Parallel Headless Mode (3 Lanes + Stealth)...")
        
        # 🟢 IMPROVISATION: Headless Mode Activated 
        browser = await p.chromium.launch(headless=True)
        
        # 🟢 IMPROVISATION: Added Stealth Headers
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            extra_http_headers={"Accept-Language": "en-IN,en-GB;q=0.9,en;q=0.8"}
        )

        response = supabase.table("products").select("name").execute()
        db_products = response.data

        # 🟢 IMPROVISATION: Gather and execute concurrently via Semaphore
        tasks = [scrape_flipkart_product(context, item) for item in db_products]
        await asyncio.gather(*tasks)

        await browser.close()
        print("\n✨ ALL PRODUCT SYNC TASKS COMPLETED!")

if __name__ == "__main__":
    asyncio.run(main())