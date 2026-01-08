import csv
import time
import re
import requests
from bs4 import BeautifulSoup
from pathlib import Path

# ---------------- CONFIG ----------------
INPUT_CSV = r"uk_acts_utf8.csv"   # input (TAB-separated)
OUTPUT_CSV = r"uk_acts_extracted.csv"

REQUEST_DELAY = 0.3

HEADERS = {
    "User-Agent": "Mozilla/5.0 (UKSI-Extractor/1.0)"
}

# ---------------- EXTRACTION ----------------
def extract_clean_text(act_url: str) -> str:
    resp = requests.get(act_url, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")

    # ✅ CORRECT container for modern BAILII legislation
    content_div = soup.find("div", id="viewLegContents")
    if not content_div:
        raise ValueError("viewLegContents not found")

    # Remove scripts, styles just in case
    for tag in content_div.find_all(["script", "style"]):
        tag.decompose()

    # Get readable text
    text = content_div.get_text("\n", strip=True)

    # --- CLEANUP ---
    text = re.sub(r"\r", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)

    return text.strip()

# ---------------- MAIN PIPELINE ----------------
def enrich_csv():
    input_path = Path(INPUT_CSV)
    output_path = Path(OUTPUT_CSV)

    if not input_path.exists():
        raise FileNotFoundError(f"Input CSV not found: {input_path}")

    rows_out = []

    with input_path.open("r", encoding="utf-8", newline="") as infile:
        reader = csv.DictReader(infile, delimiter=",")  # ✅ IMPORTANT

        for idx, row in enumerate(reader, start=1):
            year = row.get("Year")
            name = row.get("Act_Name")
            url = row.get("Act_URL")

            if not url:
                print(f"⚠️ [{idx}] Skipped row (missing URL)")
                continue

            print(f"📘 [{idx}] Extracting: {name}")

            try:
                text = extract_clean_text(url)
                status = "OK"
            except Exception as e:
                text = ""
                status = f"FAILED: {e}"
                print(f"❌ Failed: {e}")

            rows_out.append({
                "Year": year,
                "Act_Name": name,
                "Act_URL": url,
                "Extracted_Text": text,
                "Text_Length": len(text),
                "Fetch_Status": status
            })

            time.sleep(REQUEST_DELAY)

    # Write output CSV
    with output_path.open("w", newline="", encoding="utf-8") as outfile:
        fieldnames = [
            "Year",
            "Act_Name",
            "Act_URL",
            "Extracted_Text",
            "Text_Length",
            "Fetch_Status"
        ]
        writer = csv.DictWriter(outfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows_out)

    print("\n✅ Extraction completed")
    print(f"📄 Output written to: {output_path}")
    print(f"📊 Total records: {len(rows_out)}")

# ---------------- ENTRY ----------------
if __name__ == "__main__":
    enrich_csv()
