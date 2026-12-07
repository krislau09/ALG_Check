import io
import os
import time
import random
import pandas as pd
import streamlit as st
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from playwright.sync_api import sync_playwright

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

LOST_REASON_CHOICES = [
    "Closed Down",
    "Duplicate",
    "Invalid Data",
    "Wrong Target Group",
    "Need to Convert in sf"
]
LOST_REASON_OPTIONS = [""] + LOST_REASON_CHOICES

with st.sidebar:
    st.header("⚙️ Shop Classification Settings")
    custom_keywords = st.text_area(
        "Category keywords counted as 'Shop' (comma-separated):",
        value=", ".join(DEFAULT_SHOP_KEYWORDS),
        height=180
    )
    shop_keywords = [k.strip().lower() for k in custom_keywords.split(",") if k.strip()]

# Input options: Upload CSV (with Col A = Account ID, Col B = Grid, Col C = URL) or Paste Links
tab1, tab2 = st.tabs(["Upload CSV", "Paste Links"])
records_to_check = []
col_a_name = "Account ID"
col_b_name = "Grid"

with tab1:
    uploaded_file = st.file_uploader(
        "Upload CSV file (Col A: Account ID, Col B: Grid, Col C: Google Maps URL)",
        type=["csv"]
    )
    if uploaded_file is not None:
        df_in = pd.read_csv(uploaded_file, dtype=str).fillna("")
        if df_in.shape[1] < 3:
            st.error("Your CSV must have at least 3 columns: Column A (Account ID), Column B (Grid), and Column C (Google Maps URL).")
        else:
            col_a_name = str(df_in.columns[0]).strip() or "Account ID"
            col_b_name = str(df_in.columns[1]).strip() or "Grid"
            
            for _, row in df_in.iterrows():
                url_val = str(row.iloc[2]).strip()
                if url_val.startswith("http"):
                    records_to_check.append({
                        col_a_name: str(row.iloc[0]).strip(),
                        col_b_name: str(row.iloc[1]).strip(),
                        "URL": url_val
                    })
            st.info(f"Found {len(records_to_check)} valid URLs in Column C.")

with tab2:
    raw_text = st.text_area("Paste Google Maps URLs (one per line):", height=180, placeholder="https://www.google.com/maps/place/...")
    if raw_text and not records_to_check:
        for line in raw_text.splitlines():
            clean_url = line.strip()
            if clean_url.startswith("http"):
                records_to_check.append({
                    col_a_name: "",
                    col_b_name: "",
                    "URL": clean_url
                })

if st.button("Check Status & Shop Type", type="primary", disabled=len(records_to_check) == 0):
    results = []
    progress_bar = st.progress(0)
    status_text = st.empty()
    table_placeholder = st.empty()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="en-US")
        page = context.new_page()

        total = len(records_to_check)
        for idx, item in enumerate(records_to_check):
            raw_url = item["URL"]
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

                # 5. Auto-assign default Lost Reason based on findings
                if status == "Permanently closed":
                    lost_reason = "Closed Down"
                elif is_shop == "Yes":
                    lost_reason = "Wrong Target Group"
                else:
                    lost_reason = ""

            except Exception as e:
                business_name = "Error"
                category = "Error"
                is_shop = "Error"
                status = f"Error: {str(e)[:40]}"
                lost_reason = "Invalid Data"

            results.append({
                col_a_name: item[col_a_name],
                col_b_name: item[col_b_name],
                "Business Name": business_name,
                "Category": category,
                "Is Shop?": is_shop,
                "Status": status,
                "Lost Reason": lost_reason,
                "Duplicate id": "",
                "URL": raw_url
            })

            progress_bar.progress((idx + 1) / total)
            table_placeholder.dataframe(pd.DataFrame(results), use_container_width=True)

            if idx < total - 1:
                time.sleep(random.uniform(2.0, 4.0))

        browser.close()

    st.session_state["checked_df"] = pd.DataFrame(results)
    table_placeholder.empty()
    status_text.success("Completed checking all links! You can review or edit 'Lost Reason' and 'Duplicate id' below before downloading.")


def build_excel_with_picklist(df: pd.DataFrame) -> bytes:
    """Exports DataFrame to .xlsx with an embedded dropdown picklist on the 'Lost Reason' column."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Results")
        ws = writer.sheets["Results"]

        if "Lost Reason" in df.columns and len(df) > 0:
            col_idx = df.columns.get_loc("Lost Reason") + 1
            col_letter = get_column_letter(col_idx)

            formula_list = '"' + ",".join(LOST_REASON_CHOICES) + '"'
            dv = DataValidation(type="list", formula1=formula_list, allow_blank=True)
            dv.error = "Please select a valid Lost Reason from the dropdown list."
            dv.errorTitle = "Invalid Lost Reason"
            ws.add_data_validation(dv)

            # Apply dropdown picklist to all data rows (plus 50 extra rows for future manual entries)
            dv.add(f"{col_letter}2:{col_letter}{len(df) + 51}")

    return output.getvalue()


# Display interactive editor & download buttons whenever results are available
if "checked_df" in st.session_state and not st.session_state["checked_df"].empty:
    st.subheader("📋 Review & Edit Results")
    st.caption("Click any cell under **Lost Reason** to choose from the picklist, or type into **Duplicate id** before exporting.")

    edited_df = st.data_editor(
        st.session_state["checked_df"],
        use_container_width=True,
        hide_index=True,
        column_config={
            "Lost Reason": st.column_config.SelectboxColumn(
                "Lost Reason",
                help="Select the lost reason from the picklist",
                options=LOST_REASON_OPTIONS,
                required=False,
            ),
            "Duplicate id": st.column_config.TextColumn(
                "Duplicate id",
                help="Enter the duplicate Account ID if Lost Reason is Duplicate",
            ),
        },
    )

    col1, col2 = st.columns(2)
    with col1:
        excel_buffer = build_excel_with_picklist(edited_df)
        st.download_button(
            label="📥 Download Excel with Picklist (.xlsx) — Recommended",
            data=excel_buffer,
            file_name="gmaps_shop_and_status.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )
    with col2:
        csv_buffer = edited_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="📄 Download Plain CSV (.csv)",
            data=csv_buffer,
            file_name="gmaps_shop_and_status.csv",
            mime="text/csv",
        )
