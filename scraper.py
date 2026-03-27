from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
import time
import random
import logging
from datetime import datetime
from pymongo import MongoClient
import os
from dotenv import load_dotenv

load_dotenv()



os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(f"logs/run_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.log"),
        logging.StreamHandler()
    ]
)


client = MongoClient(os.getenv("MONGO_URI"))
db = client[os.getenv("MONGO_DB_NAME")]
col = db[os.getenv("MONGO_COLLECTION_PROFILES")] #Profiles DB
exp_col = db[os.getenv("MONGO_COLLECTION_EXPERIENCE")] #Extracted experience DB


stats = {
    "total_profiles": 0,
    "success": 0,
    "failed": 0,
    "skyvern": 0,
    "partial": 0,      # detects multi-role
    "total_experiences": 0,
    "start_time": time.time()
}


def scroll_page(page):
    prev_height = 0
    while True:
        curr_height = page.evaluate("document.body.scrollHeight")
        if curr_height == prev_height:
            break
        prev_height = curr_height
        scroll_to = curr_height + random.randint(-100, 100)
        page.evaluate(f"window.scrollTo(0, {scroll_to})")
        page.wait_for_timeout(random.randint(2000, 4000))

def expand_all_show_more(page):
    try:
        buttons = page.locator("button:has-text('Show more')")
        for i in range(buttons.count()):
            try:
                btn = buttons.nth(i)
                if btn.is_visible():
                    btn.click()
                    page.wait_for_timeout(random.randint(500, 1200))
            except:
                continue
    except Exception as e:
        logging.error(f"Show more expansion error: {e}")


def extract_experience(page):
    try:
        section = page.locator("section").filter(
            has=page.get_by_role("heading", name="Experience")
        )
        for _ in range(3):
            if section.count() > 0:
                break
            page.wait_for_timeout(2000)
        if section.count() == 0:
            logging.info("No experience section (valid).")
            return []
        items = section.locator("div[componentkey*='entity-collection-item']")
        data = []
        for i in range(items.count()):
            item = items.nth(i)
            try:
                raw_text = item.inner_text().replace("\n", " ")
                sub_roles = item.locator("li")
                if sub_roles.count() > 0:
                    company = None
                    try:
                        company = item.locator("span[aria-hidden='true']").nth(1).inner_text()
                    except:
                        pass
                    for j in range(sub_roles.count()):
                        sub = sub_roles.nth(j)
                        spans = sub.locator("span[aria-hidden='true']")
                        role = spans.nth(0).inner_text() if spans.count() > 0 else None
                        duration = spans.nth(2).inner_text() if spans.count() > 2 else None
                        data.append({
                            "role": role,
                            "company": company,
                            "duration": duration,
                            "type": "multi_role",
                            "raw_text": raw_text
                        })
                else:
                    p_tags = item.locator("p")
                    role = p_tags.nth(0).inner_text().strip() if p_tags.count() > 0 else None
                    company_line = p_tags.nth(1).inner_text().strip() if p_tags.count() > 1 else None
                    duration_line = p_tags.nth(2).inner_text().strip() if p_tags.count() > 2 else None
                    company = company_line.split("·")[0].strip() if company_line else None
                    data.append({
                        "role": role,
                        "company": company,
                        "duration": duration_line,
                        "type": "single_role",
                        "raw_text": raw_text
                    })
            except Exception as e:
                logging.error(f"Skipped entry: {e}")
                continue
        return data
    except Exception as e:
        logging.error(f"Extraction error: {e}")
        return None


def process_profile(page, profile_url):
    try:
        page.goto(profile_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        if "authwall" in page.url or "login" in page.url:
            logging.warning("Authwall detected.")
            return None
        scroll_page(page)
        expand_all_show_more(page)
        return extract_experience(page)
    except Exception as e:
        logging.error(f"Browser error: {e}")
        return None


with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context(
        storage_state="linkedin_session.json",
        viewport={'width': 1920, 'height': 1080}
    )
    page = context.new_page()
    Stealth().apply_stealth_sync(page)
    
    while True:
        user = col.find_one({
            "$or": [
                {"experience_scraped": {"$exists": False}},
                {"experience_scraped": "requires_skyvern", "retry_count": {"$lt": 2}},
                {"next_scrape_at": {"$lte": time.time()}}
            ]
        })
        if not user:
            logging.info("No more profiles.")
            break
        
        profile_url = user.get("profile_url")
        if not profile_url:
            continue
        
        col.update_one({"_id": user["_id"]}, {"$set": {"experience_scraped": "processing"}})
        stats["total_profiles"] += 1
        experience = None
        

        for attempt in range(3):
            logging.info(f"Attempt {attempt+1} for {profile_url}")
            experience = process_profile(page, profile_url)
    
            if experience is not None:
                break
            wait = random.randint(5, 10)
            logging.info(f"Retrying after {wait}s...")
            time.sleep(wait) 
        

        if experience is not None:
            if len(experience) == 0:
                logging.info("No experience (valid).")
                col.update_one({"_id": user["_id"]}, {
                    "$set": {
                        "experience_scraped": "no_experience",
                        "last_scraped_at": time.time(),
                        "next_scrape_at": time.time() + (60*60*24*90)
                    }
                })
                stats["success"] += 1
            else:
                if not exp_col.find_one({"profile_url": profile_url}):
                    exp_col.insert_one({
                        "profile_url": profile_url,
                        "experience": experience,
                        "scraped_at": time.time()
                    })
                if len(experience) < 2:
                    stats["partial"] += 1
                    col.update_one({"_id": user["_id"]}, {
                        "$set": {"experience_scraped": "partial"}
                    })
                else:
                    stats["success"] += 1
                    col.update_one({"_id": user["_id"]}, {
                        "$set": {
                            "experience_scraped": True,
                            "last_scraped_at": time.time(),
                            "next_scrape_at": time.time() + (60*60*24*60)
                        }
                    })
                stats["total_experiences"] += len(experience)
        else:
            stats["failed"] += 1
            retry_count = user.get("retry_count", 0)
            if retry_count >= 2:
                col.update_one({"_id": user["_id"]}, {
                    "$set": {"experience_scraped": "failed_permanently"}
                })
            else:
                stats["skyvern"] += 1
                col.update_one({"_id": user["_id"]}, {
                    "$set": {
                        "experience_scraped": "requires_skyvern",
                        "retry_count": retry_count + 1
                    }
                })
        
        time.sleep(random.uniform(15, 30))
    
    browser.close()

#log
duration = time.time() - stats["start_time"]
logging.info("===== RUN SUMMARY =====")
logging.info(f"Total Profiles: {stats['total_profiles']}")
logging.info(f"Success: {stats['success']}")
logging.info(f"Partial: {stats['partial']}")
logging.info(f"Failed: {stats['failed']}")
logging.info(f"Skyvern Tagged: {stats['skyvern']}")
logging.info(f"Experiences Extracted: {stats['total_experiences']}")
logging.info(f"Duration: {round(duration/60, 2)} minutes")