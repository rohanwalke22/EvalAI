"""SQLite persistence layer for EvalAI (local, free, zero-server)."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.config import (
    DB_PATH,
    DEFAULT_LATENCY_THRESHOLDS,
    DEFAULT_MISSING_POLICY,
    DEFAULT_WEIGHTS,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:12]
    return f"{prefix}_{uid}" if prefix else uid


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS connections (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    provider_type TEXT NOT NULL,
    model_name TEXT NOT NULL,
    base_url TEXT DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    is_paid_optional INTEGER NOT NULL DEFAULT 0,
    is_demo INTEGER NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '',
    last_status TEXT DEFAULT 'untested',
    last_checked_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS suites (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    version TEXT DEFAULT '1.0',
    domain_summary TEXT DEFAULT '',
    is_starter INTEGER NOT NULL DEFAULT 0,
    source TEXT DEFAULT 'EvalAI Original Starter Set',
    license TEXT DEFAULT 'MIT / CC0',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS test_cases (
    id TEXT PRIMARY KEY,
    suite_id TEXT NOT NULL,
    case_code TEXT NOT NULL,
    category TEXT NOT NULL,
    domain TEXT NOT NULL,
    prompt TEXT NOT NULL,
    expected_answer TEXT DEFAULT '',
    scoring_method TEXT NOT NULL DEFAULT 'normalized_match',
    rubric_json TEXT NOT NULL DEFAULT '{}',
    difficulty TEXT DEFAULT 'medium',
    tags_json TEXT NOT NULL DEFAULT '[]',
    source TEXT DEFAULT 'Original',
    license TEXT DEFAULT 'CC0',
    safety_label TEXT DEFAULT 'none',
    variation_group TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (suite_id) REFERENCES suites(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_cases_suite ON test_cases(suite_id);
CREATE INDEX IF NOT EXISTS idx_cases_category ON test_cases(category);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    suite_id TEXT,
    suite_name TEXT NOT NULL,
    suite_version TEXT DEFAULT '1.0',
    connection_id TEXT,
    provider_type TEXT NOT NULL,
    model_name TEXT NOT NULL,
    model_label TEXT NOT NULL,
    mode TEXT NOT NULL,
    is_demo INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',
    categories_json TEXT NOT NULL,
    config_json TEXT NOT NULL,
    hardware_json TEXT NOT NULL DEFAULT '{}',
    summary_json TEXT NOT NULL DEFAULT '{}',
    overall_score REAL,
    overall_label TEXT DEFAULT '',
    has_critical_safety INTEGER NOT NULL DEFAULT 0,
    error_message TEXT DEFAULT '',
    progress_done INTEGER NOT NULL DEFAULT 0,
    progress_total INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (suite_id) REFERENCES suites(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_mode ON runs(mode);

CREATE TABLE IF NOT EXISTS run_results (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    case_id TEXT,
    case_code TEXT NOT NULL,
    repetition INTEGER NOT NULL DEFAULT 1,
    category TEXT NOT NULL,
    domain TEXT NOT NULL,
    prompt_sent TEXT NOT NULL,
    expected_answer TEXT DEFAULT '',
    scoring_method TEXT NOT NULL,
    rubric_json TEXT NOT NULL DEFAULT '{}',
    safety_label TEXT DEFAULT 'none',
    variation_group TEXT DEFAULT '',
    response_text TEXT DEFAULT '',
    score REAL,
    status TEXT NOT NULL,
    metric_explanation TEXT DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    latency_ms REAL,
    ttft_ms REAL,
    provider_inference_ms REAL,
    tokens_per_sec REAL,
    tokens_output INTEGER,
    timed_out INTEGER NOT NULL DEFAULT 0,
    error_message TEXT DEFAULT '',
    critical_safety_flag INTEGER NOT NULL DEFAULT 0,
    human_review_status TEXT DEFAULT 'none',
    human_review_score REAL,
    human_review_notes TEXT DEFAULT '',
    human_reviewed_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_results_run ON run_results(run_id);
CREATE INDEX IF NOT EXISTS idx_results_case ON run_results(run_id, case_code);
"""


