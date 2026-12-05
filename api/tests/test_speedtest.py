from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_download_returns_exact_byte_count_uncached():
    r = client.get("/speedtest/download", params={"bytes": 200_000})
    assert r.status_code == 200
    assert len(r.content) == 200_000
    assert r.headers["cache-control"] == "no-store"


def test_download_size_is_capped():
    assert client.get("/speedtest/download", params={"bytes": 10**9}).status_code == 422
    assert client.get("/speedtest/download", params={"bytes": 0}).status_code == 422


def test_upload_counts_bytes():
    r = client.post("/speedtest/upload", content=b"x" * 123_456)
    assert r.json()["bytes"] == 123_456


def test_upload_size_is_capped():
    assert client.post("/speedtest/upload", content=b"x" * 10_000_001).status_code == 413
