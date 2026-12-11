import io
import zipfile

from fastapi.testclient import TestClient

from pdf_image_catalog.server import create_app


def test_workbench_serves_the_sample_catalog(tmp_path):
    client = TestClient(create_app(tmp_path))
    page = client.get("/")
    assert page.status_code == 200
    assert "Textbook figures" in page.text

    created = client.post("/api/catalog/sample")
    assert created.status_code == 200
    body = created.json()
    catalog = body["catalog"]
    assert catalog["summary"]["figure_count"] == 5
    cell = catalog["chapters"][0]["images"][0]
    image = client.get("/api/jobs/" + body["job_id"] + "/file", params={"path": cell["file"]})
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/")
    listing = client.get(
        "/api/jobs/" + body["job_id"] + "/file",
        params={"path": "catalog.json"},
    )
    assert listing.status_code == 200

    escaped = client.get(
        "/api/jobs/" + body["job_id"] + "/file",
        params={"path": "../source.pdf"},
    )
    assert escaped.status_code == 404
    assert client.get("/api/jobs/not-a-job/file", params={"path": "catalog.json"}).status_code == 404

    archive = client.get(body["download_url"])
    assert archive.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(archive.content)).namelist()
    assert "catalog.json" in names
    assert cell["file"] in names


def test_upload_rejects_a_non_pdf(tmp_path):
    client = TestClient(create_app(tmp_path), raise_server_exceptions=False)
    response = client.post(
        "/api/catalog",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 400
    assert "PDF" in response.json()["error"]
