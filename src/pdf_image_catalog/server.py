"""Local workbench around catalog_pdf.

The page is a thin client. The extraction logic lives in the library, which
is what another team should copy or call.
"""

from __future__ import annotations

import re
import tempfile
import uuid
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from pdf_image_catalog.models import CatalogError
from pdf_image_catalog.pipeline import catalog_pdf
from pdf_image_catalog.sample import build_sample_pdf

MAX_BYTES = 200 * 1024 * 1024
_JOB_ID = re.compile(r"^[a-f0-9]{32}$")
_WEB_ROOT = Path(__file__).resolve().parent / "web"


def create_app(job_root: Path | None = None) -> FastAPI:
    root = job_root or Path(tempfile.gettempdir()) / "pdf-image-catalog"
    root.mkdir(parents=True, exist_ok=True)
    app = FastAPI(title="Textbook figures")

    @app.exception_handler(CatalogError)
    async def _catalog_error(_request, exc: CatalogError):
        return JSONResponse({"error": str(exc)}, status_code=400)

    @app.get("/")
    def index():
        return FileResponse(_WEB_ROOT / "index.html")

    @app.post("/api/catalog")
    async def catalog_upload(file: UploadFile = File(...)):
        data = await file.read()
        if len(data) > MAX_BYTES:
            raise CatalogError("That PDF is larger than 200 MB.")
        if not data.startswith(b"%PDF"):
            raise CatalogError("Upload a PDF textbook.")
        return _run(root, data, file.filename or "textbook.pdf")

    @app.post("/api/catalog/sample")
    def catalog_sample():
        return _run(root, build_sample_pdf(), "sample-textbook.pdf")

    @app.get("/api/jobs/{job_id}/file")
    def job_file(job_id: str, path: str = Query(...)):
        return FileResponse(_safe_file(root, job_id, path))

    @app.get("/api/jobs/{job_id}/download")
    def download(job_id: str):
        archive = _job_dir(root, job_id) / "textbook-figures.zip"
        if not archive.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(
            archive,
            media_type="application/zip",
            filename="textbook-figures.zip",
        )

    return app


def _run(root: Path, data: bytes, filename: str) -> dict:
    job_id = uuid.uuid4().hex
    job = root / job_id
    catalog_dir = job / "catalog"
    job.mkdir(parents=True)
    (job / "source.pdf").write_bytes(data)
    try:
        catalog = catalog_pdf(job / "source.pdf", catalog_dir)
    except CatalogError:
        raise
    except Exception as exc:
        raise CatalogError(f"Could not read this PDF ({exc.__class__.__name__}).") from exc
    archive = job / "textbook-figures.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(catalog_dir.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(catalog_dir).as_posix())
    return {
        "job_id": job_id,
        "download_url": f"/api/jobs/{job_id}/download",
        "source_name": Path(filename).name,
        "catalog": catalog,
    }


def _job_dir(root: Path, job_id: str) -> Path:
    if not _JOB_ID.fullmatch(job_id):
        raise HTTPException(status_code=404)
    job = (root / job_id).resolve()
    if not job.is_dir() or job.parent != root.resolve():
        raise HTTPException(status_code=404)
    return job


def _safe_file(root: Path, job_id: str, relative: str) -> Path:
    catalog = (_job_dir(root, job_id) / "catalog").resolve()
    if not catalog.is_dir():
        raise HTTPException(status_code=404)
    target = (catalog / relative).resolve()
    try:
        target.relative_to(catalog)
    except ValueError:
        raise HTTPException(status_code=404) from None
    if not target.is_file():
        raise HTTPException(status_code=404)
    return target
