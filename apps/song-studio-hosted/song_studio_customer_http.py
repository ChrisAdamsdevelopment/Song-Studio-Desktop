"""Authenticated customer songwriting workspace HTTP routes.

Mounted only when separate customer authentication and separate customer
workspace storage are configured. Never exposes owner data, private research,
workspace backup dumps, MCP operations, or un-metered paid AI inference.
"""
import json
from pathlib import Path
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

from song_studio_breakdown import build_breakdown, verify_breakdown
from song_studio_customer_policy import CURRENCY, CUSTOMER_SCOPE, PRICE_CENTS, TRIAL_DAYS
from song_studio_customer_seed import CustomerSeedUnavailableError
from song_studio_customer_workspace import (
    CustomerConflictError,
    CustomerInputError,
    CustomerNotFoundError,
)
from song_studio_lyric_tools import analyze_line

HERE = Path(__file__).resolve().parent


async def _limited_body(request, limit):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > limit:
            raise CustomerInputError("Request too large.")
    return bytes(raw)


def customer_workspace_routes(
    workspaces,
    verifier,
    customer_auth,
    settings,
    secure_headers,
    *,
    billing_enabled=False,
    metered_enabled=False,
):
    def json_resp(data, status=200):
        r = secure_headers(JSONResponse(data, status_code=status))
        r.headers["Cache-Control"] = "no-store"
        return r

    async def verify_customer(request):
        h = request.headers.get("authorization", "")
        if not h.startswith("Bearer "):
            raise PermissionError("Customer sign-in required.")
        return await run_in_threadpool(verifier.verify, h[7:])

    async def workspace_shell(request):
        response = FileResponse(HERE / "song_studio_host.html", media_type="text/html")
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "connect-src 'self' "
            + settings.issuer.rstrip("/")
            + "; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        )
        return secure_headers(response)

    async def workspace_config(request):
        if request.query_params:
            return json_resp({"error": "Invalid configuration query."}, 400)
        return json_resp(
            {
                "surface": "customer",
                "issuer": settings.issuer,
                "client_id": customer_auth.client_id,
                "audience": customer_auth.audience,
                "resource": customer_auth.audience,
                "scope": "openid " + CUSTOMER_SCOPE,
                "billing_enabled": bool(billing_enabled),
                "ai_assistant_enabled": bool(metered_enabled),
                "membership": {
                    "price_cents": PRICE_CENTS,
                    "currency": CURRENCY,
                    "interval": "month",
                    "trial_days": TRIAL_DAYS,
                    "available": False,
                },
            }
        )

    async def workspace_session(request):
        try:
            p = await verify_customer(request)
            if request.query_params:
                return json_resp({"error": "Invalid session request."}, 400)
            async for chunk in request.stream():
                if chunk:
                    return json_resp({"error": "Invalid session request."}, 400)
            state = await run_in_threadpool(workspaces.ensure_workspace, p)
            return json_resp(
                {
                    "session": "authenticated",
                    "created": state["created"],
                    "workspace_ready": True,
                    "billing_enabled": bool(billing_enabled),
                    "ai_assistant_enabled": bool(metered_enabled),
                }
            )
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except CustomerSeedUnavailableError:
            return json_resp({"error": "workspace unavailable"}, 503)
        except Exception:
            return json_resp({"error": "workspace unavailable"}, 503)

    async def workspace_account(request):
        try:
            p = await verify_customer(request)
            if request.query_params:
                return json_resp({"error": "Invalid account query."}, 400)
            await run_in_threadpool(workspaces.ensure_workspace, p)
            return json_resp(
                {
                    "session": "authenticated",
                    "account_label": "Songwriter Engine account",
                    "membership_label": (
                        "Membership & credits (sandbox)" if billing_enabled else "No subscription needed"
                    ),
                    "billing_enabled": bool(billing_enabled),
                    "ai_assistant_enabled": bool(metered_enabled),
                }
            )
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except Exception:
            return json_resp({"error": "account unavailable"}, 503)

    async def list_songs(request):
        try:
            p = await verify_customer(request)
            allowed_keys = set(request.query_params.keys())
            if not allowed_keys <= {"limit"}:
                raise CustomerInputError("Invalid song list query.")
            limit = 100
            if "limit" in request.query_params:
                raw_limit = request.query_params["limit"]
                if not raw_limit.isdigit():
                    raise CustomerInputError("Invalid song list limit.")
                limit = int(raw_limit)
            rows = await run_in_threadpool(workspaces.list_runs, p, limit)
            return json_resp({"songs": rows})
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except CustomerInputError as exc:
            return json_resp({"error": str(exc)}, 400)
        except CustomerSeedUnavailableError:
            return json_resp({"error": "workspace unavailable"}, 503)

    async def create_song(request):
        try:
            p = await verify_customer(request)
            if request.query_params:
                raise CustomerInputError("Invalid song creation query.")
            b = json.loads(await _limited_body(request, 65536))
            if not isinstance(b, dict) or set(b) - {"mode"} != {"request_id", "title", "brief"}:
                raise CustomerInputError("Invalid song creation request.")
            mode = b.get("mode", "compose")
            result = await run_in_threadpool(
                workspaces.create_song, p, b["request_id"], b["title"], b["brief"], mode
            )
            return json_resp(result)
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except CustomerConflictError as exc:
            return json_resp({"error": str(exc)}, 409)
        except (CustomerInputError, ValueError, TypeError, KeyError):
            return json_resp({"error": "invalid or conflicting song creation request"}, 400)
        except CustomerSeedUnavailableError:
            return json_resp({"error": "workspace unavailable"}, 503)

    async def get_song(request):
        try:
            p = await verify_customer(request)
            if set(request.query_params.keys()) != {"run_id"}:
                raise CustomerInputError("Invalid song query.")
            result = await run_in_threadpool(
                workspaces.get_customer_run, p, request.query_params["run_id"]
            )
            return json_resp(result)
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except CustomerNotFoundError:
            return json_resp({"error": "Song not found."}, 404)
        except (CustomerInputError, ValueError, TypeError):
            return json_resp({"error": "Invalid song request."}, 400)
        except CustomerSeedUnavailableError:
            return json_resp({"error": "workspace unavailable"}, 503)

    async def save_song(request):
        try:
            p = await verify_customer(request)
            if request.query_params:
                raise CustomerInputError("Invalid save query.")
            b = json.loads(await _limited_body(request, 500000))
            required = {
                "run_id",
                "request_id",
                "expected_revision",
                "title",
                "lyrics",
                "style",
                "exclude",
                "reference_notes",
                "source_candidate_id",
            }
            if (
                not isinstance(b, dict)
                or set(b) - {"arrangement_note"} != required
                or ("arrangement_note" in b and not isinstance(b["arrangement_note"], str))
            ):
                raise CustomerInputError("invalid save request")
            if not isinstance(b["request_id"], str) or not isinstance(b["run_id"], str):
                raise CustomerInputError("invalid save request")
            run_id = b.pop("run_id")
            result = await run_in_threadpool(workspaces.save_working_copy, p, run_id, **b)
            return json_resp(result)
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except CustomerNotFoundError:
            return json_resp({"error": "Song not found."}, 404)
        except CustomerConflictError:
            return json_resp({"error": "save conflict"}, 409)
        except (CustomerInputError, ValueError, TypeError, KeyError):
            return json_resp({"error": "invalid save request"}, 400)
        except CustomerSeedUnavailableError:
            return json_resp({"error": "workspace unavailable"}, 503)

    async def history_visibility(request):
        try:
            p = await verify_customer(request)
            if request.query_params:
                raise CustomerInputError("Invalid history query.")
            b = json.loads(await _limited_body(request, 32768))
            if not isinstance(b, dict) or set(b) != {"run_id", "entry_ids", "archived"}:
                raise CustomerInputError("Invalid history selection.")
            result = await run_in_threadpool(
                workspaces.set_history_archived,
                p,
                b["run_id"],
                b["entry_ids"],
                b["archived"],
            )
            return json_resp(result)
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except CustomerNotFoundError:
            return json_resp({"error": "Song not found."}, 404)
        except (CustomerInputError, ValueError, TypeError):
            return json_resp({"error": "Invalid history selection."}, 400)
        except CustomerSeedUnavailableError:
            return json_resp({"error": "workspace unavailable"}, 503)

    async def managed_breakdown(request):
        try:
            p = await verify_customer(request)
            if request.method == "GET":
                if set(request.query_params.keys()) != {"run_id"}:
                    raise CustomerInputError("Invalid breakdown query.")
                result = await run_in_threadpool(
                    workspaces.breakdown_state, p, request.query_params["run_id"]
                )
                return json_resp(result)
            if request.query_params:
                raise CustomerInputError("Invalid breakdown query.")
            b = json.loads(await _limited_body(request, 65536))
            result = await run_in_threadpool(workspaces.dispatch_breakdown, p, b)
            return json_resp(result)
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except CustomerNotFoundError:
            return json_resp({"error": "Song not found."}, 404)
        except CustomerConflictError as exc:
            return json_resp({"error": str(exc)}, 409)
        except CustomerInputError as exc:
            return json_resp({"error": str(exc)}, 400)
        except (ValueError, TypeError, KeyError):
            return json_resp({"error": "Invalid breakdown request."}, 400)
        except CustomerSeedUnavailableError:
            return json_resp({"error": "workspace unavailable"}, 503)

    async def breakdown_preview(request):
        try:
            await verify_customer(request)
            if request.query_params:
                raise CustomerInputError("Invalid preview query.")
            b = json.loads(await _limited_body(request, 4096))
            if not isinstance(b, dict) or set(b) != {"duration", "profile", "bpm"}:
                raise CustomerInputError("Invalid breakdown preview request.")
            result = await run_in_threadpool(build_breakdown, b["duration"], b["profile"], b["bpm"])
            if not verify_breakdown(result):
                raise RuntimeError("Breakdown validation failed")
            return json_resp(result)
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except (CustomerInputError, ValueError, TypeError):
            return json_resp({"error": "Invalid breakdown preview request."}, 400)

    async def managed_vocal(request):
        try:
            p = await verify_customer(request)
            if request.method == "GET":
                if set(request.query_params.keys()) != {"run_id"}:
                    raise CustomerInputError("Invalid vocal query.")
                result = await run_in_threadpool(
                    workspaces.vocal_state, p, request.query_params["run_id"]
                )
                return json_resp(result)
            if request.query_params:
                raise CustomerInputError("Invalid vocal query.")
            b = json.loads(await _limited_body(request, 196608))
            result = await run_in_threadpool(workspaces.dispatch_vocal, p, b)
            return json_resp(result)
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except CustomerNotFoundError:
            return json_resp({"error": "Song not found."}, 404)
        except CustomerConflictError as exc:
            return json_resp({"error": str(exc)}, 409)
        except CustomerInputError as exc:
            return json_resp({"error": str(exc)}, 400)
        except (ValueError, TypeError, KeyError):
            return json_resp({"error": "Invalid vocal director request."}, 400)
        except CustomerSeedUnavailableError:
            return json_resp({"error": "workspace unavailable"}, 503)

    async def customer_lyric_analysis(request):
        try:
            await verify_customer(request)
            if request.query_params:
                raise CustomerInputError("Invalid line analysis query.")
            b = json.loads(await _limited_body(request, 8192))
            if not isinstance(b, dict) or set(b) != {"line"}:
                raise CustomerInputError("Select one lyric line.")
            result = await run_in_threadpool(analyze_line, b["line"])
            return json_resp(result)
        except PermissionError:
            return json_resp({"error": "access denied"}, 401)
        except (CustomerInputError, ValueError, TypeError):
            return json_resp({"error": "Select one lyric line."}, 400)

    return [
        Route("/customer/workspace", workspace_shell, methods=["GET"]),
        Route("/api/customer/workspace/config", workspace_config, methods=["GET"]),
        Route("/api/customer/workspace/session", workspace_session, methods=["POST"]),
        Route("/api/customer/workspace/account", workspace_account, methods=["GET"]),
        Route("/api/customer/workspace/songs", list_songs, methods=["GET"]),
        Route("/api/customer/workspace/songs/create", create_song, methods=["POST"]),
        Route("/api/customer/workspace/songs/run", get_song, methods=["GET"]),
        Route("/api/customer/workspace/songs/save", save_song, methods=["POST"]),
        Route("/api/customer/workspace/songs/history", history_visibility, methods=["POST"]),
        Route("/api/customer/workspace/songs/breakdown", managed_breakdown, methods=["GET", "POST"]),
        Route("/api/customer/workspace/breakdown-preview", breakdown_preview, methods=["POST"]),
        Route("/api/customer/workspace/songs/vocal", managed_vocal, methods=["GET", "POST"]),
        Route("/api/customer/workspace/lyric-analysis", customer_lyric_analysis, methods=["POST"]),
    ]
