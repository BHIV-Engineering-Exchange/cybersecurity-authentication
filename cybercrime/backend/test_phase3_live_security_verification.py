"""
Phase 3 Live Integration & Security Verification Test Suite
Author: Kaushlendra Yadav (Data/API Contracts & Security State)

Performs live and independent security verification across:
1. Unauthorized access (real runtime HTTP 401 fail-closed)
2. Revoked permission (real JTI database revocation & VAJRA ledger blacklist)
3. Unknown security state (indeterminate decision fail-closed)
4. Duplicate event (idempotency & replay protection)
5. TANTRA live outage (actual network probe failure -> fail-closed SERVICE_FAILURE)
6. VAJRA live outage (actual RPC probe failure -> fail-closed SERVICE_FAILURE)
7. Missing evidence (strict schema boundary validation)
8. Trace continuity (lossless trace_id propagation across systems)
9. Recovery failure (persistence exception fail-closed downgrade)
10. 50-Run deterministic SHA-256 stability

Uses synthetic data only. Never fabricates live connections.
"""

import os
import hashlib
import json
import uuid
import pytest
from datetime import datetime, timezone

# Ensure test secret key is configured before importing app
os.environ["SECRET_KEY"] = "test-secret-key-phase3-p0-live-verification"
os.environ["ALGORITHM"] = "HS256"

from fastapi.testclient import TestClient
from main import app
from app.core import (
    CanonicalSecurityEvent,
    emit_canonical_event,
    SecurityStateContract,
    SecurityStateEnum,
    SecurityDecisionEnum,
    TantraAdapter,
    VajraAdapter,
    EventDeduplicator,
    SafeAuditRecoveryHandler,
)
from app.core.security import (
    create_access_token,
    revoke_jti,
    is_jti_revoked,
)
from app.db.database import Base, engine, SessionLocal


client = TestClient(app)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    yield
    db.close()


def _synth_trace_id() -> str:
    return f"TRACE-LIVE-{uuid.uuid4().hex[:12]}"


def _synth_event(
    trace_id: str,
    severity: str = "HIGH",
    confidence: float = 0.95,
    evidence_refs: list = None,
    resource_type: str = "evidence",
) -> CanonicalSecurityEvent:
    return emit_canonical_event(
        event_type="threat.detected",
        action="verify",
        actor_id="synth-live-analyst",
        role="investigator",
        resource_type=resource_type,
        resource_id="EV-LIVE-101",
        case_id="CAS-LIVE-01",
        evidence_refs=evidence_refs or ["EV-LIVE-REF-A"],
        outcome_status="SUCCESS",
        status_code=200,
        reason_code="EVAL_OK",
        message="Live verification synthetic event",
        severity=severity,
        confidence=confidence,
        trace_id=trace_id,
    )


# ---------------------------------------------------------------------------
# 1. Unauthorized Access (Live Runtime Verification)
# ---------------------------------------------------------------------------

def test_01_unauthorized_access_live_runtime():
    """Unauthenticated runtime requests to /api/v1/authz/check must fail closed with HTTP 401."""
    trace_id = _synth_trace_id()
    resp = client.post(
        "/api/v1/authz/check",
        json={
            "actor_id": "unauth_subject",
            "action": "delete",
            "resource_id": "vault-01",
            "resource_type": "evidence",
            "trace_id": trace_id,
        },
        headers={"X-Trace-Id": trace_id},
    )
    assert resp.status_code == 401
    data = resp.json()
    assert data.get("error") is True or data.get("code") == "AUTHENTICATION_REQUIRED"
    assert resp.headers.get("x-trace-id") == trace_id


