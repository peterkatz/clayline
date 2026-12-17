"""FastAPI shell for Clayline's immutable local workflow.

The server accepts SVG text only from the local browser, performs the complete
pipeline in a worker thread, and returns views derived from the exact prepared
trace that produced the audited G-code.  It intentionally has no configurable
bind address: paste-printer files and artwork stay on this machine.
"""

import asyncio
import base64
import binascii
import hashlib
import hmac
import json
import math
import re
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from clayline import __version__
from clayline import defaults as _defaults
from clayline.emit import DEFAULT_WET_DENSITY_G_CM3, profile_start_charge_e
from clayline.lead_in import LeadInError, LeadInRing, parse_lead_in
from clayline.models import PageMode, PassModel, Point, Profile, ZMode
from clayline.work_cancel import WorkCancelled

_STATIC = Path(__file__).with_name("static")
_REPO_EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
_DEMO_FIXTURE_DIRS = ("gallery",)
_DEMO_FIXTURE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
# The page queues its passes, so nothing should wait here.  This is the backstop.
_SHAPE_LINES_LOCK = threading.Lock()
# Matches the 100-pass cap below: Draw sends one row per design (Pete, 2026-12-06).
_MAX_FILES = 100
_MAX_SVG_BYTES = 8 * 1024 * 1024
_MAX_TOTAL_BYTES = 24 * 1024 * 1024
# A portable pattern carries its original raster uploads in base64 alongside the
# mesh controls. This holds three at the 17 MiB upload limit.
_MAX_REQUEST_BYTES = 72 * 1024 * 1024
# The server is localhost-only, so these bounds exist to catch nonsense —
# never to refuse an artist's real file. Scanned meshes routinely run
# hundreds of MB as ASCII OBJ/PLY (Pete's 892k-triangle scans).
_MAX_MESH_BYTES = 1024 * 1024 * 1024
# A Tessellations wall file: its relief, held to a mesh's bound, and the
# project's settings, held to project-file.js's MAX_WALL_MANIFEST_BYTES
# (requested 2026-12-08).
_MAX_WALL_FILE_BYTES = _MAX_MESH_BYTES + 80 * 1024 * 1024
_MAX_GCODE_BYTES = 64 * 1024 * 1024
# A phone photo, not a scan — nowhere near the mesh bound above.
_MAX_IMAGE_BYTES = 64 * 1024 * 1024


def _limit_label(byte_count: int) -> str:
    """Render a byte bound for error copy — the text derives from the
    constant so the message can never drift from the enforced limit."""

    if byte_count % (1024**3) == 0:
        return f"{byte_count // 1024**3} GiB"
    return f"{byte_count // 1024**2} MiB"


_MAX_SOURCE_NAME_BYTES = 120
_MAX_ARTIFACT_STEM_CHARS = 80
_LOCAL_HOST = "127.0.0.1"
_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
SESSION_COOKIE = "clayline_session"
_MESH_SUFFIXES = {".3mf", ".obj", ".ply", ".stl"}


class UiRequestError(ValueError):
    """Raised when a browser request is invalid or unsafe to execute.

    F9.7: user-facing slice failures carry a structured detail — an artist
    sentence with the numbers and the ways out (``message``), a machine slug
    (``code``), and the raw numbers (``data``).  Programmer errors (malformed
    requests, wrong types) keep a plain-string detail.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 422,
        code: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.data = data

    @property
    def detail(self) -> str | dict[str, Any]:
        if self.code is None:
            return str(self)
        return {"message": str(self), "code": self.code, "data": self.data or {}}


def create_app(
    *,
    desktop_token: str | None = None,
    desktop_origin: str | None = None,
) -> Any:
    """Create the optional local FastAPI application.

    FastAPI is imported lazily so importing :mod:`clayline` never requires the
    ``ui`` extra.  Desktop mode authenticates every route with a per-launch
    session cookie and requires an exact same-origin header on mutating calls.
    """

    if (desktop_token is None) != (desktop_origin is None):
        raise ValueError("desktop_token and desktop_origin must be provided together")

    try:
        from fastapi import FastAPI, HTTPException, Request
        from fastapi.middleware.trustedhost import TrustedHostMiddleware
        from fastapi.responses import FileResponse, JSONResponse, Response
        from fastapi.staticfiles import StaticFiles
    except ImportError as exc:  # pragma: no cover - exercised by clean-core smoke test
        raise RuntimeError("Clayline UI requires `pip install clayline[ui]`") from exc

    from clayline.webui.weave_session import WeaveSessionManager
    from clayline.webui.weave_work import WeaveWorkManager, run_request_work

    weave_sessions = WeaveSessionManager()
    weave_work = WeaveWorkManager()
    support_estimates = WeaveWorkManager()

    def _resolve_weave_session(request: Any) -> tuple[Any, str, bool]:
        # A single-artist desktop app has exactly one session for the life of
        # the process — there is no second client to isolate. Pin every
        # request to the per-launch desktop token (already the unguessable
        # auth secret) so the mesh/slice/result caches survive regardless of
        # whether the WKWebView round-trips the separate weave cookie; an edit
        # can never land in a fresh empty session and see a phantom "expired"
        # error (Pete 2026-07-22: "it's a Mac app, why is it complaining about
        # web shit"). Browsers keep the opaque-minted cookie session.
        if desktop_token is not None:
            return weave_sessions.resolve_fixed(desktop_token)
        return weave_sessions.resolve(request.cookies.get(_weave_session_cookie()))

    @asynccontextmanager
    async def lifespan(_app: Any) -> Any:
        try:
            yield
        finally:
            weave_work.clear()
            support_estimates.clear()
            weave_sessions.clear()

    app = FastAPI(
        title="Clayline — Ceramic Printing Toolpath Studio (local)",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
    )
    app.mount("/static", StaticFiles(directory=_STATIC), name="static")

    app.state.weave_sessions = weave_sessions
    app.state.weave_work = weave_work
    app.state.support_estimates = support_estimates

    def weave_session_http_error(exc: Any) -> Any:
        messages = {
            "slice": (
                "This session sat idle long enough that the sliced form was cleared. "
                "Slice the form again — your pattern is untouched."
            ),
            "mesh": (
                "This session sat idle long enough that the loaded form was cleared. "
                "Load the mesh again — your settings are untouched."
            ),
            "recipe": (
                "This session sat idle long enough that the restored settings were cleared. "
                "Load the saved G-code again."
            ),
            "prepared": (
                "This session sat idle long enough that the pending final-path check was cleared. "
                "Rebuild the final path."
            ),
            "result": (
                "This session sat idle long enough that the finished file was cleared. "
                "Rebuild the final path before downloading."
            ),
            "session": (
                "This studio session sat idle long enough that its working data was cleared. "
                "Continue from the loaded file."
            ),
        }
        kind = getattr(exc, "kind", "session")
        return HTTPException(
            status_code=404,
            detail={
                "message": messages.get(kind, messages["session"]),
                "code": f"weave_{kind}_expired",
                "data": {"kind": kind},
            },
        )

    @app.middleware("http")
    async def local_security_headers(request: Request, call_next: Any) -> Any:
        if desktop_token is not None:
            supplied = request.cookies.get(SESSION_COOKIE, "")
            if not hmac.compare_digest(supplied, desktop_token):
                response = JSONResponse(
                    {"detail": "desktop session authentication required"},
                    status_code=401,
                )
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    @app.get("/", include_in_schema=False)
    async def index() -> Any:
        return FileResponse(_STATIC / "index.html")

    @app.get("/api/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        # The page stamps the saved project with the version it was saved by.
        return {"status": "ok", "scope": "localhost", "version": __version__}

    @app.get("/api/profiles", include_in_schema=False)
    async def profiles() -> dict[str, list[dict[str, Any]]]:
        from clayline.profiles import available_profiles, load_profile

        rows = []
        for name in available_profiles():
            profile = load_profile(name)
            rows.append(
                {
                    "name": profile.name,
                    "label": _profile_label(profile.name),
                    "facts": _profile_facts(profile.name),
                    "verified": profile.verified,
                    "extrusion_mode": profile.extrusion_mode.value,
                    "virtual_filament_diameter": profile.virtual_filament_diameter,
                    "start_charge_e": profile_start_charge_e(profile),
                    "work_bounds": {
                        "min_x": profile.work_bounds.min_x,
                        "max_x": profile.work_bounds.max_x,
                        "min_y": profile.work_bounds.min_y,
                        "max_y": profile.work_bounds.max_y,
                    },
                    "nozzle_diameters": profile.nozzle_diameters,
                    "default_nozzle_diameter": profile.default_nozzle_diameter,
                }
            )
        return {"profiles": rows}

    @app.get("/api/defaults", include_in_schema=False)
    async def defaults_table() -> dict[str, Any]:
        # F10.5: one shared defaults table; the front end must render these
        # instead of shipping its own numbers.
        return {"schema": "clayline.ui.defaults.v1", "defaults": _defaults.ui_defaults()}

    @app.get("/api/weave/textures", include_in_schema=False)
    async def weave_textures() -> dict[str, Any]:
        """Discover fitted pattern-only textures and their exact provenance."""

        from clayline.textures import load_texture_preset, texture_presets
        from clayline.webui.weave_payload import pattern_payload

        rows = []
        for item in texture_presets():
            rows.append(
                {
                    "slug": item.slug,
                    "label": item.label,
                    "description": item.description,
                    "provenance": item.provenance,
                    "reference_file": item.reference_file,
                    "evidence_path": item.evidence_path,
                    "follow_form_integrated": item.slug == "edge-boost",
                    "pattern": pattern_payload(load_texture_preset(item.slug)),
                }
            )
        return {"schema": "clayline.ui.weave-textures.v1", "presets": rows}

    @app.get("/api/images/catalogue", include_in_schema=False)
    async def images_catalogue() -> dict[str, Any]:
        from clayline.image_relief import image_catalogue

        return {
            "images": [
                {**item, "preview_url": f"/api/images/catalogue/{item['id']}/preview"}
                for item in image_catalogue()
            ]
        }

    @app.get("/api/images/catalogue/{source_id}/preview", include_in_schema=False)
    async def images_catalogue_preview(source_id: str) -> Any:
        from clayline.image_relief import ImageEffect, image_preview_png

        try:
            content = await asyncio.to_thread(
                image_preview_png, ImageEffect(source_id=source_id), repeat=1
            )
            return Response(content=content, media_type="image/png")
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="Image is not in the catalogue") from exc

    @app.post("/api/images/upload", include_in_schema=False)
    async def images_upload(request: Request) -> Any:
        from clayline.image_relief import (
            SOURCE_TOO_LARGE,
            SOURCE_UNREADABLE,
            image_bytes,
            image_edge_mismatch,
            image_from_payload,
            image_info,
            image_is_blank,
            image_to_payload,
        )

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise ValueError("Choose an image to upload")
            image = image_from_payload(
                {
                    "name": payload.get("name", "Uploaded image"),
                    "data_base64": payload.get("data_base64"),
                    "placement": "once",
                }
            )
            await asyncio.to_thread(image_bytes, image)
            if await asyncio.to_thread(image_is_blank, image):
                raise ValueError(SOURCE_UNREADABLE)
            mismatch = await asyncio.to_thread(image_edge_mismatch, image)
            return {
                "image": image_to_payload(image),
                "edge_mismatch": mismatch,
                "info": await asyncio.to_thread(image_info, image),
            }
        except UiRequestError as exc:
            # The request limit's own words are about a slice request.
            detail = SOURCE_TOO_LARGE if exc.status_code == 413 else exc.detail
            raise HTTPException(status_code=exc.status_code, detail=detail) from exc
        except (OSError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/images/preview", include_in_schema=False)
    async def images_preview(request: Request) -> Any:
        from clayline.image_relief import image_from_payload, image_preview_png

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise ValueError("Choose an image to preview")
            image = image_from_payload(payload.get("image"))
            content = await asyncio.to_thread(image_preview_png, image, repeat=1)
            return Response(content=content, media_type="image/png")
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/images/extrusion-preset", include_in_schema=False)
    async def images_extrusion_preset(request: Request) -> Any:
        from clayline.wave import extrusion_preset
        from clayline.weave_models import CurvePoint, Pattern

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict) or not isinstance(payload.get("name"), str):
                raise ValueError("Choose Flat, Ridge boost, or Trough boost")
            # Images use a tonal track whose outward crest is phase zero.
            reference = Pattern(wave=(CurvePoint(0.0, 1.0), CurvePoint(0.5, -1.0)))
            pattern = extrusion_preset(payload["name"], base=reference)
            return {
                "extrusion": [{"u": point.u, "value": point.value} for point in pattern.extrusion]
            }
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Localhost-only demo/verification hook (the server never binds anything
    # but 127.0.0.1): GET /api/demo-slice?fixture=<name> runs the NORMAL slice
    # worker path on examples/gallery/<name>.svg from
    # this repository checkout, with the current shared defaults, and returns
    # the identical /api/slice response.  It only reads the fixture SVG text —
    # no files are written.  In a bundled install without the examples tree it
    # answers 404.
    @app.get("/api/demo-slice", include_in_schema=False)
    async def demo_slice(fixture: str) -> Any:
        try:
            content = await asyncio.to_thread(_demo_slice_response_bytes, fixture)
            return Response(content=content, media_type="application/json")
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/slice", include_in_schema=False)
    async def slice_job(request: Request) -> Any:
        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            content = await asyncio.to_thread(_slice_response_bytes, payload)
            return Response(content=content, media_type="application/json")
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/layout-check", include_in_schema=False)
    async def layout_check(request: Request) -> Any:
        # F9.7: live bed-fit check before slicing — ingest + bounding boxes
        # through the identical sizing/layout code the slice path uses; no
        # planning, no emission.
        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            content = await asyncio.to_thread(_layout_check_response_bytes, payload)
            return Response(content=content, media_type="application/json")
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/svg/examine", include_in_schema=False)
    async def svg_examine(request: Request) -> Any:
        """Sort a file: leave it as it is, or hand back a copy for the page to paint."""

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            content = await asyncio.to_thread(_svg_examine_response_bytes, payload)
            return Response(content=content, media_type="application/json")
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=_MAKE_LINES_FAILED) from exc

    @app.post("/api/svg/make-lines", include_in_schema=False)
    async def svg_make_lines(request: Request) -> Any:
        """Lines from a file and the page's painting of it, as an ordinary SVG."""

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            content = await asyncio.to_thread(_svg_make_lines_response_bytes, payload)
            return Response(content=content, media_type="application/json")
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=_MAKE_LINES_FAILED) from exc

    @app.post("/api/convert-image", include_in_schema=False)
    async def convert_image(request: Request) -> Any:
        """Fallback for a reference photo the browser could not decode itself.

        The draw studio's reference lightbox always tries ``createImageBitmap``
        locally first — in the packaged app that decodes HEIC natively.  Only
        when that fails (typically HEIC in a non-Safari engine) does the photo
        come here to be re-encoded as JPEG with Pillow/pi-heif. It never
        touches a pass or a slice request.
        """

        try:
            body = await _read_image_request(request, required_origin=desktop_origin)
            content = await asyncio.to_thread(_convert_image_to_jpeg, body)
            return Response(content=content, media_type="image/jpeg")
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/weave/mesh", include_in_schema=False)
    async def weave_mesh(request: Request) -> Any:
        """Load one bounded raw mesh without embedding megabytes in JSON."""

        from clayline.webui.weave_session import WeaveCacheLimitError, WeaveSessionError

        try:
            body = await _read_mesh_request(request, required_origin=desktop_origin)
            cache, token, created = _resolve_weave_session(request)
            restore_id = request.query_params.get("restore_id")
            restore_profile = None if not restore_id else cache.get("recipe", restore_id).profile
            started = time.perf_counter()
            mesh, payload = await asyncio.to_thread(
                _load_weave_mesh_payload,
                body,
                dict(request.query_params),
                restore_profile,
            )
            loaded = time.perf_counter()
            mesh_id = weave_sessions.put(token, "mesh", mesh)
            payload["mesh_id"] = mesh_id
            payload["timing_ms"] = {
                "engine": _milliseconds(loaded - started),
                "total": _milliseconds(time.perf_counter() - started),
            }
            response = _json_response(Response, payload)
            _set_weave_cookie(response, token, created=created)
            return response
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc
        except WeaveCacheLimitError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/weave/slice", include_in_schema=False)
    async def weave_slice(request: Request) -> Any:
        from clayline.webui.weave_session import WeaveCacheLimitError, WeaveSessionError

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            cache, token, created = _resolve_weave_session(request)
            mesh = cache.get("mesh", _required_id(payload, "mesh_id"))
            restore_id = payload.get("restore_id")
            restore_recipe = (
                None
                if restore_id is None
                else cache.get("recipe", _required_id(payload, "restore_id"))
            )
            restore_profile = None if restore_recipe is None else restore_recipe.profile
            if restore_recipe is not None and "top_layer" not in payload:
                # The saved job's own top-layer rule, unless the page says one.
                payload = {**payload, "top_layer": restore_recipe.top_layer}
            if restore_recipe is not None and "hollows" not in payload:
                # Likewise the saved job's hollows setting.
                payload = {**payload, "hollows": restore_recipe.hollows}
            started = time.perf_counter()
            sliced, result = await asyncio.to_thread(
                _slice_weave_mesh_payload, mesh, payload, restore_profile
            )
            sliced_at = time.perf_counter()
            result["slice_id"] = weave_sessions.put(token, "slice", sliced)
            result["timing_ms"] = {
                "engine": _milliseconds(sliced_at - started),
                "total": _milliseconds(time.perf_counter() - started),
            }
            response = _json_response(Response, result)
            _set_weave_cookie(response, token, created=created)
            return response
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc
        except WeaveCacheLimitError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/weave/support-analysis", include_in_schema=False)
    async def weave_support_analysis(request: Request) -> Any:
        """Estimate external mesh overhangs without generating decorated paths."""
        from clayline.webui.weave_session import WeaveSessionError

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            cache, token, created = _resolve_weave_session(request)
            sliced = cache.get("slice", _required_id(payload, "slice_id"))
            # Estimates replace only other estimates. Their independent gate
            # lets a quick mesh read coexist with an already running export
            # check, while obsolete reads unwind at their next checkpoint.
            ticket = support_estimates.begin(token, _weave_work_id(payload))
            result = await run_request_work(
                request, ticket, _mesh_support_analysis_payload, sliced, payload
            )
            response = _json_response(Response, result)
            _set_weave_cookie(response, token, created=created)
            return response
        except WorkCancelled as exc:
            raise HTTPException(
                status_code=409, detail={"message": str(exc), "code": "weave_work_cancelled"}
            ) from exc
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc
        except (OSError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/weave/modulate", include_in_schema=False)
    async def weave_modulate(request: Request) -> Any:
        from clayline.weave_workflow import PreparedWeaveResult
        from clayline.webui.weave_session import WeaveCacheLimitError, WeaveSessionError

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            cache, token, created = _resolve_weave_session(request)
            slice_id = _required_id(payload, "slice_id")
            sliced = (
                cache.get_throttled("slice", slice_id)
                if payload.get("quality", "settle") == "settle"
                else cache.get("slice", slice_id, touch=False)
            )
            restore_id = payload.get("restore_id")
            restore_recipe = (
                None
                if restore_id is None
                else cache.get("recipe", _required_id(payload, "restore_id"))
            )
            verify_restore = _boolean(payload, "verify_supported_restore", False)
            if verify_restore and (
                restore_recipe is None or restore_recipe.supported_body_sha256 is None
            ):
                raise UiRequestError("A supported restore requires its saved print file.")
            if verify_restore and sliced.source_sha256 != restore_recipe.source_mesh_sha256:
                raise UiRequestError("A supported restore requires the matching source mesh.")
            ticket = weave_work.begin(token, _weave_work_id(payload))
            result, response_payload = await run_request_work(
                request,
                ticket,
                _modulate_weave_payload,
                sliced,
                payload,
                None if restore_recipe is None else restore_recipe.profile,
                None if restore_recipe is None else restore_recipe.profile_prime_mm,
                None if restore_recipe is None else restore_recipe.profile_end_early_mm,
                restore_recipe if verify_restore else None,
            )
            if isinstance(result, PreparedWeaveResult):
                # Keep the active slice newer than superseded derived results
                # when this exact geometry needs room in the bounded cache.
                cache.get("slice", slice_id)
                prepared_id = weave_sessions.put(token, "prepared", result)
                response_payload["prepared_id"] = prepared_id
            elif result is not None:
                result_id = weave_sessions.put(token, "result", result)
                response_payload["result_id"] = result_id
                response_payload["gcode_url"] = f"/api/weave/result/{result_id}/gcode"
                response_payload["obj_url"] = f"/api/weave/result/{result_id}/obj"
            response = _json_response(Response, response_payload)
            _set_weave_cookie(response, token, created=created)
            return response
        except WorkCancelled as exc:
            raise HTTPException(
                status_code=409, detail={"message": str(exc), "code": "weave_work_cancelled"}
            ) from exc
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc
        except WeaveCacheLimitError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/weave/finalize", include_in_schema=False)
    async def weave_finalize(request: Request) -> Any:
        """Audit one exact prepared trace without rebuilding its geometry."""

        from clayline.webui.weave_session import WeaveCacheLimitError, WeaveSessionError

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            cache, token, created = _resolve_weave_session(request)
            prepared_id = _required_id(payload, "prepared_id")
            prepared = cache.get("prepared", prepared_id)
            ticket = weave_work.begin(token, _weave_work_id(payload), continuation=True)
            result, response_payload = await run_request_work(
                request, ticket, _finalize_weave_payload, prepared, payload
            )
            if result is not None:
                # The finalized result owns its exact path now. Keeping the
                # consumed reference geometry would evict the editable slice.
                cache.discard("prepared", prepared_id)
                # The repaired preview is already in response_payload. Its
                # planning/reference buffers are no longer needed for export
                # or reporting; retain only the accepted emitted artifact.
                result = replace(result, support_repair=None)
                result_id = weave_sessions.put(token, "result", result)
                response_payload["result_id"] = result_id
                response_payload["gcode_url"] = f"/api/weave/result/{result_id}/gcode"
                response_payload["obj_url"] = f"/api/weave/result/{result_id}/obj"
            response = _json_response(Response, response_payload)
            _set_weave_cookie(response, token, created=created)
            return response
        except WorkCancelled as exc:
            raise HTTPException(
                status_code=409, detail={"message": str(exc), "code": "weave_work_cancelled"}
            ) from exc
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc
        except WeaveCacheLimitError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/weave/cancel", include_in_schema=False)
    async def weave_cancel(request: Request) -> Any:
        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            work_id = _weave_work_id(payload)
            if work_id is None:
                raise UiRequestError("work_id is required")
            kind = payload.get("kind", "path")
            if kind not in ("path", "support-analysis"):
                raise UiRequestError("kind must be 'path' or 'support-analysis'")
            _cache, token, _created = _resolve_weave_session(request)
            manager = support_estimates if kind == "support-analysis" else weave_work
            manager.cancel(token, work_id)
            return Response(status_code=204)
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    @app.post("/api/weave/pattern", include_in_schema=False)
    async def weave_pattern(request: Request) -> Any:
        from clayline.webui.weave_payload import pattern_payload, resolve_pattern
        from clayline.webui.weave_session import WeaveSessionError

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            cache, token, created = _resolve_weave_session(request)
            sliced = None
            if payload.get("slice_id") is not None:
                sliced = cache.get_throttled("slice", _required_id(payload, "slice_id"))
                from clayline.weave_range import select_layer_range

                sliced = select_layer_range(sliced, payload.get("layer_range"))
            response = _json_response(
                Response,
                {
                    "schema": "clayline.ui.weave-pattern.v1",
                    "pattern": pattern_payload(
                        resolve_pattern(payload),
                        sliced,
                        defer_path=payload.get("defer_path") is True,
                    ),
                },
            )
            _set_weave_cookie(response, token, created=created)
            return response
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/weave/restore", include_in_schema=False)
    async def weave_restore(request: Request) -> Any:
        """Read one bounded G-code header and return its deterministic recipe."""

        from clayline.webui.weave_session import WeaveCacheLimitError, WeaveSessionError

        try:
            body = await _read_gcode_request(request, required_origin=desktop_origin)
            cache, token, created = _resolve_weave_session(request)
            mesh = None
            mesh_id = request.query_params.get("mesh_id")
            if mesh_id:
                mesh = cache.get("mesh", mesh_id)
            from clayline.weave_restore import parse_weave_gcode

            recipe = await asyncio.to_thread(parse_weave_gcode, body)
            payload = await asyncio.to_thread(_restore_weave_gcode_payload, body, mesh, recipe)
            payload["restore_id"] = weave_sessions.put(
                token,
                "recipe",
                recipe,
                size_bytes=_restore_recipe_cache_bytes(body, recipe),
            )
            response = _json_response(Response, payload)
            _set_weave_cookie(response, token, created=created)
            return response
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc
        except WeaveCacheLimitError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/weave/restore/form", include_in_schema=False)
    async def weave_restore_form(request: Request) -> Any:
        """Make a form from a Clayline print file's printed wall.

        docs/plan-form-from-print-file.md, Round 1.  The page sends the print
        file again, through the same bounded reader as the restore, so nothing
        is cached between the two.  A file the restore refuses is refused
        here the same way; any other file answers 200 with ``kind`` either
        ``as_printed`` (the form, where to put it and its layers) or ``none``
        with a reason code the page turns into its own sentence.
        """

        try:
            print_file = _print_file_name(request.query_params.get("filename"))
            body = await _read_gcode_request(request, required_origin=desktop_origin)
            from clayline.form_from_print import form_from_print, form_from_print_payload
            from clayline.weave_restore import parse_weave_gcode

            recipe = await asyncio.to_thread(parse_weave_gcode, body)
            result = await asyncio.to_thread(
                form_from_print, body, print_file=print_file, recipe=recipe
            )
            return _json_response(Response, form_from_print_payload(result))
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/weave/result/{result_id}/gcode", include_in_schema=False)
    async def weave_gcode(result_id: str, request: Request) -> Any:
        from clayline.webui.weave_session import WeaveSessionError

        try:
            cache, token, created = _resolve_weave_session(request)
            result = cache.get("result", result_id)
            filename = _artifact_stem(None, source_name=result.sliced.source_path.name) + ".gcode"
            response = Response(
                content=result.emission.gcode.encode("utf-8"),
                media_type="text/x-gcode; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
            _set_weave_cookie(response, token, created=created)
            return response
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc

    @app.post("/api/weave/surface", include_in_schema=False)
    async def weave_designed_surface(request: Request) -> Any:
        """Bake current designs into the whole placed source, before Slice."""
        from clayline.surface_export import designed_surface, has_surface_design
        from clayline.webui.weave_payload import resolve_pattern
        from clayline.webui.weave_session import WeaveSessionError

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            if not isinstance(payload, dict):
                raise UiRequestError("request body must be a JSON object")
            cache, token, created = _resolve_weave_session(request)
            mesh = cache.get("mesh", _required_id(payload, "mesh_id"))
            pattern = resolve_pattern(payload)
            sliced = None
            if has_surface_design(pattern):
                # A source surface is always the complete placed form. Print
                # range, automatic island stops and ignored hollows cannot
                # remove source geometry from this export.
                sliced, _ = await asyncio.to_thread(
                    _slice_weave_mesh_payload,
                    mesh,
                    {**payload, "layer_range": None, "island_stop": False, "hollows": "keep"},
                )
            exported = await asyncio.to_thread(designed_surface, mesh, pattern, sliced=sliced)
            stem = _artifact_stem(None, source_name=mesh.source_path.name)
            response = Response(
                content=exported.obj.encode("utf-8"),
                media_type="model/obj; charset=utf-8",
                headers={
                    "Content-Disposition": f'attachment; filename="{stem}-surface.obj"',
                    "X-Clayline-Surface-Tolerance-MM": str(exported.tolerance_mm),
                    "X-Clayline-Surface-Maximum-Error-MM": str(exported.maximum_error_mm),
                },
            )
            _set_weave_cookie(response, token, created=created)
            return response
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/weave/result/{result_id}/obj", include_in_schema=False)
    async def weave_obj(result_id: str, request: Request) -> Any:
        # Export Mesh: the printed coils of the same settled result the
        # G-code route serves, never the decimated drag preview.
        from clayline.mesh_export import coil_obj_text
        from clayline.webui.weave_session import WeaveSessionError

        try:
            cache, token, created = _resolve_weave_session(request)
            result = cache.get("result", result_id)
            stem = _artifact_stem(None, source_name=result.sliced.source_path.name)
            text = await asyncio.to_thread(coil_obj_text, result.emission.prepared, name=stem)
            response = Response(
                content=text.encode("utf-8"),
                media_type="model/obj; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{stem}-coils.obj"'},
            )
            _set_weave_cookie(response, token, created=created)
            return response
        except WeaveSessionError as exc:
            raise weave_session_http_error(exc) from exc

    @app.get("/api/slice/obj", include_in_schema=False)
    async def draw_obj(request: Request) -> Any:
        # Draw in Clay keeps no result cache, so the coils come from the one
        # slice most recently answered, named by its print file's hash.
        from clayline.mesh_export import coil_obj_text

        sha = request.query_params.get("sha", "")
        held = _DRAW_COIL_CACHE.get(sha)
        if held is None:
            raise HTTPException(
                status_code=404,
                detail="That slice is no longer held. Slice again, then export the mesh.",
            )
        prepared, stem = held
        text = await asyncio.to_thread(coil_obj_text, prepared, name=stem)
        return Response(
            content=text.encode("utf-8"),
            media_type="model/obj; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}-coils.obj"'},
        )

    @app.delete("/api/weave/session", include_in_schema=False)
    async def clear_weave_session(request: Request) -> Any:
        try:
            _require_local_origin(request, desktop_origin)
            _c, token, _cr = _resolve_weave_session(request)
            if token is not None:
                weave_work.clear(token)
                support_estimates.clear(token)
                weave_sessions.clear(token)
            response = Response(status_code=204)
            response.delete_cookie(_weave_session_cookie(), path="/api/weave")
            return response
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    # Tessellations: a relief sculpture in, a wall of tiles out.  The work is
    # in tessellations_work.  Every route that changes anything reads its
    # request through the readers the routes above use, so it is held to the
    # same Origin and the same kind of body before anything is read or written.
    from clayline.webui import tessellations_work

    tessellations = tessellations_work.Tessellations(print_file=wall_tile_print_file)
    app.state.tessellations = tessellations

    @app.get("/api/tessellations/defaults", include_in_schema=False)
    async def tessellations_defaults() -> Any:
        return _json_response(Response, tessellations_work.defaults())

    @app.post("/api/tessellations/relief", include_in_schema=False)
    async def tessellations_relief(request: Request) -> Any:
        """Read one model or picture as the relief a wall is cut from."""

        try:
            body = await _read_mesh_request(request, required_origin=desktop_origin)
            answer = await asyncio.to_thread(
                tessellations.read_relief, body, dict(request.query_params)
            )
            return _json_response(Response, answer)
        except UiRequestError as exc:
            # The reader's own words for an empty or oversized file are about a mesh upload.
            refusal = tessellations_work.relief_refusal(exc)
            raise HTTPException(status_code=refusal.status_code, detail=refusal.detail) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=tessellations_work.FAILED) from exc

    @app.post("/api/tessellations/plan", include_in_schema=False)
    async def tessellations_plan(request: Request) -> Any:
        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            answer = await asyncio.to_thread(tessellations.plan, payload)
            return _json_response(Response, answer)
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=tessellations_work.FAILED) from exc

    @app.post("/api/tessellations/surface", include_in_schema=False)
    async def tessellations_surface(request: Request) -> Any:
        """The whole wall's face as a light grid of heights, for its 3D view."""

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            answer = await asyncio.to_thread(tessellations.surface, payload)
            return _json_response(Response, answer)
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=tessellations_work.FAILED) from exc

    @app.post("/api/tessellations/tile", include_in_schema=False)
    async def tessellations_tile(request: Request) -> Any:
        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            content, media_type, disposition, handed = await asyncio.to_thread(
                tessellations.tile_handed, payload
            )
            headers = {"Content-Disposition": disposition}
            if handed is not None:
                # On a wall whose every Weave and Image is laid across it,
                # what Mesh Mode is handed with the tile, so it can lay one
                # the same on every tile for this tile alone (requested
                # 2026-12-09).  Any other wall's plan hands it over already.
                headers["X-Clayline-Wall-Lay"] = json.dumps(handed, separators=(",", ":"))
            return Response(content=content, media_type=media_type, headers=headers)
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=tessellations_work.FAILED) from exc

    @app.post("/api/tessellations/test-bar", include_in_schema=False)
    async def tessellations_test_bar(request: Request) -> Any:
        """The shrinkage test bar's print file (requested 2026-12-08), with the
        bar's length and height as printed in a header."""

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            content, disposition, (length, height) = await asyncio.to_thread(
                tessellations.test_bar, payload
            )
            return Response(
                content=content,
                media_type="text/plain; charset=utf-8",
                headers={
                    "Content-Disposition": disposition,
                    "X-Clayline-Bar-Size": f"{length:g} {height:g}",
                },
            )
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=tessellations_work.FAILED) from exc

    @app.post("/api/tessellations/export", include_in_schema=False)
    async def tessellations_export(request: Request) -> Any:
        """Start writing a wall's tiles into a new folder inside the one the potter chose."""

        try:
            payload = await _read_json_request(request, required_origin=desktop_origin)
            answer = await asyncio.to_thread(tessellations.start_export, payload)
            return _json_response(Response, answer)
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=tessellations_work.FAILED) from exc

    @app.get("/api/tessellations/export/{export_id}", include_in_schema=False)
    async def tessellations_export_status(export_id: str) -> Any:
        try:
            return _json_response(Response, tessellations.export_status(export_id))
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    @app.post("/api/tessellations/export/{export_id}/wall-file", include_in_schema=False)
    async def tessellations_export_wall_file(export_id: str, request: Request) -> Any:
        """Write the page's wall file into a save's folder, beside its tiles
        (requested 2026-12-08).  Refused once the save is gone."""

        try:
            # A page from elsewhere is refused before it can touch the save.
            _require_local_origin(request, desktop_origin)
            try:
                body = await _read_mesh_request(
                    request, required_origin=desktop_origin, limit=_MAX_WALL_FILE_BYTES
                )
            except UiRequestError:
                # Nothing to write: the save's sheet goes on without it.
                tessellations.let_wall_file_go(export_id)
                raise
            answer = await asyncio.to_thread(tessellations.write_wall_file, export_id, body)
            return _json_response(Response, answer)
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    @app.post("/api/tessellations/export/{export_id}/stop", include_in_schema=False)
    async def tessellations_export_stop(export_id: str, request: Request) -> Any:
        try:
            # A stop carries no body to read, so its Origin is checked on its own.
            _require_local_origin(request, desktop_origin)
            return _json_response(Response, tessellations.stop_export(export_id))
        except UiRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return app


