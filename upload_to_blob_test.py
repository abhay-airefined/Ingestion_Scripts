import os
import requests
import pandas as pd
from tqdm import tqdm
from multiprocessing import Process
from concurrent.futures import ThreadPoolExecutor, as_completed
from azure.storage.blob import BlobServiceClient
from urllib.parse import urlparse
import logging
from itertools import islice

# ==========================
# CONFIGURATION
# ==========================

INPUT_CSV = "UK_Legislation_Data_full.csv"
OUTPUT_DIR = "outputs-test"
FINAL_OUTPUT = "UK_Legislation_With_Azure_Links.csv"

START_YEAR = 1200
END_YEAR = 2025

# CHANGE: Now define ONLY the document types you WANT to process
REQUIRED_DOCUMENT_TYPES = {
    "UnitedKingdomPrivateOrPersonalAct"
    # "UnitedKingdomMinisterialOrder"
    # "UKLocalAct",
    # "UKStatutoryInstrument",
    # "NorthernIrelandAct",
    # "ScotlandAct",
    # "WalesAct",
    # "NorthernIrelandStatutoryRule",
    # Add more types here if needed
    # Example: "ChurchOfEnglandMeasure", etc.
}

MAX_PROCESSES = 6
THREADS_PER_PROCESS = 8

# NOTE: Your connection string seems incomplete/insecure in the original
# Make sure to keep the full real one in environment variables in production!
AZURE_CONNECTION_STRING = " "
AZURE_CONTAINER_NAME = "legislation-pdfs"

REQUEST_TIMEOUT = 60

# ==========================
# LOGGING
# ==========================

logging.basicConfig(
    filename="upload_legislation.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)

# ==========================
# UTILS
# ==========================

def safe_filename(url):
    return os.path.basename(urlparse(url).path)

def download_pdf(url):
    try:
        r = requests.get(url, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        return r.content
    except Exception as e:
        logger.error(f"PDF download failed: {url} | {e}")
        return None

def is_completed(doc_type):
    """
    A document type is considered completed if its CSV exists and is non-empty
    """
    path = os.path.join(OUTPUT_DIR, f"{doc_type}.csv")
    if not os.path.exists(path):
        return False

    try:
        df = pd.read_csv(path)
        return not df.empty
    except Exception:
        return False

def chunked(iterable, size):
    it = iter(iterable)
    while True:
        chunk = list(islice(it, size))
        if not chunk:
            break
        yield chunk

# ==========================
# WORKER
# ==========================

def process_document_type(doc_type, df_subset):
    logger.info(f"[START] {doc_type} | Records: {len(df_subset)}")

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    blob_service = BlobServiceClient.from_connection_string(AZURE_CONNECTION_STRING)
    container = blob_service.get_container_client(AZURE_CONTAINER_NAME)

    output_rows = []

    def handle_row(row):
        pdf_url = row.get("pdf_link")
        if not isinstance(pdf_url, str) or not pdf_url.startswith("http"):
            return None

        year = int(row["year"])
        filename = safe_filename(pdf_url)
        blob_path = f"{doc_type}/{year}/{filename}"
        blob_client = container.get_blob_client(blob_path)

        try:
            if not blob_client.exists():
                pdf = download_pdf(pdf_url)
                if not pdf:
                    return None
                blob_client.upload_blob(pdf, overwrite=True)
        except Exception as e:
            logger.error(f"[{doc_type}] Upload failed | {pdf_url} | {e}")
            return None

        return {
            "id": row["id"],
            "title": row["title"],
            "updated": row["updated"],
            "published": row["published"],
            "document_type": doc_type,
            "year": year,
            "number": row["number"],
            "isbn": row["isbn"],
            "subject": row["subject"],
            "summary": row["summary"],
            "azure_pdf_link": blob_client.url
        }

    with ThreadPoolExecutor(max_workers=THREADS_PER_PROCESS) as executor:
        futures = [executor.submit(handle_row, row) for _, row in df_subset.iterrows()]
        for f in tqdm(as_completed(futures), total=len(futures), desc=doc_type):
            res = f.result()
            if res:
                output_rows.append(res)

    if output_rows:
        out_path = os.path.join(OUTPUT_DIR, f"{doc_type}.csv")
        pd.DataFrame(output_rows).to_csv(out_path, index=False)
        logger.info(f"[COMPLETED] {doc_type} | Rows: {len(output_rows)}")
    else:
        logger.warning(f"[EMPTY] {doc_type} | No valid rows")

# ==========================
# MAIN
# ==========================

def main():
    logger.info("========== INGESTION STARTED ==========")

    if not os.path.exists(INPUT_CSV):
        logger.error(f"Input CSV not found: {INPUT_CSV}")
        return

    df = pd.read_csv(INPUT_CSV, low_memory=False)

    # Filter by year
    df = df[(df["year"] >= START_YEAR) & (df["year"] <= END_YEAR)]

    # CHANGE: Only keep REQUIRED document types
    df = df[df["document_type"].isin(REQUIRED_DOCUMENT_TYPES)]

    if df.empty:
        logger.warning("No records match the required document types and year range.")
        return

    all_types = sorted(df["document_type"].dropna().unique().tolist())

    # Skip already completed types
    completed = [dt for dt in all_types if is_completed(dt)]
    pending = [dt for dt in all_types if dt not in completed]

    logger.info(f"Required document types  : {len(REQUIRED_DOCUMENT_TYPES)}")
    logger.info(f"Matching types in data   : {len(all_types)}")
    logger.info(f"Already completed (skip) : {len(completed)}")
    logger.info(f"Pending ingestion        : {len(pending)}")
    logger.info(f"Pending list             : {pending}")

    # Process in batches using multiprocessing
    for batch in chunked(pending, MAX_PROCESSES):
        processes = []
        for doc_type in batch:
            subset = df[df["document_type"] == doc_type].copy()
            if subset.empty:
                continue
            p = Process(target=process_document_type, args=(doc_type, subset))
            p.start()
            processes.append(p)

        for p in processes:
            p.join()

    # ==========================
    # MERGE ALL OUTPUTS
    # ==========================

    logger.info("Merging all output CSVs...")
    frames = []

    for f in os.listdir(OUTPUT_DIR):
        if f.endswith(".csv"):
            file_path = os.path.join(OUTPUT_DIR, f)
            try:
                df_out = pd.read_csv(file_path)
                if not df_out.empty:
                    frames.append(df_out)
            except Exception as e:
                logger.warning(f"Failed to read {f}: {e}")

    if frames:
        final_df = pd.concat(frames, ignore_index=True)
        final_df.to_csv(FINAL_OUTPUT, index=False)
        logger.info(f"FINAL OUTPUT CREATED: {FINAL_OUTPUT} | Total rows: {len(final_df)}")
    else:
        logger.error("No data found to merge")

    logger.info("========== INGESTION FINISHED ==========")

if __name__ == "__main__":
    main()