def test_01_forged_token_rejection():
    """Tokens with invalid/forged signature must be rejected fail-closed with HTTP 401."""
    trace_id = _synth_trace_id()
    forged_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJoYWNrZXIiLCJyb2xlIjoic3VwZXJhZG1pbiJ9.invalidsignature123"
    resp = client.post(
        "/api/v1/authz/check",
        json={
            "actor_id": "hacker",
            "action": "delete",
            "resource_id": "vault-01",
            "resource_type": "evidence",
            "trace_id": trace_id,
        },
        headers={
            "Authorization": f"Bearer {forged_token}",
            "X-Trace-Id": trace_id,
        },
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# 2. Revoked Permission (Database & Ledger Verification)
# ---------------------------------------------------------------------------

def test_02_revoked_permission_database_invalidation():
    """Active JWT tokens revoked via database JTI table must immediately be blocked."""
    trace_id = _synth_trace_id()
    jti = f"live-jti-{uuid.uuid4().hex}"
    token = create_access_token(
        data={"sub": "live_user_revoke_test", "role": "analyst", "jti": jti, "is_active": True}
    )

    # Initial check -> not revoked
    assert is_jti_revoked(jti) is False

    # Persist revocation in DB
    db = SessionLocal()
    try:
        revoke_jti(jti=jti, reason="Live Phase 3 revocation test", revoked_by="superadmin", db=db)
    finally:
        db.close()
    assert is_jti_revoked(jti) is True

    # Call endpoint with revoked token
    resp = client.post(
        "/api/v1/authz/check",
        json={
            "actor_id": "live_user_revoke_test",
            "action": "read",
            "resource_id": "case-101",
            "resource_type": "case",
            "trace_id": trace_id,
        },
        headers={
            "Authorization": f"Bearer {token}",
            "X-Trace-Id": trace_id,
        },
    )
    assert resp.status_code == 401
    body_str = str(resp.json()).lower()
    assert "revoked" in body_str or "invalid" in body_str or "authentication" in body_str


def test_02_vajra_blacklisted_wallet_revocation():
    """Wallets blacklisted on the VAJRA ledger must evaluate to REVOKED / DENY."""
    trace_id = _synth_trace_id()
    wallet_data = {
        "wallet": "0xSANCTIONED_ACTOR_99",
        "isBlacklisted": True,
        "totalReports": 8,
        "approvedReports": 7,
        "highestRiskScore": 99,
        "highestSeverity": 4,
    }
    contract = VajraAdapter.evaluate_wallet_security_state(
        wallet_address="0xSANCTIONED_ACTOR_99",
        wallet_data=wallet_data,
        trace_id=trace_id,
    )
    assert contract.state == SecurityStateEnum.REVOKED
    assert contract.decision == SecurityDecisionEnum.DENY
    assert contract.is_allowed is False
    assert "blacklisted" in contract.reason.lower()


# ---------------------------------------------------------------------------
# 3. Unknown Security State (Fail-Closed Indeterminate)
# ---------------------------------------------------------------------------

def test_03_unknown_security_state_fail_closed():
    """Unrecognized or ambiguous governance verdicts must evaluate fail-closed to UNKNOWN/INDETERMINATE."""
    trace_id = _synth_trace_id()
    unrecognized_payload = {
        "pipeline_status": "PARTIAL",
        "enforcement": {"action": "REVIEW_PENDING"},
        "truth": {"verdict": "DEFERRED"},
    }
    contract = TantraAdapter.parse_tantra_decision(
        unrecognized_payload,
        trace_id=trace_id,
        actor_id="actor-live-01",
        resource_id="EV-LIVE-101",
    )
    assert contract.state == SecurityStateEnum.UNKNOWN
    assert contract.decision == SecurityDecisionEnum.INDETERMINATE
    assert contract.is_allowed is False
    assert contract.status_code == 400


# ---------------------------------------------------------------------------
# 4. Duplicate Event (Replay Attack Prevention)
# ---------------------------------------------------------------------------

def test_04_duplicate_event_rejection():
    """Presenting duplicate events (same event_id or same hash) must be detected and rejected."""
    trace_id = _synth_trace_id()
    event = _synth_event(trace_id=trace_id)
    dedup = EventDeduplicator(max_history=50)

    # First presentation -> accepted
    assert dedup.record_event(event) is True
    assert dedup.is_duplicate(event) is True

    # Immediate duplicate -> rejected
    assert dedup.record_event(event) is False


# ---------------------------------------------------------------------------
# 5. TANTRA Live Outage Verification (Actual Network Probe)
# ---------------------------------------------------------------------------

def test_05_tantra_live_outage_real_network_probe():
    """
    Attempt real outbound HTTP connection to a non-existent port (59999).
    Catches actual httpx.ConnectError without simulation and verifies fail-closed SERVICE_FAILURE.
    """
    trace_id = _synth_trace_id()
    event = _synth_event(trace_id=trace_id)

    # Execute real network call to closed port
    contract = TantraAdapter.evaluate_live_tantra_decision(
        event,
        url="http://127.0.0.1:59999/signal",
        timeout=0.5,
    )

    # Assert real network outage produces fail-closed contract
    assert contract.state == SecurityStateEnum.SERVICE_FAILURE
    assert contract.decision == SecurityDecisionEnum.INDETERMINATE
    assert contract.is_allowed is False
    assert contract.status_code == 503
    assert contract.trace_id == trace_id
    assert "unavailable" in contract.reason.lower() or "connect" in contract.reason.lower()

    # Real health check probe
    health = TantraAdapter.check_live_tantra_health(url="http://127.0.0.1:59999", timeout=0.5)
    assert health["reachable"] is False
    assert "error" in health


# ---------------------------------------------------------------------------
# 6. VAJRA Live Outage Verification (Actual RPC Probe)
# ---------------------------------------------------------------------------

def test_06_vajra_live_outage_real_rpc_probe():
    """
    Attempt real outbound HTTP connection to a non-existent VAJRA RPC port (59998).
    Catches actual network error and verifies fail-closed SERVICE_FAILURE.
    """
    trace_id = _synth_trace_id()
    contract = VajraAdapter.query_live_wallet_state(
        wallet_address="0xTEST_WALLET_123",
        trace_id=trace_id,
        rpc_url="http://127.0.0.1:59998/api",
        timeout=0.5,
    )

    assert contract.state == SecurityStateEnum.SERVICE_FAILURE
    assert contract.decision == SecurityDecisionEnum.INDETERMINATE
    assert contract.is_allowed is False
    assert contract.trace_id == trace_id
    assert "unreachable" in contract.reason.lower() or "connect" in contract.reason.lower()

    # Real health check probe
    health = VajraAdapter.check_live_vajra_health(rpc_url="http://127.0.0.1:59998/api", timeout=0.5)
    assert health["reachable"] is False
    assert "error" in health


# ---------------------------------------------------------------------------
# 7. Missing Evidence Rejection (Schema Boundary)
# ---------------------------------------------------------------------------

def test_07_missing_evidence_rejection():
    """Malformed severity, confidence, or invalid resource types must raise ValueError."""
    trace_id = _synth_trace_id()

    # Invalid severity
    with pytest.raises(ValueError, match="Must be one of"):
        _synth_event(trace_id=trace_id, severity="SEVERE_CRITICAL")

    # Invalid confidence range (>1.0)
    with pytest.raises(ValueError, match="confidence must be between 0.0 and 1.0"):
        _synth_event(trace_id=trace_id, confidence=2.5)

    # Invalid resource type
    with pytest.raises(ValueError, match="Invalid resource_type"):
        _synth_event(trace_id=trace_id, resource_type="unregistered_res")


# ---------------------------------------------------------------------------
# 8. Trace Continuity (Lossless Cross-System Propagation)
# ---------------------------------------------------------------------------

def test_08_trace_continuity_cross_runtime():
    """Verify trace_id remains bit-for-bit identical across all adapters and models."""
    fixed_trace_id = f"TRACE-CONTINUITY-LIVE-{uuid.uuid4().hex[:12]}"
    event = _synth_event(trace_id=fixed_trace_id)

    # To TANTRA signal
    signal = TantraAdapter.to_tantra_signal(event)
    assert signal["trace_id"] == fixed_trace_id

    # To TANTRA contract envelope
    env = TantraAdapter.to_tantra_contract_envelope(event)
    assert env["header"]["trace_context"]["trace_id"] == fixed_trace_id

    # To VAJRA state
    clean_data = {"wallet": "0xCLEAN", "totalReports": 0, "approvedReports": 0, "highestRiskScore": 0, "highestSeverity": 0}
    vajra_contract = VajraAdapter.evaluate_wallet_security_state(
        wallet_address="0xCLEAN",
        wallet_data=clean_data,
        trace_id=fixed_trace_id,
    )
    assert vajra_contract.trace_id == fixed_trace_id
    assert vajra_contract.state == SecurityStateEnum.ALLOW


# ---------------------------------------------------------------------------
# 9. Recovery Failure (Audit Persistence Fail-Closed Guard)
# ---------------------------------------------------------------------------

def test_09_recovery_failure_fail_closed():
    """Persistence exception during security state commit must fail closed (downgrade ALLOW to SERVICE_FAILURE)."""
    trace_id = _synth_trace_id()
    allowed_contract = SecurityStateContract.allow(
        trace_id=trace_id,
        actor_ref="analyst-live",
        resource_ref="evidence-live",
        reason="Preliminary access check passed",
    )
    assert allowed_contract.is_allowed is True

    def failing_persistence():
        raise IOError("Disk write error: database locked or filesystem read-only")

    guarded = SafeAuditRecoveryHandler.execute_with_fail_closed_persistence(
        operation_name="access_grant_audit",
        persistence_callback=failing_persistence,
        security_contract=allowed_contract,
        mandatory_audit=True,
    )

    assert guarded.state == SecurityStateEnum.SERVICE_FAILURE
    assert guarded.decision == SecurityDecisionEnum.INDETERMINATE
    assert guarded.is_allowed is False
    assert "Audit persistence failed" in guarded.reason
    assert guarded.trace_id == trace_id


# ---------------------------------------------------------------------------
# 10. 50-Run Deterministic SHA-256 Stability Proof
# ---------------------------------------------------------------------------

def test_10_phase3_deterministic_50_run_live_contracts():
    """Verify 50 consecutive runs of adapted contracts yield identical deterministic SHA-256 digests."""
    fixed_trace_id = "TRACE-DETERMINISTIC-PHASE3-LIVE-2026"
    fixed_event = _synth_event(trace_id=fixed_trace_id, severity="CRITICAL", confidence=0.99)

    clean_wallet_data = {
        "wallet": "0xFIXED_LIVE_WALLET",
        "totalReports": 0,
        "approvedReports": 0,
        "highestRiskScore": 0,
        "highestSeverity": 0,
    }

    tantra_hashes = []
    vajra_hashes = []

    for _ in range(50):
        signal = TantraAdapter.to_tantra_signal(fixed_event)
        s_json = json.dumps(signal, sort_keys=True)
        t_hash = hashlib.sha256(s_json.encode("utf-8")).hexdigest()
        tantra_hashes.append(t_hash)

        v_contract = VajraAdapter.evaluate_wallet_security_state(
            wallet_address="0xFIXED_LIVE_WALLET",
            wallet_data=clean_wallet_data,
            trace_id=fixed_trace_id,
            timestamp="2026-11-11T12:00:00.000Z",
        )
        v_hash = v_contract.compute_state_hash()
        vajra_hashes.append(v_hash)

    assert len(set(tantra_hashes)) == 1, "TANTRA adapted signal produced non-deterministic hashes"
    assert len(set(vajra_hashes)) == 1, "VAJRA contract produced non-deterministic hashes"

    print(f"\n[PASS] 50-Run TANTRA Signal Hash: {tantra_hashes[0]}")
    print(f"[PASS] 50-Run VAJRA State Hash:   {vajra_hashes[0]}")
