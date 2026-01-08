# import os
# import requests
# import pandas as pd
# from tqdm import tqdm
# from concurrent.futures import ThreadPoolExecutor, as_completed
# from azure.storage.blob import BlobServiceClient
# from urllib.parse import urlparse
# import logging

# # ==========================
# # CONFIGURATION
# # ==========================

# INPUT_CSV = "UK_Legislation_Data_full.csv"
# OUTPUT_DIR = "outputs-single"
# FINAL_OUTPUT = "UK_Legislation_Single_Type.csv"

# START_YEAR = 1200
# END_YEAR = 2025

# # 👉 SINGLE document type ONLY
# DOCUMENT_TYPE = "GreatBritainAct"

# THREADS = 20  # Ideal for i5 + 16GB RAM (IO bound)


# AZURE_CONTAINER_NAME = "legislation-pdfs-test"

# REQUEST_TIMEOUT = 60

# os.makedirs(OUTPUT_DIR, exist_ok=True)

# # ==========================
# # LOGGING
# # ==========================

# logging.basicConfig(
#     filename="upload_legislation_single.log",
#     level=logging.INFO,
#     format="%(asctime)s | %(levelname)s | %(message)s"
# )
# logger = logging.getLogger(__name__)

# # ==========================
# # UTILS
# # ==========================

# def safe_filename(url: str) -> str:
#     return os.path.basename(urlparse(url).path)

# def download_pdf(url: str) -> bytes | None:
#     try:
#         r = requests.get(url, timeout=REQUEST_TIMEOUT)
#         r.raise_for_status()
#         return r.content
#     except Exception as e:
#         logger.error(f"Download failed: {url} | {e}")
#         return None

# # ==========================
# # MAIN WORKER
# # ==========================

# def main():
#     logger.info(f"========== START | {DOCUMENT_TYPE} ==========")

#     if not os.path.exists(INPUT_CSV):
#         logger.error(f"Input CSV not found: {INPUT_CSV}")
#         return

#     # Fast CSV load
#     df = pd.read_csv(INPUT_CSV, low_memory=False)

#     # Filter early (critical for speed)
#     df = df[
#         (df["year"].between(START_YEAR, END_YEAR)) &
#         (df["document_type"] == DOCUMENT_TYPE)
#     ]

#     if df.empty:
#         logger.warning("No records found for this document type.")
#         return

#     logger.info(f"Records to process: {len(df)}")

#     # Azure client (reuse once)
#     blob_service = BlobServiceClient.from_connection_string(AZURE_CONNECTION_STRING)
#     container = blob_service.get_container_client(AZURE_CONTAINER_NAME)

#     output_rows = []

#     def handle_row(row):
#         pdf_url = row.pdf_link
#         if not isinstance(pdf_url, str) or not pdf_url.startswith("http"):
#             return None

#         year = int(row.year)
#         filename = safe_filename(pdf_url)
#         blob_path = f"{DOCUMENT_TYPE}/{year}/{filename}"
#         blob_client = container.get_blob_client(blob_path)

#         try:
#             if not blob_client.exists():
#                 pdf = download_pdf(pdf_url)
#                 if not pdf:
#                     return None
#                 blob_client.upload_blob(pdf, overwrite=True)
#         except Exception as e:
#             logger.error(f"Upload failed | {pdf_url} | {e}")
#             return None

#         return {
#             "id": row.id,
#             "title": row.title,
#             "updated": row.updated,
#             "published": row.published,
#             "document_type": DOCUMENT_TYPE,
#             "year": year,
#             "number": row.number,
#             "isbn": row.isbn,
#             "subject": row.subject,
#             "summary": row.summary,
#             "azure_pdf_link": blob_client.url
#         }

#     # ==========================
#     # THREADED EXECUTION
#     # ==========================

#     with ThreadPoolExecutor(max_workers=THREADS) as executor:
#         futures = [
#             executor.submit(handle_row, row)
#             for row in df.itertuples(index=False)
#         ]

#         for f in tqdm(as_completed(futures), total=len(futures), desc=DOCUMENT_TYPE):
#             res = f.result()
#             if res:
#                 output_rows.append(res)

#     # ==========================
#     # SAVE OUTPUT
#     # ==========================

#     if output_rows:
#         out_path = os.path.join(OUTPUT_DIR, f"{DOCUMENT_TYPE}.csv")
#         pd.DataFrame(output_rows).to_csv(out_path, index=False)
#         logger.info(f"Saved {len(output_rows)} rows → {out_path}")

#         # optional final copy
#         # pd.DataFrame(output_rows).to_csv(FINAL_OUTPUT, index=False)
#         final_df = pd.DataFrame(output_rows)

#         if not final_df.empty:
#             write_header = not os.path.exists(FINAL_OUTPUT)

#             final_df.to_csv(
#                 FINAL_OUTPUT,
#                 mode="a",
#                 header=write_header,
#                 index=False
#             )

#             logger.info(
#                 f"Appended {len(final_df)} rows → {FINAL_OUTPUT}"
#             )

#     else:
#         logger.warning("No valid rows processed.")

#     logger.info("========== FINISHED ==========")

# if __name__ == "__main__":
#     main()

import os
import requests
import pandas as pd
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
from azure.storage.blob import BlobServiceClient
from urllib.parse import urlparse
import logging
import re

