import os
import re
import time
import random
import logging
import requests
import pandas as pd
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
from azure.storage.blob import BlobServiceClient
from urllib.parse import urlparse

# ==========================
# CONFIG
# ==========================

INPUT_CSV = "UK_Legislation_Data_full.csv"
OUTPUT_DIR = "outputs-single"
FINAL_OUTPUT = "UK_Legislation_Single_Type2.csv"

DOCUMENT_TYPE = "NorthernIrelandAct"
START_YEAR = 1200
END_YEAR = 2025

THREADS = 28
MAX_RETRIES = 5
REQUEST_TIMEOUT = 60

  
AZURE_CONTAINER_NAME = "legislation-pdfs"

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==========================
# LOGGING
# ==========================

logging.basicConfig(
    filename="upload_legislation_final.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)

# ==========================
# UTILS
# ==========================

def safe_text(text, max_len=120):
    if not isinstance(text, str):
        return "unknown"
    text = re.sub(r'[<>:"/\\|?*\x00-\x1F]', '_', text.strip())
    return text[:max_len]

def make_filename(row):
    number = safe_text(str(row.number)) if pd.notna(row.number) else None
    title = safe_text(row.title or "untitled")
    return f"{number}_{title}.pdf" if number else f"{title}.pdf"

def download_with_retry(session, url):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = session.get(url, timeout=REQUEST_TIMEOUT)
            if r.status_code == 429:
                logger.warning(f"[429] Throttled, backing off | {url}")
                time.sleep(random.uniform(1, 3) * attempt)
                continue
            r.raise_for_status()
            return r.content
        except Exception as e:
            logger.warning(f"[RETRY {attempt}/{MAX_RETRIES}] {url} | {e}")
            time.sleep(random.uniform(0.3, 0.8) * attempt)

    return None

# ==========================
# MAIN
# ==========================

def main():
    logger.info(f"===== START INGESTION | {DOCUMENT_TYPE} =====")

    df = pd.read_csv(INPUT_CSV, low_memory=False)
    df = df[
        (df["document_type"] == DOCUMENT_TYPE) &
        (df["year"].between(START_YEAR, END_YEAR))
    ]

    total_records = len(df)
    logger.info(f"Total records found: {total_records}")

    blob_service = BlobServiceClient.from_connection_string(AZURE_CONNECTION_STRING)
    container = blob_service.get_container_client(AZURE_CONTAINER_NAME)

    results = []

    def worker(row):
        result = {
            "id": row.id,
            "document_type": DOCUMENT_TYPE,
            "year": row.year,
            "title": row.title,
            "pdf_link": row.pdf_link,
            "status": "FAILED",
            "error": None,
            "azure_pdf_link": None
        }

        if not isinstance(row.pdf_link, str):
            result["error"] = "Invalid PDF URL"
            return result

        session = requests.Session()
        pdf = download_with_retry(session, row.pdf_link)

        if not pdf:
            result["error"] = "Download failed after retries"
            return result

        filename = make_filename(row)
        blob_path = f"{DOCUMENT_TYPE}/{row.year}/{filename}"
        blob_client = container.get_blob_client(blob_path)

        try:
            blob_client.upload_blob(pdf, overwrite=True)
            result["status"] = "SUCCESS"
            result["azure_pdf_link"] = blob_client.url
            return result
        except Exception as e:
            result["error"] = f"Azure upload failed: {e}"
            return result

    with ThreadPoolExecutor(max_workers=THREADS) as executor:
        futures = [executor.submit(worker, row) for row in df.itertuples(index=False)]
        for f in tqdm(as_completed(futures), total=total_records):
            results.append(f.result())

    # ==========================
    # SAVE RESULTS (NO DATA LOSS)
    # ==========================

    out_df = pd.DataFrame(results)

    per_type_csv = os.path.join(OUTPUT_DIR, f"{DOCUMENT_TYPE}.csv")
    out_df.to_csv(per_type_csv, index=False)

    write_header = not os.path.exists(FINAL_OUTPUT)
    out_df.to_csv(FINAL_OUTPUT, mode="a", header=write_header, index=False)

    success = (out_df["status"] == "SUCCESS").sum()
    failed = total_records - success

    logger.info(f"SUCCESS: {success}")
    logger.info(f"FAILED : {failed}")
    logger.info("===== INGESTION FINISHED =====")

if __name__ == "__main__":
    main()
