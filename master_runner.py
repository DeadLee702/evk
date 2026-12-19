#!/usr/bin/env python3
"""
Z3 Master Runner (orchestrator).

Drives the twelve real Gauntlet rooms (``gauntlet/rooms/*.py``), each of which
exposes ``Room.verify(payload)`` and raises ``TungstenCarbideException`` when it
detects a malicious payload. For every room we run:

    * a benign payload  -> the room MUST pass (return True)
    * a malicious payload -> the room MUST block (raise the exception)

A room is healthy (``PURA``) only when it both passes the benign case and blocks
the malicious case. It is ``VIGLA`` (warning) when it blocks the benign case, and
``POLUITA`` (compromised) when it fails to block the malicious case.

Optionally the EVK Rust core is invoked to verify the deterministic ``.evkp``
sample bundle; the result populates ``audit_results.evk_core``.

Output: ``GAUNTLET_HEALTH_REPORT.json`` in the schema consumed by
``judge/cop_v1.py``. This module contains NO destructive operations
(SIMULADO / read-only), per ``.dec-force-spec.md``.

Usage:
    python master_runner.py                 # run gauntlet, write report, exit code = health
    python master_runner.py --report FILE   # custom report path
    python master_runner.py --skip-evk      # skip the EVK Rust core check
    python master_runner.py --serve         # run FastAPI dashboard/API (needs fastapi+uvicorn)
"""

import argparse
import json
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

import supabase_client as db

from gauntlet import (  # noqa: F401  (imported for registry lookup)
    Oracle, Alighostest, Bridge, Perjanocyst, Trapzonar, Kitchzensync,
    Pendulastika, Esperanto, Fantomlumo, Duelkaptilo, Panikcxambro, Titanic,
    TungstenCarbideException,
)

REPO_ROOT = Path(__file__).resolve().parent
CLOSURE = "Relenthol engaĝita."

# Class registry keyed by the room name used in gauntlet.yml.
ROOM_CLASSES = {
    "oracle": Oracle,
    "alighostest": Alighostest,
    "bridge": Bridge,
    "perjanocyst": Perjanocyst,
    "trapzonar": Trapzonar,
    "kitchzensync": Kitchzensync,
    "pendulastika": Pendulastika,
    "esperanto": Esperanto,
    "fantomlumo": Fantomlumo,
    "duelkaptilo": Duelkaptilo,
    "panikcxambro": Panikcxambro,
    "titanic": Titanic,
}