# ==========================
# CONFIGURATION
# ==========================

INPUT_CSV = "UK_Legislation_Data_full.csv"
OUTPUT_DIR = "outputs-single"
FINAL_OUTPUT = "UK_Legislation_Single_Type.csv"

START_YEAR = 1200
END_YEAR = 2025

# 👉 SINGLE document type ONLY
DOCUMENT_TYPE = "GreatBritainAct"

THREADS = 20  # Good for IO-bound task


AZURE_CONTAINER_NAME = "legislation-pdfs-test"

REQUEST_TIMEOUT = 60

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==========================
# LOGGING
# ==========================

logging.basicConfig(
    filename="upload_legislation_single.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)

# ==========================
# UTILS
# ==========================

def safe_filename_part(text: str, max_len: int = 100) -> str:
    """Clean string for use in filename"""
    if not isinstance(text, str):
        return "unknown"
    # Remove invalid chars
    text = re.sub(r'[<>:"/\\|?*\x00-\x1F]', '_', text.strip())
    # Truncate
    if len(text) > max_len:
        text = text[:max_len]
    return text

def make_unique_filename(row):
    """Create unique, readable filename using number + title"""
    # Primary: chapter number (most reliable unique key)
    chapter = getattr(row, "number", None)
    if chapter is not None and str(chapter).strip() and str(chapter).strip().lower() != "nan":
        chapter = str(chapter).strip()
        prefix = chapter
    else:
        # Fallback: use part of title
        title_part = safe_filename_part(getattr(row, "title", "no_title"), max_len=80)
        prefix = title_part

    # Add cleaned title for readability
    title_clean = safe_filename_part(getattr(row, "title", "untitled"), max_len=120)

    return f"{prefix}_{title_clean}.pdf"

def download_pdf(url: str) -> bytes | None:
    try:
        r = requests.get(url, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        return r.content
    except Exception as e:
        logger.error(f"Download failed: {url} | {e}")
        return None

# ==========================
# MAIN WORKER
# ==========================

def main():
    logger.info(f"========== START | {DOCUMENT_TYPE} ==========")

    if not os.path.exists(INPUT_CSV):
        logger.error(f"Input CSV not found: {INPUT_CSV}")
        return

    df = pd.read_csv(INPUT_CSV, low_memory=False)

    df = df[
        (df["year"].between(START_YEAR, END_YEAR)) &
        (df["document_type"] == DOCUMENT_TYPE)
    ]

    if df.empty:
        logger.warning("No records found for this document type.")
        return

    logger.info(f"Records to process: {len(df)}")

    blob_service = BlobServiceClient.from_connection_string(AZURE_CONNECTION_STRING)
    container = blob_service.get_container_client(AZURE_CONTAINER_NAME)

    output_rows = []

    def handle_row(row):
        pdf_url = getattr(row, "pdf_link", None)
        if not isinstance(pdf_url, str) or not pdf_url.startswith("http"):
            return None

        try:
            year = int(row.year)
        except (ValueError, TypeError):
            logger.warning(f"Invalid year for row: {row}")
            return None

        unique_filename = make_unique_filename(row)
        blob_path = f"{DOCUMENT_TYPE}/{year}/{unique_filename}"
        blob_client = container.get_blob_client(blob_path)

        try:
            if blob_client.exists():
                logger.info(f"[SKIP] Already exists: {blob_path}")
            else:
                logger.info(f"[DOWNLOAD & UPLOAD] {blob_path} ← {pdf_url}")
                pdf = download_pdf(pdf_url)
                if not pdf:
                    return None
                blob_client.upload_blob(pdf, overwrite=True)
                logger.info(f"[SUCCESS] Uploaded {len(pdf)/1024/1024:.2f} MB")

            return {
                "id": row.id,
                "title": row.title,
                "updated": row.updated,
                "published": row.published,
                "document_type": DOCUMENT_TYPE,
                "year": year,
                "number": row.number,
                "isbn": row.isbn,
                "subject": row.subject,
                "summary": row.summary,
                "azure_pdf_link": blob_client.url
            }
        except Exception as e:
            logger.error(f"Failed | {pdf_url} | {e}")
            return None

    with ThreadPoolExecutor(max_workers=THREADS) as executor:
        futures = [executor.submit(handle_row, row) for row in df.itertuples(index=False)]

        for f in tqdm(as_completed(futures), total=len(futures), desc=DOCUMENT_TYPE):
            res = f.result()
            if res:
                output_rows.append(res)

    # ==========================
    # SAVE OUTPUT
    # ==========================

    if output_rows:
        out_path = os.path.join(OUTPUT_DIR, f"{DOCUMENT_TYPE}.csv")
        pd.DataFrame(output_rows).to_csv(out_path, index=False)
        logger.info(f"Saved {len(output_rows)} rows → {out_path}")

        # Append to combined file
        final_df = pd.DataFrame(output_rows)
        write_header = not os.path.exists(FINAL_OUTPUT)
        final_df.to_csv(FINAL_OUTPUT, mode="a", header=write_header, index=False)
        logger.info(f"Appended to {FINAL_OUTPUT}")
    else:
        logger.warning("No valid rows processed.")

    logger.info("========== FINISHED ==========")

if __name__ == "__main__":
    main()