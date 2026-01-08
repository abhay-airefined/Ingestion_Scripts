import requests
from xml.etree import ElementTree as ET
import pandas as pd
import time
from urllib.parse import urljoin

# Base settings
BASE_URL = 'http://www.legislation.gov.uk/'
ROBOTS_URL = urljoin(BASE_URL, 'robots.txt')
HEADERS = {'User-Agent': 'UK-Legislation-Crawler/1.0 (+your-email@example.com)'}  # Add your email for politeness
CRAWL_DELAY = 1  # Seconds

# Step 1: Get top-level sitemaps from robots.txt
def get_top_level_sitemaps():
    response = requests.get(ROBOTS_URL, headers=HEADERS)
    response.raise_for_status()
    sitemaps = []
    for line in response.text.splitlines():
        if line.strip().startswith('Sitemap:'):
            url = line.split(':', 1)[1].strip()
            sitemaps.append(url)
    print(f"Found {len(sitemaps)} top-level sitemaps.")
    return sitemaps

# Step 2: Recursively collect all sub-sitemap URLs
def collect_sub_sitemaps(top_sitemaps):
    sub_sitemaps = []
    namespaces = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    
    for top_url in top_sitemaps:
        print(f"Processing top-level: {top_url}")
        try:
            resp = requests.get(top_url, headers=HEADERS)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            
            if root.tag.endswith('sitemapindex'):
                for elem in root.findall('s:sitemap', namespaces):
                    loc = elem.find('s:loc', namespaces)
                    if loc is not None and loc.text:
                        sub_sitemaps.append(loc.text)
            elif root.tag.endswith('urlset'):
                # Rare: direct urlset as "sub"
                sub_sitemaps.append(top_url)
            time.sleep(CRAWL_DELAY)
        except Exception as e:
            print(f"Error processing {top_url}: {e}")
    
    print(f"Collected {len(sub_sitemaps)} sub-sitemaps.")
    return sub_sitemaps

# Step 3: Parse details from sub-sitemap URLs
def parse_sub_sitemap_details(sub_urls):
    data = []
    for url in sub_urls:
        path = url.replace(BASE_URL, '')
        parts = path.replace('sitemap-', '').replace('.xml', '').split('-')
        
        if len(parts) < 2:
            category = 'unknown'
            variant = 'unknown'
            year = 'N/A'
            range_ = 'N/A'
        else:
            category = parts[0]  # e.g., ukpga, uksi
            variant = parts[1]   # revised or final
            year = parts[2] if len(parts) > 2 else 'N/A'
            range_ = '-'.join(parts[3:]) if len(parts) > 3 else 'N/A'
        
        data.append({
            'sub_sitemap_url': url,
            'category': category,          # e.g., ukpga, uksi, ssi
            'variant': variant,            # revised (preferred for latest) or final
            'year': year,
            'number_range': range_,         # e.g., 30-39
            'priority_for_rag': 'High' if variant == 'revised' else 'Medium'  # Helper column
        })
    return data

# Main execution
if __name__ == '__main__':
    top_sitemaps = get_top_level_sitemaps()
    sub_sitemaps = collect_sub_sitemaps(top_sitemaps)
    
    df_data = parse_sub_sitemap_details(sub_sitemaps)
    df = pd.DataFrame(df_data)
    
    # Sort for usability
    df = df.sort_values(['category', 'variant', 'year', 'number_range'])
    
    # Save to Excel
    output_file = 'uk_legislation_all_sitemap_sources.xlsx'
    df.to_excel(output_file, index=False)
    print(f"\nSaved {len(df)} rows to {output_file}")
    print("Columns: sub_sitemap_url, category, variant, year, number_range, priority_for_rag")
    print("\nThis is your master 'source of truth' file!")
    print("Next step: Use the 'sub_sitemap_url' column to fetch individual legislation URLs, then /data.rdf and /data.xml.")