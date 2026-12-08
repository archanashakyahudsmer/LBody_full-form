from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from processor import process_pdf, TaggingError

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
logger = logging.getLogger("lbody_span_tagger")
app = FastAPI(title="LBody Span ActualText PDF Tagger")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

MAX_UPLOAD = 50 * 1024 * 1024


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.post("/api/tag")
async def tag_pdf(file: UploadFile = File(...)):
    filename = file.filename or "input.pdf"
    if Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(400, "Please upload a PDF file.")

    data = await file.read()
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Maximum upload size is 50 MB.")

    workdir = Path(tempfile.mkdtemp(prefix="lbody_span_"))
    input_path = workdir / Path(filename).name
    output_path = workdir / f"{input_path.stem}_tagged.pdf"
    input_path.write_bytes(data)

    try:
        report = process_pdf(input_path, output_path)
    except TaggingError as exc:
        logger.warning("PDF tagging rejected for %s: %s", filename, exc)
        raise HTTPException(422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected PDF tagging failure for %s", filename)
        raise HTTPException(
            500,
            detail=f"PDF processing failed: {type(exc).__name__}: {exc}",
        ) from exc

    return FileResponse(
        output_path,
        media_type="application/pdf",
        filename=output_path.name,
        headers={
            "X-LBody-Processed": str(report["lbody_processed"]),
            "Access-Control-Expose-Headers": "X-LBody-Processed",
        },
        background=None,
    )


@app.get("/health")
def health():
    return {"status": "ok"}