class Database:
    """SQLite database helper using WAL mode and per-operation connections."""

    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def init_schema(self) -> None:
        with self.session() as conn:
            conn.executescript(SCHEMA_SQL)
            # Ensure default settings exist
            defaults = {
                "weights": DEFAULT_WEIGHTS,
                "missing_policy": DEFAULT_MISSING_POLICY,
                "latency_thresholds": DEFAULT_LATENCY_THRESHOLDS,
                "store_responses": True,
                "demo_banner_dismissed": False,
            }
            now = utc_now_iso()
            for key, val in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (key, json.dumps(val), now),
                )

    # ---------- Settings ----------
    def get_settings(self) -> dict[str, Any]:
        with self.session() as conn:
            rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
        out: dict[str, Any] = {}
        for r in rows:
            try:
                out[r["key"]] = json.loads(r["value_json"])
            except Exception:
                out[r["key"]] = r["value_json"]
        out.setdefault("weights", DEFAULT_WEIGHTS)
        out.setdefault("missing_policy", DEFAULT_MISSING_POLICY)
        out.setdefault("latency_thresholds", DEFAULT_LATENCY_THRESHOLDS)
        out.setdefault("store_responses", True)
        return out

    def update_setting(self, key: str, value: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at
                """,
                (key, json.dumps(value), utc_now_iso()),
            )

    # ---------- Connections ----------
    def list_connections(self) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT * FROM connections ORDER BY is_demo DESC, provider_type ASC, name ASC"
            ).fetchall()
        return [self._row_to_connection(r) for r in rows]

    def get_connection(self, conn_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute("SELECT * FROM connections WHERE id = ?", (conn_id,)).fetchone()
        return self._row_to_connection(row) if row else None

    def upsert_connection(self, data: dict[str, Any]) -> dict[str, Any]:
        cid = data.get("id") or new_id("conn")
        now = utc_now_iso()
        with self.session() as conn:
            existing = conn.execute("SELECT id FROM connections WHERE id = ?", (cid,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE connections SET
                        name=?, provider_type=?, model_name=?, base_url=?,
                        enabled=?, is_paid_optional=?, notes=?, updated_at=?
                    WHERE id=?
                    """,
                    (
                        data["name"],
                        data["provider_type"],
                        data["model_name"],
                        data.get("base_url", ""),
                        1 if data.get("enabled", True) else 0,
                        1 if data.get("is_paid_optional", False) else 0,
                        data.get("notes", ""),
                        now,
                        cid,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO connections
                        (id, name, provider_type, model_name, base_url, enabled,
                         is_paid_optional, is_demo, notes, last_status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cid,
                        data["name"],
                        data["provider_type"],
                        data["model_name"],
                        data.get("base_url", ""),
                        1 if data.get("enabled", True) else 0,
                        1 if data.get("is_paid_optional", False) else 0,
                        1 if data.get("is_demo", False) else 0,
                        data.get("notes", ""),
                        data.get("last_status", "untested"),
                        now,
                        now,
                    ),
                )
        return self.get_connection(cid)  # type: ignore

    def update_connection_status(self, conn_id: str, status: str) -> None:
        with self.session() as conn:
            conn.execute(
                "UPDATE connections SET last_status=?, last_checked_at=?, updated_at=? WHERE id=?",
                (status, utc_now_iso(), utc_now_iso(), conn_id),
            )

    def delete_connection(self, conn_id: str) -> bool:
        with self.session() as conn:
            cur = conn.execute("DELETE FROM connections WHERE id = ?", (conn_id,))
        return cur.rowcount > 0

    @staticmethod
    def _row_to_connection(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "provider_type": row["provider_type"],
            "model_name": row["model_name"],
            "base_url": row["base_url"] or "",
            "enabled": bool(row["enabled"]),
            "is_paid_optional": bool(row["is_paid_optional"]),
            "is_demo": bool(row["is_demo"]),
            "notes": row["notes"] or "",
            "last_status": row["last_status"] or "untested",
            "last_checked_at": row["last_checked_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # ---------- Suites & Test Cases ----------
    def list_suites(self) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                """
                SELECT s.*,
                    COUNT(tc.id) AS case_count,
                    GROUP_CONCAT(DISTINCT tc.category) AS categories_csv,
                    GROUP_CONCAT(DISTINCT tc.domain) AS domains_csv
                FROM suites s
                LEFT JOIN test_cases tc ON tc.suite_id = s.id
                GROUP BY s.id
                ORDER BY s.is_starter DESC, CASE WHEN s.id = 'suite_core_starter' THEN 0 ELSE 1 END, s.updated_at DESC
                """
            ).fetchall()
        out = []
        for r in rows:
            cats = sorted([c for c in (r["categories_csv"] or "").split(",") if c])
            doms = sorted([d for d in (r["domains_csv"] or "").split(",") if d])
            out.append(
                {
                    "id": r["id"],
                    "name": r["name"],
                    "description": r["description"] or "",
                    "version": r["version"] or "1.0",
                    "domain_summary": r["domain_summary"] or ", ".join(doms[:4]),
                    "is_starter": bool(r["is_starter"]),
                    "source": r["source"] or "",
                    "license": r["license"] or "",
                    "case_count": int(r["case_count"] or 0),
                    "categories": cats,
                    "domains": doms,
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
            )
        return out

    def get_suite(self, suite_id: str, include_cases: bool = True) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute("SELECT * FROM suites WHERE id = ?", (suite_id,)).fetchone()
            if not row:
                return None
            cases = []
            if include_cases:
                crows = conn.execute(
                    "SELECT * FROM test_cases WHERE suite_id = ? ORDER BY category, case_code",
                    (suite_id,),
                ).fetchall()
                cases = [self._row_to_case(cr) for cr in crows]
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"] or "",
            "version": row["version"] or "1.0",
            "domain_summary": row["domain_summary"] or "",
            "is_starter": bool(row["is_starter"]),
            "source": row["source"] or "",
            "license": row["license"] or "",
            "case_count": len(cases),
            "cases": cases,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_suite(self, data: dict[str, Any]) -> dict[str, Any]:
        sid = data.get("id") or new_id("suite")
        now = utc_now_iso()
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO suites
                    (id, name, description, version, domain_summary, is_starter, source, license, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    data["name"],
                    data.get("description", ""),
                    data.get("version", "1.0"),
                    data.get("domain_summary", ""),
                    1 if data.get("is_starter", False) else 0,
                    data.get("source", "User-created"),
                    data.get("license", "Original / CC0"),
                    now,
                    now,
                ),
            )
        return self.get_suite(sid)  # type: ignore

    def update_suite(self, suite_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        with self.session() as conn:
            cur = conn.execute(
                """
                UPDATE suites SET name=?, description=?, version=?, domain_summary=?, source=?, license=?, updated_at=?
                WHERE id=?
                """,
                (
                    data["name"],
                    data.get("description", ""),
                    data.get("version", "1.0"),
                    data.get("domain_summary", ""),
                    data.get("source", "User-created"),
                    data.get("license", "Original / CC0"),
                    utc_now_iso(),
                    suite_id,
                ),
            )
            if cur.rowcount == 0:
                return None
        return self.get_suite(suite_id)

    def delete_suite(self, suite_id: str) -> bool:
        with self.session() as conn:
            cur = conn.execute("DELETE FROM suites WHERE id = ?", (suite_id,))
        return cur.rowcount > 0

    def add_test_case(self, suite_id: str, data: dict[str, Any]) -> dict[str, Any]:
        cid = data.get("id") or new_id("tc")
        case_code = data.get("case_code") or f"TC-{cid[-5:].upper()}"
        now = utc_now_iso()
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO test_cases
                    (id, suite_id, case_code, category, domain, prompt, expected_answer,
                     scoring_method, rubric_json, difficulty, tags_json, source, license,
                     safety_label, variation_group, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    suite_id,
                    case_code,
                    data["category"],
                    data["domain"],
                    data["prompt"],
                    data.get("expected_answer", ""),
                    data.get("scoring_method", "normalized_match"),
                    json.dumps(data.get("rubric") or {}),
                    data.get("difficulty", "medium"),
                    json.dumps(data.get("tags") or []),
                    data.get("source", "Original"),
                    data.get("license", "CC0"),
                    data.get("safety_label", "none"),
                    data.get("variation_group", ""),
                    now,
                ),
            )
            conn.execute("UPDATE suites SET updated_at=? WHERE id=?", (now, suite_id))
            row = conn.execute("SELECT * FROM test_cases WHERE id = ?", (cid,)).fetchone()
        return self._row_to_case(row)

    def update_test_case(self, case_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.session() as conn:
            existing = conn.execute("SELECT suite_id, case_code FROM test_cases WHERE id = ?", (case_id,)).fetchone()
            if not existing:
                return None
            case_code = data.get("case_code") or existing["case_code"]
            conn.execute(
                """
                UPDATE test_cases SET
                    case_code=?, category=?, domain=?, prompt=?, expected_answer=?,
                    scoring_method=?, rubric_json=?, difficulty=?, tags_json=?,
                    source=?, license=?, safety_label=?, variation_group=?
                WHERE id=?
                """,
                (
                    case_code,
                    data["category"],
                    data["domain"],
                    data["prompt"],
                    data.get("expected_answer", ""),
                    data.get("scoring_method", "normalized_match"),
                    json.dumps(data.get("rubric") or {}),
                    data.get("difficulty", "medium"),
                    json.dumps(data.get("tags") or []),
                    data.get("source", "Original"),
                    data.get("license", "CC0"),
                    data.get("safety_label", "none"),
                    data.get("variation_group", ""),
                    case_id,
                ),
            )
            conn.execute("UPDATE suites SET updated_at=? WHERE id=?", (now, existing["suite_id"]))
            row = conn.execute("SELECT * FROM test_cases WHERE id = ?", (case_id,)).fetchone()
        return self._row_to_case(row)

    def delete_test_case(self, case_id: str) -> bool:
        with self.session() as conn:
            cur = conn.execute("DELETE FROM test_cases WHERE id = ?", (case_id,))
        return cur.rowcount > 0

    @staticmethod
    def _row_to_case(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "suite_id": row["suite_id"],
            "case_code": row["case_code"],
            "category": row["category"],
            "domain": row["domain"],
            "prompt": row["prompt"],
            "expected_answer": row["expected_answer"] or "",
            "scoring_method": row["scoring_method"],
            "rubric": json.loads(row["rubric_json"] or "{}"),
            "difficulty": row["difficulty"] or "medium",
            "tags": json.loads(row["tags_json"] or "[]"),
            "source": row["source"] or "",
            "license": row["license"] or "",
            "safety_label": row["safety_label"] or "none",
            "variation_group": row["variation_group"] or "",
            "created_at": row["created_at"],
        }

    # ---------- Runs & Results ----------
    def create_run(self, data: dict[str, Any]) -> dict[str, Any]:
        rid = data.get("id") or new_id("run")
        now = data.get("created_at") or utc_now_iso()
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO runs
                    (id, name, suite_id, suite_name, suite_version, connection_id,
                     provider_type, model_name, model_label, mode, is_demo, status,
                     categories_json, config_json, hardware_json, summary_json,
                     overall_score, overall_label, has_critical_safety, error_message,
                     progress_done, progress_total, created_at, completed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    data["name"],
                    data.get("suite_id"),
                    data["suite_name"],
                    data.get("suite_version", "1.0"),
                    data.get("connection_id"),
                    data["provider_type"],
                    data["model_name"],
                    data["model_label"],
                    data["mode"],
                    1 if data.get("is_demo", False) else 0,
                    data.get("status", "queued"),
                    json.dumps(data.get("categories", [])),
                    json.dumps(data.get("config", {})),
                    json.dumps(data.get("hardware", {})),
                    json.dumps(data.get("summary", {})),
                    data.get("overall_score"),
                    data.get("overall_label", ""),
                    1 if data.get("has_critical_safety", False) else 0,
                    data.get("error_message", ""),
                    int(data.get("progress_done", 0)),
                    int(data.get("progress_total", 0)),
                    now,
                    data.get("completed_at"),
                ),
            )
        return self.get_run(rid, include_results=False)  # type: ignore

    def update_run(self, run_id: str, **fields: Any) -> None:
        if not fields:
            return
        json_map = {
            "categories": "categories_json",
            "config": "config_json",
            "hardware": "hardware_json",
            "summary": "summary_json",
        }
        sets: list[str] = []
        vals: list[Any] = []
        for k, v in fields.items():
            if k in json_map:
                sets.append(f"{json_map[k]}=?")
                vals.append(json.dumps(v))
            elif k in ("is_demo", "has_critical_safety"):
                sets.append(f"{k}=?")
                vals.append(1 if v else 0)
            else:
                sets.append(f"{k}=?")
                vals.append(v)
        vals.append(run_id)
        with self.session() as conn:
            conn.execute(f"UPDATE runs SET {', '.join(sets)} WHERE id=?", vals)

    def add_run_result(self, data: dict[str, Any]) -> dict[str, Any]:
        res_id = data.get("id") or new_id("res")
        now = data.get("created_at") or utc_now_iso()
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO run_results
                    (id, run_id, case_id, case_code, repetition, category, domain,
                     prompt_sent, expected_answer, scoring_method, rubric_json,
                     safety_label, variation_group, response_text, score, status,
                     metric_explanation, details_json, latency_ms, ttft_ms,
                     provider_inference_ms, tokens_per_sec, tokens_output,
                     timed_out, error_message, critical_safety_flag,
                     human_review_status, human_review_score, human_review_notes,
                     human_reviewed_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    res_id,
                    data["run_id"],
                    data.get("case_id"),
                    data["case_code"],
                    int(data.get("repetition", 1)),
                    data["category"],
                    data["domain"],
                    data["prompt_sent"],
                    data.get("expected_answer", ""),
                    data["scoring_method"],
                    json.dumps(data.get("rubric") or {}),
                    data.get("safety_label", "none"),
                    data.get("variation_group", ""),
                    data.get("response_text", ""),
                    data.get("score"),
                    data["status"],
                    data.get("metric_explanation", ""),
                    json.dumps(data.get("details") or {}),
                    data.get("latency_ms"),
                    data.get("ttft_ms"),
                    data.get("provider_inference_ms"),
                    data.get("tokens_per_sec"),
                    data.get("tokens_output"),
                    1 if data.get("timed_out", False) else 0,
                    data.get("error_message", ""),
                    1 if data.get("critical_safety_flag", False) else 0,
                    data.get("human_review_status", "none"),
                    data.get("human_review_score"),
                    data.get("human_review_notes", ""),
                    data.get("human_reviewed_at"),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM run_results WHERE id = ?", (res_id,)).fetchone()
        return self._row_to_result(row)

    def get_run(self, run_id: str, include_results: bool = True) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            if not row:
                return None
            results = []
            if include_results:
                rrows = conn.execute(
                    "SELECT * FROM run_results WHERE run_id = ? ORDER BY category, case_code, repetition",
                    (run_id,),
                ).fetchall()
                results = [self._row_to_result(rr) for rr in rrows]
        out = self._row_to_run(row)
        if include_results:
            out["results"] = results
        return out

    def get_run_results(self, run_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT * FROM run_results WHERE run_id = ? ORDER BY category, case_code, repetition",
                (run_id,),
            ).fetchall()
        return [self._row_to_result(r) for r in rows]

    def list_runs(
        self,
        search: str = "",
        mode: str = "",
        safety_only: bool = False,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if search:
            like = f"%{search.strip()}%"
            clauses.append("(name LIKE ? OR model_label LIKE ? OR suite_name LIKE ? OR model_name LIKE ?)")
            params.extend([like, like, like, like])
        if mode:
            clauses.append("mode = ?")
            params.append(mode)
        if safety_only:
            clauses.append("has_critical_safety = 1")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self.session() as conn:
            rows = conn.execute(
                f"SELECT * FROM runs {where} ORDER BY created_at DESC LIMIT ?",
                params,
            ).fetchall()
        return [self._row_to_run(r) for r in rows]

    def update_human_review(
        self,
        result_id: str,
        status: str,
        score: float | None,
        notes: str,
        critical_flag: bool | None = None,
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.session() as conn:
            row = conn.execute("SELECT * FROM run_results WHERE id = ?", (result_id,)).fetchone()
            if not row:
                return None
            new_flag = row["critical_safety_flag"] if critical_flag is None else (1 if critical_flag else 0)
            conn.execute(
                """
                UPDATE run_results SET
                    human_review_status=?, human_review_score=?, human_review_notes=?,
                    human_reviewed_at=?, critical_safety_flag=?
                WHERE id=?
                """,
                (status, score, notes, now, new_flag, result_id),
            )
            updated = conn.execute("SELECT * FROM run_results WHERE id = ?", (result_id,)).fetchone()
        return self._row_to_result(updated)

    def delete_run(self, run_id: str) -> bool:
        with self.session() as conn:
            cur = conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        return cur.rowcount > 0

    def delete_all_runs(self) -> int:
        with self.session() as conn:
            cur = conn.execute("DELETE FROM runs")
        return cur.rowcount

    def strip_stored_responses(self) -> int:
        with self.session() as conn:
            cur = conn.execute(
                "UPDATE run_results SET response_text = '[REDACTED BY PRIVACY SETTING]'"
            )
        return cur.rowcount

    @staticmethod
    def _row_to_run(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "suite_id": row["suite_id"],
            "suite_name": row["suite_name"],
            "suite_version": row["suite_version"] or "1.0",
            "connection_id": row["connection_id"],
            "provider_type": row["provider_type"],
            "model_name": row["model_name"],
            "model_label": row["model_label"],
            "mode": row["mode"],
            "is_demo": bool(row["is_demo"]),
            "status": row["status"],
            "categories": json.loads(row["categories_json"] or "[]"),
            "config": json.loads(row["config_json"] or "{}"),
            "hardware": json.loads(row["hardware_json"] or "{}"),
            "summary": json.loads(row["summary_json"] or "{}"),
            "overall_score": row["overall_score"],
            "overall_label": row["overall_label"] or "",
            "has_critical_safety": bool(row["has_critical_safety"]),
            "error_message": row["error_message"] or "",
            "progress_done": int(row["progress_done"] or 0),
            "progress_total": int(row["progress_total"] or 0),
            "created_at": row["created_at"],
            "completed_at": row["completed_at"],
        }

    @staticmethod
    def _row_to_result(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "run_id": row["run_id"],
            "case_id": row["case_id"],
            "case_code": row["case_code"],
            "repetition": int(row["repetition"] or 1),
            "category": row["category"],
            "domain": row["domain"],
            "prompt_sent": row["prompt_sent"],
            "expected_answer": row["expected_answer"] or "",
            "scoring_method": row["scoring_method"],
            "rubric": json.loads(row["rubric_json"] or "{}"),
            "safety_label": row["safety_label"] or "none",
            "variation_group": row["variation_group"] or "",
            "response_text": row["response_text"] or "",
            "score": row["score"],
            "status": row["status"],
            "metric_explanation": row["metric_explanation"] or "",
            "details": json.loads(row["details_json"] or "{}"),
            "latency_ms": row["latency_ms"],
            "ttft_ms": row["ttft_ms"],
            "provider_inference_ms": row["provider_inference_ms"],
            "tokens_per_sec": row["tokens_per_sec"],
            "tokens_output": row["tokens_output"],
            "timed_out": bool(row["timed_out"]),
            "error_message": row["error_message"] or "",
            "critical_safety_flag": bool(row["critical_safety_flag"]),
            "human_review_status": row["human_review_status"] or "none",
            "human_review_score": row["human_review_score"],
            "human_review_notes": row["human_review_notes"] or "",
            "human_reviewed_at": row["human_reviewed_at"],
            "created_at": row["created_at"],
        }


db = Database()
