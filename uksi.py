import requests
import pandas as pd
from lxml import etree

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "leg": "http://www.legislation.gov.uk/namespaces/legislation",
    "ukm": "http://www.legislation.gov.uk/namespaces/metadata",
    "xhtml": "http://www.w3.org/1999/xhtml"
}

ROOT_FEED = "https://www.legislation.gov.uk/new/uksi/data.feed"


def get_year_feeds():
    xml = requests.get(ROOT_FEED, timeout=30).content
    root = etree.fromstring(xml)

    year_feeds = {}
    for fy in root.findall(".//leg:facetYear", namespaces=NS):
        year = fy.attrib.get("year")
        href = fy.attrib.get("href")
        if year and href:
            year_feeds[int(year)] = href

    return dict(sorted(year_feeds.items(), reverse=True))


def iterate_year_feed(feed_url):
    url = feed_url

    while url:
        xml = requests.get(url, timeout=30).content
        root = etree.fromstring(xml)
        yield root

        next_link = root.xpath(
            ".//atom:link[@rel='next']/@href",
            namespaces=NS
        )
        url = next_link[0] if next_link else None


def extract_entries(feed_root):
    records = []

    for entry in feed_root.findall("atom:entry", namespaces=NS):

        # ---- Extract English title from XHTML ----
        title = entry.xpath(
            ".//atom:title/xhtml:div/xhtml:span[@xml:lang='en']/text()",
            namespaces=NS
        )
        title = title[0].strip() if title else None

        # ---- Extract year ----
        year_el = entry.find(".//ukm:Year", namespaces=NS)
        year = year_el.attrib.get("Value") if year_el is not None else None

        # ---- Extract English PDF ----
        pdf_url = None
        for link in entry.findall("atom:link", namespaces=NS):
            href = link.attrib.get("href", "")
            if href.endswith("_en.pdf"):
                pdf_url = href
                break

        if title and year and pdf_url:
            records.append({
                "Title": title,
                "Year": year,
                "PDF_URL": pdf_url
            })

    return records


def build_excel(output_file="uksi_acts.xlsx"):
    all_records = []

    year_feeds = get_year_feeds()
    print(f"Found {len(year_feeds)} years")

    for year, feed_url in year_feeds.items():
        print(f"Processing year {year}")
        for page_root in iterate_year_feed(feed_url):
            all_records.extend(extract_entries(page_root))

    df = pd.DataFrame(all_records)
    df.sort_values(["Year", "Title"], ascending=[False, True], inplace=True)
    df.to_excel(output_file, index=False)

    print(f"Saved {len(df)} records to {output_file}")


if __name__ == "__main__":
    build_excel()
