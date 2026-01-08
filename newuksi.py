import time
import requests
import pandas as pd
from lxml import etree

# ------------------ Namespaces ------------------
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "leg": "http://www.legislation.gov.uk/namespaces/legislation",
    "ukm": "http://www.legislation.gov.uk/namespaces/metadata",
    "xhtml": "http://www.w3.org/1999/xhtml"
}

# ------------------ Config ------------------
START_YEAR = 2024
END_YEAR = 2025
BASE_FEED = "https://www.legislation.gov.uk/uksi"

OUTPUT_FILE = "uksi_only_statutory_instruments.xlsx"

HEADERS = {
    "User-Agent": "UKSI-Research-Bot/1.0 (academic use)"
}


# ------------------ Helpers ------------------
def fetch_xml(url):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        time.sleep(0.2)  # polite rate limiting
        return etree.fromstring(resp.content)
    except Exception as e:
        print(f"❌ Failed to fetch {url} → {e}")
        return None


def iterate_feed(feed_url):
    """Iterate through all pages of a year feed"""
    url = feed_url
    while url:
        root = fetch_xml(url)
        if root is None:
            break

        yield root

        next_link = root.xpath(
            ".//atom:link[@rel='next']/@href",
            namespaces=NS
        )
        url = next_link[0] if next_link else None


def extract_entries(feed_root):
    """Extract UKSI entries only"""
    records = []

    for entry in feed_root.findall("atom:entry", namespaces=NS):

        # ---- STRICT FILTER: UKSI ONLY ----
        entry_id = entry.findtext("atom:id", namespaces=NS)
        if not entry_id or "/uksi/" not in entry_id:
            continue

        # ---- Title (English) ----
        title = entry.xpath(
            ".//atom:title/xhtml:div/xhtml:span[@xml:lang='en']/text()",
            namespaces=NS
        )
        title = title[0].strip() if title else None

        # ---- Year ----
        year_el = entry.find(".//ukm:Year", namespaces=NS)
        year = year_el.attrib.get("Value") if year_el is not None else None

        # ---- SI Number ----
        num_el = entry.find(".//ukm:Number", namespaces=NS)
        si_number = num_el.attrib.get("Value") if num_el is not None else None

        # ---- English PDF ----
        pdf_url = None
        for link in entry.findall("atom:link", namespaces=NS):
            href = link.attrib.get("href", "")
            if "/uksi/" in href and href.endswith(".pdf"):
                pdf_url = href
                break

        if title and year and si_number and pdf_url:
            records.append({
                "Title": title,
                "Year": int(year),
                "SI_Number": si_number,
                "PDF_URL": pdf_url,
                "Canonical_URL": entry_id
            })

    return records


# ------------------ Main Builder ------------------
def build_excel():
    all_records = []

    for year in range(END_YEAR, START_YEAR - 1, -1):
        feed_url = f"{BASE_FEED}/{year}/data.feed"
        print(f"📅 Processing UKSI {year}")

        for page_root in iterate_feed(feed_url):
            rows = extract_entries(page_root)
            all_records.extend(rows)

    df = pd.DataFrame(all_records)

    if df.empty:
        print("❌ No UKSI records collected. Aborting.")
        return

    df.drop_duplicates(subset=["Canonical_URL"], inplace=True)
    df.sort_values(["Year", "SI_Number"], ascending=[False, True], inplace=True)
    df.to_excel(OUTPUT_FILE, index=False)

    print(f"\n✅ Saved {len(df)} UKSI records to {OUTPUT_FILE}")



# ------------------ Entrypoint ------------------
if __name__ == "__main__":
    build_excel()
