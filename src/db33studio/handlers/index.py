"""Serve the compiled web UI and the API metadata endpoint.

The Svelte app lives in ``web/`` and is compiled into ``src/db33studio/webui``
by ``python scripts/build_ui.py`` (the staged directory is gitignored build
output that ships inside the wheel). This router serves that directory at the
site root and falls back to ``index.html`` for unknown non-API paths, so deep
links and page reloads keep working for the single-page app.

The application version used to be returned by ``GET /``; it now lives at
``GET /api/info``. Unknown ``/api`` paths answer with JSON, never HTML.
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .. import __version__
from ..lib.response import StandardResponse

router = APIRouter()

WEBUI_DIR = Path(__file__).resolve().parents[1] / "webui"

INDEX_FILE = "index.html"
ASSETS_DIR = "assets"

INDEX_HEADERS = {"Cache-Control": "no-cache"}
ASSET_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}

BUILD_HINT = (
    "The web UI is not built. Run `python scripts/build_ui.py` "
    "(or reinstall the db33studio package)."
)


def _json_error(status_code: int, errcode: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"errcode": errcode, "message": message},
    )


def _index_response() -> FileResponse:
    index = WEBUI_DIR / INDEX_FILE
    if not index.is_file():
        raise _json_error(503, "UINotBuilt", BUILD_HINT)
    return FileResponse(index, media_type="text/html", headers=INDEX_HEADERS)


def _ui_path(full_path: str) -> Path:
    """Resolve a request path inside WEBUI_DIR, rejecting path traversal."""
    root = WEBUI_DIR.resolve()
    candidate = (root / full_path).resolve()
    if not candidate.is_relative_to(root):
        raise _json_error(404, "NotFound", f"Invalid path: /{full_path}")
    return candidate


def _file_headers(path: Path) -> dict[str, str]:
    if ASSETS_DIR in path.relative_to(WEBUI_DIR.resolve()).parts:
        return ASSET_HEADERS
    return INDEX_HEADERS


@router.get("/api/info")
async def info():
    return StandardResponse(
        "ok", data={"name": "db33studio", "version": __version__}
    ).success()


@router.api_route(
    "/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False
)
async def serve_ui(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise _json_error(404, "NotFound", f"Unknown API route: /{full_path}")

    if not full_path:
        return _index_response()

    file = _ui_path(full_path)
    if file.is_file():
        return FileResponse(file, headers=_file_headers(file))

    # Unknown static path: hand it to the SPA (or report the build hint).
    return _index_response()
