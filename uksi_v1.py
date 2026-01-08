import time
import re
import requests
import pandas as pd
from bs4 import BeautifulSoup
from urllib.parse import urljoin

# ---------------- CONFIG ----------------
BASE_INDEX = "https://www.bailii.org/uk/legis/num_reg/"
OUTPUT_FILE = "uk_statutory_instruments.xlsx"

# 🔧 CHANGE RANGE HERE
START_YEAR = 1947
END_YEAR = 2025

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; LegalResearchBot/1.0)"
}

# ---------------- HELPERS ----------------
def get_available_years():
    resp = requests.get(BASE_INDEX, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    years = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(strip=True)

        if re.fullmatch(r"/uk/legis/num_reg/\d{4}/", href) and text.isdigit():
            years.add(int(text))

    return sorted(years)


def scrape_year(year):
    url = f"{BASE_INDEX}{year}/"
    print(f"📅 Processing UKSI {year}")

    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    records = []

    for a in soup.find_all("a", href=True):
        title = a.get_text(strip=True)
        href = a["href"]

        # ✅ FIX: accept absolute + relative links
        if "uksi_" in href and href.endswith(".html"):
            full_url = urljoin(url, href)

            # Extract SI number from anywhere in href
            match = re.search(r"uksi_(\d{4})(\d+)_", href)
            si_number = f"{match.group(1)}/{match.group(2)}" if match else None

            records.append({
                "Year": year,
                "SI_Number": si_number,
                "SI_Title": title,
                "SI_URL": full_url
            })

    print(f"   ➜ Found {len(records)} instruments")
    time.sleep(0.3)
    return records


# ---------------- MAIN ----------------
def build_excel():
    all_records = []

    available_years = get_available_years()
    print(f"📚 Found {len(available_years)} UKSI years on BAILII")

    years = [y for y in available_years if START_YEAR <= y <= END_YEAR]

    if not years:
        print("❌ No years found in the given range")
        return

    print(f"✅ Processing years: {years}")

    for year in sorted(years, reverse=True):
        try:
            all_records.extend(scrape_year(year))
        except Exception as e:
            print(f"❌ Failed year {year}: {e}")

    if not all_records:
        print("❌ No UKSI records collected. Aborting.")
        return

    df = pd.DataFrame(all_records)
    df.drop_duplicates(inplace=True)
    df.sort_values(["Year", "SI_Number"], ascending=[False, True], inplace=True)

    df.to_excel(OUTPUT_FILE, index=False)
    print(f"\n✅ Saved {len(df)} UK Statutory Instruments to {OUTPUT_FILE}")


# ---------------- ENTRY ----------------
if __name__ == "__main__":
    build_excel()
