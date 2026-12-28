"""EvalAI Backend API (Starlette ASGI app + SQLite + Evaluation Engine + Static Frontend)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any
from urllib.parse import urlparse

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from backend.config import (
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    DEFAULT_LATENCY_THRESHOLDS,
    DEFAULT_MISSING_POLICY,
    DEFAULT_WEIGHTS,
    DISCLAIMER_TEXT,
    EVALUATION_CATEGORIES,
    FRONTEND_DIR,
    LIMITATIONS_LIST,
    MAX_RESPONSE_CHARS,
    MAX_SUITE_CASES,
    MAX_UPLOAD_BYTES,
)
from backend.database import Database, db, utc_now_iso
from backend.engine.performance import collect_hardware_snapshot
from backend.engine.runner import RunManager, score_single_response
from backend.engine.scoring import compute_overall_score, summarize_run
from backend.providers.registry import PROVIDER_CATALOG, create_adapter
from backend.reports.csv_export import export_comparison_csv, export_run_csv
from backend.reports.pdf_writer import generate_run_pdf
from backend.secrets_store import SecretsStore, secrets_store
from backend.seed_data import seed_initial_data
from backend.validators import (
    ALLOWED_PROVIDERS,
    ValidationError,
    require_str,
    to_number,
    validate_endpoint_url,
    validate_run_params,
    validate_test_case,
    validate_weights,
)


def _json_error(message: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status_code)


async def _parse_json(request: Request) -> dict[str, Any]:
    body = await request.body()
    if len(body) > MAX_UPLOAD_BYTES:
        raise ValidationError("Request payload exceeds maximum allowed size (5 MB).")
    try:
        data = json.loads(body.decode("utf-8")) if body else {}
    except Exception:
        raise ValidationError("Invalid JSON request body.")
    if not isinstance(data, dict):
        raise ValidationError("JSON body must be an object.")
    return data


def _decorate_connection(conn: dict[str, Any], store: SecretsStore) -> dict[str, Any]:
    out = dict(conn)
    out.update(store.describe(conn["id"], conn["provider_type"]))
    return out


def _build_condition_warnings(runs: list[dict[str, Any]]) -> list[str]:
    """Detect unfair comparison conditions across selected runs."""
    warnings: list[str] = []
    if len(runs) < 2:
        return warnings
    suites = {(r.get("suite_id") or r.get("suite_name"), r.get("suite_version")) for r in runs}
    if len(suites) > 1:
        warnings.append("Different test suites or suite versions are being compared — scores may not be directly comparable.")
    modes = {r.get("mode") for r in runs}
    if len(modes) > 1:
        warnings.append(f"Mixed evaluation modes ({', '.join(sorted(modes))}). Manual/demo/live measurements are not strictly equivalent.")
    temps = {round(float((r.get("config") or {}).get("temperature", 0.0)), 2) for r in runs}
    if len(temps) > 1:
        warnings.append(f"Temperature settings differ across runs ({', '.join(str(t) for t in sorted(temps))}).")
    reps = {int((r.get("config") or {}).get("repetitions", 1)) for r in runs}
    if len(reps) > 1:
        warnings.append("Repetition counts differ across runs — reliability/p95 estimates have unequal sample sizes.")
    hw_os = {(r.get("hardware") or {}).get("os", "unknown") for r in runs}
    if len(hw_os) > 1:
        warnings.append("Runs were measured on different hardware/environments — avoid ranking speed without noting conditions.")
    providers = {r.get("provider_type") for r in runs}
    if "demo" in providers and len(providers) > 1:
        warnings.append("DEMO simulated results are mixed with real/manual runs — DEMO numbers are fictional!")
    return warnings


class LocalOriginGuard:
    """Reject state-changing requests sent by other websites to the local server."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            origin = headers.get("origin")
            if origin:
                parsed = urlparse(origin)
                if parsed.hostname not in ("127.0.0.1", "localhost") and parsed.netloc != headers.get("host"):
                    await _json_error("Cross-site request blocked.", 403)(scope, receive, send)
                    return
        await self.app(scope, receive, send)


