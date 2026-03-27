from playwright.sync_api import sync_playwright

with sync_playwright() as p:

    browser = p.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()
    page.goto("https://www.linkedin.com/login")
    print("Login to LinkedIn in the browser window.")
    input("After logging in, press ENTER here.")
    context.storage_state(path="linkedin_session.json")
    print("Session saved successfully!")
    browser.close()