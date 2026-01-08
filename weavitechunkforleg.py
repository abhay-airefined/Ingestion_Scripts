# uk_legislation_ingest_from_excel.py

import pandas as pd
import requests
from pathlib import Path
import time
import hashlib
from io import BytesIO
from pypdf import PdfReader
import json
import argparse
from tqdm import tqdm
import logging

# ----------------------------- CONFIG -----------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# Adjust these as needed
CHUNK_SIZE = 6000        # characters (~1500–2000 tokens)
OVERLAP = 1000           # important for context continuity in RAG
DOWNLOAD_DELAY = 1.0     # seconds between PDF downloads (be respectful)
MAX_RETRIES = 3
OUTPUT_JSONL = "uk_legislation_chunks_ready_for_weaviate.jsonl"
PDF_CACHE_DIR = Path("downloaded_pdfs")
PDF_CACHE_DIR.mkdir(exist_ok=True)

# -----------------------------------------------------------------

def download_pdf(pdf_url: str, cache_path: Path) -> BytesIO:
    """Download PDF with retry and caching"""
    if cache_path.exists():
        logger.debug(f"Using cached PDF: {cache_path.name}")
        return BytesIO(cache_path.read_bytes())

    for attempt in range(MAX_RETRIES):
        try:
            headers = {'User-Agent': 'UK-Legislation-RAG-Ingestor/1.0 (+your-email@example.com)'}
            response = requests.get(pdf_url, headers=headers, timeout=30)
            response.raise_for_status()
            content = BytesIO(response.content)
            
            # Cache for future runs
            cache_path.write_bytes(response.content)
            logger.debug(f"Downloaded and cached: {cache_path.name}")
            return content
        except Exception as e:
            logger.warning(f"Attempt {attempt+1} failed for {pdf_url}: {e}")
            time.sleep(2 ** attempt)  # exponential backoff
    
    raise Exception(f"Failed to download PDF after {MAX_RETRIES} attempts: {pdf_url}")

def extract_text_from_pdf(pdf_bytes: BytesIO) -> str:
    """Extract text from PDF bytes"""
    try:
        reader = PdfReader(pdf_bytes)
        text_parts = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            text_parts.append(page_text)
        full_text = "\n".join(text_parts).strip()
        if not full_text:
            logger.warning("No text extracted from PDF")
        return full_text
    except Exception as e:
        logger.error(f"Error reading PDF: {e}")
        return ""

def chunk_text_with_overlap(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Simple but effective chunking with overlap"""
    if len(text) <= chunk_size:
        return [text.strip()] if text.strip() else []

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk.strip())
        if end >= len(text):
            break
        start = end - overlap
    return chunks

def process_row(row: pd.Series, index: int) -> list[dict]:
    """Process one legislation entry → return list of chunk objects"""
    pdf_url = row.get('pdf_link')
    if pd.isna(pdf_url) or str(pdf_url).strip() == '':
        logger.debug(f"Row {index}: No PDF link, skipping")
        return []

    # Safely extract string fields, handling NaN
    def safe_str(val):
        if pd.isna(val):
            return ''
        return str(val).strip()

    doc_id = safe_str(row.get('id')).split('/')[-1] if '/' in safe_str(row.get('id')) else f"doc_{index}"
    title = safe_str(row.get('title'))
    year = int(row.get('year')) if pd.notna(row.get('year')) else None
    doc_type = safe_str(row.get('document_type'))
    published = safe_str(row.get('published'))
    number = safe_str(row.get('number'))
    summary = safe_str(row.get('summary'))

    # Cache filename
    url_hash = hashlib.md5(str(pdf_url).encode()).hexdigest()[:12]
    cache_filename = f"{year or 'unknown'}_{doc_type}_{number}_{url_hash}.pdf".replace('/', '_')
    cache_path = PDF_CACHE_DIR / cache_filename

    try:
        pdf_bytes = download_pdf(str(pdf_url), cache_path)
        full_text = extract_text_from_pdf(pdf_bytes)

        if not full_text:
            logger.info(f"Row {index}: Empty text after extraction — skipping {title or 'Unknown'}")
            return []

        md5_hash = hashlib.md5(full_text.encode('utf-8')).hexdigest()
        chunks = chunk_text_with_overlap(full_text, CHUNK_SIZE, OVERLAP)

        chunk_objects = []
        for i, chunk_text in enumerate(chunks):
            chunk_obj = {
                "type": "legislation",
                "parentDocumentId": doc_id,
                "rawText": chunk_text,
                "caseName": title or "Untitled Legislation",
                "title": title,
                "year": year,
                "documentType": doc_type,
                "number": number,
                "publishedDate": published,
                "summary": summary,
                "blobUrl": str(pdf_url),
                "md5Hash": md5_hash,
                "orgId": 1,
            }
            chunk_objects.append(chunk_obj)

        logger.info(f"Row {index}: {title[:60] or 'Untitled'}... → {len(chunks)} chunks")
        return chunk_objects

    except Exception as e:
        logger.error(f"Failed processing row {index} ({title or 'Unknown'}): {e}")
        return []
def main(input_file: str):
    logger.info(f"Loading input file: {input_file}")
    
    # Support both CSV and Excel
    if input_file.endswith('.xlsx'):
        df = pd.read_excel(input_file)
    else:
        df = pd.read_csv(input_file)

    logger.info(f"Loaded {len(df)} rows. Looking for pdf_link column...")

    if 'pdf_link' not in df.columns:
        logger.error("Column 'pdf_link' not found! Check your file.")
        logger.info(f"Available columns: {list(df.columns)}")
        return

    # Filter only rows with PDF
    df_with_pdf = df[df['pdf_link'].notna() & (df['pdf_link'].str.strip() != '')].reset_index(drop=True)
    logger.info(f"Found {len(df_with_pdf)} entries with PDF links.")

    all_chunks = []
    for idx, row in tqdm(df_with_pdf.iterrows(), total=len(df_with_pdf), desc="Processing documents"):
        chunks = process_row(row, idx)
        all_chunks.extend(chunks)
        time.sleep(DOWNLOAD_DELAY)  # Be nice to the server

    logger.info(f"Total chunks generated: {len(all_chunks)}")

    # Save as JSONL — perfect for Weaviate batch import or your /ingest endpoint
    with open(OUTPUT_JSONL, 'w', encoding='utf-8') as f:
        for chunk in all_chunks:
            f.write(json.dumps(chunk, ensure_ascii=False) + '\n')

    logger.info(f"All done! Ready-to-import chunks saved to: {OUTPUT_JSONL}")
    logger.info(f"PDFs cached in: {PDF_CACHE_DIR}")
    logger.info("Next step: Use your existing /ingest endpoint or Weaviate batch import to upload these chunks.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest UK legislation from crawled Excel/CSV into Weaviate-ready chunks")
    parser.add_argument("input_file", help="Path to your UK_Legislation_Data_full.csv or .xlsx file")
    args = parser.parse_args()

    main(args.input_file)