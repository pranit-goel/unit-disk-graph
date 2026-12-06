"""FastAPI adapter for deploying the existing UDG API on Vercel.

The graph algorithms and endpoint implementations remain in server.py and
the existing Python modules. This file only adapts HTTP requests to them.
"""

import os
from typing import Any

from fastapi import Body, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import server


# Vercel Functions have an ephemeral writable /tmp directory. Use it for the
# current JSON store so writes do not fail on the read-only application bundle.
# This is NOT durable storage: data may disappear on cold starts or on another
# function instance. Configure UDG_FORBIDDEN_STORE_PATH only when pointing at
# a genuinely persistent mounted store.
store_path = os.environ.get(
    "UDG_FORBIDDEN_STORE_PATH",
    os.path.join("/tmp", "udg_forbidden_graphs.json"),
)
server.STORE.path = store_path
server.STORE.load()

app = FastAPI(title="Unit Disk Graph API")

allowed_origins = [
    origin.strip()
    for origin in os.environ.get("UDG_ALLOWED_ORIGIN", "*").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins or ["*"],
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(server.ApiError)
async def api_error_handler(_request: Request, exc: server.ApiError):
    return JSONResponse(status_code=exc.status, content={"error": exc.message})


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    return server.get_config({})


@app.post("/api/udg/make")
def make_udg(body: dict[str, Any] = Body(default={})):
    return server.udg_make(body)


@app.post("/api/udg/place")
def place_udg(body: dict[str, Any] = Body(default={})):
    return server.udg_place(body)


@app.get("/api/forbidden")
def forbidden_list():
    return server.forbidden_list({})


@app.post("/api/forbidden")
def forbidden_add(body: dict[str, Any] = Body(default={})):
    return server.forbidden_add(body)


@app.post("/api/forbidden/check")
def forbidden_check(body: dict[str, Any] = Body(default={})):
    return server.forbidden_check(body)


@app.patch("/api/forbidden/{index}")
def forbidden_rename(index: int, body: dict[str, Any] = Body(default={})):
    return server.forbidden_rename(body, str(index))


@app.delete("/api/forbidden/{index}")
def forbidden_remove(index: int):
    return server.forbidden_remove({}, str(index))


@app.post("/api/graph/serialize")
def graph_serialize(body: dict[str, Any] = Body(default={})):
    return server.graph_serialize(body)


@app.post("/api/graph/parse")
def graph_parse(body: dict[str, Any] = Body(default={})):
    return server.graph_parse(body)
