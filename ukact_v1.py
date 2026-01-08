import time
import re
import requests
import pandas as pd
from bs4 import BeautifulSoup
from urllib.parse import urljoin

# ---------------- CONFIG ----------------
BASE_INDEX = "https://www.bailii.org/uk/legis/num_act/"
OUTPUT_FILE = "uk_acts_bailii.xlsx"

# 🔧 SET RANGE HERE
START_YEAR = 1215
END_YEAR = 2025

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ResearchBot/1.0)"
}


# ---------------- HELPERS ----------------
def get_available_years():
    """Extract available years from the BAILII Acts index page"""
    resp = requests.get(BASE_INDEX, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    years = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(strip=True)

        # Matches: /uk/legis/num_act/2025/
        if re.fullmatch(r"/uk/legis/num_act/\d{4}/", href) and text.isdigit():
            years.add(int(text))

    return sorted(years)


def scrape_year(year):
    """Scrape all Acts for a given year"""
    url = f"{BASE_INDEX}{year}/"
    print(f"📅 Processing year {year}")

    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    records = []

    for a in soup.find_all("a", href=True):
        title = a.get_text(strip=True)
        href = a["href"]

        # Example: ukpga_202527_en_1.html
        if href.endswith(".html") and "Act" in title:
            records.append({
                "Year": year,
                "Act_Name": title,
                "Act_URL": urljoin(url, href)
            })

    time.sleep(0.3)
    return records


# ---------------- MAIN ----------------
def build_excel():
    all_records = []

    available_years = get_available_years()
    print(f"📚 Found {len(available_years)} available years")

    years = [
        y for y in available_years
        if START_YEAR <= y <= END_YEAR
    ]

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
        print("❌ No Acts collected. Aborting.")
        return

    df = pd.DataFrame(all_records)
    df.drop_duplicates(inplace=True)
    df.sort_values(["Year", "Act_Name"], ascending=[False, True], inplace=True)

    df.to_excel(OUTPUT_FILE, index=False)
    print(f"\n✅ Saved {len(df)} Acts to {OUTPUT_FILE}")


# ---------------- ENTRY ----------------
if __name__ == "__main__":
    build_excel()
