import csv
import time
import re
import requests
from bs4 import BeautifulSoup
from pathlib import Path

# ================= CONFIG =================
INPUT_CSV = r"uk_acts_utf8.csv"
OUTPUT_CSV = r"uk_acts_extracted.csv"
LOG_CSV = r"uk_acts_extraction_log.csv"

START_YEAR = 2024   # 🔴 set None to disable
END_YEAR = 2025     # 🔴 set None to disable

REQUEST_DELAY = 0.3

HEADERS = {
    "User-Agent": "Mozilla/5.0 (UK-Acts-Extractor/1.0)"
}

# ================= EXTRACTION =================
def extract_clean_text(act_url: str):
    """
    Fetch and extract clean legal text from BAILII.
    Returns (text, layout_used)
    """
    resp = requests.get(act_url, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")

    container = None
    layout = None

    # 1️⃣ Modern legislation pages
    container = soup.find("div", id="viewLegContents")
    if container:
        layout = "viewLegContents"

    # 2️⃣ Mid-era layout
    if not container:
        container = soup.find("div", class_="LegSnippet")
        if container:
            layout = "LegSnippet"

    # 3️⃣ Older document layout
    if not container:
        container = soup.find("div", class_="doc")
        if container:
            layout = "doc"

    # 4️⃣ Very old plain text
    if not container:
        container = soup.find("pre")
        if container:
            layout = "pre"

    if not container:
        raise ValueError("No known legislation container found")

    # Remove scripts/styles
    for tag in container.find_all(["script", "style"]):
        tag.decompose()

    text = container.get_text("\n", strip=True)

    # --- CLEANUP ---
    text = re.sub(r"\r", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"BAILII.*?\n", "", text, flags=re.IGNORECASE)

    return text.strip(), layout


# ================= MAIN PIPELINE =================
def enrich_csv():
    input_path = Path(INPUT_CSV)
    if not input_path.exists():
        raise FileNotFoundError(f"Input CSV not found: {input_path}")

    extracted_rows = []
    log_rows = []

    with input_path.open("r", encoding="utf-8", newline="") as infile:
        reader = csv.DictReader(infile)

        for idx, row in enumerate(reader, start=1):
            year = row.get("Year")
            name = row.get("Act_Name")
            url = row.get("Act_URL")

            # ---------- Year filter ----------
            try:
                year_int = int(year)
            except Exception:
                continue

            if START_YEAR and year_int < START_YEAR:
                continue
            if END_YEAR and year_int > END_YEAR:
                continue

            print(f"📘 [{idx}] Extracting: {name}")

            status = "OK"
            error_reason = ""
            layout_used = ""
            text = ""

            try:
                if not url:
                    raise ValueError("Missing Act_URL")

                text, layout_used = extract_clean_text(url)

            except Exception as e:
                status = "FAILED"
                error_reason = str(e)
                print(f"❌ Failed: {e}")

            extracted_rows.append({
                "Year": year,
                "Act_Name": name,
                "Act_URL": url,
                "Extracted_Text": text,
                "Text_Length": len(text),
                "Layout_Used": layout_used,
                "Fetch_Status": status
            })

            log_rows.append({
                "Year": year,
                "Act_Name": name,
                "Act_URL": url,
                "Status": status,
                "Layout_Used": layout_used,
                "Error_Reason": error_reason
            })

            time.sleep(REQUEST_DELAY)

    # ---------- Write main extracted CSV ----------
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=[
            "Year",
            "Act_Name",
            "Act_URL",
            "Extracted_Text",
            "Text_Length",
            "Layout_Used",
            "Fetch_Status"
        ])
        writer.writeheader()
        writer.writerows(extracted_rows)

    # ---------- Write log CSV ----------
    with open(LOG_CSV, "w", newline="", encoding="utf-8") as log:
        writer = csv.DictWriter(log, fieldnames=[
            "Year",
            "Act_Name",
            "Act_URL",
            "Status",
            "Layout_Used",
            "Error_Reason"
        ])
        writer.writeheader()
        writer.writerows(log_rows)

    print("\n✅ Extraction completed")
    print(f"📄 Data CSV: {OUTPUT_CSV}")
    print(f"🧾 Log CSV : {LOG_CSV}")
    print(f"📊 Records processed: {len(extracted_rows)}")


# ================= ENTRY =================
if __name__ == "__main__":
    enrich_csv()
