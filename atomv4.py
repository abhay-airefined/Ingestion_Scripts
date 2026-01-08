import requests
import xml.etree.ElementTree as ET
import pandas as pd

# URL of the Atom XML feed
base_feed_url = "http://www.legislation.gov.uk/all/data.feed?sort=published"

# Year filter
start_year = 2000
end_year = 2025

# Namespaces in the XML
ns = {
    'atom': 'http://www.w3.org/2005/Atom',
    'ukm': 'http://www.legislation.gov.uk/namespaces/metadata'
}

# List to store parsed data
all_entries = []

def fetch_feed(url):
    """Fetch XML content from a feed URL"""
    response = requests.get(url)
    if response.status_code != 200:
        raise Exception(f"Failed to fetch XML feed: {response.status_code}")
    return response.content

def parse_entries(xml_content):
    """Parse XML content and extract all entries"""
    root = ET.fromstring(xml_content)
    entries = []

    for entry in root.findall('atom:entry', ns):
        # Extract year
        year_elem = entry.find('ukm:Year', ns)
        if year_elem is not None:
            year = int(year_elem.attrib.get('Value', 0))
            if year < start_year or year > end_year:
                continue
        else:
            continue

        entry_data = {}

        # Basic info
        entry_data['id'] = entry.find('atom:id', ns).text if entry.find('atom:id', ns) is not None else ''
        entry_data['title'] = entry.find('atom:title', ns).text if entry.find('atom:title', ns) is not None else ''
        entry_data['updated'] = entry.find('atom:updated', ns).text if entry.find('atom:updated', ns) is not None else ''
        entry_data['published'] = entry.find('atom:published', ns).text if entry.find('atom:published', ns) is not None else ''

        # Metadata
        entry_data['document_type'] = entry.find('ukm:DocumentMainType', ns).attrib.get('Value', '') if entry.find('ukm:DocumentMainType', ns) is not None else ''
        entry_data['year'] = year
        entry_data['number'] = entry.find('ukm:Number', ns).attrib.get('Value', '') if entry.find('ukm:Number', ns) is not None else ''
        entry_data['isbn'] = entry.find('ukm:ISBN', ns).attrib.get('Value', '') if entry.find('ukm:ISBN', ns) is not None else ''
        entry_data['subject'] = entry.find('ukm:Subject', ns).attrib.get('Value', '') if entry.find('ukm:Subject', ns) is not None else ''

        # Summary
        entry_data['summary'] = entry.find('atom:summary', ns).text if entry.find('atom:summary', ns) is not None else ''

        # Links for alternate types
        for link in entry.findall('atom:link', ns):
            rel = link.attrib.get('rel', '')
            link_type = link.attrib.get('type', '')
            href = link.attrib.get('href', '')
            if rel == 'alternate':
                if link_type == 'application/xml':
                    entry_data['xml_link'] = href
                elif link_type == 'application/pdf':
                    entry_data['pdf_link'] = href
                elif link_type == 'text/csv':
                    entry_data['csv_link'] = href

        entries.append(entry_data)
    return entries, root

# Start fetching pages
next_page_url = base_feed_url
k=0
while next_page_url:
    print(f"Fetching: {next_page_url}")
    xml_content = fetch_feed(next_page_url)
    entries, root = parse_entries(xml_content)
    all_entries.extend(entries)

    # Check if there is a next page
    next_link = root.find('atom:link[@rel="next"]', ns)
    if next_link is not None:
        next_page_url = next_link.attrib.get('href')
    else:
        next_page_url = None

# Convert to DataFrame
df = pd.DataFrame(all_entries)

# Save to CSV
output_file = 'UK_Legislation_Data_2025_2000.csv'
df.to_csv(output_file, index=False)

print(f"\nCSV file '{output_file}' created successfully with {len(df)} entries from {start_year} to {end_year}!")
