from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
import time
import random
import logging

# ---------------- CONFIG ----------------
TEST_PROFILE = "https://www.linkedin.com/in/abhinandan-b-s"

# ---------------- LOGGING ----------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger()

# ---------------- HELPERS ----------------
def scroll_page(page):
    for _ in range(6):
        page.mouse.wheel(0, random.randint(2000, 4000))
        time.sleep(random.uniform(1, 2))

def expand_all_show_more(page):
    try:
        buttons = page.locator("button:has-text('Show more')")
        for i in range(buttons.count()):
            btn = buttons.nth(i)
            if btn.is_visible():
                btn.click()
                time.sleep(random.uniform(0.5, 1.2))
    except:
        pass

# ---------------- SAFE NAVIGATION ----------------
def safe_goto(page, url):
    for i in range(3):
        try:
            logger.info(f"Navigation attempt {i+1}")
            page.goto(url, wait_until="load", timeout=120000)

            # ❗ detect login/authwall
            if "login" in page.url or "authwall" in page.url:
                logger.error("Session expired or blocked. Re-login needed.")
                return False

            return True

        except Exception as e:
            logger.warning(f"Retry {i+1} failed: {e}")
            time.sleep(5)

    return False

# ---------------- CORE EXTRACTION ----------------
def extract_experience(page):
    try:
        section = page.locator("section").filter(
            has=page.get_by_role("heading", name="Experience")
        )

        if section.count() == 0:
            logger.info("No experience section")
            return []

        items = section.locator(":scope > div > ul > li")
        data = []

        for i in range(items.count()):
            item = items.nth(i)

            try:
                raw_text = item.inner_text().replace("\n", " ")

                sub_roles = item.locator("ul > li")

                # ---------------- MULTI ROLE ----------------
                if sub_roles.count() > 0:
                    try:
                        company = item.locator("p").first.inner_text().strip()
                    except:
                        company = None

                    for j in range(sub_roles.count()):
                        sub = sub_roles.nth(j)

                        p_tags = sub.locator("p")
                        texts = [
                            p_tags.nth(k).inner_text().strip()
                            for k in range(p_tags.count())
                        ]

                        role = texts[0] if len(texts) > 0 else None
                        employment_type = texts[1] if len(texts) > 1 else None

                        duration = None
                        for t in texts:
                            if " - " in t or " – " in t:
                                duration = t
                                break

                        data.append({
                            "role": role,
                            "company": company,
                            "employment_type": employment_type,
                            "duration": duration,
                            "type": "multi_role"
                        })

                # ---------------- SINGLE ROLE ----------------
                else:
                    p_tags = item.locator("p")
                    texts = [
                        p_tags.nth(k).inner_text().strip()
                        for k in range(p_tags.count())
                    ]

                    role = texts[0] if len(texts) > 0 else None
                    company = texts[1].split("·")[0] if len(texts) > 1 else None

                    duration = None
                    for t in texts:
                        if " - " in t or " – " in t:
                            duration = t
                            break

                    data.append({
                        "role": role,
                        "company": company,
                        "duration": duration,
                        "type": "single_role"
                    })

            except Exception as e:
                logger.error(f"Item error: {e}")
                continue

        return data

    except Exception as e:
        logger.error(f"Extraction error: {e}")
        return None

# ---------------- MAIN TEST ----------------
def test_single_profile():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)

        context = browser.new_context(
            storage_state="linkedin_session.json",
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={'width': 1920, 'height': 1080}
        )

        page = context.new_page()
        Stealth().apply_stealth_sync(page)

        logger.info(f"Opening: {TEST_PROFILE}")

        # ✅ SAFE NAVIGATION
        success = safe_goto(page, TEST_PROFILE)
        if not success:
            logger.error("Failed to load page.")
            return

        time.sleep(3)

        scroll_page(page)
        expand_all_show_more(page)

        data = extract_experience(page)

        print("\n\n====== FINAL OUTPUT ======\n")
        for d in data:
            print(d)

        browser.close()

# ---------------- RUN ----------------
if __name__ == "__main__":
    test_single_profile()