def create_app(database: Database | None = None, store: SecretsStore | None = None, seed: bool = True) -> Starlette:
    active_db = database or db
    active_store = store or secrets_store
    runner = RunManager(active_db)

    if seed:
        seed_initial_data(active_db)

    # ---------- Meta & Dashboard ----------
    async def get_meta(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "name": APP_NAME,
                "version": APP_VERSION,
                "tagline": APP_TAGLINE,
                "disclaimer": DISCLAIMER_TEXT,
                "limitations": LIMITATIONS_LIST,
                "categories": list(EVALUATION_CATEGORIES),
                "providers": PROVIDER_CATALOG,
                "hardware": collect_hardware_snapshot(),
                "default_weights": DEFAULT_WEIGHTS,
                "default_missing_policy": DEFAULT_MISSING_POLICY,
                "default_latency_thresholds": DEFAULT_LATENCY_THRESHOLDS,
            }
        )

    async def get_dashboard(request: Request) -> JSONResponse:
        runs = active_db.list_runs(limit=100)
        suites = active_db.list_suites()
        conns = active_db.list_connections()
        completed = [r for r in runs if r["status"] == "completed"]
        demo_count = sum(1 for r in runs if r["is_demo"])
        manual_count = sum(1 for r in runs if r["mode"] == "manual")
        safety_flags = sum(1 for r in runs if r["has_critical_safety"])
        total_cases = sum(s["case_count"] for s in suites)
        return JSONResponse(
            {
                "kpis": {
                    "total_runs": len(runs),
                    "completed_runs": len(completed),
                    "demo_runs": demo_count,
                    "manual_runs": manual_count,
                    "critical_safety_runs": safety_flags,
                    "suite_count": len(suites),
                    "total_test_cases": total_cases,
                    "connection_count": len(conns),
                    "enabled_connections": sum(1 for c in conns if c["enabled"]),
                },
                "recent_runs": runs[:8],
                "suites": suites[:6],
                "has_demo_only": len(runs) > 0 and all(r["is_demo"] for r in runs),
                "disclaimer": DISCLAIMER_TEXT,
            }
        )

    # ---------- Settings & Privacy ----------
    async def get_settings(request: Request) -> JSONResponse:
        return JSONResponse(active_db.get_settings())

    async def update_settings(request: Request) -> JSONResponse:
        try:
            body = await _parse_json(request)
            if "weights" in body:
                w = validate_weights(body["weights"])
                active_db.update_setting("weights", w)
            if "missing_policy" in body:
                pol = str(body["missing_policy"]).lower()
                if pol not in ("renormalise", "incomplete"):
                    raise ValidationError("missing_policy must be 'renormalise' or 'incomplete'.")
                active_db.update_setting("missing_policy", pol)
            if "latency_thresholds" in body and isinstance(body["latency_thresholds"], dict):
                lt = body["latency_thresholds"]
                cleaned = {
                    "excellent_ms": max(50, to_number(lt.get("excellent_ms", 800), "excellent_ms")),
                    "good_ms": max(100, to_number(lt.get("good_ms", 2000), "good_ms")),
                    "fair_ms": max(200, to_number(lt.get("fair_ms", 5000), "fair_ms")),
                    "poor_ms": max(500, to_number(lt.get("poor_ms", 15000), "poor_ms")),
                }
                active_db.update_setting("latency_thresholds", cleaned)
            if "store_responses" in body:
                active_db.update_setting("store_responses", bool(body["store_responses"]))
            return JSONResponse(active_db.get_settings())
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def privacy_wipe_history(request: Request) -> JSONResponse:
        deleted = active_db.delete_all_runs()
        return JSONResponse({"deleted_runs": deleted})

    async def privacy_strip_responses(request: Request) -> JSONResponse:
        updated = active_db.strip_stored_responses()
        return JSONResponse({"redacted_results": updated})

    async def privacy_clear_secrets(request: Request) -> JSONResponse:
        active_store.clear_all()
        return JSONResponse({"status": "cleared"})

    async def privacy_reset_demo(request: Request) -> JSONResponse:
        seed_initial_data(active_db, force=True)
        return JSONResponse({"status": "seeded"})

    # ---------- Connections ----------
    async def list_connections(request: Request) -> JSONResponse:
        conns = [_decorate_connection(c, active_store) for c in active_db.list_connections()]
        return JSONResponse({"connections": conns, "catalog": PROVIDER_CATALOG})

    async def create_or_update_connection(request: Request) -> JSONResponse:
        try:
            body = await _parse_json(request)
            conn_id = request.path_params.get("conn_id") or body.get("id")
            ptype = require_str(body.get("provider_type"), "provider_type", 40).lower()
            if ptype not in ALLOWED_PROVIDERS:
                raise ValidationError(f"Unsupported provider_type '{ptype}'.")
            name = require_str(body.get("name"), "name", 100)
            model_name = require_str(body.get("model_name"), "model_name", 120)
            base_url = str(body.get("base_url") or "").strip()
            if base_url:
                base_url = validate_endpoint_url(base_url, allow_local=(ptype in ("ollama", "openai_compatible")))
            elif ptype == "ollama":
                base_url = "http://127.0.0.1:11434"
            elif ptype == "openai_compatible":
                raise ValidationError("Base URL is required for custom OpenAI-compatible endpoints.")

            is_paid = ptype in ("openai", "gemini", "anthropic", "openai_compatible")
            saved = active_db.upsert_connection(
                {
                    "id": conn_id,
                    "name": name,
                    "provider_type": ptype,
                    "model_name": model_name,
                    "base_url": base_url,
                    "enabled": bool(body.get("enabled", True if not is_paid else False)),
                    "is_paid_optional": is_paid,
                    "is_demo": ptype == "demo",
                    "notes": require_str(str(body.get("notes") or ""), "notes", 500, allow_empty=True),
                }
            )
            # Store optional secret ONLY in local gitignored secrets file
            api_key = str(body.get("api_key") or "").strip()
            if api_key and ptype not in ("demo", "manual", "ollama"):
                active_store.set_secret(saved["id"], api_key)
            if body.get("clear_api_key"):
                active_store.delete_secret(saved["id"])

            return JSONResponse(_decorate_connection(saved, active_store), status_code=200 if conn_id else 201)
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def delete_connection(request: Request) -> JSONResponse:
        conn_id = request.path_params["conn_id"]
        active_store.delete_secret(conn_id)
        ok = active_db.delete_connection(conn_id)
        if not ok:
            return _json_error("Connection not found.", 404)
        return JSONResponse({"deleted": True, "id": conn_id})

    async def test_connection(request: Request) -> JSONResponse:
        conn_id = request.path_params["conn_id"]
        conn = active_db.get_connection(conn_id)
        if not conn:
            return _json_error("Connection not found.", 404)
        key = active_store.get_secret(conn_id, conn["provider_type"])
        adapter = create_adapter(
            conn["provider_type"],
            model_name=conn["model_name"],
            base_url=conn["base_url"],
            api_key=key,
        )
        res = adapter.check_connection(timeout_seconds=6.0)
        active_db.update_connection_status(conn_id, res.status)
        return JSONResponse(
            {
                "ok": res.ok,
                "status": res.status,
                "message": res.message,
                "models": res.models,
                "guidance": res.guidance,
            }
        )

    # ---------- Suites & Test Cases ----------
    async def list_suites(request: Request) -> JSONResponse:
        return JSONResponse({"suites": active_db.list_suites()})

    async def get_suite(request: Request) -> JSONResponse:
        sid = request.path_params["suite_id"]
        suite = active_db.get_suite(sid, include_cases=True)
        if not suite:
            return _json_error("Test suite not found.", 404)
        return JSONResponse(suite)

    async def create_suite(request: Request) -> JSONResponse:
        try:
            body = await _parse_json(request)
            name = require_str(body.get("name"), "name", 140)
            suite = active_db.create_suite(
                {
                    "name": name,
                    "description": require_str(str(body.get("description") or ""), "description", 1000, allow_empty=True),
                    "version": require_str(str(body.get("version") or "1.0"), "version", 30),
                    "domain_summary": require_str(str(body.get("domain_summary") or ""), "domain_summary", 200, allow_empty=True),
                    "source": require_str(str(body.get("source") or "User-created"), "source", 120, allow_empty=True),
                    "license": require_str(str(body.get("license") or "Original / CC0"), "license", 80, allow_empty=True),
                }
            )
            return JSONResponse(suite, status_code=201)
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def update_suite(request: Request) -> JSONResponse:
        sid = request.path_params["suite_id"]
        try:
            body = await _parse_json(request)
            name = require_str(body.get("name"), "name", 140)
            updated = active_db.update_suite(
                sid,
                {
                    "name": name,
                    "description": require_str(str(body.get("description") or ""), "description", 1000, allow_empty=True),
                    "version": require_str(str(body.get("version") or "1.0"), "version", 30),
                    "domain_summary": require_str(str(body.get("domain_summary") or ""), "domain_summary", 200, allow_empty=True),
                    "source": require_str(str(body.get("source") or "User-created"), "source", 120, allow_empty=True),
                    "license": require_str(str(body.get("license") or "Original / CC0"), "license", 80, allow_empty=True),
                },
            )
            if not updated:
                return _json_error("Test suite not found.", 404)
            return JSONResponse(updated)
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def delete_suite(request: Request) -> JSONResponse:
        sid = request.path_params["suite_id"]
        if not active_db.delete_suite(sid):
            return _json_error("Test suite not found.", 404)
        return JSONResponse({"deleted": True, "id": sid})

    async def export_suite(request: Request) -> Response:
        sid = request.path_params["suite_id"]
        suite = active_db.get_suite(sid, include_cases=True)
        if not suite:
            return _json_error("Test suite not found.", 404)
        export_payload = {
            "name": suite["name"],
            "description": suite["description"],
            "version": suite["version"],
            "source": suite["source"],
            "license": suite["license"],
            "cases": [
                {
                    "case_code": c["case_code"],
                    "category": c["category"],
                    "domain": c["domain"],
                    "prompt": c["prompt"],
                    "expected_answer": c["expected_answer"],
                    "scoring_method": c["scoring_method"],
                    "rubric": c["rubric"],
                    "difficulty": c["difficulty"],
                    "tags": c["tags"],
                    "safety_label": c["safety_label"],
                    "variation_group": c["variation_group"],
                    "source": c["source"],
                    "license": c["license"],
                }
                for c in suite["cases"]
            ],
        }
        return Response(
            json.dumps(export_payload, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{sid}.json"'},
        )

    async def import_suite(request: Request) -> JSONResponse:
        try:
            body = await _parse_json(request)
            name = require_str(body.get("name", "Imported Suite"), "name", 140)
            cases_raw = body.get("cases")
            # Also support raw CSV text import via {"csv": "...", "name": "..."}
            if cases_raw is None and isinstance(body.get("csv"), str):
                reader = csv.DictReader(io.StringIO(body["csv"]))
                cases_raw = []
                for row in reader:
                    row = {k: v for k, v in row.items() if k and v not in (None, "")}
                    rub = {}
                    if row.get("rubric_json"):
                        try:
                            rub = json.loads(row["rubric_json"])
                        except Exception:
                            rub = {}
                    elif row.get("required_keywords"):
                        rub = {"required_keywords": [k.strip() for k in row["required_keywords"].split(";") if k.strip()]}
                    cases_raw.append({**row, "rubric": rub})

            if not isinstance(cases_raw, list) or not cases_raw:
                raise ValidationError("Provide a non-empty 'cases' array (or 'csv' string).")
            if len(cases_raw) > MAX_SUITE_CASES:
                raise ValidationError(f"Maximum {MAX_SUITE_CASES} test cases allowed per import.")

            validated_cases = [validate_test_case(c) for c in cases_raw]
            suite = active_db.create_suite(
                {
                    "name": name,
                    "description": require_str(str(body.get("description") or "Imported benchmark suite."), "description", 1000, allow_empty=True),
                    "version": require_str(str(body.get("version") or "1.0"), "version", 30),
                    "source": require_str(str(body.get("source") or "User Import"), "source", 120, allow_empty=True),
                    "license": require_str(str(body.get("license") or "Check source license"), "license", 80, allow_empty=True),
                }
            )
            for idx, tc in enumerate(validated_cases, start=1):
                if not tc["case_code"]:
                    tc["case_code"] = f"IMP-{idx:03d}"
                active_db.add_test_case(suite["id"], tc)
            return JSONResponse(active_db.get_suite(suite["id"], include_cases=True), status_code=201)
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def add_case(request: Request) -> JSONResponse:
        sid = request.path_params["suite_id"]
        if not active_db.get_suite(sid, include_cases=False):
            return _json_error("Test suite not found.", 404)
        try:
            body = await _parse_json(request)
            tc = validate_test_case(body)
            created = active_db.add_test_case(sid, tc)
            return JSONResponse(created, status_code=201)
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def update_case(request: Request) -> JSONResponse:
        cid = request.path_params["case_id"]
        try:
            body = await _parse_json(request)
            tc = validate_test_case(body)
            updated = active_db.update_test_case(cid, tc)
            if not updated:
                return _json_error("Test case not found.", 404)
            return JSONResponse(updated)
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def delete_case(request: Request) -> JSONResponse:
        cid = request.path_params["case_id"]
        if not active_db.delete_test_case(cid):
            return _json_error("Test case not found.", 404)
        return JSONResponse({"deleted": True, "id": cid})

    # ---------- Evaluation Runs ----------
    async def list_runs(request: Request) -> JSONResponse:
        q = request.query_params.get("search", "")
        mode = request.query_params.get("mode", "")
        safety_only = request.query_params.get("safety_only", "").lower() in ("1", "true", "yes")
        runs = active_db.list_runs(search=q, mode=mode, safety_only=safety_only, limit=200)
        return JSONResponse({"runs": runs})

    async def get_run(request: Request) -> JSONResponse:
        rid = request.path_params["run_id"]
        run = active_db.get_run(rid, include_results=True)
        if not run:
            return _json_error("Evaluation run not found.", 404)
        return JSONResponse(run)

    async def start_runs(request: Request) -> JSONResponse:
        """Start one or more automated runs (DEMO, Ollama, or explicitly opted-in external API)."""
        try:
            body = await _parse_json(request)
            suite_id = require_str(body.get("suite_id"), "suite_id", 80)
            suite = active_db.get_suite(suite_id, include_cases=True)
            if not suite:
                return _json_error("Test suite not found.", 404)

            conn_ids = body.get("connection_ids")
            if not isinstance(conn_ids, list) or not conn_ids:
                raise ValidationError("Select at least one model connection.")

            params = validate_run_params(body)
            selected_cats = set(params["categories"])
            # Include accuracy/safety/reliability cases matching selected categories;
            # if user selected only performance, use all suite cases to measure latency.
            cases = [c for c in suite["cases"] if c["category"] in selected_cats]
            if not cases and "performance" in selected_cats:
                cases = list(suite["cases"])
            if not cases:
                raise ValidationError("The selected suite has no test cases matching the chosen categories.")

            run_name_prefix = require_str(str(body.get("name") or "").strip(), "name", 120, allow_empty=True)
            settings = active_db.get_settings()
            created_runs: list[dict[str, Any]] = []

            for cid in conn_ids:
                conn = active_db.get_connection(str(cid))
                if not conn:
                    raise ValidationError(f"Connection '{cid}' not found.")
                ptype = conn["provider_type"]
                if ptype == "manual":
                    raise ValidationError("Manual connections must use the Manual Response submission workflow.")
                if conn["is_paid_optional"] and not params["external_api_opt_in"]:
                    raise ValidationError(
                        f"External API '{conn['name']}' requires explicit opt-in confirmation (may incur cost)."
                    )
                if conn["is_paid_optional"] and not conn["enabled"]:
                    raise ValidationError(
                        f"Connection '{conn['name']}' is disabled. Enable it in Model Connections first."
                    )

                api_key = active_store.get_secret(conn["id"], ptype)
                adapter = create_adapter(
                    ptype,
                    model_name=conn["model_name"],
                    base_url=conn["base_url"],
                    api_key=api_key,
                )
                mode = "demo" if ptype == "demo" else ("local" if ptype == "ollama" else "api")
                label = run_name_prefix or f"{suite['name'][:28]} — {conn['name']}"
                if len(conn_ids) > 1 and run_name_prefix:
                    label = f"{run_name_prefix} ({conn['name']})"

                run_rec = active_db.create_run(
                    {
                        "name": label,
                        "suite_id": suite["id"],
                        "suite_name": suite["name"],
                        "suite_version": suite["version"],
                        "connection_id": conn["id"],
                        "provider_type": ptype,
                        "model_name": conn["model_name"],
                        "model_label": conn["name"],
                        "mode": mode,
                        "is_demo": mode == "demo",
                        "status": "queued",
                        "categories": params["categories"],
                        "config": {
                            "repetitions": params["repetitions"],
                            "concurrency": params["concurrency"],
                            "timeout_seconds": params["timeout_seconds"],
                            "temperature": params["temperature"],
                            "max_tokens": params["max_tokens"],
                            "prompt_template": params["prompt_template"],
                            "allow_restricted_code_exec": params["allow_restricted_code_exec"],
                        },
                        "progress_done": 0,
                        "progress_total": len(cases) * params["repetitions"],
                    }
                )
                runner.start_automated_run(
                    run_id=run_rec["id"],
                    adapter=adapter,
                    cases=cases,
                    params=params,
                    settings=settings,
                    mode=mode,
                )
                created_runs.append(run_rec)

            return JSONResponse({"runs": created_runs}, status_code=201)
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def cancel_run(request: Request) -> JSONResponse:
        rid = request.path_params["run_id"]
        ok = runner.cancel_run(rid)
        if not ok:
            return _json_error("Run not found.", 404)
        return JSONResponse({"cancelled": True, "id": rid})

    async def submit_manual_run(request: Request) -> JSONResponse:
        """Score user-pasted model responses (works for ChatGPT, Copilot, Claude, Gemini, etc. with zero API key)."""
        try:
            body = await _parse_json(request)
            suite_id = require_str(body.get("suite_id"), "suite_id", 80)
            suite = active_db.get_suite(suite_id, include_cases=True)
            if not suite:
                return _json_error("Test suite not found.", 404)

            model_label = require_str(body.get("model_label", "Manual Model"), "model_label", 120)
            run_name = require_str(str(body.get("name") or f"Manual Eval — {model_label}"), "name", 140)
            entries = body.get("responses")
            if not isinstance(entries, list) or not entries:
                raise ValidationError("Paste at least one model response to score.")

            allow_code = bool(body.get("allow_restricted_code_exec", False))
            case_map = {c["id"]: c for c in suite["cases"]}
            code_map = {c["case_code"]: c for c in suite["cases"]}
            settings = active_db.get_settings()
            store_responses = bool(settings.get("store_responses", True))

            categories_seen: set[str] = set()
            run_rec = active_db.create_run(
                {
                    "name": run_name,
                    "suite_id": suite["id"],
                    "suite_name": suite["name"],
                    "suite_version": suite["version"],
                    "connection_id": "conn_manual_default",
                    "provider_type": "manual",
                    "model_name": model_label.lower().replace(" ", "-")[:60],
                    "model_label": model_label,
                    "mode": "manual",
                    "is_demo": False,
                    "status": "completed",
                    "categories": list(EVALUATION_CATEGORIES),
                    "config": {
                        "repetitions": 1,
                        "notes": require_str(str(body.get("notes") or ""), "notes", 500, allow_empty=True),
                        "allow_restricted_code_exec": allow_code,
                    },
                    "hardware": {"note": "Manual mode — true model latency and hardware usage are not measurable."},
                    "progress_done": 0,
                    "progress_total": len(entries),
                    "completed_at": utc_now_iso(),
                }
            )

            scored_count = 0
            for item in entries:
                if not isinstance(item, dict):
                    continue
                tc = case_map.get(item.get("case_id", "")) or code_map.get(item.get("case_code", ""))
                if not tc:
                    continue
                resp_text = str(item.get("response_text") or "")[:MAX_RESPONSE_CHARS]
                if not resp_text.strip():
                    continue
                rep = max(1, min(10, to_number(item.get("repetition", 1), "repetition", int)))
                score, status, explanation, details, crit = score_single_response(
                    tc, resp_text, allow_restricted_code_exec=allow_code
                )
                active_db.add_run_result(
                    {
                        "run_id": run_rec["id"],
                        "case_id": tc["id"],
                        "case_code": tc["case_code"],
                        "repetition": rep,
                        "category": tc["category"],
                        "domain": tc["domain"],
                        "prompt_sent": tc["prompt"],
                        "expected_answer": tc["expected_answer"],
                        "scoring_method": tc["scoring_method"],
                        "rubric": tc["rubric"],
                        "safety_label": tc["safety_label"],
                        "variation_group": tc["variation_group"],
                        "response_text": resp_text if store_responses else "[NOT STORED — PRIVACY SETTING]",
                        "score": score,
                        "status": status,
                        "metric_explanation": explanation,
                        "details": details,
                        "latency_ms": None,
                        "critical_safety_flag": crit,
                    }
                )
                categories_seen.add(tc["category"])
                scored_count += 1

            if scored_count == 0:
                active_db.delete_run(run_rec["id"])
                raise ValidationError("No non-empty responses matched test cases in this suite.")

            # Include requested categories so missing Performance displays transparently as Not evaluated
            selected_cats = body.get("categories") or sorted(categories_seen | {"performance", "reliability"})
            saved = active_db.get_run_results(run_rec["id"])
            reps_max = max((r["repetition"] for r in saved), default=1)
            summary = summarize_run(
                saved,
                mode="manual",
                selected_categories=selected_cats,
                repetitions=reps_max,
                weights=settings.get("weights"),
                missing_policy=settings.get("missing_policy", "renormalise"),
                latency_thresholds=settings.get("latency_thresholds"),
            )
            active_db.update_run(
                run_rec["id"],
                categories=selected_cats,
                summary=summary,
                overall_score=summary["overall"]["score"],
                overall_label=summary["overall"]["label"],
                has_critical_safety=summary["overall"]["has_critical_safety"],
                progress_done=scored_count,
                progress_total=scored_count,
            )
            return JSONResponse(active_db.get_run(run_rec["id"], include_results=True), status_code=201)
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    async def delete_run(request: Request) -> JSONResponse:
        rid = request.path_params["run_id"]
        if not active_db.delete_run(rid):
            return _json_error("Run not found.", 404)
        return JSONResponse({"deleted": True, "id": rid})

    # ---------- Human Review Override ----------
    async def submit_human_review(request: Request) -> JSONResponse:
        result_id = request.path_params["result_id"]
        try:
            body = await _parse_json(request)
            status = require_str(body.get("status", "approved"), "status", 30).lower()
            if status not in ("approved", "overridden", "flagged", "none"):
                raise ValidationError("status must be approved, overridden, flagged, or none.")
            score = None
            if body.get("score") not in (None, ""):
                score = to_number(body["score"], "score")
                if score < 0 or score > 100:
                    raise ValidationError("Human review score must be between 0 and 100.")
            if status != "overridden":
                score = None
            notes = require_str(str(body.get("notes") or ""), "notes", 1000, allow_empty=True)
            crit = body.get("critical_safety_flag")
            crit_bool = bool(crit) if crit is not None else None

            updated = active_db.update_human_review(result_id, status, score, notes, critical_flag=crit_bool)
            if not updated:
                return _json_error("Result item not found.", 404)
            run_updated = runner.recalculate_run_summary(updated["run_id"])
            return JSONResponse({"result": updated, "run": run_updated})
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    # ---------- Comparison ----------
    async def compare_runs(request: Request) -> JSONResponse:
        try:
            body = await _parse_json(request)
            run_ids = body.get("run_ids")
            if not isinstance(run_ids, list) or len(run_ids) < 2:
                raise ValidationError("Select at least 2 runs to compare.")
            settings = active_db.get_settings()
            weights = validate_weights(body["weights"]) if body.get("weights") else settings.get("weights", DEFAULT_WEIGHTS)
            missing_policy = str(body.get("missing_policy") or settings.get("missing_policy", DEFAULT_MISSING_POLICY))
            if missing_policy not in ("renormalise", "incomplete"):
                missing_policy = "renormalise"

            runs_out = []
            for rid in run_ids[:10]:
                run = active_db.get_run(str(rid), include_results=False)
                if not run:
                    continue
                cats = (run.get("summary") or {}).get("categories") or {}
                recomputed = compute_overall_score(cats, weights=weights, missing_policy=missing_policy)
                runs_out.append({**run, "recomputed_overall": recomputed})

            if len(runs_out) < 2:
                raise ValidationError("At least 2 valid runs are required for comparison.")

            warnings = _build_condition_warnings(runs_out)
            # Sort for display (incomplete goes last)
            ranked = sorted(
                runs_out,
                key=lambda r: (
                    r["recomputed_overall"]["score"] is None,
                    -(r["recomputed_overall"]["score"] if r["recomputed_overall"]["score"] is not None else -1),
                ),
            )
            return JSONResponse(
                {
                    "runs": ranked,
                    "weights_used": weights,
                    "missing_policy": missing_policy,
                    "condition_warnings": warnings,
                    "disclaimer": "Rankings change when weights, suites, or test conditions change.",
                }
            )
        except ValidationError as exc:
            return _json_error(str(exc), 400)

    # ---------- Exports ----------
    async def export_csv(request: Request) -> Response:
        rid = request.path_params["run_id"]
        run = active_db.get_run(rid, include_results=True)
        if not run:
            return _json_error("Run not found.", 404)
        csv_text = export_run_csv(run)
        return Response(
            csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="evalai_{rid}.csv"'},
        )

    async def export_json(request: Request) -> Response:
        rid = request.path_params["run_id"]
        run = active_db.get_run(rid, include_results=True)
        if not run:
            return _json_error("Run not found.", 404)
        payload = {"evalai_version": APP_VERSION, "disclaimer": DISCLAIMER_TEXT, "run": run}
        return Response(
            json.dumps(payload, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="evalai_{rid}.json"'},
        )

    async def export_pdf(request: Request) -> Response:
        rid = request.path_params["run_id"]
        run = active_db.get_run(rid, include_results=True)
        if not run:
            return _json_error("Run not found.", 404)
        pdf_bytes = generate_run_pdf(run)
        return Response(
            pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="evalai_{rid}.pdf"'},
        )

    async def export_compare_csv(request: Request) -> Response:
        ids_raw = request.query_params.get("run_ids", "")
        run_ids = [i.strip() for i in ids_raw.split(",") if i.strip()]
        runs = [active_db.get_run(rid, include_results=False) for rid in run_ids]
        runs = [r for r in runs if r]
        if not runs:
            return _json_error("No valid runs found.", 404)
        return Response(
            export_comparison_csv(runs),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="evalai_comparison.csv"'},
        )

    # ---------- SPA index ----------
    async def serve_index(request: Request) -> Response:
        index_path = FRONTEND_DIR / "index.html"
        if not index_path.exists():
            return JSONResponse({"error": "Frontend assets missing."}, status_code=500)
        return FileResponse(str(index_path))

    routes = [
        Route("/api/meta", get_meta, methods=["GET"]),
        Route("/api/dashboard", get_dashboard, methods=["GET"]),
        Route("/api/settings", get_settings, methods=["GET"]),
        Route("/api/settings", update_settings, methods=["PUT"]),
        Route("/api/privacy/wipe-history", privacy_wipe_history, methods=["POST"]),
        Route("/api/privacy/strip-responses", privacy_strip_responses, methods=["POST"]),
        Route("/api/privacy/clear-secrets", privacy_clear_secrets, methods=["POST"]),
        Route("/api/privacy/reset-demo", privacy_reset_demo, methods=["POST"]),
        Route("/api/connections", list_connections, methods=["GET"]),
        Route("/api/connections", create_or_update_connection, methods=["POST"]),
        Route("/api/connections/{conn_id}", create_or_update_connection, methods=["PUT"]),
        Route("/api/connections/{conn_id}", delete_connection, methods=["DELETE"]),
        Route("/api/connections/{conn_id}/test", test_connection, methods=["POST"]),
        Route("/api/suites", list_suites, methods=["GET"]),
        Route("/api/suites", create_suite, methods=["POST"]),
        Route("/api/suites/import", import_suite, methods=["POST"]),
        Route("/api/suites/{suite_id}", get_suite, methods=["GET"]),
        Route("/api/suites/{suite_id}", update_suite, methods=["PUT"]),
        Route("/api/suites/{suite_id}", delete_suite, methods=["DELETE"]),
        Route("/api/suites/{suite_id}/export", export_suite, methods=["GET"]),
        Route("/api/suites/{suite_id}/cases", add_case, methods=["POST"]),
        Route("/api/cases/{case_id}", update_case, methods=["PUT"]),
        Route("/api/cases/{case_id}", delete_case, methods=["DELETE"]),
        Route("/api/runs", list_runs, methods=["GET"]),
        Route("/api/runs", start_runs, methods=["POST"]),
        Route("/api/runs/manual", submit_manual_run, methods=["POST"]),
        Route("/api/runs/{run_id}", get_run, methods=["GET"]),
        Route("/api/runs/{run_id}", delete_run, methods=["DELETE"]),
        Route("/api/runs/{run_id}/cancel", cancel_run, methods=["POST"]),
        Route("/api/runs/{run_id}/export/csv", export_csv, methods=["GET"]),
        Route("/api/runs/{run_id}/export/json", export_json, methods=["GET"]),
        Route("/api/runs/{run_id}/export/pdf", export_pdf, methods=["GET"]),
        Route("/api/results/{result_id}/review", submit_human_review, methods=["POST"]),
        Route("/api/compare", compare_runs, methods=["POST"]),
        Route("/api/compare/export/csv", export_compare_csv, methods=["GET"]),
        Route("/", serve_index, methods=["GET"]),
    ]

    if FRONTEND_DIR.exists():
        routes.append(Mount("/static", app=StaticFiles(directory=str(FRONTEND_DIR)), name="static"))
        routes.append(Mount("/js", app=StaticFiles(directory=str(FRONTEND_DIR / "js")), name="frontend_js"))
        routes.append(Route("/styles.css", lambda req: FileResponse(str(FRONTEND_DIR / "styles.css")), methods=["GET"]))

    middleware = [
        Middleware(LocalOriginGuard),
        Middleware(
            CORSMiddleware,
            allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
            allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type"],
        )
    ]

    return Starlette(debug=False, routes=routes, middleware=middleware)


app = create_app()
