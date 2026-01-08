import os
import requests
import pandas as pd
from tqdm import tqdm
from multiprocessing import Process
from concurrent.futures import ThreadPoolExecutor, as_completed
from azure.storage.blob import BlobServiceClient
from urllib.parse import urlparse
import logging

# ==========================
# CONFIGURATION
# ==========================

INPUT_CSV = "UK_Legislation_Data_full.csv"
OUTPUT_DIR = "outputs"
FINAL_OUTPUT = "UK_Legislation_With_Azure_Links.csv"

START_YEAR = 1200
END_YEAR = 2025

SKIP_DOCUMENT_TYPES = {
    "EuropeanUnionRegulation",
    "EuropeanUnionDecision",
    "EuropeanUnionDirective"
}

MAX_PROCESSES = 6
THREADS_PER_PROCESS = 8

AZURE_CONNECTION_STRING =""
AZURE_CONTAINER_NAME = "legislation-pdfs"

REQUEST_TIMEOUT = 60

# ==========================
# LOGGING SETUP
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
        logger.error(f"Failed to download PDF: {url} | {e}")
        return None

# ==========================
# WORKER FUNCTION
# ==========================

def process_document_type(doc_type, df_subset):
    logger.info(f"[START] Processing document type: {doc_type} | Records: {len(df_subset)}")

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    blob_service = BlobServiceClient.from_connection_string(
        AZURE_CONNECTION_STRING
    )
    container = blob_service.get_container_client(AZURE_CONTAINER_NAME)

    output_rows = []

    def handle_row(row):
        pdf_url = row.get("pdf_link")
        if not isinstance(pdf_url, str) or not pdf_url.startswith("http"):
            logger.warning(f"Skipping invalid PDF URL for ID {row.get('id')}")
            return None

        year = int(row["year"])
        filename = safe_filename(pdf_url)
        blob_path = f"{doc_type}/{year}/{filename}"
        blob_client = container.get_blob_client(blob_path)

        try:
            if not blob_client.exists():
                pdf_bytes = download_pdf(pdf_url)
                if pdf_bytes:
                    blob_client.upload_blob(pdf_bytes)
                else:
                    return None
        except Exception as e:
            logger.error(f"Azure upload failed for {pdf_url} | {e}")
            return None

        azure_pdf_url = blob_client.url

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
            "azure_pdf_link": azure_pdf_url
        }

    with ThreadPoolExecutor(max_workers=THREADS_PER_PROCESS) as executor:
        futures = [executor.submit(handle_row, row) for _, row in df_subset.iterrows()]

        for f in tqdm(as_completed(futures), total=len(futures), desc=doc_type):
            result = f.result()
            if result:
                output_rows.append(result)

    if output_rows:
        output_df = pd.DataFrame(output_rows)
        out_file = os.path.join(OUTPUT_DIR, f"{doc_type}.csv")
        output_df.to_csv(out_file, index=False)
        logger.info(f"[DONE] {doc_type} | Saved: {out_file}")
    else:
        logger.warning(f"No valid rows for document type: {doc_type}")

# ==========================
# MAIN
# ==========================

def main():
    logger.info("Starting script...")

    if not os.path.exists(INPUT_CSV):
        logger.error(f"Input CSV not found: {INPUT_CSV}")
        return

    logger.info(f"Loading CSV: {INPUT_CSV}")
    df = pd.read_csv(INPUT_CSV)

    logger.info(f"Filtering years: {START_YEAR} - {END_YEAR}")
    df = df[(df["year"] >= START_YEAR) & (df["year"] <= END_YEAR)]

    logger.info(f"Removing skipped document types: {SKIP_DOCUMENT_TYPES}")
    df = df[~df["document_type"].isin(SKIP_DOCUMENT_TYPES)]

    document_types = df["document_type"].dropna().unique().tolist()
    logger.info(f"Unique document types found: {len(document_types)}")

    processes = []

    for doc_type in document_types[:MAX_PROCESSES]:
        subset = df[df["document_type"] == doc_type].copy()
        p = Process(target=process_document_type, args=(doc_type, subset))
        p.start()
        processes.append(p)

    for p in processes:
        p.join()

    logger.info("Merging output CSVs...")
    all_outputs = []
    for f in os.listdir(OUTPUT_DIR):
        if f.endswith(".csv"):
            path = os.path.join(OUTPUT_DIR, f)
            df_out = pd.read_csv(path)
            if not df_out.empty:
                all_outputs.append(df_out)
            else:
                logger.warning(f"Skipping empty CSV: {f}")

    if all_outputs:
        final_df = pd.concat(all_outputs, ignore_index=True)
        final_df.to_csv(FINAL_OUTPUT, index=False)
        logger.info(f"FINAL OUTPUT CREATED: {FINAL_OUTPUT}")
    else:
        logger.error("No CSV outputs found to merge. Exiting without final output.")

if __name__ == "__main__":
    main()