def run_ui(*, port: int = 8765, open_browser: bool = True) -> None:
    """Run the UI on the IPv4 loopback interface only."""

    if isinstance(port, bool) or not 1 <= port <= 65_535:
        raise UiRequestError("UI port must be between 1 and 65535")
    try:
        import uvicorn
    except ImportError as exc:  # pragma: no cover - depends on optional environment
        raise RuntimeError("Clayline UI requires `pip install clayline[ui]`") from exc

    if open_browser:
        import threading
        import webbrowser

        url = f"http://{_LOCAL_HOST}:{port}/"
        timer = threading.Timer(0.65, webbrowser.open, args=(url,))
        timer.daemon = True
        timer.start()
    uvicorn.run(create_app(), host=_LOCAL_HOST, port=port, log_level="warning")


def _slice_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Synchronously build one response; the route always calls this in a worker."""

    from clayline.preview import PreviewOptions, build_toolpath_figure, render_plan_svg
    from clayline.stack import LayoutError, StackError
    from clayline.workflow import PipelineRequest, _same_planned_path, build_pipeline

    draw_schema_version = _draw_schema_version(payload)
    explicit_passes = draw_schema_version == 2
    files = _validated_files(payload.get("files"), explicit_passes=explicit_passes)
    _require_total_bytes_within_limit(files)
    # Default export name is the first word of every included SVG joined
    # (Pete 2026-07-23), e.g. gothic-quatrefoil + pantile-wave-back ->
    # "gothic-pantile". An explicit typed filename still wins.
    artifact_stem = _artifact_stem(
        payload.get("filename"),
        source_name=_default_export_stem([file_[0] for file_ in files]),
    )
    page_mode = PageMode(_string(payload, "page_mode", _defaults.DEFAULT_PAGE_MODE))
    if explicit_passes and page_mode is not PageMode.STACK:
        raise UiRequestError("draw_schema_version 2 pass rows require page_mode='stack'")
    if explicit_passes and payload.get("scale") is not None:
        raise UiRequestError(
            "draw_schema_version 2 uses per-pass Size; global scale must be null or omitted"
        )
    split_pages = _boolean(payload, "split_pages", False)
    if page_mode is PageMode.STACK and split_pages:
        raise UiRequestError(
            "Stack mode prints all pages as one combined piece, so it cannot export "
            "per-page files. Turn off split-page export or switch Pages to Bed mode.",
            code="stack_split_conflict",
            data={"page_mode": "stack", "split_pages": True},
        )

    with tempfile.TemporaryDirectory(prefix="clayline-ui-") as directory:
        root = Path(directory)
        expanded_sources, nudges, transforms = _write_expanded_sources(files, root)

        # Passing the expanded ordered list preserves per-file copies and lets
        # the workflow ingest each unique path once while retaining page order.
        # Every fallback below comes from the one shared defaults table
        # (clayline.defaults, PRD F10.5); do not restate numbers here.
        page_pause_seconds = _optional_finite(
            payload,
            "page_pause_seconds",
            minimum=0.0,
        )
        if explicit_passes and page_pause_seconds == 0.0:
            page_pause_seconds = None
        raw_protection_model = payload.get("thread_protection_model")
        if raw_protection_model is not None and not isinstance(raw_protection_model, str):
            raise UiRequestError("thread_protection_model must be a string when provided")
        request = PipelineRequest(
            sources=tuple(expanded_sources),
            profile=_string(payload, "profile", "potterbot-xl"),
            # F1.3: an absent or null scale honors the document's declared size.
            scale=(
                1.0
                if explicit_passes
                else (
                    _defaults.resolved_scale(_defaults.DEFAULT_SCALE)
                    if payload.get("scale") is None
                    else _scale(payload["scale"])
                )
            ),
            flatten_tol=_finite(
                payload, "flatten_tol", _defaults.DEFAULT_FLATTEN_TOL_MM, minimum=0.001
            ),
            weld_tol=_finite(payload, "weld_tol", _defaults.DEFAULT_WELD_TOL_MM, minimum=0.0),
            nozzle_diameter=_finite(
                payload, "nozzle", _defaults.DEFAULT_NOZZLE_DIAMETER_MM, minimum=0.01
            ),
            bead_width=(
                _optional_finite(payload, "bead_width", minimum=0.01)
                if explicit_passes
                else _finite(payload, "bead_width", _defaults.DEFAULT_BEAD_WIDTH_MM, minimum=0.01)
            ),
            kiss=_boolean(payload, "kiss", _defaults.DEFAULT_KISS),
            kiss_tol=_optional_finite(payload, "kiss_tol", minimum=0.0),
            layers=_integer(payload, "layers", _defaults.DEFAULT_LAYERS, minimum=1, maximum=10_000),
            layer_height=_finite(
                payload, "layer_height", _defaults.DEFAULT_LAYER_HEIGHT_MM, minimum=0.001
            ),
            first_layer_height=_optional_finite(
                payload,
                "first_layer_height",
                minimum=0.001,
            ),
            alternate=_boolean(payload, "alternate", _defaults.DEFAULT_ALTERNATE),
            helical=_boolean(payload, "helical", False),
            z_mode=ZMode(_string(payload, "z_mode", _defaults.DEFAULT_Z_MODE)),
            standoff_z=_finite(payload, "standoff_z", _defaults.DEFAULT_STANDOFF_Z_MM, minimum=0.0),
            bed_offset=_finite(payload, "bed_offset", _defaults.DEFAULT_BED_OFFSET_MM, minimum=0.0),
            # F5.6: absent/null z-step follows layer_height downstream; 0 stays
            # a supported explicit choice.
            z_step_per_layer=_optional_finite(
                payload,
                "z_step_per_layer",
                minimum=0.0,
            ),
            flow_modulation=_finite(payload, "flow_modulation", 0.0, minimum=0.0),
            z_modulation=_finite(payload, "z_modulation", 0.0, minimum=0.0),
            modulation_wavelength=_finite(
                payload,
                "modulation_wavelength",
                _defaults.DEFAULT_MODULATION_WAVELENGTH_MM,
                minimum=0.001,
            ),
            joint_boost=_finite(payload, "joint_boost", 0.0, minimum=0.0, maximum=2.0),
            thread_protection_model=raw_protection_model,
            settle_valleys=_boolean(payload, "settle_valleys", False),
            flow_multiplier=_finite(
                payload, "flow_multiplier", _defaults.DEFAULT_FLOW_MULTIPLIER, minimum=0.001
            ),
            start_charge_e=_optional_finite(payload, "start_charge_e", minimum=0.0),
            lead_in=_lead_in(payload),
            page_mode=page_mode,
            page_gap=_finite(payload, "page_gap", _defaults.DEFAULT_PAGE_GAP_MM, minimum=0.0),
            page_pause_seconds=page_pause_seconds,
            overlap_fraction=_finite(
                payload,
                "overlap_fraction",
                0.2,
                minimum=0.0,
                maximum=1.0,
            ),
            reproducible=_boolean(payload, "reproducible", False),
            page_nudges=nudges,
            page_transforms=transforms,
            artifact_stem=artifact_stem,
            draw_schema_version=draw_schema_version,
        )
        try:
            result = build_pipeline(request)
        except LayoutError as exc:
            # F9.7: turn the pipeline's bed-overflow refusal into an artist
            # sentence with the numbers, computed by the same layout math.
            raise _layout_overflow_error(expanded_sources, nudges, request) from exc
        except StackError as exc:
            # The engine names a page with nothing to print by its own id.
            # Only on a refusal, measure the passes the way the live size
            # check does, so such a pass is named by its row in the same words.
            if explicit_passes:
                try:
                    _measure_source_plans(
                        expanded_sources,
                        flatten_tol=request.flatten_tol,
                        nozzle_diameter=request.nozzle_diameter,
                        bead_width=request.bead_width,
                        weld_tol=request.weld_tol,
                        kiss=request.kiss,
                        kiss_tol=request.kiss_tol,
                        overlap_fraction=request.overlap_fraction,
                        layer_height=request.layer_height,
                        z_mode=request.z_mode,
                    )
                except UiRequestError as refusal:
                    raise refusal from exc
            # The raw finding is not the potter's language.  It rides along for the
            # page's small print, the way Mesh Mode's final check does.
            if "failed independent G-code lint" in str(exc):
                raise UiRequestError(
                    _FINAL_CHECK_FAILED,
                    code="emission_lint_failed",
                    data={"technical": {"message": str(exc)}},
                ) from exc
            raise

    options = PreviewOptions(
        width_px=1200,
        height_px=900,
        z_mode=request.z_mode,
    )
    plan_svg = render_plan_svg(
        result.emission.stream,
        result.profile,
        settings=result.emission.settings,
        prepared=result.emission.prepared,
        options=options,
    )
    figure = build_toolpath_figure(
        result.emission.stream,
        result.profile,
        settings=result.emission.settings,
        prepared=result.emission.prepared,
        options=options,
    )
    toolpath = json.loads(figure.to_json())
    report = result.job_report.to_dict()
    splits = []
    if split_pages:
        for split in result.emission.splits:
            split_payload: dict[str, Any] = {
                "filename": split.filename,
                "gcode": split.gcode,
            }
            if split.thread_protection_audit is not None:
                split_payload["thread_protection_audit"] = split.thread_protection_audit.to_dict()
            splits.append(split_payload)
    closed_source_counts = tuple(
        sum(polyline.closed for polyline in design.polylines) for design in result.designs
    )
    planned_stroke_count = sum(len(plan.strokes) for plan in result.plans)
    planned_travel_count = sum(len(plan.travels) for plan in result.plans)
    # F5.3 (amended): the engine spirals every stroke independently, so
    # seamless-spiral only needs every planned stroke, on every page, to be
    # closed — page count and per-page stroke count are no longer limits.
    helical_eligible = (
        planned_stroke_count > 0
        and all(stroke.closed for plan in result.plans for stroke in plan.strokes)
        # The engine refuses a seamless spiral with any area fill, even one
        # that is waiting and lays nothing (clayline.workflow).
        and not any(design.fill_seeds for design in result.designs)
        and (
            not explicit_passes
            or (
                request.page_pause_seconds is None
                and all(
                    _same_planned_path(result.plans[0], candidate)
                    and request.page_nudges[index] == request.page_nudges[0]
                    for index, candidate in enumerate(result.plans[1:], start=1)
                )
            )
        )
    )
    pass_count = (
        len(result.emission.laid_out_job.pages) * result.emission.laid_out_job.settings.layers
        if explicit_passes
        else request.layers
    )
    trace = _trace_payload(result.emission)
    if explicit_passes:
        # A valid seamless spiral may collapse identical authored rows into
        # one internal page with multiple layers. Keep one user-facing source
        # name for every authored pass while retaining the exact move order.
        trace["meta"]["page_names"] = [file_[0] for file_ in files for _ in range(file_[2])]
    response_warnings = [*report["warnings"], *report.get("diagnostics", [])]
    settle_outcome = report.get("settle_outcome")
    response = {
        "schema": "clayline.ui.slice.v1",
        "gcode": result.emission.gcode,
        "gcode_sha256": hashlib.sha256(result.emission.gcode.encode("utf-8")).hexdigest(),
        "filename": f"{artifact_stem}.gcode",
        "plan_svg": plan_svg,
        "toolpath": {
            "data": toolpath["data"],
            "layout": toolpath["layout"],
            "config": {"displaylogo": False, "responsive": True, "scrollZoom": True},
        },
        "report": report,
        # F9.4: plan-level and motion-level numbers are separate, never
        # conflated, and no computable stat is left null.
        "stats": {
            "plan_strokes": planned_stroke_count,
            "plan_travels": planned_travel_count,
            "passes": pass_count,
            "motion_strokes": result.job_report.totals.stroke_count,
            # For drape jobs (including z-step 0) the report already carries
            # the physical estimate passes x layer_height, never the nominal
            # Z range, so this is always a number.
            "stack_height_mm": report["totals"]["total_stack_height_mm"],
            "stack_height_estimated": request.z_mode is ZMode.DRAPE,
        },
        # F9.5/R2: the scrubber consumes the exact export trace.
        "trace": trace,
        "warnings": response_warnings,
        # F3.5: neutral construction facts (fuse points and laps), never
        # mixed into warnings; plan-mm coordinates for viewport toggles.
        "construction": report["construction"],
        "lint": result.emission.lint_report.format(),
        "splits": splits,
        "capabilities": {
            "planned_stroke_count": planned_stroke_count,
            "closed_source_count": sum(closed_source_counts),
            "kiss_eligible": any(count >= 2 for count in closed_source_counts),
            "helical_eligible": helical_eligible,
        },
    }
    laid_twice = _laid_twice_summary(trace)
    if laid_twice is not None:
        # Only a drawing with lines on top of each other carries this key.  The
        # speed multiple comes from the print file itself, so the words the
        # page shows follow the printer profile's value (Pete, 2026-12-03).
        speed = re.search(r"^; shared_line_speed=([0-9.]+)$", response["gcode"], re.MULTILINE)
        response["laid_twice"] = {
            **laid_twice,
            "speed": float(speed.group(1)) if speed else 2.0,
        }
    if settle_outcome is not None:
        response["settle_outcome"] = settle_outcome
    _DRAW_COIL_CACHE.clear()
    _DRAW_COIL_CACHE[response["gcode_sha256"]] = (result.emission.prepared, artifact_stem)
    response["obj_url"] = f"/api/slice/obj?sha={response['gcode_sha256']}"
    if result.emission.thread_protection_audit is not None:
        response["thread_protection_audit"] = result.emission.thread_protection_audit.to_dict()
    return response


async def _read_json_request(request: Any, *, required_origin: str | None = None) -> Any:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "application/json":
        raise UiRequestError(
            "slice requests require Content-Type: application/json",
            status_code=415,
        )
    origin = request.headers.get("origin")
    if required_origin is not None:
        if origin != required_origin:
            raise UiRequestError(
                "desktop slice requests require the exact local Origin",
                status_code=403,
            )
    elif origin is not None:
        parsed = urlsplit(origin)
        expected_host = request.headers.get("host", "")
        if (
            parsed.scheme.lower() != "http"
            or parsed.netloc.lower() != expected_host.lower()
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise UiRequestError(
                "cross-origin slice requests are not allowed",
                status_code=403,
            )
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise UiRequestError("invalid Content-Length header", status_code=400) from exc
        if declared_length < 0:
            raise UiRequestError("invalid Content-Length header", status_code=400)
        if declared_length > _MAX_REQUEST_BYTES:
            raise UiRequestError(
                f"slice request exceeds the {_limit_label(_MAX_REQUEST_BYTES)} request limit",
                status_code=413,
            )

    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > _MAX_REQUEST_BYTES - len(body):
            raise UiRequestError(
                f"slice request exceeds the {_limit_label(_MAX_REQUEST_BYTES)} request limit",
                status_code=413,
            )
        body.extend(chunk)
    try:
        return await asyncio.to_thread(json.loads, bytes(body))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UiRequestError("slice request contains invalid JSON") from exc


async def _read_mesh_request(
    request: Any, *, required_origin: str | None = None, limit: int = _MAX_MESH_BYTES
) -> bytes:
    """Read a bounded raw mesh upload; multipart and JSON are intentionally absent.

    ``limit`` is the most it takes: a mesh's own bound unless the caller reads
    something that carries a mesh and more, such as a Tessellations wall file.
    """

    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "application/octet-stream":
        raise UiRequestError(
            "mesh uploads require Content-Type: application/octet-stream",
            status_code=415,
        )
    _require_local_origin(request, required_origin)
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise UiRequestError("invalid Content-Length header", status_code=400) from exc
        if declared_length < 0:
            raise UiRequestError("invalid Content-Length header", status_code=400)
        if declared_length > limit:
            raise UiRequestError(
                f"mesh upload exceeds the {_limit_label(limit)} request limit",
                status_code=413,
            )
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > limit - len(body):
            raise UiRequestError(
                f"mesh upload exceeds the {_limit_label(limit)} request limit",
                status_code=413,
            )
        body.extend(chunk)
    if not body:
        raise UiRequestError("mesh upload is empty")
    return bytes(body)


async def _read_image_request(request: Any, *, required_origin: str | None = None) -> bytes:
    """Read a bounded raw photo upload for the HEIC-conversion fallback."""

    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "application/octet-stream":
        raise UiRequestError(
            "photo uploads require Content-Type: application/octet-stream",
            status_code=415,
        )
    _require_local_origin(request, required_origin)
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise UiRequestError("invalid Content-Length header", status_code=400) from exc
        if declared_length < 0:
            raise UiRequestError("invalid Content-Length header", status_code=400)
        if declared_length > _MAX_IMAGE_BYTES:
            raise UiRequestError(
                f"photo exceeds the {_limit_label(_MAX_IMAGE_BYTES)} request limit",
                status_code=413,
            )
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > _MAX_IMAGE_BYTES - len(body):
            raise UiRequestError(
                f"photo exceeds the {_limit_label(_MAX_IMAGE_BYTES)} request limit",
                status_code=413,
            )
        body.extend(chunk)
    if not body:
        raise UiRequestError("photo upload is empty")
    return bytes(body)


def _convert_image_to_jpeg(body: bytes) -> bytes:
    """Decode a photo (Pillow, plus pi-heif for HEIC/HEIF) and re-encode it as
    JPEG. Synchronous — the route always calls this in a worker thread.
    pi-heif is the decode-only build of pillow-heif: no bundled HEVC encoder,
    which this route never needed.
    """

    import io

    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise UiRequestError(
            "This build of Clayline was not packaged with photo support — "
            "resave the photo as PNG, JPEG, or WebP and try again.",
            status_code=501,
            code="reference-photo-support-missing",
        ) from exc
    try:
        import pi_heif

        pi_heif.register_heif_opener()
    except ImportError:
        pass  # A HEIC upload will fail the open below with an honest message.
    try:
        with Image.open(io.BytesIO(body)) as image:
            image.load()
            # A phone stores a portrait shot sideways and says so in EXIF; the
            # JPEG handed back carries no tags, so the turn is baked in here.
            upright = ImageOps.exif_transpose(image)
            rgb = upright.convert("RGB")
    except Exception as exc:
        raise UiRequestError(
            "That photo could not be read — Clayline reads PNG, JPEG, WebP, and HEIC.",
            status_code=422,
            code="reference-photo-unreadable",
        ) from exc
    buffer = io.BytesIO()
    rgb.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


async def _read_gcode_request(request: Any, *, required_origin: str | None = None) -> bytes:
    """Read a bounded raw G-code artifact for header-only restore."""

    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type not in {
        "application/octet-stream",
        "application/gcode",
        "text/plain",
        "text/x-gcode",
    }:
        raise UiRequestError(
            "G-code restore requires a raw text or octet-stream body",
            status_code=415,
        )
    _require_local_origin(request, required_origin)
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise UiRequestError("invalid Content-Length header", status_code=400) from exc
        if declared_length < 0:
            raise UiRequestError("invalid Content-Length header", status_code=400)
        if declared_length > _MAX_GCODE_BYTES:
            raise UiRequestError(
                f"G-code exceeds the {_limit_label(_MAX_GCODE_BYTES)} restore limit",
                status_code=413,
            )
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > _MAX_GCODE_BYTES - len(body):
            raise UiRequestError(
                f"G-code exceeds the {_limit_label(_MAX_GCODE_BYTES)} restore limit",
                status_code=413,
            )
        body.extend(chunk)
    if not body:
        raise UiRequestError("G-code restore input is empty")
    return bytes(body)


def _require_local_origin(request: Any, required_origin: str | None) -> None:
    origin = request.headers.get("origin")
    if required_origin is not None:
        if origin != required_origin:
            raise UiRequestError("desktop requests require the exact local Origin", status_code=403)
        return
    if origin is None:
        return
    parsed = urlsplit(origin)
    expected_host = request.headers.get("host", "")
    if (
        parsed.scheme.lower() != "http"
        or parsed.netloc.lower() != expected_host.lower()
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise UiRequestError("cross-origin requests are not allowed", status_code=403)


# A wall tile's file says where the tile sits on its wall
# (clayline.wall_pattern).  The note is read when the file is loaded and kept
# under the file's own fingerprint until the tile is sliced: the same bytes
# always carry the same note, so nothing here ever goes stale.
_WALL_TILE_NOTES: dict[str, Any] = {}
_WALL_TILE_NOTES_LOCK = threading.Lock()
_WALL_TILE_NOTES_KEPT = 512


def _keep_wall_tile_note(mesh: Any, body: bytes, filename: str) -> None:
    from clayline.wall_pattern import read_frame

    fingerprint = mesh.source_sha256
    frame = read_frame(body, filename) if fingerprint else None
    if frame is None:
        return
    with _WALL_TILE_NOTES_LOCK:
        _WALL_TILE_NOTES.pop(fingerprint, None)
        _WALL_TILE_NOTES[fingerprint] = frame
        while len(_WALL_TILE_NOTES) > _WALL_TILE_NOTES_KEPT:
            _WALL_TILE_NOTES.pop(next(iter(_WALL_TILE_NOTES)))


def _wall_tile_note(mesh: Any) -> Any | None:
    """The note of a wall tile standing as its file says, or None.

    A tile that has been turned, stretched or resized no longer sits where its
    note says, and is read as any other model is.
    """

    from clayline.weave_models import UpAxis

    with _WALL_TILE_NOTES_LOCK:
        frame = _WALL_TILE_NOTES.get(mesh.source_sha256)
    if frame is None:
        return None
    as_drawn = (
        mesh.up_axis == UpAxis.Z
        and mesh.scale == 1.0
        and mesh.scale_x == 1.0
        and mesh.scale_y == 1.0
        and mesh.scale_z == 1.0
        and mesh.rotation_deg == 0.0
        and mesh.rotation_x_deg == 0.0
        and mesh.rotation_y_deg == 0.0
    )
    return frame if as_drawn else None


def _load_weave_mesh_payload(
    body: bytes,
    query: dict[str, str],
    profile_override: Any | None = None,
) -> tuple[Any, dict[str, Any]]:
    from clayline.profiles import load_profile
    from clayline.weave_api import load_mesh
    from clayline.webui.weave_payload import compact_mesh_payload

    filename = _mesh_basename(query.get("filename"))
    up = query.get("up", _defaults.DEFAULT_WEAVE_UP_AXIS)
    profile = (
        query.get("profile", _defaults.DEFAULT_WEAVE_PROFILE)
        if profile_override is None
        else profile_override
    )
    profile = profile if isinstance(profile, Profile) else load_profile(profile)
    scale = _query_optional_float(query, "scale", _defaults.DEFAULT_WEAVE_SCALE)
    fit_height = _query_optional_float(query, "fit_height", _defaults.DEFAULT_WEAVE_FIT_HEIGHT_MM)
    offset_x = _query_float(query, "offset_x", _defaults.DEFAULT_WEAVE_XY_OFFSET_MM[0])
    offset_y = _query_float(query, "offset_y", _defaults.DEFAULT_WEAVE_XY_OFFSET_MM[1])
    rotation_deg = _query_float(query, "rotation_deg", _defaults.DEFAULT_WEAVE_ROTATION_DEG)
    rotation_x_deg = _query_float(query, "rotation_x_deg", _defaults.DEFAULT_WEAVE_ROTATION_X_DEG)
    rotation_y_deg = _query_float(query, "rotation_y_deg", _defaults.DEFAULT_WEAVE_ROTATION_Y_DEG)
    scale_x = _query_float(query, "scale_x", _defaults.DEFAULT_WEAVE_SCALE_X)
    scale_y = _query_float(query, "scale_y", _defaults.DEFAULT_WEAVE_SCALE_Y)
    scale_z = _query_float(query, "scale_z", _defaults.DEFAULT_WEAVE_SCALE_Z)
    for label, factor in (("scale_x", scale_x), ("scale_y", scale_y), ("scale_z", scale_z)):
        if factor <= 0:
            raise UiRequestError(f"{label} must be positive")
    rebuilt = None
    with tempfile.TemporaryDirectory(prefix="clayline-weave-upload-") as directory:
        path = Path(directory) / filename
        if filename.lower().endswith(".gcode"):
            # Another slicer's print file: rebuild the form from its
            # clay-laying moves and load that shell like any OBJ.
            from clayline.gcode_import import GcodeImportError, is_clayline_gcode, rebuild_form

            text = body.decode("utf-8", errors="replace")
            if is_clayline_gcode(text):
                raise UiRequestError(
                    "This print file was written by Clayline. Drop it on the box under "
                    "01 Form instead: every setting comes back, and the form too when "
                    "Clayline can make it from the print."
                )
            try:
                rebuilt = rebuild_form(text)
            except GcodeImportError as exc:
                raise UiRequestError(f"The print file could not be rebuilt: {exc}.") from exc
            path = Path(directory) / f"{Path(filename).stem}-rebuilt.obj"
            path.write_text(rebuilt.obj_text, encoding="utf-8")
        else:
            path.write_bytes(body)
        mesh = load_mesh(
            path,
            up=up,
            scale=scale,
            fit_height=fit_height,
            offset=Point(offset_x, offset_y),
            rotation_deg=rotation_deg,
            rotation_x_deg=rotation_x_deg,
            rotation_y_deg=rotation_y_deg,
            scale_x=scale_x,
            scale_y=scale_y,
            scale_z=scale_z,
            profile=profile,
        )
    _keep_wall_tile_note(mesh, body, filename)
    honesty = mesh.honesty
    payload: dict[str, Any] = {
        "schema": "clayline.ui.weave-mesh.v1",
        "filename": filename,
        "source_sha256": mesh.source_sha256,
        "profile_name": mesh.profile_name,
        "placement_center_mm": [profile.center.x, profile.center.y],
        "bounds_mm": _bounds_payload(mesh.bounds),
        "honesty": {
            "format": honesty.source_format,
            "assumed_units": honesty.assumed_units,
            "vertex_count_before_weld": honesty.vertex_count_before_weld,
            "vertex_count": honesty.vertex_count,
            "duplicate_vertices_welded": honesty.duplicate_vertices_welded,
            "triangle_count": honesty.triangle_count,
            "watertight": honesty.watertight,
            "hole_count": honesty.hole_count,
        },
        "warnings": [_form_warning_payload(warning) for warning in mesh.warnings],
        "preview": compact_mesh_payload(mesh),
    }
    if rebuilt is not None:
        payload["rebuilt_from_print_file"] = {
            "source_name": filename,
            "layer_height_mm": rebuilt.layer_height_mm,
            "first_layer_z_mm": rebuilt.first_layer_z_mm,
            "layer_count": rebuilt.layer_count,
            "ring_count": rebuilt.ring_count,
            "bead_width_mm": rebuilt.bead_width_mm,
            "continuous_rise": rebuilt.continuous_rise,
            "used_e_axis": rebuilt.used_e_axis,
            "notes": list(rebuilt.notes),
        }
    return mesh, payload


def _slice_weave_mesh_payload(
    mesh: Any,
    payload: dict[str, Any],
    profile_override: Any | None = None,
) -> tuple[Any, dict[str, Any]]:
    from clayline.support_primary import supported_vase_wall
    from clayline.weave_api import sliced_form_stats
    from clayline.weave_emergence import find_island_emergence
    from clayline.weave_models import (
        HOLLOWS_KEEP,
        HOLLOWS_RULES,
        TOP_LAYER_NEAREST,
        TOP_LAYER_RULES,
        SeamPolicy,
    )
    from clayline.weave_range import (
        layer_range_payload,
        select_layer_range,
        trim_leading_empty_layers,
    )
    from clayline.weave_zblend import zblend_disabled_hint
    from clayline.webui.weave_payload import compact_slice_payload

    # Nozzle-derived defaults (Pete 2026-07-18): null layer_height/bead_width
    # follow the nozzle through the ONE facade derivation so UI and CLI stay
    # byte-identical; the front end normally sends the numbers it displays.
    nozzle = (
        None
        if "nozzle" not in payload or payload["nozzle"] is None
        else _finite(payload, "nozzle", _defaults.DEFAULT_NOZZLE_DIAMETER_MM, minimum=0.01)
    )
    if nozzle is None and profile_override is not None:
        nozzle = profile_override.default_nozzle_diameter
    layer_height = (
        None
        if "layer_height" not in payload or payload["layer_height"] is None
        else _finite(payload, "layer_height", 1.0, minimum=0.001)
    )
    first_layer_height = (
        _defaults.DEFAULT_WEAVE_FIRST_LAYER_HEIGHT_MM
        if "first_layer_height" not in payload or payload["first_layer_height"] is None
        else _finite(payload, "first_layer_height", 1.0, minimum=0.001)
    )
    sample_spacing = (
        _defaults.DEFAULT_WEAVE_SAMPLE_SPACING_MM
        if "sample_spacing" not in payload or payload["sample_spacing"] is None
        else _finite(payload, "sample_spacing", 1.0, minimum=0.001)
    )
    bead_width = (
        None
        if "bead_width" not in payload or payload["bead_width"] is None
        else _finite(payload, "bead_width", 1.0, minimum=0.01)
    )
    # Every new job reads the top to the nearest layer.  A print file 0.5.1
    # saved comes back with "below", and the page sends that while its job is
    # the one on the table, so it slices to the layers it was saved with.
    top_layer = _string(payload, "top_layer", TOP_LAYER_NEAREST)
    if top_layer not in TOP_LAYER_RULES:
        raise UiRequestError(f"top_layer must be one of {', '.join(TOP_LAYER_RULES)}")
    # "keep" prints every wall the model has; "ignore" prints only the outside
    # of each piece, and the interior fills straight across the hollows.
    hollows = _string(payload, "hollows", HOLLOWS_KEEP)
    if hollows not in HOLLOWS_RULES:
        raise UiRequestError(f"hollows must be one of {', '.join(HOLLOWS_RULES)}")
    sliced = mesh.slice(
        nozzle=nozzle,
        layer_height=layer_height,
        first_layer_height=first_layer_height,
        sample_spacing=sample_spacing,
        bead_width=bead_width,
        top_layer=top_layer,
        hollows=hollows,
    )
    wall_tile = _wall_tile_note(mesh)
    if wall_tile is not None:
        # A wall tile standing as its file says: every ring learns its place
        # on the wall, so a Weave or an Image is laid on the tile's face in
        # line with its neighbours.  Nothing about the plain tile changes.
        from clayline.wall_pattern import seat_on_wall

        sliced = seat_on_wall(sliced, wall_tile, mesh.bounds)
    requested_range = payload.get("layer_range")
    # The page says when Vase mode is on: its one continuous spiral cannot
    # print past a split of any length, so the proposal reads the form strictly.
    emergence = find_island_emergence(
        sliced,
        transient_layers=_island_split_allowance(_boolean(payload, "z_blend", False)),
    )
    # Island handling is a studio proposal, never an engine-wide range rule:
    # command-line/API callers keep their full-form default, and an explicit
    # range from the artist always wins.  The full Stage-A slice stays cached
    # either way for later range changes and the Item 8 crown interlock.
    # An artist who switched the range off has declined the proposal, and the
    # page says so with island_stop: false; without it every re-slice turned
    # the range back on.
    supports_active = _boolean(payload, "supports_enabled", False)
    island_stop_wanted = _boolean(payload, "island_stop", True) and not supports_active
    default_island_stop = requested_range is None and emergence is not None and island_stop_wanted
    selected = select_layer_range(
        sliced,
        (1, emergence.layer_index) if default_island_stop else requested_range,
    )
    # Capabilities reflect what modulation will actually print: leading empty
    # layers are auto-trimmed there, so the vase-mode hint must look past them.
    try:
        hint_form = trim_leading_empty_layers(selected)
    except ValueError:
        hint_form = selected
    wall = supported_vase_wall(hint_form) if supports_active else None
    hint = zblend_disabled_hint(hint_form if wall is None else wall.sliced, SeamPolicy.CHAINED)
    # The first presentation of an automatic island stop deliberately retains
    # full mesh facts/warnings.  An artist needs to see that the form really
    # continues above the proposed print range, not a falsely truncated mesh.
    display = sliced if default_island_stop else selected
    return sliced, {
        "schema": "clayline.ui.weave-slice.v1",
        "stats": sliced_form_stats(display),
        "centerline": compact_slice_payload(display),
        "print_range": layer_range_payload(selected),
        "island_emergence": _island_emergence_payload(
            emergence, selected.layer_range, applied=default_island_stop
        ),
        "capabilities": {
            "z_blend_eligible": hint is None,
            "z_blend_disabled_hint": hint,
        },
    }


def _island_split_allowance(vase_mode: bool) -> int:
    """How many layers a split may last and still not stop the print.

    Vase mode climbs in one continuous spiral and cannot print a layer in two
    pieces, so with it on a split of any length stops the print, as every split
    did before short ones were let through.  With it off, a short skirt beside
    a dish is printed through: the thread drags across it for a layer or two
    and the wall is one again.
    """

    from clayline.weave_emergence import TRANSIENT_SPLIT_LAYERS

    return 0 if vase_mode else TRANSIENT_SPLIT_LAYERS


def _island_emergence_payload(
    emergence: Any | None,
    selected_range: tuple[int, int],
    *,
    applied: bool,
) -> dict[str, Any] | None:
    """The split the studio read, in the words and numbers the page shows.

    ``applied`` says whether the studio's own island rule chose the range
    (the stop, or Vase mode's crown) rather than the artist.
    """

    if emergence is None:
        return None
    first = emergence.layer_number
    last = emergence.last_layer_number
    islands = emergence.outer_count
    selected_first, selected_last = selected_range
    # Whether the selected band takes in any of the split layers: it has to
    # reach the split's first layer and not start above its last.
    range_includes_islands = selected_last >= first and selected_first <= last
    span = f"Layers {first}\N{EN DASH}{last} split" if last > first else f"Layer {first} splits"
    return {
        "layer": first,
        "last_layer": last,
        "outer_count": islands,
        "base_outer_count": emergence.base_outer_count,
        "default_stop_to_layer": first - 1,
        "default_applied": applied,
        "message": (
            f"{span} into {islands} separate pieces \N{EM DASH} the printer "
            "can't cut the thread between them, so printing stops at layer "
            f"{first - 1}. Raise 'To layer' to print past them."
        ),
        "override_message": (
            f"{span} into {islands} separate pieces. This selected range "
            "includes them, so the thread will drag between the pieces."
            if range_includes_islands and not applied
            else None
        ),
    }


def _crown_finish_payload(
    sliced: Any,
    zblend_path: Any | None,
    *,
    applied: bool | None = None,
    automatic: bool = False,
    transient_layers: int,
) -> dict[str, Any] | None:
    """Return server-owned truth for the island/crown range interlock."""

    from clayline.weave_emergence import find_island_emergence

    emergence = find_island_emergence(sliced, transient_layers=transient_layers)
    if emergence is None:
        return None
    if applied is None:
        applied = bool(zblend_path is not None and zblend_path.has_top_follow)
    first = sliced.source_layer_start + emergence.layer_index + 1
    last = sliced.source_layer_start + len(sliced.layers)
    result = {
        "applied": bool(applied),
        "automatic": automatic,
        "from_layer": first,
        "to_layer": last,
        "message": (
            f"Layers {first}\N{EN DASH}{last} shape the continuous wall's Z contour; "
            f"the terminal path follows the form's top without stacked crown passes."
        ),
    }
    if zblend_path is not None and zblend_path.top_follow is not None:
        requested = [point[2] for point in zblend_path.top_follow.requested]
        supported = zblend_path.top_follow.supported_z_offsets
        result["requested_relief_mm"] = round(max(requested) - min(requested), 6)
        result["reached_relief_mm"] = round(max(supported) - min(supported), 6)
        result["support_scale"] = round(zblend_path.top_follow.support_scale, 6)
        result["slope_clamped"] = zblend_path.top_follow.slope_clamped
        result["ghosted_unsupported"] = zblend_path.top_follow.omitted
    return result


def _attach_top_follow_ghost(trace: dict[str, Any], zblend_path: Any | None) -> None:
    """Add requested-but-unsupported contour as display-only trace metadata."""

    plan = None if zblend_path is None else zblend_path.top_follow
    if plan is None or not plan.ghost_segments:
        return
    trace["ghost_top"] = {
        "source": "requested_top_minus_reachable",
        "reason": "support_limit",
        "segments": [
            [[round(value, 6) for value in start], [round(value, 6) for value in end]]
            for start, end in plan.ghost_segments
        ],
    }


def _support_guide_stream(prepared_result: Any) -> Any:
    """Keep provisional support guides on the same profile as support sizing."""

    source = prepared_result.support_source
    if source is not None and source.reference_stream is not None:
        return source.reference_stream
    if prepared_result.support_reference is not None:
        return prepared_result.support_reference.source_stream
    return source.stream if source is not None else prepared_result.stream


def _mesh_support_analysis_payload(sliced: Any, payload: dict[str, Any]) -> dict[str, Any]:
    from clayline.support_analysis import analyze_mesh_support
    from clayline.weave_range import select_layer_range, trim_leading_empty_layers

    thresholds = {}
    for key in ("threshold", "base_threshold", "curtain_threshold"):
        value = payload.get(key, payload.get("threshold", 0.4))
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 0 <= value <= 0.95
        ):
            raise UiRequestError(f"{key} must be a number between 0 and 0.95")
        thresholds[key] = value
    base_enabled = _boolean(payload, "base_enabled", False)
    curtains_enabled = _boolean(payload, "curtains_enabled", False)
    base_threshold = thresholds["base_threshold"]
    curtain_threshold = thresholds["curtain_threshold"]
    if base_enabled and curtains_enabled:
        threshold, scope = min(base_threshold, curtain_threshold), "base_and_curtains"
    elif base_enabled:
        threshold, scope = base_threshold, "base"
    else:
        threshold = curtain_threshold
        scope = "curtains" if curtains_enabled else "inspection"
    selected = trim_leading_empty_layers(select_layer_range(sliced, payload.get("layer_range")))
    started = time.perf_counter()
    analysis = analyze_mesh_support(
        selected,
        threshold=threshold,
        base_threshold=base_threshold,
        curtain_threshold=curtain_threshold,
        threshold_scope=scope,
    )
    return {
        "analysis": analysis.to_dict(),
        "timing_ms": {"engine": _milliseconds(time.perf_counter() - started)},
    }


# Said when a wall tile from Tessellations carries a Weave or an Image and is
# asked to print in a way that cannot lay them on its face alone.
WALL_TILE_PATTERN_NO_SUPPORTS = (
    "Supports can't be built for a wall tile that carries a Weave or an Image. "
    "Turn Supports off, or switch the tile's Weaves and Images off."
)
WALL_TILE_NO_ROOM = (
    "This wall tile was drawn with no room behind its face for a Weave or an Image. "
    "Turn Weaves and Images on for the wall in Tessellations, so its tiles are drawn deeper."
)


def _modulate_weave_payload(
    sliced: Any,
    payload: dict[str, Any],
    profile_override: Any | None = None,
    profile_prime_mm: float | None = None,
    profile_end_early_mm: float | None = None,
    verify_restore: Any | None = None,
) -> tuple[Any | None, dict[str, Any]]:
    from clayline.support_geometry import curtain_guides
    from clayline.support_models import parse_support_settings
    from clayline.support_primary import supported_vase_wall
    from clayline.wall_pattern import face_room, lays_anything, on_a_wall, tile_swing
    from clayline.weave_emergence import find_island_emergence
    from clayline.weave_range import (
        bottom_disabled_hint,
        interior_disabled_hint,
        layer_range_payload,
        select_layer_range,
        trim_leading_empty_layers,
    )
    from clayline.weave_workflow import prepare_weave_result
    from clayline.weave_zblend import build_zblend_path, zblend_disabled_hint
    from clayline.webui.weave_payload import (
        drag_trace_payload,
        pattern_payload,
        resolve_pattern,
        stream_warning_payload,
    )

    quality = payload.get("quality", "settle")
    if quality not in {"drag", "settle"}:
        raise UiRequestError("quality must be 'drag' or 'settle'")
    pattern = resolve_pattern(payload)
    wall_laid: dict[str, Any] | None = None
    lay = payload.get("wall_lay")
    if lay is not None and on_a_wall(sliced):
        # A tile from a wall whose Weaves and Images are the same on every
        # tile: they are nudged to the wall's steps, as its print files are,
        # before any press (requested 2026-12-08).  Each has its own choice,
        # and each reads its own frame: the tile's place on the wall, or its
        # pattern cell (requested 2026-12-09).
        from clayline.same_pattern import (
            Lattice,
            add_cells,
            mark_skips,
            nudge,
            read_lays,
            read_skips,
        )

        if not isinstance(lay, dict):
            raise UiRequestError("wall_lay must give the wall's two steps")
        try:
            weaves = read_lays(lay["weaves"]) if "weaves" in lay else None
            images = read_lays(lay["images"]) if "images" in lay else None
            steps = Lattice.from_json(lay) if "across" in lay else None
            if steps is not None and "moved" in lay:
                sliced = add_cells(sliced, lay)
            # Each one's Skip layers and fades, counted along the wall or on
            # each tile (requested 2026-12-10).
            skips = lay.get("skips")
            if skips is not None and not isinstance(skips, dict):
                raise ValueError("a wall tile's skips are an object")
            weave_skips = read_skips((skips or {}).get("weaves"))
            image_skips = read_skips((skips or {}).get("images"))
        except ValueError as exc:
            raise UiRequestError("wall_lay must give the wall's two steps") from exc
        if steps is not None:
            from clayline.same_pattern import laid_json

            laid = nudge(pattern, steps, sliced.layer_height, weaves, images)
            pattern = laid.pattern
            # The numbers each prints with on this tile, for the page to say
            # beside its boxes (requested 2026-12-09).
            wall_laid = laid_json(laid)
        pattern = mark_skips(pattern, weave_skips, image_skips)
    press = payload.get("wall_press")
    if (
        isinstance(press, int | float)
        and not isinstance(press, bool)
        and 0.0 <= press < 1.0
        and on_a_wall(sliced)
    ):
        # A tile from a wall pressed to Stands out at most: its Weaves and
        # Images are pressed by the same share as the wall's own print files,
        # so the tile prints as its wall was planned (requested 2026-12-08).
        from clayline.wall_pattern import pressed

        pattern = pressed(pattern, float(press))
    support_settings = (
        parse_support_settings(payload["support_settings"])
        if "support_settings" in payload
        else None
    )
    supports_active = support_settings is not None and support_settings.enabled
    # A Weave or an Image on a wall tile is laid on its face alone, in layers
    # or, with Vase mode on, on its one climbing thread (requested 2026-12-07).
    # Supports are built round the plain tile and do not know the face from
    # the back, so they are refused rather than laid round the tile as if it
    # were a pot.
    patterned_wall_tile = on_a_wall(sliced) and lays_anything(pattern)
    if patterned_wall_tile and supports_active:
        raise UiRequestError(WALL_TILE_PATTERN_NO_SUPPORTS)
    if patterned_wall_tile:
        # A tile is drawn only as deep as its wall's own Weaves and Images
        # need, where they really fall on it (requested 2026-12-08).  One set
        # by hand that reaches further in would press the face's coil into
        # the coil of the tile's own back.
        inward = tile_swing(pattern, sliced)[0]
        room = face_room(sliced)
        if inward > room + 0.05:
            raise UiRequestError(
                WALL_TILE_NO_ROOM
                if room < 0.05
                else (
                    f"These Weaves and Images move the tile's face in by up to {inward:.1f} mm, "
                    f"and it was drawn with room for {room:.1f} mm. Make them shallower, or set "
                    "them in Tessellations so the tiles are drawn deeper."
                )
            )
    split_allowance = _island_split_allowance(pattern.settings.z_blend)
    emergence = find_island_emergence(sliced, transient_layers=split_allowance)
    island_range_auto = _boolean(payload, "island_range_auto", False)
    # The artist declined the island stop (range switched off): no stop is
    # proposed here either, so the range they chose is the whole form.
    island_stop_declined = supports_active or not _boolean(payload, "island_stop", True)
    explicit_range = None if supports_active and island_range_auto else payload.get("layer_range")
    if (
        pattern.settings.z_blend
        and not island_stop_declined
        and (explicit_range is None or island_range_auto)
    ):
        # Vase mode switched on after the slice: the slice let a short split
        # through and proposed no stop, or a later one, but the spiral cannot
        # print past any split, so the studio's island rule decides here.  A
        # range sent with island_range_auto is that earlier proposal, never one
        # the artist typed (typing a layer clears it), so it is read again too.
        island_range_auto = True
        explicit_range = None
    # Top-follow uses the split suffix only as a target field. With it on, Z
    # relief grows through the continuous wall; with it off, the wall stops at
    # the last one-ring layer. The disconnected suffix is never threaded.
    auto_crown = (
        island_range_auto
        and not supports_active
        and emergence is not None
        and pattern.settings.z_blend
        and pattern.settings.follow_top_edge
        and not pattern.settings.level_rim
    )
    island_stop = (
        not auto_crown
        and explicit_range is None
        and island_range_auto
        and not island_stop_declined
        and emergence is not None
    )
    if auto_crown:
        requested_range = None
    elif explicit_range is not None:
        requested_range = explicit_range
    elif island_stop:
        # No crown to absorb the split (Vase mode off, or its level rim on or
        # top-follow off): stop at the split instead of printing islands with
        # dragged threads between them.
        requested_range = (1, emergence.layer_index)
    else:
        requested_range = None
    selected = select_layer_range(sliced, requested_range)
    try:
        selected = trim_leading_empty_layers(selected)
    except ValueError as error:
        raise UiRequestError(str(error)) from error
    bottom_hint = bottom_disabled_hint(selected)
    if bottom_hint is not None and pattern.settings.bottom_layers:
        raise UiRequestError(f"Bottom cannot be enabled: {bottom_hint}")
    # Both gates are checked here, before the quality branch, so the drag
    # preview refuses in exactly the words and with exactly the status settle
    # will use.  Without this one the artist watched ribs appear on the slider
    # and only learned at settle that the range they chose cannot carry them —
    # ribs on a range that does not start at the form's own first layer would
    # be laid on air.
    interior_hint = interior_disabled_hint(selected)
    if interior_hint is not None and pattern.settings.interior != "hollow":
        raise UiRequestError(f"The interior cannot be filled: {interior_hint}")
    # The split this job was read against, so a stop Vase mode called for
    # after the slice reaches the page's range readout too.
    island_emergence = _island_emergence_payload(
        emergence, selected.layer_range, applied=auto_crown or island_stop
    )
    wall = supported_vase_wall(selected) if supports_active else None
    hint = zblend_disabled_hint(selected if wall is None else wall.sliced, pattern.settings.seam)
    if pattern.settings.z_blend and hint is not None:
        # F9.7 + Pete 2026-07-22 (restored-settings deadlock): a persisted
        # Vase mode toggle can refuse a freshly loaded, otherwise-fine form
        # before the only control that clears it (below the fold, hidden
        # until a slice succeeds) ever renders. The refusal itself must
        # carry the one-click way out — house pattern from the pinch
        # warning's inline "apply" action — so the artist is never stuck.
        raise UiRequestError(
            hint,
            code="z_blend_disabled",
            data={
                "recovery_action": {
                    "kind": "disable_z_blend",
                    "label": "Vase mode is on but this form can't use it "
                    "\N{EM DASH} turn off Vase mode and re-slice.",
                }
            },
        )
    started = time.perf_counter()
    if quality == "drag":
        split_vase = wall is not None and pattern.settings.z_blend
        drag_pattern = (
            replace(pattern, settings=replace(pattern.settings, z_blend=False))
            if split_vase
            else pattern
        )
        zblend_path = (
            build_zblend_path(selected, drag_pattern) if drag_pattern.settings.z_blend else None
        )
        crown_finish = _crown_finish_payload(
            selected,
            zblend_path,
            automatic=auto_crown,
            transient_layers=split_allowance,
        )
        trace = drag_trace_payload(
            selected,
            drag_pattern,
            surface_only=_boolean(payload, "surface_only", False),
            max_points=_integer(
                payload,
                "display_point_budget",
                20_000,
                minimum=500,
                maximum=50_000,
            ),
            zblend_path=zblend_path,
            # Stack pieces plans with the clay flow (it widens the beads the
            # nozzle clears); nothing else in the trace reads it.
            flow_multiplier=_flow_multiplier(payload) if pattern.settings.stack_pieces else 1.0,
            # A ring starts an odd base on its rim, as the settled job does.
            rim_start=_lead_in(payload) is not None and not supports_active,
        )
        _attach_top_follow_ghost(trace, zblend_path)
        engine_at = time.perf_counter()
        visuals = pattern_payload(drag_pattern, selected, zblend_path=zblend_path)
        finished = time.perf_counter()
        return None, {
            "schema": "clayline.ui.weave-result.v1",
            "quality": "drag",
            "exportable": False,
            **({"wall_laid": wall_laid} if wall_laid is not None else {}),
            "trace": trace,
            "pattern": visuals,
            "print_range": layer_range_payload(selected),
            "island_emergence": island_emergence,
            "crown_finish": crown_finish,
            "warnings": [],
            "warnings_settled": False,
            "capabilities": {
                "bottom_eligible": bottom_hint is None,
                "bottom_disabled_hint": bottom_hint,
                # The interior rides beside Bottom in the same shape so the
                # Interior control can gray itself out with the reason showing,
                # BEFORE the artist chooses a fill the range cannot carry.
                "interior_eligible": interior_hint is None,
                "interior_disabled_hint": interior_hint,
                "z_blend_eligible": hint is None,
                "z_blend_disabled_hint": hint,
            },
            "timing_ms": {
                "engine_and_decimation": _milliseconds(engine_at - started),
                "pattern_visuals": _milliseconds(finished - engine_at),
                "total": _milliseconds(finished - started),
            },
        }

    flow = _flow_multiplier(payload)
    prime_mm = _optional_finite(payload, "prime_mm", minimum=0.0)
    end_early_mm = _optional_finite(payload, "end_early_mm", minimum=0.0)
    start_charge_e = _optional_finite(payload, "start_charge_e", minimum=0.0)
    lead_in = _lead_in(payload)
    # The studio sends its "Keep clay flowing on crossings" switch (on by
    # default there); a request that does not say keeps the engine's off.
    keep_clay_flowing = _boolean(payload, "keep_clay_flowing", False)
    reproducible = _boolean(payload, "reproducible", False)
    wet_density = (
        DEFAULT_WET_DENSITY_G_CM3
        if payload.get("wet_density_g_cm3") is None
        else _finite(
            payload,
            "wet_density_g_cm3",
            DEFAULT_WET_DENSITY_G_CM3,
            minimum=0.001,
        )
    )
    job_id = payload.get("job_id")
    if job_id is not None and (not isinstance(job_id, str) or not job_id.strip()):
        raise UiRequestError("job_id must be non-blank text when provided")
    if verify_restore is not None:
        job_id = verify_restore.job_id
    prepared_result = prepare_weave_result(
        sliced,
        pattern,
        profile=profile_override,
        profile_prime_mm=profile_prime_mm,
        profile_end_early_mm=profile_end_early_mm,
        flow_multiplier=flow,
        wet_density_g_cm3=wet_density,
        start_charge_e=start_charge_e,
        prime_mm=prime_mm,
        end_early_mm=end_early_mm,
        reproducible=reproducible,
        job_id=job_id,
        layer_range=requested_range,
        keep_clay_flowing=keep_clay_flowing,
        support_settings=support_settings,
        lead_in=lead_in,
    )
    if verify_restore is not None:
        prepared_result = replace(
            prepared_result, supported_restore_body_sha256=verify_restore.supported_body_sha256
        )
    safe_amplitude, safe_swing = _safe_offer(
        prepared_result.sliced,
        pattern,
        zblend_path=prepared_result.zblend_path,
        pinched=any(warning.code.value == "pinch" for warning in prepared_result.warnings),
    )
    engine_at = time.perf_counter()
    trace = _weave_trace_payload(prepared_result)
    guides = (
        curtain_guides(
            _support_guide_stream(prepared_result),
            prepared_result.sliced,
            prepared_result.profile,
            support_settings,
        )
        if support_settings is not None and prepared_result.support_error is not None
        else []
    )
    artifact_stem = _artifact_stem(payload.get("filename"), source_name=sliced.source_path.name)
    finished = time.perf_counter()
    top_follow_applied = bool(
        prepared_result.zblend_path is not None and prepared_result.zblend_path.has_top_follow
    )
    return prepared_result, {
        "schema": "clayline.ui.weave-result.v1",
        "quality": "settle",
        **({"wall_laid": wall_laid} if wall_laid is not None else {}),
        "geometry_exact": prepared_result.support_error is None,
        **({"support_guides": guides} if guides else {}),
        "finalizing": True,
        "exportable": False,
        "filename": f"{artifact_stem}.gcode",
        "trace": trace,
        "warnings": stream_warning_payload(
            prepared_result.warnings,
            safe_amplitude_mm=safe_amplitude,
            safe_swing=safe_swing,
        ),
        "warnings_settled": True,
        "lint": "PENDING — exact geometry is visible; export audit is running.",
        "pattern": pattern_payload(
            pattern,
            prepared_result.sliced,
            zblend_path=prepared_result.zblend_path,
        ),
        "print_range": layer_range_payload(prepared_result.sliced),
        "island_emergence": island_emergence,
        "crown_finish": _crown_finish_payload(
            prepared_result.sliced,
            prepared_result.zblend_path,
            applied=top_follow_applied,
            automatic=auto_crown,
            transient_layers=split_allowance,
        ),
        "capabilities": {
            "bottom_eligible": bottom_hint is None,
            "bottom_disabled_hint": bottom_hint,
            "interior_eligible": interior_hint is None,
            "interior_disabled_hint": interior_hint,
            "z_blend_eligible": hint is None,
            "z_blend_disabled_hint": hint,
        },
        "timing_ms": {
            "exact_geometry": _milliseconds(engine_at - started),
            "serialize_views": _milliseconds(finished - engine_at),
            "total": _milliseconds(finished - started),
        },
    }


# Mirrors the #weaveTopFollowSlope control's own min="1" step="0.25"
# (index.html): the one notch this recovery action ever offers is the same
# one the slider itself would land on.
TOP_FOLLOW_REACH_FLOOR = 1.0
TOP_FOLLOW_REACH_STEP = 0.25


def _lower_zblend_reach_action(prepared_result: Any) -> dict[str, Any] | None:
    """One notch down on Z-blend reach, or ``None`` already at the floor.

    House pattern: mirrors the ``disable_z_blend`` recovery action below —
    a machine ``kind``, a potter-worded ``label``, and here the one number
    the page needs to move the control itself.
    """

    current_reach = prepared_result.pattern.settings.top_follow_slope_multiplier
    next_reach = max(TOP_FOLLOW_REACH_FLOOR, current_reach - TOP_FOLLOW_REACH_STEP)
    if next_reach >= current_reach:
        return None
    return {
        "kind": "lower_zblend_reach",
        "label": f"Lower reach to {next_reach:.2f}\N{MULTIPLICATION SIGN} and rebuild",
        "top_follow_slope_multiplier": next_reach,
    }


def _safe_offer(
    sliced: Any,
    pattern: Any,
    *,
    zblend_path: Any,
    pinched: bool,
) -> tuple[float | None, Any | None]:
    """The pinch warning's one-click offer: Weave 1's amplitude, or every weave's.

    One weave keeps the offer it always had.  With extra weaves every weave
    is scaled together, and the offer carries each one's checked amplitude.
    Nothing is worked out unless the wall pinches.
    """

    from clayline.weave_analysis import largest_pinch_free_amplitude, largest_pinch_free_swing

    if not pinched:
        return None, None
    if pattern.extra_weaves:
        return None, largest_pinch_free_swing(sliced, pattern, zblend_path=zblend_path)
    return largest_pinch_free_amplitude(sliced, pattern, zblend_path=zblend_path), None


# The settings a project file and an error report carry.  One weave printing
# writes the first version, byte for byte; a pattern with extra weaves, with
# Weave 1 switched off, with a weave keeping the same number of waves, or
# with Weave 1 turned by Rotate, writes the second, which Clayline from before
# them refuses as newer.  Supports write the third.  Any weave sharpened writes
# the fourth, with or without supports, which 0.25.4 and every Clayline before
# it refuses as newer rather than opening the job smooth (its page reads a
# saved pattern's settings itself and passes over keys it does not know).
# Band spacing on any weave requires the fifth version for the same reason.
WEAVE_SETTINGS_SCHEMA_V1 = "clayline.weave-settings.v1"
WEAVE_SETTINGS_SCHEMA_V2 = "clayline.weave-settings.v2"
WEAVE_SETTINGS_SCHEMA_V3 = "clayline.weave-settings.v3"
WEAVE_SETTINGS_SCHEMA_V4 = "clayline.weave-settings.v4"
WEAVE_SETTINGS_SCHEMA_V5 = "clayline.weave-settings.v5"


def needs_weave_settings_v4(pattern: Any) -> bool:
    """Whether any weave of ``pattern`` uses a setting only v4 carries.

    Sharpness, Lean, Stretch, Swell or Twirl (requested 2026-12-10).
    """

    from clayline.wave import shapes_phase

    return any(
        weave.wave_sharp != 0.0
        or shapes_phase(weave)
        or weave.swell_mode is not None
        or weave.twirl_mode is not None
        for weave in (pattern.settings, *pattern.extra_weaves)
    )


def weave_settings_schema(pattern: Any, *, has_supports: bool = False) -> str:
    """Choose the oldest settings version that preserves the whole pattern."""

    weaves = (pattern.settings, *pattern.extra_weaves)
    if any(weave.band_spacing_mm is not None for weave in weaves):
        return WEAVE_SETTINGS_SCHEMA_V5
    if needs_weave_settings_v4(pattern):
        return WEAVE_SETTINGS_SCHEMA_V4
    if has_supports:
        return WEAVE_SETTINGS_SCHEMA_V3
    if (
        pattern.extra_weaves
        or not pattern.settings.wave_on
        or pattern.settings.hold_wave_count
        or pattern.settings.rotate_deg != 0.0
    ):
        return WEAVE_SETTINGS_SCHEMA_V2
    return WEAVE_SETTINGS_SCHEMA_V1


def _weave_settings_snapshot(prepared_result: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Serialize exactly what built ``prepared_result``, in the persisted shape.

    Mirrors ``weaveSettingsSnapshot()`` in weave.js / ``StudioSettingsStore``'s
    ``clayline-ui-state.v1`` (pattern_json + placement + slice + export) so a
    settings snapshot pulled from an error report and one restored from the
    studio's own persistence are the same document an artist (or an agent)
    can replay headlessly without guessing at any field.
    """

    from clayline.support_models import SupportSettings
    from clayline.wave import pattern_to_json

    sliced = prepared_result.sliced
    settings = prepared_result.settings
    layer_from, layer_to = sliced.layer_range
    supports = prepared_result.support_settings
    has_support_intent = supports is not None and supports != SupportSettings()
    return {
        "schema": weave_settings_schema(prepared_result.pattern, has_supports=has_support_intent),
        **({"support_settings": supports.to_dict()} if has_support_intent else {}),
        "pattern_json": pattern_to_json(prepared_result.pattern),
        "placement": {
            "up_axis": sliced.up_axis.value,
            "scale": sliced.scale,
            "offset_x": sliced.placement_offset.x,
            "offset_y": sliced.placement_offset.y,
            "rotation_deg": sliced.rotation_deg,
            "rotation_x_deg": sliced.rotation_x_deg,
            "rotation_y_deg": sliced.rotation_y_deg,
            "scale_x": sliced.scale_x,
            "scale_y": sliced.scale_y,
            "scale_z": sliced.scale_z,
        },
        "slice": {
            "profile": prepared_result.profile.name,
            "layer_height": sliced.layer_height,
            "first_layer_height": sliced.first_layer_height,
            "sample_spacing": sliced.sample_spacing,
            "bead_width": settings.bead_width,
            "range_from": layer_from,
            "range_to": layer_to,
            "range_total": sliced.source_layer_total,
            # Written the way the page saves them, only when they differ from
            # a fresh slice, so a failure report replays the stack that failed.
            **({"top_layer": "below"} if sliced.top_layer == "below" else {}),
            **({"hollows": "ignore"} if sliced.hollows == "ignore" else {}),
        },
        "export": {
            "flow_multiplier": settings.flow_multiplier,
            "wet_density_g_cm3": settings.wet_density_g_cm3,
            "reproducible": settings.reproducible,
            "prime_mm": settings.prime_mm,
            "end_early_mm": settings.end_early_mm,
            "start_charge_e": settings.start_charge_e,
            # Written only for a job that asked for the ring, as the page saves it.
            **_lead_in_payload(settings.lead_in),
            # Written the way the page saves it: only when the switch is off.
            **({} if settings.keep_clay_flowing else {"keep_clay_flowing": False}),
            "filename": payload.get("filename"),
        },
        "source": {
            "filename": sliced.source_path.name,
            "source_sha256": sliced.source_sha256,
        },
    }


def _finalize_weave_payload(
    prepared_result: Any,
    payload: dict[str, Any],
) -> tuple[Any, dict[str, Any]]:
    """Finish artifacts from one exact prepared object, never rebuilt geometry."""

    from clayline.support_geometry import curtain_guides
    from clayline.weave_workflow import (
        SupportPlanRefused,
        TopFollowClimbRefused,
        WeaveWorkflowError,
        finalize_weave_result,
    )
    from clayline.webui.weave_payload import warning_rows_with_safe_offer

    started = time.perf_counter()
    try:
        result = finalize_weave_result(prepared_result)
    except SupportPlanRefused as exc:
        draft = exc.draft
        settings = prepared_result.support_settings
        guides = (
            curtain_guides(
                _support_guide_stream(prepared_result),
                prepared_result.sliced,
                prepared_result.profile,
                settings,
            )
            if settings is not None
            else []
        )
        return None, {
            **(
                {"geometry_repaired": True, "trace": _weave_trace_payload(draft)}
                if draft is not None and draft is not prepared_result
                else {}
            ),
            **({"support_guides": guides} if guides else {}),
            "schema": "clayline.ui.weave-finalized.v1",
            "quality": "settle",
            "geometry_exact": False,
            "finalizing": False,
            "exportable": False,
            "support_error": str(exc),
            "support_analysis": None if exc.analysis is None else exc.analysis.to_dict(),
            "settings_snapshot": _weave_settings_snapshot(prepared_result, payload),
        }
    except TopFollowClimbRefused as exc:
        # Layer 3 (no dead ends): the bounded repair in finalize_weave_result
        # already tried easing the rim and rebuilding, up to its budget, and
        # still could not bring this one spot under the climb limit. The
        # headline names something the artist can do about it; the raw
        # internal finding rides in data.technical for reproduction, never
        # as the sentence itself (interface charter: no engine terms surface).
        raise UiRequestError(
            "Z-blend at this reach climbs too steeply in one spot on this form.",
            code="top_follow_climb_refused",
            data={
                "recovery_action": _lower_zblend_reach_action(prepared_result),
                "technical": {"message": str(exc)},
                "settings_snapshot": _weave_settings_snapshot(prepared_result, payload),
            },
        ) from exc
    except WeaveWorkflowError as exc:
        # 2026-07-22 (reopened): "Weave emission failed lint" reached Pete
        # on a fresh install with restored persisted settings — custom wave
        # points, seam policy, print range, none of which the reproduction
        # attempts that chased it carried. The exact settings that produced
        # it ride along in data, so the next occurrence is reproducible from
        # the error report alone instead of a fresh multi-hour investigation.
        # Layer 3: the artist-facing sentence is now the plan's generic one —
        # the raw lint finding is not artist language — and the raw message
        # moves to data.technical alongside it.
        if str(exc).startswith("Weave emission failed lint"):
            raise UiRequestError(
                "Clayline's final check found a problem it could not repair, "
                "so nothing was exported.",
                code="emission_lint_failed",
                data={
                    "technical": {"message": str(exc)},
                    "settings_snapshot": _weave_settings_snapshot(prepared_result, payload),
                },
            ) from exc
        raise
    finalized_at = time.perf_counter()
    # The audit may have eased the shaped rim and rebuilt the path rather than
    # refuse the job.  When it did, the exact trace the artist is looking at is
    # no longer the one being exported, so ``exact`` becomes the repaired trace
    # and the response carries it back for the page to draw.  Without a repair
    # this is the same object it always was, and the identity still holds.
    repaired = result.support_repair
    if repaired is None and result.climb_repair is not None:
        repaired = result.climb_repair.prepared
    exact = prepared_result if repaired is None else repaired
    if result.emission.stream is not exact.stream:
        raise UiRequestError("finalized Weave result rebuilt the exact MoveStream")
    if result.emission.prepared is not exact.prepared:
        raise UiRequestError("finalized Weave result rebuilt the exact prepared trace")
    report = result.job_report.to_dict()
    safe_amplitude, safe_swing = _safe_offer(
        exact.sliced,
        exact.pattern,
        zblend_path=exact.zblend_path,
        pinched=any(warning.code.value == "pinch" for warning in exact.warnings),
    )
    gcode_bytes = result.emission.gcode.encode("utf-8")
    artifact_stem = _artifact_stem(
        payload.get("filename"),
        source_name=exact.sliced.source_path.name,
    )
    # Only the drawn path is replaced. Everything else the settle response sent
    # — the pattern visuals, the reach readout, the print range — describes the
    # same form and the same controls; easing the relief moves the rim by less
    # than those readouts show.
    repaired_views: dict[str, Any] = (
        {}
        if repaired is None
        else {"geometry_repaired": True, "trace": _weave_trace_payload(repaired)}
    )
    finished = time.perf_counter()
    return result, {
        **repaired_views,
        "schema": "clayline.ui.weave-finalized.v1",
        "quality": "settle",
        "geometry_exact": True,
        "finalizing": False,
        "exportable": True,
        "gcode_sha256": hashlib.sha256(gcode_bytes).hexdigest(),
        # W17 sidecar: motion index -> 1-based line in the exact exported file.
        "gcode_line_map": list(result.emission.motion_line_numbers),
        "gcode_line_count": result.emission.gcode.count("\n"),
        "gcode_bytes": len(gcode_bytes),
        "filename": f"{artifact_stem}.gcode",
        "report": report,
        **(
            {"support_analysis": report["support_analysis"]} if "support_analysis" in report else {}
        ),
        "warnings": warning_rows_with_safe_offer(
            report["warnings"],
            safe_amplitude_mm=safe_amplitude,
            safe_swing=safe_swing,
        ),
        "warnings_settled": True,
        "construction": report["construction"],
        "lint": result.emission.lint_report.format(),
        "timing_ms": {
            "artifact_finalize": _milliseconds(finalized_at - started),
            "serialize_views": _milliseconds(finished - finalized_at),
            "total": _milliseconds(finished - started),
        },
    }


# How a wall tile from Tessellations stands in Mesh Mode: as its own file says,
# at its own size.  The same words the page's mesh request carries once
# standWallTile (weave.js) has cleared what the last model left behind.
_WALL_TILE_PLACEMENT = {
    "up": "z",
    "scale": "1",
    "scale_x": "1",
    "scale_y": "1",
    "scale_z": "1",
    "offset_x": "0",
    "offset_y": "0",
    "rotation_deg": "0",
    "rotation_x_deg": "0",
    "rotation_y_deg": "0",
}
# What is passed on from the two requests Mesh Mode's page says it would send
# for a wall tile (wallTileRequests in weave.js).  Anything else is left out:
# no cached result of the page's own session is named, the whole tile always
# prints, and the wall's coil width and layer height are written in below.
_WALL_TILE_SLICE_KEYS = (
    "nozzle",
    "first_layer_height",
    "sample_spacing",
    "hollows",
    "z_blend",
    "supports_enabled",
)
_WALL_TILE_PATH_KEYS = (
    "pattern",
    "flow_multiplier",
    "start_charge_e",
    "lead_in",
    "keep_clay_flowing",
    "support_settings",
    # What Mesh Mode is handed with a tile of a wall that lays its Weaves and
    # Images tile by tile, so a save prints each group as Mesh Mode prints
    # that tile (requested 2026-12-09).  Absent for every other wall.
    "wall_lay",
)


class WallTileNotPrinted(Exception):
    """A wall tile that gets no print file.  Its own file is not affected."""


def _same_length(sent: Any, wanted: float) -> bool:
    return (
        isinstance(sent, (int, float))
        and not isinstance(sent, bool)
        and math.isfinite(sent)
        and abs(float(sent) - wanted) <= 0.005
    )


def wall_tile_print_file(
    body: bytes,
    filename: str,
    *,
    profile: str,
    coil_mm: float,
    layer_mm: float,
    asked: dict[str, Any],
) -> tuple[bytes, int]:
    """The print file Mesh Mode would write for one wall tile, sliced as it stands.

    ``body`` is the tile's file as it was saved and ``filename`` its name, so
    the print file records the model that sits beside it.  ``asked`` holds the
    slice and final-path requests Mesh Mode's page says it would send for a
    wall tile.  The steps are the ones Mesh Mode's own routes run, in their
    order, with no session: nothing the potter has on the table there is
    touched or let go of.

    Three things are the wall's and never Mesh Mode's: the printer, the coil
    width and the layer height.  A tile is drawn for them, and sliced at
    others it prints at the wrong size.  When Mesh Mode is set to another coil
    or layer, the first layer and the spacing of points follow the wall's too.

    Returns the file's bytes and how many warnings the final check left.
    Raises ``WallTileNotPrinted`` for a tile that prints in separate pieces or
    whose supports cannot be built; any other refusal is raised as it is.
    """

    slice_asked = asked.get("slice")
    slice_asked = slice_asked if isinstance(slice_asked, dict) else {}
    path_asked = asked.get("path")
    path_asked = path_asked if isinstance(path_asked, dict) else {}
    slice_request = {key: slice_asked[key] for key in _WALL_TILE_SLICE_KEYS if key in slice_asked}
    if not (
        _same_length(slice_asked.get("bead_width"), coil_mm)
        and _same_length(slice_asked.get("layer_height"), layer_mm)
    ):
        slice_request.pop("first_layer_height", None)
        slice_request.pop("sample_spacing", None)
    slice_request.update(bead_width=coil_mm, layer_height=layer_mm, layer_range=None)
    path_request = {key: path_asked[key] for key in _WALL_TILE_PATH_KEYS if key in path_asked}
    path_request.update(
        quality="settle", reproducible=True, layer_range=None, island_range_auto=False
    )
    # A print file carries its whole pattern, a picture the potter loaded into
    # Mesh Mode's Images included, at several times the picture's size.  For a
    # tile that picture is switched off and shapes nothing, so it is left out
    # of every tile's file.  ``asked`` is shared by all the tiles and is never
    # changed: the pattern passed on is a copy.
    pattern = path_request.get("pattern")
    images = pattern.get("images") if isinstance(pattern, dict) else None
    if isinstance(images, list):
        kept = [
            image
            for image in images
            if not (
                isinstance(image, dict)
                and image.get("enabled") is False
                and image.get("data_base64")
            )
        ]
        if len(kept) != len(images):
            path_request["pattern"] = {**pattern, "images": kept}

    mesh, _ = _load_weave_mesh_payload(
        body, {"filename": filename, "profile": profile, **_WALL_TILE_PLACEMENT}
    )
    sliced, answer = _slice_weave_mesh_payload(mesh, slice_request)
    if answer["island_emergence"] is not None:
        # Mesh Mode would stop such a form where it splits: part of a tile.
        raise WallTileNotPrinted("the tile prints in separate pieces")
    prepared, _ = _modulate_weave_payload(sliced, path_request)
    result, final = _finalize_weave_payload(prepared, {})
    if result is None:
        raise WallTileNotPrinted(str(final.get("support_error") or "no print file was made"))
    return result.emission.gcode.encode("utf-8"), len(final["warnings"])


def _restore_weave_gcode_payload(
    body: bytes,
    mesh: Any | None,
    recipe: Any | None = None,
) -> dict[str, Any]:
    """Expose one strict saved recipe and current mesh-content match state."""

    from clayline.weave_restore import mesh_restore_warning, parse_weave_gcode
    from clayline.webui.weave_payload import pattern_payload

    recipe = parse_weave_gcode(body) if recipe is None else recipe
    warning = None if mesh is None else mesh_restore_warning(recipe, mesh)
    return {
        "schema": "clayline.ui.weave-restore.v1",
        **(
            {
                "support_settings": recipe.support_settings.to_dict(),
                "supported_body_sha256": recipe.supported_body_sha256,
            }
            if recipe.support_settings is not None
            else {}
        ),
        "needs_mesh": mesh is None,
        "source_mesh": {
            "filename": recipe.source_mesh_name,
            "sha256": recipe.source_mesh_sha256,
            "match": None if mesh is None else warning is None,
            "warning": warning,
        },
        "pattern": pattern_payload(recipe.pattern),
        "layer_range": {
            "from": recipe.layer_range[0],
            "to": recipe.layer_range[1],
            "total": recipe.source_layer_total,
            "semantics": "one_based_inclusive",
            "rebased_to_bed": True,
        },
        "settings": {
            "profile": recipe.profile_name,
            "up": recipe.up_axis.value,
            "scale": recipe.scale,
            "offset": [recipe.offset.x, recipe.offset.y],
            "rotation_deg": recipe.rotation_deg,
            "rotation_x_deg": recipe.rotation_x_deg,
            "rotation_y_deg": recipe.rotation_y_deg,
            "scale_x": recipe.scale_x,
            "scale_y": recipe.scale_y,
            "scale_z": recipe.scale_z,
            "layer_height": recipe.layer_height,
            "first_layer_height": recipe.first_layer_height,
            "sample_spacing": recipe.sample_spacing,
            "bead_width": recipe.bead_width,
            "flow_multiplier": recipe.flow_multiplier,
            # Blank in the file means the printer's own charge, and comes back blank.
            "start_charge_e": recipe.start_charge_e,
            # A file that does not say (0.14.6 and earlier) started from the
            # charge at the bed centre, and comes back that way.
            "lead_in": _lead_in_payload(recipe.lead_in).get("lead_in"),
            # A file that does not say (0.7.2 and earlier) stopped the clay on
            # every crossing, and comes back with the switch off.
            "keep_clay_flowing": recipe.keep_clay_flowing,
            "wet_density_g_cm3": recipe.wet_density_g_cm3,
            "prime_mm": recipe.prime_mm,
            "end_early_mm": recipe.end_early_mm,
            "job_id": recipe.job_id,
            "reproducible": recipe.reproducible,
            # "below" for a file 0.5.1 or earlier saved: the page slices that
            # job with only the planes under the top, as it was saved.
            "top_layer": recipe.top_layer,
            # "ignore" when the saved job printed only the outside of the model.
            "hollows": recipe.hollows,
        },
    }


def _restore_recipe_cache_bytes(body: bytes, recipe: Any) -> int:
    """Charge at least the uploaded artifact and the decoded recipe estimate."""

    from clayline.webui.weave_session import estimate_cache_bytes

    return max(len(body), estimate_cache_bytes(recipe))


def _weave_trace_payload(result: Any) -> dict[str, Any]:
    passes = len(result.sliced.layers) + result.pattern.settings.bottom_layers
    prepared = result.emission.prepared if hasattr(result, "emission") else result.prepared
    trace = _prepared_trace_payload(
        prepared,
        passes=passes,
        layer_height=result.sliced.layer_height,
        bead_width=result.sliced.bead_width,
        pass_labels=None,
        page_names=[result.sliced.source_path.name],
        axis_labels={
            "progress": "Layer",
            "horizontal": "Centerline X/Y (mm)",
            "vertical": "Z (mm)",
        },
        layer_labels=_weave_layer_labels(result),
        include_support_roles=result.support_settings is not None,
    )
    _attach_top_follow_ghost(trace, result.zblend_path)
    return trace


def _weave_layer_labels(result: Any) -> list[str]:
    """Name scrubber passes from the exact prepared Weave source moves."""

    from clayline.emit import EmissionMotion
    from clayline.models import MoveKind

    bottom_layers = result.pattern.settings.bottom_layers
    wall_layers = len(result.sliced.layers)
    labels = [
        (
            f"bottom {index + 1} of {bottom_layers}"
            if index < bottom_layers
            else f"wall {index - bottom_layers + 1} of {wall_layers}"
        )
        for index in range(bottom_layers + wall_layers)
    ]
    prepared = result.emission.prepared if hasattr(result, "emission") else result.prepared
    for event in prepared.events:
        if not isinstance(event, EmissionMotion) or event.kind is not MoveKind.PRINT:
            continue
        layer = event.layer
        raw_comment = event.source_move.comment
        comment = "" if raw_comment is None else raw_comment.strip()
        if not (0 <= layer < bottom_layers) or not comment.startswith("bottom "):
            continue
        # Multiple islands share one scrubber pass.  Preserve the common
        # physical bottom-layer label while leaving island detail on each move.
        labels[layer] = comment.partition(" · island ")[0]
    return labels


def _mesh_basename(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise UiRequestError("mesh filename query parameter is required")
    if "\x00" in value or "\r" in value or "\n" in value or Path(value).name != value:
        raise UiRequestError("mesh filename must be a plain basename")
    if len(value.encode("utf-8")) > _MAX_SOURCE_NAME_BYTES:
        raise UiRequestError("mesh filename is too long")
    if Path(value).suffix.lower() not in _MESH_SUFFIXES and not value.lower().endswith(".gcode"):
        raise UiRequestError("mesh filename must end in .obj, .stl, .ply, .3mf, or .gcode")
    return value


def _print_file_name(value: Any) -> str:
    """The print file's own name, as the page has it: one plain file name."""

    if not isinstance(value, str) or not value.strip():
        raise UiRequestError("filename query parameter is required")
    if "\x00" in value or "\r" in value or "\n" in value or Path(value).name != value:
        raise UiRequestError("print file name must be a plain basename")
    if len(value.encode("utf-8")) > 255:
        raise UiRequestError("print file name is too long")
    return value


def _query_optional_float(query: dict[str, str], key: str, default: float | None) -> float | None:
    value = query.get(key)
    if value is None or value == "":
        return default
    return _query_float(query, key, 0.0)


def _query_float(query: dict[str, str], key: str, default: float) -> float:
    value = query.get(key)
    if value is None or value == "":
        return float(default)
    try:
        resolved = float(value)
    except ValueError as exc:
        raise UiRequestError(f"{key} must be a number") from exc
    if not math.isfinite(resolved):
        raise UiRequestError(f"{key} must be finite")
    return resolved


def _weave_work_id(payload: dict[str, Any]) -> str | None:
    value = payload.get("work_id")
    if value is not None and (not isinstance(value, str) or not value or len(value) > 128):
        raise UiRequestError("work_id must be a non-empty string of at most 128 characters")
    return value


def _required_id(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise UiRequestError(f"{key} must be a non-empty opaque id")
    return value


def _lead_in(payload: dict[str, Any]) -> LeadInRing | None:
    """The lead-in ring a request asks for; none keeps the charge at the bed centre."""

    try:
        return parse_lead_in(payload.get("lead_in"))
    except LeadInError as error:
        raise UiRequestError(f"{error}.") from error


def _lead_in_payload(lead_in: LeadInRing | None) -> dict[str, Any]:
    if lead_in is None:
        return {}
    return {"lead_in": {"laps": lead_in.laps, "clearance_mm": lead_in.clearance_mm}}


def _form_warning_payload(warning: Any) -> dict[str, Any]:
    return {
        "code": warning.code.value,
        "severity": warning.severity.value,
        "message": warning.message,
        "layer": None if warning.ring is None else warning.ring.layer_index,
        "island": None if warning.ring is None else warning.ring.island_index,
    }


def _bounds_payload(bounds: Any) -> dict[str, float]:
    return {
        "min_x": bounds.min_x,
        "max_x": bounds.max_x,
        "min_y": bounds.min_y,
        "max_y": bounds.max_y,
        "min_z": bounds.min_z,
        "max_z": bounds.max_z,
    }


def _json_response(response_type: Any, payload: dict[str, Any]) -> Any:
    return response_type(
        content=json.dumps(
            payload,
            allow_nan=False,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8"),
        media_type="application/json",
    )


def _weave_session_cookie() -> str:
    from clayline.webui.weave_session import CACHE_SESSION_COOKIE

    return CACHE_SESSION_COOKIE


def _set_weave_cookie(response: Any, token: str, *, created: bool) -> None:
    from clayline.webui.weave_session import DEFAULT_TTL_SECONDS

    # Refreshing the bounded server-side TTL and cookie together keeps an
    # active console alive; `created` is retained for explicit call-site truth.
    del created
    response.set_cookie(
        _weave_session_cookie(),
        token,
        max_age=int(DEFAULT_TTL_SECONDS),
        httponly=True,
        samesite="strict",
        secure=False,
        path="/api/weave",
    )


def _milliseconds(seconds: float) -> float:
    return round(seconds * 1000.0, 3)


# The last Draw slice, keyed by its print file's SHA-256, for Export Mesh.
# One entry: a new slice replaces it, and a restart forgets it (the route
# then says to slice again).
_DRAW_COIL_CACHE: dict[str, tuple[Any, str]] = {}


_MAKE_LINES_FAILED = "Clayline couldn't make lines from this drawing."
_FINAL_CHECK_FAILED = (
    "Clayline's final check found a problem it could not repair, so nothing was exported. "
    "Try a different size or coil width."
)


def _svg_text(payload: dict[str, Any]) -> str:
    svg = payload.get("svg")
    if not isinstance(svg, str):
        raise UiRequestError("svg must be the file's text")
    return svg


def _svg_examine_response_bytes(payload: dict[str, Any]) -> bytes:
    from clayline.shape_lines import examine

    with _SHAPE_LINES_LOCK:
        answer = examine(_svg_text(payload))
    return json.dumps(answer, allow_nan=False, ensure_ascii=False).encode("utf-8")


def _svg_make_lines_response_bytes(payload: dict[str, Any]) -> bytes:
    from clayline.shape_lines import LARGEST_SIZE_MM, make_lines

    svg = _svg_text(payload)
    picture = payload.get("png")
    if not isinstance(picture, str):
        raise UiRequestError("png must be the painted picture as base64")
    try:
        png = base64.b64decode(picture.removeprefix("data:image/png;base64,"), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise UiRequestError("png must be the painted picture as base64") from exc
    bed = payload.get("bed_mm")
    if bed is not None and not (
        isinstance(bed, list)
        and len(bed) == 2
        and all(
            isinstance(side, int | float) and math.isfinite(side) and 0 < side <= LARGEST_SIZE_MM
            for side in bed
        )
    ):
        raise UiRequestError("bed_mm must be two positive numbers")
    with _SHAPE_LINES_LOCK:
        answer = make_lines(
            svg,
            png,
            bead=_finite(payload, "coil_width_mm", 5.0, minimum=0.1, maximum=100.0),
            join=_finite(payload, "join", 0.2, minimum=0.0, maximum=0.9),
            target_mm=_optional_finite(payload, "target_mm", minimum=1.0, maximum=LARGEST_SIZE_MM),
            bed_mm=None if bed is None else (float(bed[0]), float(bed[1])),
        )
    return json.dumps(answer, allow_nan=False, ensure_ascii=False).encode("utf-8")


def _slice_response_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        _slice_payload(payload),
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def _demo_slice_response_bytes(fixture: str) -> bytes:
    """Run the normal slice worker on one bundled example SVG (read-only)."""

    if not isinstance(fixture, str) or not _DEMO_FIXTURE_NAME.fullmatch(fixture):
        raise UiRequestError("fixture must name a bundled example (letters, digits, - or _)")
    for directory in _DEMO_FIXTURE_DIRS:
        path = _REPO_EXAMPLES / directory / f"{fixture}.svg"
        if path.is_file():
            svg = path.read_text(encoding="utf-8")
            return _slice_response_bytes({"files": [{"name": path.name, "svg": svg}]})
    raise UiRequestError(
        f"no bundled example named {fixture!r} (looked in {', '.join(_DEMO_FIXTURE_DIRS)})",
        status_code=404,
    )


def _write_expanded_sources(
    files: tuple[tuple[str, str, int, Point, float, float], ...],
    root: Path,
) -> tuple[tuple[Path, ...], tuple[Point, ...], tuple[tuple[float, float], ...]]:
    """Write each uploaded SVG once and expand copies into ordered page lists."""

    expanded_sources: list[Path] = []
    nudges: list[Point] = []
    transforms: list[tuple[float, float]] = []
    for index, (name, svg, copies, nudge, rotation, page_scale) in enumerate(files):
        source_directory = root / f"source-{index + 1:02d}"
        source_directory.mkdir()
        path = source_directory / _svg_basename(name)
        path.write_text(svg, encoding="utf-8")
        expanded_sources.extend([path] * copies)
        nudges.extend([nudge] * copies)
        transforms.extend([(rotation, page_scale)] * copies)
    return tuple(expanded_sources), tuple(nudges), tuple(transforms)


def _require_total_bytes_within_limit(
    files: tuple[tuple[str, str, int, Point, float, float], ...],
) -> None:
    # A drawing repeated on several rows is one drawing: count it once.
    total_bytes = sum(len(svg.encode("utf-8")) for svg in {file[1] for file in files})
    if total_bytes > _MAX_TOTAL_BYTES:
        raise UiRequestError(
            f"These files add up to {total_bytes / 1_048_576:.1f} MB — the studio accepts "
            f"up to {_MAX_TOTAL_BYTES // 1_048_576} MB per job. Simplify the drawings or "
            "slice them in smaller groups.",
            code="input_too_large",
            data={"total_bytes": total_bytes, "limit_bytes": _MAX_TOTAL_BYTES},
        )


def _design_sizes(
    expanded_sources: tuple[Path, ...],
    *,
    scale: float | str,
    flatten_tol: float,
) -> tuple[tuple[float, float], ...]:
    """Ingest each unique SVG once (the pipeline's own loader) and measure it.

    This is ingest + bounding box only — no planning, no emission (F9.7's
    live check must be fast) — but the sizing comes from the identical
    ``load_svg`` call the slice path performs, never a re-implementation.
    """

    from clayline.api import load_svg

    sizes_by_path: dict[Path, tuple[float, float]] = {}
    for source in dict.fromkeys(expanded_sources):
        design = load_svg(source, scale=scale, flatten_tol=flatten_tol)
        xs = [point.x for polyline in design.polylines for point in polyline.points]
        ys = [point.y for polyline in design.polylines for point in polyline.points]
        if not xs:
            raise UiRequestError(f"{source.name!r} contains no drawable strokes")
        sizes_by_path[source] = (max(xs) - min(xs), max(ys) - min(ys))
    return tuple(sizes_by_path[source] for source in expanded_sources)


@dataclass(frozen=True)
class _SourceMeasurement:
    size: tuple[float, float]
    strokes: int
    travels: int


def _measure_source_plans(
    expanded_sources: tuple[Path, ...],
    *,
    flatten_tol: float,
    nozzle_diameter: float,
    bead_width: float | None,
    weld_tol: float,
    kiss: bool,
    kiss_tol: float | None,
    overlap_fraction: float,
    layer_height: float,
    z_mode: ZMode,
) -> dict[Path, _SourceMeasurement]:
    """Reuse the schema-2 size check to count each design's paths before area fills."""

    from clayline.api import load_svg

    measurements: dict[Path, _SourceMeasurement] = {}
    for source in dict.fromkeys(expanded_sources):
        design = load_svg(source, scale=1.0, flatten_tol=flatten_tol)
        plan = design.plan(
            nozzle=nozzle_diameter,
            bead_width=bead_width,
            weld_tol=weld_tol,
            kiss=kiss,
            kiss_tol=kiss_tol,
            overlap_fraction=overlap_fraction,
            layer_height=layer_height,
            auto_center=False,
            z_mode=z_mode,
        )
        width = plan.bounds.max_x - plan.bounds.min_x
        height = plan.bounds.max_y - plan.bounds.min_y
        if not math.isfinite(width) or not math.isfinite(height) or max(width, height) <= 0:
            # Schema 2 writes every pass row to its own source, so the row is
            # the source's place in the list.
            raise _nothing_to_print(
                expanded_sources.index(source) + 1,
                has_lines=bool(plan.strokes),
                only_filled_shapes=design.only_filled_shapes,
            )
        measurements[source] = _SourceMeasurement(
            (width, height), len(plan.strokes), len(plan.travels)
        )
    return measurements


def _nothing_to_print(
    pass_number: int,
    *,
    has_lines: bool,
    only_filled_shapes: bool = False,
) -> UiRequestError:
    """A Draw pass the planner leaves nothing on, named by its row.

    The live size check stops on it before Slice can run, and a slice that
    reaches one anyway says the same, never the engine's page id.

    A file of filled shapes normally gets lines when it is added, so this is
    reached only after Use original or a failed conversion.  The row offers Make
    lines again on such a pass, so that is what the sentence asks for.
    """

    if has_lines:
        reason = "its lines are too short to lay a coil. Draw on it, or remove the pass."
    elif only_filled_shapes:
        reason = "this file holds only filled shapes. Press Make lines again, or remove the pass."
    else:
        reason = "it has no lines to follow. Draw on it, or remove the pass."
    return UiRequestError(
        f"Pass {pass_number} has nothing to print: {reason}",
        code="pass_has_nothing_to_print",
        data={"pass": pass_number},
    )


def _layout_overflow_error(
    expanded_sources: tuple[Path, ...],
    nudges: tuple[Point, ...],
    request: Any,
) -> UiRequestError:
    """Build the F9.7 bed-overflow 422 with per-page numbers and ways out."""

    from clayline.profiles import load_profile
    from clayline.stack import check_layout

    profile = (
        request.profile if isinstance(request.profile, Profile) else load_profile(request.profile)
    )
    sizes = _design_sizes(
        expanded_sources,
        scale=request.scale,
        flatten_tol=request.flatten_tol,
    )
    check = check_layout(
        sizes,
        nudges,
        page_gap=request.page_gap,
        page_mode=request.page_mode,
        profile=profile,
    )
    data = {
        "needed_x_mm": _mm(check.needed_x_mm),
        "needed_y_mm": _mm(check.needed_y_mm),
        "bed_x_mm": _mm(check.bed_x_mm),
        "bed_y_mm": _mm(check.bed_y_mm),
        "page_count": len(expanded_sources),
        "page_gap_mm": _mm(request.page_gap),
        "page_mode": request.page_mode.value,
    }
    page_count = len(expanded_sources)
    if page_count > 1 and request.page_mode is PageMode.BED:
        if check.needed_x_mm > check.bed_x_mm + 1e-6:
            needed, bed = _mm(check.needed_x_mm), _mm(check.bed_x_mm)
        elif check.needed_y_mm > check.bed_y_mm + 1e-6:
            needed, bed = _mm(check.needed_y_mm), _mm(check.bed_y_mm)
        else:
            return UiRequestError(
                f"These {page_count} pages sit partly off the bed — the placement nudges "
                "push the layout outside. Reduce the nudges or re-center the pages.",
                code="bed_overflow",
                data=data,
            )
        return UiRequestError(
            f"These {page_count} pages don't fit side by side ({needed:g} mm needed, "
            f"bed is {bed:g} mm). Try the design's own size, a smaller gap, or Stack mode.",
            code="bed_overflow",
            data=data,
        )
    widest = max(check.placements, key=lambda item: item.width_mm * item.height_mm)
    if (
        widest.width_mm <= check.bed_x_mm + 1e-6
        and widest.height_mm <= check.bed_y_mm + 1e-6
        and all(
            placement.width_mm <= check.bed_x_mm + 1e-6
            and placement.height_mm <= check.bed_y_mm + 1e-6
            for placement in check.placements
        )
    ):
        return UiRequestError(
            "The design fits the bed, but its placement nudge pushes it outside. "
            "Reduce the nudge or re-center it.",
            code="out_of_bed",
            data=data,
        )
    return UiRequestError(
        f"This design doesn't fit the bed ({_mm(widest.width_mm):g} x "
        f"{_mm(widest.height_mm):g} mm; bed is {_mm(check.bed_x_mm):g} x "
        f"{_mm(check.bed_y_mm):g} mm). Try the design's own size or a smaller scale.",
        code="out_of_bed",
        data=data,
    )


def _mm(value: float) -> float:
    return round(float(value), 1)


def _layout_check_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """F9.7 pre-slice bed-fit check: ingest + bbox through the slice layout math."""

    from clayline.profiles import load_profile
    from clayline.stack import check_layout

    draw_schema_version = _draw_schema_version(payload)
    explicit_passes = draw_schema_version == 2
    files = _validated_files(payload.get("files"), explicit_passes=explicit_passes)
    _require_total_bytes_within_limit(files)
    page_mode = PageMode(_string(payload, "page_mode", _defaults.DEFAULT_PAGE_MODE))
    if explicit_passes and page_mode is not PageMode.STACK:
        raise UiRequestError("draw_schema_version 2 pass rows require page_mode='stack'")
    if explicit_passes and payload.get("scale") is not None:
        raise UiRequestError(
            "draw_schema_version 2 uses per-pass Size; global scale must be null or omitted"
        )
    page_gap = _finite(payload, "page_gap", _defaults.DEFAULT_PAGE_GAP_MM, minimum=0.0)
    profile = load_profile(_string(payload, "profile", "potterbot-xl"))
    scale = (
        1.0
        if explicit_passes
        else (
            _defaults.resolved_scale(_defaults.DEFAULT_SCALE)
            if payload.get("scale") is None
            else _scale(payload["scale"])
        )
    )
    flatten_tol = _finite(payload, "flatten_tol", _defaults.DEFAULT_FLATTEN_TOL_MM, minimum=0.001)

    with tempfile.TemporaryDirectory(prefix="clayline-ui-layout-") as directory:
        expanded_sources, nudges, transforms = _write_expanded_sources(files, Path(directory))
        if explicit_passes:
            measurements = _measure_source_plans(
                expanded_sources,
                flatten_tol=flatten_tol,
                nozzle_diameter=_finite(
                    payload,
                    "nozzle",
                    _defaults.DEFAULT_NOZZLE_DIAMETER_MM,
                    minimum=0.01,
                ),
                bead_width=_optional_finite(payload, "bead_width", minimum=0.01),
                weld_tol=_finite(
                    payload,
                    "weld_tol",
                    _defaults.DEFAULT_WELD_TOL_MM,
                    minimum=0.0,
                ),
                kiss=_boolean(payload, "kiss", _defaults.DEFAULT_KISS),
                kiss_tol=_optional_finite(payload, "kiss_tol", minimum=0.0),
                overlap_fraction=_finite(
                    payload,
                    "overlap_fraction",
                    0.2,
                    minimum=0.0,
                    maximum=1.0,
                ),
                layer_height=_finite(
                    payload,
                    "layer_height",
                    _defaults.DEFAULT_LAYER_HEIGHT_MM,
                    minimum=0.001,
                ),
                z_mode=ZMode(_string(payload, "z_mode", _defaults.DEFAULT_Z_MODE)),
            )
            source_sizes = tuple(measurements[source].size for source in expanded_sources)
        else:
            source_sizes = _design_sizes(
                expanded_sources,
                scale=scale,
                flatten_tol=flatten_tol,
            )
        sizes = tuple(
            _transformed_size(size, rotation, page_scale)
            for size, (rotation, page_scale) in zip(source_sizes, transforms, strict=True)
        )
        check = check_layout(
            sizes,
            nudges,
            page_gap=page_gap,
            page_mode=page_mode,
            profile=profile,
        )
    return {
        "fits": check.fits,
        "needed_x_mm": _round3(check.needed_x_mm),
        "needed_y_mm": _round3(check.needed_y_mm),
        "bed_x_mm": _round3(check.bed_x_mm),
        "bed_y_mm": _round3(check.bed_y_mm),
        "pages": [
            {
                "name": source.stem,
                "w_mm": _round3(placement.width_mm),
                "h_mm": _round3(placement.height_mm),
                "x0": _round3(placement.min_x),
                "y0": _round3(placement.min_y),
                "x1": _round3(placement.max_x),
                "y1": _round3(placement.max_y),
                "rotation_deg": _round3(transform[0]),
                "scale_factor": _round3(transform[1]),
                **(
                    {
                        "source_w_mm": source_size[0],
                        "source_h_mm": source_size[1],
                        "source_longest_mm": max(source_size),
                        "source_strokes": measurements[source].strokes,
                        "source_travels": measurements[source].travels,
                    }
                    if explicit_passes
                    else {}
                ),
            }
            for source, placement, transform, source_size in zip(
                expanded_sources,
                check.placements,
                transforms,
                source_sizes,
                strict=True,
            )
        ],
    }


def _transformed_size(
    size: tuple[float, float], rotation_deg: float, page_scale: float
) -> tuple[float, float]:
    """Axis-aligned bounding size of a rotated, scaled page (live bed-fit)."""

    import math as _math

    width, height = size
    angle = _math.radians(rotation_deg)
    cos_a = abs(_math.cos(angle))
    sin_a = abs(_math.sin(angle))
    return (
        page_scale * (width * cos_a + height * sin_a),
        page_scale * (width * sin_a + height * cos_a),
    )


def _round3(value: float) -> float:
    return round(float(value), 3)


def _layout_check_response_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        _layout_check_payload(payload),
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def _prepared_trace_payload(
    prepared: Any,
    *,
    passes: int,
    layer_height: float,
    bead_width: float | None = None,
    pass_labels: list[str] | None,
    page_names: list[str],
    axis_labels: dict[str, str] | None = None,
    layer_labels: list[str] | None = None,
    stroke_indices: dict[tuple[int, str], int] | None = None,
    stroke_elements: dict[tuple[int, str], str] | None = None,
    global_pass_order: bool = False,
    include_support_roles: bool = False,
) -> dict[str, Any]:
    """Mode-neutral serializer for one exact prepared emission trace."""

    from clayline.emit import EmissionMotion, is_flowing_crossing
    from clayline.models import MoveKind
    from clayline.support_analysis import deposition_role
    from clayline.work_cancel import check_cancelled

    indices = {} if stroke_indices is None else dict(stroke_indices)
    elements = {} if stroke_elements is None else dict(stroke_elements)
    moves: list[list[Any]] = []
    # Stretches the route lays twice (Draw lines drawn on top of each other,
    # Pete, 2026-12-03), as inclusive [first, last] runs of indices into
    # `moves`.  The fact travels in `meta`, in its own key, because the flow
    # column cannot say it (ripple and first-layer factors change flow too) and
    # no existing move column may shift.  A job with no repeats never gets the
    # key, so its payload is byte-identical to before.
    laid_twice_runs: list[list[int]] = []
    # [start, stop, min, max] for each continuous stretch of automatic
    # vase ramp. Keep the design's range separately from the delivered
    # multipliers in moves[start:stop], without adding columns to the trace.
    vase_rise_runs: list[list[int | float]] = []
    for index, event in enumerate(prepared.events):
        if index % 2048 == 0:
            check_cancelled()
        if not isinstance(event, EmissionMotion):
            continue
        flow = event.source_move.flow_multiplier
        if event.kind in (MoveKind.PRINT, MoveKind.CARRY, MoveKind.THREAD_RELEASE):
            kind = 1 if event.extrude else 2
        elif is_flowing_crossing(event):
            kind = 1
            # The source travel has no first-layer boost. Read the bead the
            # emitter actually laid, relative to the same job flow as the wall.
            settings = prepared.settings
            bead = settings.deposit_area_mm2 or settings.bead_width * settings.layer_height
            flow = event.area_mm2 / (bead * settings.flow_multiplier)
        else:
            kind = 0
        pass_index = event.layer
        if global_pass_order:
            # Schema-2 jobs always carry one layer per page today.  Retain the
            # general page-major formula without multiplying by the total pass
            # count passed to this serializer.
            layers_per_page = max(1, passes // max(1, len(page_names)))
            pass_index = event.page * layers_per_page + event.layer
        key = None if event.stroke is None else (event.page, event.stroke)
        if key is not None and key not in indices:
            indices[key] = len(indices)
            metadata = dict(event.source_move.metadata)
            elements[key] = str(metadata.get("page_name", ""))
        moves.append(
            [
                round(event.point.x, 6),
                round(event.point.y, 6),
                round(event.point.z, 6),
                kind,
                pass_index,
                -1 if key is None else indices.get(key, -1),
                pass_index if global_pass_order else event.page,
                "" if key is None else elements.get(key, ""),
                # W16 (additive column): the flow multiplier the E math used,
                # so the preview can color by clay flow without recomputing.
                round(flow, 4),
            ]
        )
        if include_support_roles:
            moves[-1].extend(
                (deposition_role(event) if kind else None, event.source_move.support_id)
            )
        if kind == 1:
            last = len(moves) - 1
            for name, value in event.source_move.metadata:
                if name == "times_laid" and int(value or 1) > 1:
                    if laid_twice_runs and laid_twice_runs[-1][1] == last - 1:
                        laid_twice_runs[-1][1] = last
                    else:
                        laid_twice_runs.append([last, last])
                elif name == "vase_rise_flow":
                    design = float(value)
                    if vase_rise_runs and vase_rise_runs[-1][1] == last:
                        run = vase_rise_runs[-1]
                        run[1] = last + 1
                        run[2] = min(run[2], design)
                        run[3] = max(run[3], design)
                    else:
                        vase_rise_runs.append([last, last + 1, design, design])
    initial = prepared.initial_point
    meta: dict[str, Any] = {
        "passes": passes,
        "layer_height": layer_height,
    }
    if bead_width is not None:
        # Weave's pseudo-tube viewport consumes the exact sliced width.  Draw
        # keeps its historical trace meta shape and reads the same fact from
        # the finalized report parameters instead.
        meta["bead_width"] = bead_width
    # Tiles retains its historical `pass_labels` key and exact meta shape.
    # Weave supplies honest layer terminology through the mode-neutral keys.
    if pass_labels is not None:
        meta["pass_labels"] = pass_labels
    meta["page_names"] = page_names
    meta["start"] = (
        None if initial is None else [round(initial.x, 6), round(initial.y, 6), round(initial.z, 6)]
    )
    if axis_labels is not None:
        meta["axis_labels"] = axis_labels
    if layer_labels is not None:
        meta["layer_labels"] = layer_labels
    if laid_twice_runs:
        meta["laid_twice"] = laid_twice_runs
    if vase_rise_runs:
        meta["vase_rise_flow"] = vase_rise_runs
    return {"moves": moves, "meta": meta}


def _laid_twice_summary(trace: dict[str, Any]) -> dict[str, Any] | None:
    """Count the stretches one layer lays twice, for the result sentence.

    Reads the first layer that has any, from the trace's own marked runs.  A
    stretch is walked twice, so it counts once per pair of walks and its
    length is half the walked length.  A run also ends where the line turns
    straight back on itself, so a line that runs back along itself still reads
    as two walks.  None when nothing is laid twice (the response then carries
    nothing new).
    """

    runs = trace.get("meta", {}).get("laid_twice")
    if not runs:
        return None
    moves = trace["moves"]
    start = trace["meta"].get("start")
    first = moves[runs[0][0]]
    page, layer = first[6], first[4]
    walks = 0
    walked_mm = 0.0
    for lo, hi in runs:
        if moves[lo][6] != page or moves[lo][4] != layer:
            continue
        walks += 1
        direction = None
        for index in range(lo, hi + 1):
            before = moves[index - 1] if index > 0 else start
            if before is None:
                continue
            dx = moves[index][0] - before[0]
            dy = moves[index][1] - before[1]
            length = math.hypot(dx, dy)
            if length <= 1e-9:
                continue
            heading = (dx / length, dy / length)
            turned_back = (
                direction is not None
                and direction[0] * heading[0] + direction[1] * heading[1] < -0.5
            )
            if turned_back:
                walks += 1
            direction = heading
            walked_mm += length
    if not walks:
        return None
    return {"stretches": (walks + 1) // 2, "mm_per_layer": round(walked_mm / 2.0, 1)}


def _trace_payload(emission: Any) -> dict[str, Any]:
    """Serialize the exact export trace for the F9.5 scrubber (rule R2).

    Every entry is one prepared :class:`~clayline.emit.EmissionMotion` — the
    same events, in the same order, that FullControl turns into the G-code
    body one line per motion (``stats.motion_count`` in the header counts the
    identical events).  There is no parallel display-geometry path.

    Move layout: ``[x, y, z, kind, pass_idx, stroke_idx, page_idx, elem]``
    with kind 0=travel, 1=extrude, 2=non-deposit tail; coordinates are plan mm
    (the same frame the plotly figure uses).  ``stroke_idx`` is the plan-level
    stroke index across pages (travels carry the stroke they approach);
    ``elem`` is the source SVG element provenance of that stroke.
    """

    job = emission.laid_out_job
    stroke_indices: dict[tuple[int, str], int] = {}
    stroke_elems: dict[tuple[int, str], str] = {}
    for page_index, page in enumerate(job.pages):
        for stroke in page.plan.strokes:
            key = (page_index, stroke.id)
            stroke_indices[key] = len(stroke_indices)
            stroke_elems[key] = _stroke_elem(stroke)
    global_pass_order = (
        job.pass_model is PassModel.EXPLICIT_PASSES and job.page_mode is PageMode.STACK
    )
    passes = len(job.pages) * job.settings.layers if global_pass_order else job.settings.layers
    return _prepared_trace_payload(
        emission.prepared,
        passes=passes,
        layer_height=job.settings.layer_height,
        pass_labels=[f"Pass {index + 1} of {passes}" for index in range(passes)],
        page_names=[page.name for page in job.pages],
        stroke_indices=stroke_indices,
        stroke_elements=stroke_elems,
        global_pass_order=global_pass_order,
    )


def _stroke_elem(stroke: Any) -> str:
    """One human-readable provenance label per plan stroke (F2.3)."""

    labels: list[str] = []
    for provenance in stroke.provenance:
        label = provenance.element_id or f"element[{provenance.element_index}]"
        if label not in labels:
            labels.append(label)
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    return f"{labels[0]} (+{len(labels) - 1} more)"


def _validated_files(
    value: Any,
    *,
    explicit_passes: bool = False,
) -> tuple[tuple[str, str, int, Point, float, float], ...]:
    if not isinstance(value, list) or not value:
        raise UiRequestError("add at least one SVG file")
    if len(value) > _MAX_FILES:
        raise UiRequestError(f"local UI accepts at most {_MAX_FILES} source files per job")
    files: list[tuple[str, str, int, Point, float, float]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise UiRequestError(f"file {index + 1} must be an object")
        name = item.get("name")
        svg = item.get("svg")
        if not isinstance(name, str) or not name.strip():
            raise UiRequestError(f"file {index + 1} needs a name")
        if not isinstance(svg, str) or "<svg" not in svg[:4096].lower():
            raise UiRequestError(f"{name!r} is not recognizable SVG text")
        svg_bytes = len(svg.encode("utf-8"))
        if svg_bytes > _MAX_SVG_BYTES:
            raise UiRequestError(
                f"'{name}' is {svg_bytes / 1_048_576:.1f} MB — the studio accepts files up "
                f"to {_MAX_SVG_BYTES // 1_048_576} MB. Simplify the drawing (fewer points) "
                "and try again.",
                code="input_too_large",
                data={
                    "name": name,
                    "actual_bytes": svg_bytes,
                    "limit_bytes": _MAX_SVG_BYTES,
                },
            )
        # A Draw row's Passes number arrives as copies: the drawing is sent once
        # and printed that many times, one pass on top of the other.
        copies = item.get("copies", 1)
        if isinstance(copies, bool) or not isinstance(copies, int) or not 1 <= copies <= 100:
            raise UiRequestError(f"{name!r} passes must be a whole number from 1 to 100")
        nudge = Point(
            _mapping_finite(item, "nudge_x", 0.0),
            _mapping_finite(item, "nudge_y", 0.0),
        )
        rotation = _mapping_finite(item, "rotation_deg", 0.0)
        page_scale = _mapping_finite(item, "scale_factor", 1.0, minimum=0.01, maximum=100.0)
        files.append((name, svg, copies, nudge, rotation, page_scale))
    if sum(file[2] for file in files) > 100:
        raise UiRequestError("a job prints at most 100 passes")
    return tuple(files)


def _svg_basename(name: str) -> str:
    basename = Path(name.replace("\\", "/")).name
    if not basename.lower().endswith(".svg"):
        raise UiRequestError(f"{name!r} must have an .svg filename")
    if basename in {".svg", "..svg"} or any(ord(character) < 32 for character in basename):
        raise UiRequestError(f"{name!r} is not a safe SVG filename")
    if len(basename.encode("utf-8")) > _MAX_SOURCE_NAME_BYTES:
        raise UiRequestError(f"{name!r} exceeds the {_MAX_SOURCE_NAME_BYTES}-byte filename limit")
    return basename


def _artifact_stem(value: Any, *, source_name: str | None = None) -> str:
    """Resolve the export stem: explicit name, else the first page's SVG stem."""

    if not isinstance(value, str) or not value.strip():
        if source_name is not None:
            derived = _safe_stem_text(Path(source_name.replace("\\", "/")).stem)
            if derived:
                return derived
        return "clayline-job"
    basename = Path(value.replace("\\", "/")).name.strip()
    stem = Path(basename).stem if basename.lower().endswith(".gcode") else basename
    return _safe_stem_text(stem) or "clayline-job"


def _safe_stem_text(stem: str) -> str:
    safe = _UNSAFE_FILENAME_CHARS.sub("-", stem).strip("-._")
    return safe[:_MAX_ARTIFACT_STEM_CHARS].rstrip("-._")


def _svg_first_word(name: str) -> str:
    """First word of an SVG's name — the token before the first -, _ or space."""

    stem = Path(str(name).replace("\\", "/")).stem
    token = re.split(r"[-_\s]+", stem, maxsplit=1)[0]
    return _safe_stem_text(token)


def _default_export_stem(file_names: list[str]) -> str:
    """Default export name: the first word of every included SVG, joined.

    Pete 2026-07-23: name a multi-tile job after its parts, not just the
    first file. Duplicate first words collapse (two copies of one tile add
    one word), order is preserved, and the whole thing is length-capped.
    """

    words: list[str] = []
    for name in file_names:
        word = _svg_first_word(name)
        if word and word not in words:
            words.append(word)
    joined = "-".join(words)[:_MAX_ARTIFACT_STEM_CHARS].rstrip("-._")
    return joined or "clayline-job"


def _profile_label(name: str) -> str:
    return {
        "delta-wasp-2040-clay": "Delta WASP 2040 Clay",
        "eazao-matrix-m500": "Eazao Matrix M500",
        "eazao-zero": "Eazao Zero",
        "potterbot-10-micro": "PotterBot Micro 10",
        "potterbot-10-pro": "PotterBot 10 Pro",
        "potterbot-super-10": "PotterBot Super 10",
        "potterbot-xl": "PotterBot 10 XL",
        "wasp-40100-ldm": "Delta WASP 40100 Clay (40100 LDM)",
        "generic-reprap-paste": "Generic RepRap paste",
        "generic-marlin-paste": "Generic Marlin paste",
    }.get(name, name)


def _profile_facts(name: str) -> str | None:
    return {
        "delta-wasp-2040-clay": ("round 200 mm bed — using the safe centered 120 x 120 mm square"),
        "wasp-40100-ldm": ("round 400 mm bed — using the safe centered 240 x 240 mm square"),
    }.get(name)


def _draw_schema_version(payload: dict[str, Any]) -> int | None:
    if "draw_schema_version" not in payload:
        return None
    value = payload["draw_schema_version"]
    if isinstance(value, bool) or not isinstance(value, int) or value != 2:
        raise UiRequestError("draw_schema_version must be 2 when provided")
    return value


def _scale(value: Any) -> float | str:
    if isinstance(value, str) and value.startswith("fit:"):
        suffix = value.removeprefix("fit:")
        try:
            size = float(suffix)
        except ValueError as exc:
            raise UiRequestError("fit scale must end in millimetres") from exc
        if not math.isfinite(size) or size <= 0:
            raise UiRequestError("fit scale must be finite and positive")
        return f"fit:{size:g}"
    if isinstance(value, bool):
        raise UiRequestError("scale must be numeric or fit:<millimetres>")
    try:
        scale = float(value)
    except (TypeError, ValueError) as exc:
        raise UiRequestError("scale must be numeric or fit:<millimetres>") from exc
    if not math.isfinite(scale) or scale <= 0:
        raise UiRequestError("scale must be finite and positive")
    return scale


# What the page calls each box, so a refusal names something the potter can see.
_BOX_WORDS: dict[str, tuple[str, str]] = {
    "bead_width": ("Coil width", " mm"),
    "bed_offset": ("Work surface height", " mm"),
    "coil_width_mm": ("Coil width", " mm"),
    "first_layer_height": ("First layer height", " mm"),
    "flatten_tol": ("Curve smoothness", " mm"),
    "flow_modulation": ("Hand ripple flow", ""),
    "flow_multiplier": ("Clay flow", ""),
    "join": ("Side-by-side join", ""),
    "joint_boost": ("Protect the thread", ""),
    "layer_height": ("Layer height", " mm"),
    "modulation_wavelength": ("Ripple length", " mm"),
    "nozzle": ("Nozzle opening", " mm"),
    "overlap_fraction": ("Side-by-side join", ""),
    "page_gap": ("Gap between passes", " mm"),
    "page_pause_seconds": ("Pause between passes", " seconds"),
    "rotation_deg": ("Rotation", " degrees"),
    "sample_spacing": ("Pattern smoothness", " mm"),
    "standoff_z": ("Nozzle height above canvas", " mm"),
    "start_charge_e": ("Start charge", ""),
    "lead_in": ("Lead-in ring", ""),
    "target_mm": ("Size", " mm"),
    "weld_tol": ("Join ends that nearly touch", " mm"),
    "z_modulation": ("Hand ripple height", " mm"),
    "z_step_per_layer": ("Raise nozzle each pass", " mm"),
}


def _finite(
    payload: dict[str, Any],
    key: str,
    default: float,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    return _mapping_finite(payload, key, default, minimum=minimum, maximum=maximum)


def _flow_multiplier(payload: dict[str, Any]) -> float:
    """The request's clay flow (``flow_multiplier``, or the older ``flow``)."""

    flow_value = payload.get(
        "flow_multiplier", payload.get("flow", _defaults.DEFAULT_FLOW_MULTIPLIER)
    )
    if isinstance(flow_value, bool) or not isinstance(flow_value, (int, float)):
        raise UiRequestError("flow_multiplier must be a number")
    flow = float(flow_value)
    if not math.isfinite(flow) or flow <= 0:
        raise UiRequestError("flow_multiplier must be finite and positive")
    return flow


def _optional_finite(
    payload: dict[str, Any],
    key: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    return _mapping_finite(payload, key, 0.0, minimum=minimum, maximum=maximum)


def _mapping_finite(
    payload: dict[str, Any],
    key: str,
    default: float,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    name, unit = _BOX_WORDS.get(key, (key, ""))
    value = payload.get(key, default)
    if isinstance(value, bool):
        raise UiRequestError(f"{name} needs a number.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise UiRequestError(f"{name} needs a number.") from exc
    if not math.isfinite(number):
        raise UiRequestError(f"{name} needs a number.")
    if minimum is not None and number < minimum:
        raise UiRequestError(f"{name} must be at least {minimum:g}{unit}.")
    if maximum is not None and number > maximum:
        raise UiRequestError(f"{name} must be at most {maximum:g}{unit}.")
    return number


def _integer(
    payload: dict[str, Any],
    key: str,
    default: int,
    *,
    minimum: int,
    maximum: int,
) -> int:
    value = payload.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise UiRequestError(f"{key} must be an integer")
    if not minimum <= value <= maximum:
        raise UiRequestError(f"{key} must be between {minimum} and {maximum}")
    return value


def _boolean(payload: dict[str, Any], key: str, default: bool) -> bool:
    value = payload.get(key, default)
    if not isinstance(value, bool):
        raise UiRequestError(f"{key} must be true or false")
    return value


def _string(payload: dict[str, Any], key: str, default: str) -> str:
    value = payload.get(key, default)
    if not isinstance(value, str) or not value.strip():
        raise UiRequestError(f"{key} must be a non-empty string")
    return value


__all__ = ["SESSION_COOKIE", "UiRequestError", "create_app", "run_ui"]
