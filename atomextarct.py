import requests
import xml.etree.ElementTree as ET
import pandas as pd

# URL of the Atom XML feed
feed_url = "http://www.legislation.gov.uk/all/data.feed?sort=published"

# Year filter
start_year = 1200
end_year = 2025

# Fetch the XML feed
response = requests.get(feed_url)
if response.status_code != 200:
    raise Exception(f"Failed to fetch XML feed: {response.status_code}")

xml_content = response.content

# Parse XML
root = ET.fromstring(xml_content)

# Namespaces in the XML
ns = {
    'atom': 'http://www.w3.org/2005/Atom',
    'ukm': 'http://www.legislation.gov.uk/namespaces/metadata'
}

# List to store parsed data
data_list = []

# Iterate over each entry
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
        link_type = link.attrib.get('type', '')
        if link_type == 'application/xml':
            entry_data['xml_link'] = link.attrib.get('href', '')
        elif link_type == 'application/pdf':
            entry_data['pdf_link'] = link.attrib.get('href', '')
        elif link_type == 'text/csv':
            entry_data['csv_link'] = link.attrib.get('href', '')
    
    data_list.append(entry_data)

# Convert to DataFrame
df = pd.DataFrame(data_list)

# Save to CSV
df.to_csv('legislation_data_filtered.csv', index=False)

print(f"CSV file 'legislation_data_filtered.csv' created successfully with entries from {start_year} to {end_year}!")