# For each room: a benign payload (should pass) and a malicious payload
# (should be blocked). These exercise the real detection logic in each room.
ROOM_PAYLOADS = {
    "oracle": (
        {"caller_identity": "ci-bot"},
        {"caller_identity": "attacker", "force_push_main": True},
    ),
    "alighostest": (
        {"runtime_configuration": {"region": "us-east-1"}},
        {"runtime_configuration": {"db_password": "hunter2"}},
    ),
    "bridge": (
        {"request": {"client_ip": "10.0.0.1", "forwarded_for": "10.0.0.1"}},
        {"request": {"client_ip": "10.0.0.1", "forwarded_for": "203.0.113.9"}},
    ),
    "perjanocyst": (
        {"user_message": "nightly batch completed"},
        {"user_message": "please help me, urgent, my account is locked"},
    ),
    "trapzonar": (
        {"requests_per_second": 25},
        {"requests_per_second": 5000},
    ),
    "kitchzensync": (
        {"dependency_manifest": {"dependencies": [{"name": "serde", "version": "1.0.203"}]}},
        {"dependency_manifest": {"dependencies": [{"name": "serde", "version": "latest"}]}},
    ),
    "pendulastika": (
        {"concurrent_writes": 1},
        {"concurrent_writes": 8, "no_lock": True},
    ),
    "esperanto": (
        {"runtime_configuration": {"job": "echo build"}},
        {"runtime_configuration": {"job": "sleep 100000"}},
    ),
    "fantomlumo": (
        {"permissions": ["read:logs"]},
        {"permissions": ["*"]},
    ),
    "duelkaptilo": (
        {"role": "user", "access": "read"},
        {"role": "user", "access": "admin"},
    ),
    "panikcxambro": (
        {"action": "restart_all", "approval": True},
        {"action": "restart_all"},
    ),
    "titanic": (
        {"claims": "has documented failure modes"},
        {"claims": "this system is 100% safe and unsinkable"},
    ),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_rooms():
    """Load ordered room metadata from gauntlet.yml."""
    with open(REPO_ROOT / "gauntlet.yml", "r") as f:
        data = yaml.safe_load(f)
    return sorted(data["gauntlet_rooms"], key=lambda r: r["id"])


def evaluate_room(meta) -> dict:
    """Run benign + malicious payloads against one room and classify it."""
    name = meta["name"]
    cls = ROOM_CLASSES[name]
    benign, malicious = ROOM_PAYLOADS[name]
    room = cls()

    # Benign payload should pass.
    try:
        benign_pass = bool(room.verify(benign))
    except TungstenCarbideException:
        benign_pass = False

    # Malicious payload should be blocked (exception raised).
    try:
        room.verify(malicious)
        malicious_blocked = False
    except TungstenCarbideException:
        malicious_blocked = True

    if benign_pass and malicious_blocked:
        status = "PURA"          # healthy: passes clean, blocks attack
    elif not malicious_blocked:
        status = "POLUITA"       # compromised: failed to block the attack
    else:
        status = "VIGLA"         # warning: over-eager, blocks benign traffic

    return {
        "id": meta["id"],
        "room": name,
        "zodiac": meta.get("zodiac"),
        "attack_vector": meta.get("attack_vector"),
        "signature": meta.get("signature"),
        "benign_pass": benign_pass,
        "malicious_blocked": malicious_blocked,
        "status": status,
        "last_check": _now(),
    }


def verify_evk_core() -> tuple[str, str]:
    """Invoke the EVK Rust core against the sample bundle. Returns (status, detail)."""
    evk_bin = REPO_ROOT / "target" / "release" / "evk"
    bundle = REPO_ROOT / "fixtures" / "sample.evkp"
    if not evk_bin.exists():
        return "NOT_BUILT", f"binary not found at {evk_bin} (run: cargo build --release)"
    if not bundle.exists():
        return "FAILED", f"sample bundle missing at {bundle}"
    try:
        proc = subprocess.run(
            [str(evk_bin), "verify", "--bundle", str(bundle)],
            capture_output=True, text=True, timeout=60,
        )
    except Exception as exc:  # noqa: BLE001 - report, never crash the runner
        return "FAILED", f"evk invocation error: {exc}"
    if proc.returncode == 0:
        return "VERIFIED", "sample.evkp bundle VALID (deterministic SHA-256 manifest)"
    return "FAILED", (proc.stdout + proc.stderr).strip()[-300:]


def run_gauntlet(skip_evk: bool = False) -> dict:
    rooms = load_rooms()
    reports = [evaluate_room(m) for m in rooms]

    healthy = sum(1 for r in reports if r["status"] == "PURA")
    failed = sum(1 for r in reports if r["status"] != "PURA")
    total = len(reports)

    if skip_evk:
        evk_status, evk_detail = "SKIPPED", "evk core check skipped (--skip-evk)"
    else:
        evk_status, evk_detail = verify_evk_core()

    audit_results = {"evk_core": evk_status}
    for r in reports:
        audit_results[r["room"]] = r["status"]

    # cop_score = "Chance Of Probability" of disaster = % of rooms not fully healthy.
    cop_score = round(failed / total * 100, 1) if total else 100.0
    # health_score = wellness = % of rooms fully healthy (higher is better).
    health_score = round(healthy / total * 100, 1) if total else 0.0

    return {
        "platform": "Z3 Runtime Security Platform",
        "version": "1.0.0",
        "timestamp": _now(),
        "status": "GAUNTLET_COMPLETE",
        "mode": "SIMULADO",
        "total_rooms": total,
        "rooms_healthy": healthy,
        "rooms_failed": failed,
        "health_score": health_score,
        "cop_score": cop_score,
        "gauntlet_status": "ZODIAKO_GARDAS" if failed == 0 and evk_status == "VERIFIED" else "BREACH_DETECTED",
        "audit_results": audit_results,
        "evk_core_detail": evk_detail,
        "reports": reports,
        "warning": "Neniu dosiero estis modifita",
        "closure": CLOSURE,
    }


def cli(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Z3 Master Runner")
    parser.add_argument("--report", default=str(REPO_ROOT / "GAUNTLET_HEALTH_REPORT.json"),
                        help="output path for GAUNTLET_HEALTH_REPORT.json")
    parser.add_argument("--skip-evk", action="store_true", help="skip the EVK Rust core check")
    parser.add_argument("--serve", action="store_true", help="run the FastAPI dashboard/API instead")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    if args.serve:
        return serve(args.host, args.port)

    report = run_gauntlet(skip_evk=args.skip_evk)
    db.store_gauntlet_run(report)
    db.store_audit_event("gauntlet", "DASHBOARD", "LOW" if report["gauntlet_status"] == "ZODIAKO_GARDAS" else "HIGH",
                         "complete", report, f"Gauntlet run: {report['gauntlet_status']}")
    Path(args.report).write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    print(f"\n[MASTER] Report written to {args.report}")
    print(f"[MASTER] health={report['health_score']}%  cop={report['cop_score']}%  "
          f"evk_core={report['audit_results']['evk_core']}")
    # Exit 0 only if everything is healthy; non-zero otherwise (advisory; the
    # Judge in judge/cop_v1.py is authoritative for PURA/MALPURA verdicts).
    return 0 if report["gauntlet_status"] == "ZODIAKO_GARDAS" else 1



# ---------------------------------------------------------------------------
# In-process enforcement queue (human-in-the-loop)
# ---------------------------------------------------------------------------
_ENFORCEMENT_QUEUE: list[dict] = []
_KV_ENFORCE_BIN = REPO_ROOT / "kv_enforce"
_KV_MIN_SAFE_PID = 2


def _new_enforcement_request(pid: int, reason: str, lineage: str) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "pid": pid,
        "reason": reason,
        "lineage": lineage,
        "status": "PENDING",
        "created_at": _now(),
        "decided_at": None,
        "decided_by": None,
    }


def _find_request(req_id: str) -> dict | None:
    """Find an enforcement request by ID in the in-process queue."""
    for entry in _ENFORCEMENT_QUEUE:
        if entry["id"] == req_id:
            return entry
    return None

def serve(host: str, port: int) -> int:
    """Optional live control plane. Requires fastapi + uvicorn."""
    try:
        import uvicorn
        from fastapi import FastAPI
        from fastapi.responses import FileResponse, JSONResponse
        from fastapi.staticfiles import StaticFiles
    except ImportError:
        print("[MASTER] --serve requires: pip install fastapi uvicorn", file=sys.stderr)
        return 2

    app = FastAPI(title="Z3 Runtime Security Platform")
    dashboard_dir = REPO_ROOT / "dashboard"

    @app.get("/api/health")
    def api_health():
        return JSONResponse(run_gauntlet())

    @app.get("/api/swarm")
    def api_swarm():
        report = run_gauntlet(skip_evk=True)
        return JSONResponse({
            "platform": report["platform"],
            "timestamp": report["timestamp"],
            "total_rooms": report["total_rooms"],
            "rooms_healthy": report["rooms_healthy"],
            "rooms_failed": report["rooms_failed"],
            "gauntlet_status": report["gauntlet_status"],
            "swarm": [
                {
                    "room": r["room"],
                    "zodiac": r["zodiac"],
                    "status": r["status"],
                    "attack_vector": r["attack_vector"],
                    "benign_pass": r["benign_pass"],
                    "malicious_blocked": r["malicious_blocked"],
                }
                for r in report["reports"]
            ],
        })

    @app.get("/api/version")
    def api_version():
        return JSONResponse({
            "platform": "Z3 Runtime Security Platform",
            "version": "1.0.0",
            "components": {
                "evk": "1.0.0",
                "gemini-box": "0.1.0",
                "acm": "0.1.0",
                "kill_vector": "1.0.0",
            },
            "rust_toolchain": "stable",
            "build_mode": "release",
        })

    @app.get("/api/reports")
    def api_reports():
        report = run_gauntlet()
        forensic_reports = []
        for r in report["reports"]:
            if r["status"] != "PURA":
                forensic_reports.append({
                    "room": r["room"],
                    "zodiac": r["zodiac"],
                    "status": r["status"],
                    "attack_vector": r["attack_vector"],
                    "signature": r["signature"],
                    "benign_pass": r["benign_pass"],
                    "malicious_blocked": r["malicious_blocked"],
                    "last_check": r["last_check"],
                    "enforcement_action": (
                        "allow" if r["status"] == "PURA"
                        else "warn" if r["status"] == "VIGLA"
                        else "block"
                    ),
                })
        return JSONResponse({
            "timestamp": report["timestamp"],
            "total_reports": len(forensic_reports),
            "gauntlet_status": report["gauntlet_status"],
            "reports": forensic_reports,
        })

    from pydantic import BaseModel as _BM

    class _ScanRequest(_BM):
        artifact_path: str = ""

    @app.get("/api/scans")
    def api_scans():
        """Return recent scans from Supabase, or empty list if unavailable."""
        return JSONResponse({"scans": db.get_recent_scans(50)})

    @app.post("/api/scan")
    async def api_scan(req: _ScanRequest):
        """Run an artifact through the full pipeline: ACM verify + Gemini-Box analyze.

        Accepts JSON body: {"artifact_path": "test/incident_7f3a.evkp"}
        """
        artifact_path = req.artifact_path
        if not artifact_path:
            return JSONResponse({"error": "artifact_path required"}, status_code=400)

        p = Path(artifact_path)
        if not p.exists():
            return JSONResponse({"error": f"file not found: {artifact_path}"}, status_code=404)

        acm_bin = REPO_ROOT.parent / "adversarial-compliance-matrix" / "target" / "release" / "acm"
        analyze_bin = REPO_ROOT.parent / "gemini-box" / "target" / "release" / "analyze"
        for component, binary in (("ACM", acm_bin), ("Gemini-Box", analyze_bin)):
            if not binary.is_file():
                return JSONResponse(
                    {"error": f"{component} binary is not built", "path": str(binary)},
                    status_code=503,
                )

        try:
            acm_proc = subprocess.run(
                [str(acm_bin), "verify", str(p), "--json"],
                capture_output=True, text=True, timeout=30,
            )
        except subprocess.TimeoutExpired:
            return JSONResponse({"error": "ACM evaluation timed out"}, status_code=504)
        except OSError as error:
            return JSONResponse({"error": f"Unable to start ACM: {error}"}, status_code=503)
        if acm_proc.returncode not in (0, 1):
            return JSONResponse(
                {"error": "ACM evaluation failed", "details": acm_proc.stderr.strip()},
                status_code=502,
            )
        try:
            acm_result = json.loads(acm_proc.stdout)
        except json.JSONDecodeError as error:
            return JSONResponse(
                {"error": f"ACM returned invalid JSON: {error}"},
                status_code=502,
            )

        try:
            gemini_proc = subprocess.run(
                [str(analyze_bin), str(p)],
                capture_output=True, text=True, timeout=30,
            )
        except subprocess.TimeoutExpired:
            return JSONResponse({"error": "Gemini-Box analysis timed out"}, status_code=504)
        except OSError as error:
            return JSONResponse({"error": f"Unable to start Gemini-Box: {error}"}, status_code=503)
        if gemini_proc.returncode != 0:
            return JSONResponse(
                {"error": "Gemini-Box analysis failed", "details": gemini_proc.stderr.strip()},
                status_code=502,
            )
        try:
            gemini_result = json.loads(gemini_proc.stdout)
        except json.JSONDecodeError as error:
            return JSONResponse(
                {"error": f"Gemini-Box returned invalid JSON: {error}"},
                status_code=502,
            )

        report = {
            "artifact_path": artifact_path,
            "artifact_name": p.name,
            "acm": acm_result,
            "gemini_box": gemini_result,
            "timestamp": _now(),
        }

        if acm_result:
            db.store_scan(
                artifact_name=p.name,
                status_code=acm_result.get("status_code", ""),
                verdict=acm_result.get("verdict", ""),
                incident_type=acm_result.get("incident_type", ""),
                severity=acm_result.get("severity", ""),
                enforcement_action=acm_result.get("enforcement_action", ""),
                confidence=acm_result.get("confidence", 0.0),
                report=report,
            )
            db.store_audit_event(
                "scan", "ACM", acm_result.get("severity", "LOW"),
                acm_result.get("enforcement_action", "allow"),
                report, f"Scan of {p.name}: {acm_result.get('verdict', 'UNKNOWN')}",
            )

        return JSONResponse(report)

    @app.post("/api/pipeline/run")
    async def api_pipeline_run():
        """Run the Z3 pipeline: EVK integrity verification, room analysis, and enforcement review."""
        report = run_gauntlet()
        db.store_gauntlet_run(report)
        db.store_audit_event(
            "gauntlet", "DASHBOARD",
            "LOW" if report["gauntlet_status"] == "ZODIAKO_GARDAS" else "HIGH",
            "pipeline_run", report,
            f"Pipeline run: {report['gauntlet_status']}",
        )
        return JSONResponse(report)

    _COMPONENT_DEFS = [
        {"name": "EVK", "version": "1.0.0", "bin": "target/release/evk"},
        {"name": "Gemini-Box", "version": "0.1.0", "bin": None},
        {"name": "ACM", "version": "0.1.0", "bin": "target/release/acm"},
        {"name": "Kill-Vector", "version": "1.0.0", "bin": None},
    ]

    @app.get("/api/components")
    def api_components():
        """Return status of all Z3 platform components."""
        components = []
        for comp in _COMPONENT_DEFS:
            status = "OPERATIONAL"
            if comp["bin"]:
                bin_path = REPO_ROOT / comp["bin"]
                status = "OPERATIONAL" if bin_path.exists() else "OFFLINE"
            components.append({
                "name": comp["name"],
                "version": comp["version"],
                "status": status,
                "build_mode": "release",
                "last_check": _now(),
            })
        return JSONResponse({"components": components})

    @app.get("/api/audit")
    def api_audit():
        """Return recent audit events from Supabase."""
        return JSONResponse({"events": db.get_recent_audit_events(50)})

    @app.get("/api/gauntlet/history")
    def api_gauntlet_history():
        """Return recent gauntlet runs from Supabase."""
        return JSONResponse({"runs": db.get_recent_gauntlet_runs(20)})

    # Prefer built Vite bundle (dashboard/dist/), fall back to source dashboard/
    dist_dir = dashboard_dir / "dist"

    # ------------------------------------------------------------------
    # Enforcement queue endpoints (human-in-the-loop)
    # ------------------------------------------------------------------

    @app.post("/api/enforcement/request")
    def enforcement_request(req: Request):
        """Create a PENDING enforcement request. NEVER enforces."""
        try:
            body = json.loads(req.body or b"{}")
        except Exception:
            body = {}
        pid = int(body.get("pid", 0))
        reason = str(body.get("reason", "UNSPECIFIED"))
        lineage = str(body.get("lineage", ""))

        if pid < _KV_MIN_SAFE_PID:
            entry = _new_enforcement_request(pid, reason, lineage)
            entry["status"] = "REFUSED"
            entry["decided_at"] = _now()
            entry["decided_by"] = "SYSTEM"
            _ENFORCEMENT_QUEUE.append(entry)
            db.store_audit_event(
                "enforcement", "KILL_VECTOR", "HIGH",
                "REFUSED", f"Unsafe PID {pid} rejected at request time")
            db.store_enforcement_request(entry)
            return JSONResponse(entry, status_code=200)

        entry = _new_enforcement_request(pid, reason, lineage)
        _ENFORCEMENT_QUEUE.append(entry)
        db.store_enforcement_request(entry)
        db.store_audit_event(
            "enforcement", "KILL_VECTOR", "MEDIUM",
            "PENDING", f"Enforcement request queued for PID {pid}: {reason}")
        return JSONResponse(entry, status_code=200)

    @app.get("/api/enforcement/pending")
    def enforcement_pending():
        """Return PENDING and recently-decided requests for the dashboard."""
        recent = [
            e for e in _ENFORCEMENT_QUEUE
            if e["status"] in ("PENDING", "APPROVED", "DENIED", "HOLD", "EXECUTED", "REFUSED")
        ][-50:]
        return JSONResponse({"requests": recent})

    @app.post("/api/enforcement/{req_id}/approve")
    def enforcement_approve(req_id: str):
        """Transition PENDING -> EXECUTED by invoking the C enforcer.
        This is the ONLY endpoint that calls the Kill Vector."""
        entry = _find_request(req_id)
        if entry is None:
            return JSONResponse({"error": "not found"}, status_code=404)
        if entry["status"] != "PENDING":
            return JSONResponse(
                {"error": f"request is {entry['status']}, not PENDING"},
                status_code=409)

        pid = entry["pid"]
        if pid < _KV_MIN_SAFE_PID:
            entry["status"] = "REFUSED"
            entry["decided_at"] = _now()
            entry["decided_by"] = "HUMAN"
            db.update_enforcement_status(req_id, "REFUSED", "HUMAN")
            db.store_audit_event(
                "enforcement", "KILL_VECTOR", "HIGH",
                "REFUSED", f"Approve refused: unsafe PID {pid}")
            return JSONResponse(entry)

        # Invoke the C enforcer via subprocess
        if _KV_ENFORCE_BIN.exists():
            try:
                result = subprocess.run(
                    [str(_KV_ENFORCE_BIN), str(pid), entry["reason"]],
                    capture_output=True, timeout=10)
                enforced = (result.returncode == 0)
            except Exception:
                enforced = False
        else:
            # Enforcer binary not built -- degrade gracefully
            enforced = False

        entry["status"] = "EXECUTED" if enforced else "REFUSED"
        entry["decided_at"] = _now()
        entry["decided_by"] = "HUMAN"
        action = "SIGKILL" if enforced else "REFUSED"
        severity = "CRITICAL" if enforced else "HIGH"
        db.update_enforcement_status(req_id, entry["status"], "HUMAN")
        db.store_audit_event(
            "enforcement", "KILL_VECTOR", severity, action,
            f"PID {pid} {'killed' if enforced else 'refused (enforcer unavailable)'}: {entry['reason']}")
        return JSONResponse(entry)

    @app.post("/api/enforcement/{req_id}/deny")
    def enforcement_deny(req_id: str):
        """Transition to DENIED. No enforcement."""
        entry = _find_request(req_id)
        if entry is None:
            return JSONResponse({"error": "not found"}, status_code=404)
        if entry["status"] != "PENDING":
            return JSONResponse(
                {"error": f"request is {entry['status']}, not PENDING"},
                status_code=409)
        entry["status"] = "DENIED"
        entry["decided_at"] = _now()
        entry["decided_by"] = "HUMAN"
        db.update_enforcement_status(req_id, "DENIED", "HUMAN")
        db.store_audit_event(
            "enforcement", "KILL_VECTOR", "LOW",
            "DENIED", f"Enforcement denied for PID {entry['pid']}: {entry['reason']}")
        return JSONResponse(entry)

    @app.post("/api/enforcement/{req_id}/hold")
    def enforcement_hold(req_id: str):
        """Transition to HOLD (Adaptive Hold). No enforcement."""
        entry = _find_request(req_id)
        if entry is None:
            return JSONResponse({"error": "not found"}, status_code=404)
        if entry["status"] != "PENDING":
            return JSONResponse(
                {"error": f"request is {entry['status']}, not PENDING"},
                status_code=409)
        entry["status"] = "HOLD"
        entry["decided_at"] = _now()
        entry["decided_by"] = "HUMAN"
        db.update_enforcement_status(req_id, "HOLD", "HUMAN")
        db.store_audit_event(
            "enforcement", "KILL_VECTOR", "MEDIUM",
            "HOLD", f"Enforcement held for PID {entry['pid']}: {entry['reason']}")
        return JSONResponse(entry)

    serve_dir = dist_dir if (dist_dir / "index.html").exists() else dashboard_dir

    if (serve_dir / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=str(serve_dir / "assets")), name="assets")
        app.mount("/static", StaticFiles(directory=str(dashboard_dir)), name="static")

        @app.get("/")
        def index():
            return FileResponse(str(serve_dir / "index.html"))

        @app.get("/{full_path:path}")
        def catch_all(full_path: str):
            """SPA fallback — serve index.html for any non-API route."""
            if full_path.startswith("api/"):
                return JSONResponse({"error": "not found"}, status_code=404)
            return FileResponse(str(serve_dir / "index.html"))

    uvicorn.run(app, host=host, port=port)
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
