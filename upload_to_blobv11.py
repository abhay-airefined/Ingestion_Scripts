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
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ==========================
# CONFIG
# ==========================

INPUT_CSV = "UK_Legislation_Data_full.csv"
OUTPUT_DIR = "outputs-single"
FINAL_OUTPUT = "UK_Legislation_Single_Type2.csv"

DOCUMENT_TYPE = "NorthernIrelandStatutoryRule"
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
# HTTP SESSION (HIGH POOL)
# ==========================

def create_session():
    session = requests.Session()

    adapter = HTTPAdapter(
        pool_connections=THREADS * 2,
        pool_maxsize=THREADS * 2,
        max_retries=Retry(
            total=0,  # we handle retries manually
            backoff_factor=0,
            status_forcelist=[]
        )
    )

    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session

SESSION = create_session()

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

def download_with_retry(url):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(f"[DOWNLOAD] Attempt {attempt} | {url}")
            r = SESSION.get(url, timeout=REQUEST_TIMEOUT)

            if r.status_code == 429:
                wait = random.uniform(1, 3) * attempt
                logger.warning(f"[429] Throttled | sleeping {wait:.2f}s | {url}")
                time.sleep(wait)
                continue

            r.raise_for_status()

            size_kb = len(r.content) / 1024
            logger.info(f"[DOWNLOADED] {size_kb:.1f} KB | {url}")
            return r.content

        except Exception as e:
            wait = random.uniform(0.5, 1.2) * attempt
            logger.warning(f"[RETRY {attempt}/{MAX_RETRIES}] {url} | {e}")
            time.sleep(wait)

    logger.error(f"[FAILED DOWNLOAD] {url}")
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
            logger.warning(f"[SKIP] Invalid URL | ID={row.id}")
            return result

        pdf = download_with_retry(row.pdf_link)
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
            logger.info(f"[UPLOADED] {blob_path}")
            return result
        except Exception as e:
            result["error"] = f"Azure upload failed: {e}"
            logger.error(f"[AZURE FAIL] {blob_path} | {e}")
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
