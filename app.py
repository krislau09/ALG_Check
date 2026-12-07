import time
import random
import pandas as pd
import streamlit as st
from playwright.sync_api import sync_playwright
import os
os.system("playwright install chromium")

st.set_page_config(page_title="Google Maps Status & Shop Checker", page_icon="📍", layout="wide")
st.title("📍 Google Maps Status & Shop Checker")
st.write("Check whether Google Maps listings are **Permanently closed** and whether they are categorized as a **Shop/Retail Store**.")

# Default keywords used to classify Google Maps categories as a "Shop"
DEFAULT_SHOP_KEYWORDS = [
    "shop", "store", "market", "supermarket", "boutique", "mall",
    "retail", "pharmacy", "bakery", "florist", "bookstore", "outlet",
    "department", "minimart", "convenience", "hardware", "furniture",
    "jewelry", "jeweler", "cosmetics", "electronics", "clothing", "shoe"
]

with st.sidebar:
    st.header("⚙️ Shop Classification Settings")
    custom_keywords = st.text_area(
        "Category keywords counted as 'Shop' (comma-separated):",
        value=", ".join(DEFAULT_SHOP_KEYWORDS),
        height=180
    )
    shop_keywords = [k.strip().lower() for k in custom_keywords.split(",") if k.strip()]

# Input options: Paste text or Upload CSV
tab1, tab2 = st.tabs(["Paste Links", "Upload CSV"])
urls_to_check = []

with tab1:
    raw_text = st.text_area("Paste Google Maps URLs (one per line):", height=180, placeholder="https://www.google.com/maps/place/...")
    if raw_text:
        urls_to_check = [line.strip() for line in raw_text.splitlines() if line.strip().startswith("http")]

with tab2:
    uploaded_file = st.file_uploader("Upload CSV file (links in the first column)", type=["csv"])
    if uploaded_file is not None:
        df_in = pd.read_csv(uploaded_file)
        first_col = df_in.iloc[:, 0].dropna().astype(str).tolist()
        urls_to_check = [u.strip() for u in first_col if u.strip().startswith("http")]
        st.info(f"Found {len(urls_to_check)} valid URLs in the uploaded CSV.")

if st.button("Check Status & Shop Type", type="primary", disabled=len(urls_to_check) == 0):
    results = []
    progress_bar = st.progress(0)
    status_text = st.empty()
    table_placeholder = st.empty()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="en-US")
        page = context.new_page()

        total = len(urls_to_check)
        for idx, raw_url in enumerate(urls_to_check):
            status_text.text(f"Checking {idx + 1} of {total}: {raw_url[:65]}...")

            # Force English so categories and status badges render consistently
            url = raw_url + ("&hl=en" if "?" in raw_url else "?hl=en")

            try:
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
                page.wait_for_selector("h1", timeout=10000)
                page.wait_for_timeout(1500)  # Let dynamic UI elements finish rendering

                # 1. Extract Business Name
                name_el = page.locator("h1").first
                business_name = name_el.inner_text().strip() if name_el.count() > 0 else "Unknown"

                # 2. Extract Category Label (e.g., "Clothing store", "Restaurant", "Supermarket")
                category_el = page.locator('button[jsaction*="category"]').first
                category = category_el.inner_text().strip() if category_el.count() > 0 else "Uncategorized"

                # 3. Determine if it is a Shop based on category keywords
                cat_lower = category.lower()
                is_shop = "Yes" if any(kw in cat_lower for kw in shop_keywords) else "No"

                # 4. Check Closed Status
                if page.locator("span", has_text="Permanently closed").count() > 0:
                    status = "Permanently closed"
                elif page.locator("span", has_text="Temporarily closed").count() > 0:
                    status = "Temporarily closed"
                else:
                    status = "Open"

            except Exception as e:
                business_name = "Error"
                category = "Error"
                is_shop = "Error"
                status = f"Error: {str(e)[:40]}"

            results.append({
                "Business Name": business_name,
                "Category": category,
                "Is Shop?": is_shop,
                "Status": status,
                "URL": raw_url
            })

            progress_bar.progress((idx + 1) / total)
            table_placeholder.dataframe(pd.DataFrame(results), use_container_width=True)

            if idx < total - 1:
                time.sleep(random.uniform(2.0, 4.0))

        browser.close()

    status_text.success("Completed checking all links!")

    df_out = pd.DataFrame(results)
    csv_buffer = df_out.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="📥 Download Results as CSV (for Google Sheets)",
        data=csv_buffer,
        file_name="gmaps_shop_and_status.csv",
        mime="text/csv",
    )
