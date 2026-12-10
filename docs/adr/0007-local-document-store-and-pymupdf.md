# 0007. Keep uploads in a local document store and read PDFs with PyMuPDF

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #4

## Context

No connected system supplies case documents, so investigators upload records by hand: invoices, attendance logs, payment exports. The AI and the investigator must be able to cite a specific page, and a document must never be readable from another case. Uploaded files are untrusted: they can be renamed binaries, damaged, password-protected, or contain text written to manipulate the AI. Options for PDF text were PyMuPDF, pypdf and pdfminer.six; options for storage were SQLite blobs, a local folder, or object storage.

## Decision

- **Storage:** originals sit behind a `DocumentStore` interface (`save`, `open`, `delete` by case and document ID). The prototype's `LocalDocumentStore` writes `<root>/<case_id>/<document_id>.original` under `INVESTIGATOR_DOCUMENTS_DIR` (default `.local/documents`).
  - Paths come only from validated IDs, never from the browser's file name.
  - The app refuses to start if the store is inside the built UI folder.
- **Metadata:** SQLite holds the metadata and extracted page text (migration `0401`). Document IDs are numbered per case (`doc-1`, `doc-2`) and every query includes the case ID, so `D:C1050:doc-1:p2` is stable and cannot resolve on another case.
- **Intake:** accept PDF, TXT, CSV, PNG and JPG up to 10 MB and 20 pages.
  - The file's bytes must match its extension.
  - Encrypted, damaged and non-UTF-8 files are rejected with a reason.
  - The same file uploaded twice on a case returns the first record (HTTP 200, `duplicate: true`).
- **Extraction:** **PyMuPDF** extracts text per PDF page. There is no OCR in this PR. Pages without text, and images, are stored and labeled **Text not extracted: needs live mode**, so nothing claims an unread page was read. Text files are split into pages of at most 20,000 characters.
- **Claim-number check:** the text is searched for claim numbers shaped like the case's own (for example `LTC-2034786` matches `LTC-#######`). Any other number becomes a warning.
- **Effect on the case:** uploads are labeled investigator-supplied and unverified. They never change an assessment, review status or safety hold.

## Consequences

- PyMuPDF is AGPL-3.0 (or commercial). That fits this public, open-source prototype. A closed-source deployment would need a commercial license or a switch to pypdf, behind the same extraction function.
- Image and scanned-page reading waits for live mode (model vision) in a later PR.
- The whole upload is parsed before the size check runs, which is acceptable for a local prototype. Put a request-size limit at the proxy before exposing it more widely.
- Swapping in an insurer document system means writing another `DocumentStore`. Routes, citations and metadata stay the same.
