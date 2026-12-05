"""Endpoints the browser uses to measure Wi-Fi speed during a check-in.

The client times how long it takes to download and upload a known number of
bytes. Payloads are random so nothing along the way can compress them.
"""
import os
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from . import ratelimit

router = APIRouter(prefix="/speedtest", tags=["speedtest"],
                   dependencies=[Depends(ratelimit.limiter(ratelimit.SPEEDTEST))])

MAX_DOWNLOAD_BYTES = 25_000_000
MAX_UPLOAD_BYTES = 10_000_000
CHUNK = 64 * 1024
NO_STORE = {"Cache-Control": "no-store", "Content-Encoding": "identity"}


@router.get("/download")
def download(bytes: int = Query(1_000_000, gt=0, le=MAX_DOWNLOAD_BYTES)):
    # One random block reused across chunks: cheap to generate, still incompressible.
    block = os.urandom(min(CHUNK, bytes))

    def body():
        remaining = bytes
        while remaining > 0:
            n = min(len(block), remaining)
            yield block[:n]
            remaining -= n

    return StreamingResponse(body(), media_type="application/octet-stream",
                             headers={**NO_STORE, "Content-Length": str(bytes)})


@router.post("/upload")
async def upload(request: Request):
    start = time.perf_counter()
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"Upload limit is {MAX_UPLOAD_BYTES} bytes")
    return {"bytes": received, "server_seconds": round(time.perf_counter() - start, 4)}
