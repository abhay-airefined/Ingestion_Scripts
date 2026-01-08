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

DOCUMENT_TYPE = "NorthernIrelandStatutoryRule"
START_YEAR = 1200
END_YEAR = 2025

THREADS = 28
MAX_RETRIES = 5
REQUEST_TIMEOUT = 60

  
AZURE_CONTAINER_NAME = "legislation-pdfs"

os.makedirs(OUTPUT_DIR, exist_ok=True)

OUTPUT_CSV = os.path.join(OUTPUT_DIR, f"{DOCUMENT_TYPE}.csv")

# ==========================
# LOGGING
# ==========================

logging.basicConfig(
    filename=f"upload_{DOCUMENT_TYPE}.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)

# ==========================
# HTTP SESSION (BIG POOL)
# ==========================

def create_session():
    session = requests.Session()
    adapter = HTTPAdapter(
        pool_connections=THREADS * 2,
        pool_maxsize=THREADS * 2,
        max_retries=Retry(total=0)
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
    text = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", text.strip())
    return text[:max_len]

def make_filename(row):
    number = safe_text(str(row.number)) if pd.notna(row.number) else None
    title = safe_text(row.title or "untitled")
    return f"{number}_{title}.pdf" if number else f"{title}.pdf"

def download_with_retry(url):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = SESSION.get(url, timeout=REQUEST_TIMEOUT)

            if r.status_code in (429, 432):
                wait = random.uniform(1, 3) * attempt
                logger.warning(f"[THROTTLED {r.status_code}] {url} | wait {wait:.1f}s")
                time.sleep(wait)
                continue

            r.raise_for_status()
            return r.content

        except Exception as e:
            wait = random.uniform(0.5, 1.5) * attempt
            logger.warning(f"[RETRY {attempt}/{MAX_RETRIES}] {url} | {e}")
            time.sleep(wait)

    logger.error(f"[FAILED DOWNLOAD] {url}")
    return None

# ==========================
# MAIN
# ==========================

def main():
    logger.info(f"===== START | {DOCUMENT_TYPE} =====")

    # Load master CSV
    df = pd.read_csv(INPUT_CSV, low_memory=False)
    df = df[
        (df["document_type"] == DOCUMENT_TYPE) &
        (df["year"].between(START_YEAR, END_YEAR))
    ].reset_index(drop=True)

    # Resume logic
    if os.path.exists(OUTPUT_CSV):
        prev = pd.read_csv(OUTPUT_CSV)
        df = df.merge(
            prev[["id", "status", "azure_pdf_link"]],
            on="id",
            how="left"
        )
        df = df[df["status"] != "SUCCESS"]
        logger.info(f"Resuming FAILED only → {len(df)} rows")

    if df.empty:
        logger.info("Nothing to process")
        return

    df["status"] = df.get("status", "PENDING")
    df["error"] = None
    df["azure_pdf_link"] = df.get("azure_pdf_link")

    blob_service = BlobServiceClient.from_connection_string(AZURE_CONNECTION_STRING)
    container = blob_service.get_container_client(AZURE_CONTAINER_NAME)

    # --------------------------
    # WORKER
    # --------------------------

    def worker(row):
        idx = row.Index
        pdf_url = row.pdf_link

        filename = make_filename(row)
        blob_path = f"{DOCUMENT_TYPE}/{row.year}/{filename}"
        blob_client = container.get_blob_client(blob_path)

        try:
            if blob_client.exists():
                return idx, "SUCCESS", None, blob_client.url

            if not isinstance(pdf_url, str):
                return idx, "FAILED", "Invalid PDF URL", None

            pdf = download_with_retry(pdf_url)
            if not pdf:
                return idx, "FAILED", "Download failed after retries", None

            blob_client.upload_blob(pdf, overwrite=True)
            return idx, "SUCCESS", None, blob_client.url

        except Exception as e:
            return idx, "FAILED", str(e), None

    # --------------------------
    # EXECUTION
    # --------------------------

    futures = []
    with ThreadPoolExecutor(max_workers=THREADS) as executor:
        for row in df.itertuples():
            futures.append(executor.submit(worker, row))

        for future in tqdm(as_completed(futures), total=len(futures)):
            idx, status, error, url = future.result()
            df.at[idx, "status"] = status
            df.at[idx, "error"] = error
            df.at[idx, "azure_pdf_link"] = url

    # --------------------------
    # SAVE
    # --------------------------

    if os.path.exists(OUTPUT_CSV):
        final = pd.read_csv(OUTPUT_CSV)
        final = pd.concat([final, df]).drop_duplicates("id", keep="last")
    else:
        final = df

    final.to_csv(OUTPUT_CSV, index=False)

    success = (final["status"] == "SUCCESS").sum()
    failed = (final["status"] != "SUCCESS").sum()

    logger.info(f"SUCCESS: {success}")
    logger.info(f"FAILED : {failed}")
    logger.info("===== FINISHED =====")

# ==========================
# ENTRY
# ==========================

if __name__ == "__main__":
    main()
