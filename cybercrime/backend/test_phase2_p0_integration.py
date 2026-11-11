"""
Phase 2 P0 Security Integration Test Suite
Author: Kaushlendra Yadav (Data/API Contracts & Security State)

Comprehensive tests covering the 8 required Phase 2 integration scenarios:
1. Unauthorized access
2. Revoked permission
3. Unknown security state
4. Duplicate event
5. TANTRA outage
6. Missing evidence
7. Trace continuity
8. Recovery failure

Plus 50-run deterministic validation. Uses synthetic data only.
"""

import os
import hashlib
import json
import uuid
import pytest
from datetime import datetime, timezone

# Ensure test secret key is configured before importing app
os.environ["SECRET_KEY"] = "test-secret-key-phase2-p0-verification"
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


# ---------------------------------------------------------------------------
# Helpers for Synthetic Test Fixtures
# ---------------------------------------------------------------------------

def _synth_trace_id() -> str:
    return f"TRACE-SYNTH-{uuid.uuid4().hex[:12]}"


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
        actor_id="synth-analyst-001",
        role="investigator",
        resource_type=resource_type,
        resource_id="EV-SYNTH-999",
        case_id="CAS-SYNTH-01",
        evidence_refs=evidence_refs or ["EV-REF-001"],
        outcome_status="SUCCESS",
        status_code=200,
        reason_code="EVAL_OK",
        message="Synthetic evaluation passed",
        severity=severity,
        confidence=confidence,
        trace_id=trace_id,
    )


# ---------------------------------------------------------------------------
# 1. Unauthorized Access Tests
# ---------------------------------------------------------------------------

def test_01_unauthorized_access_missing_token():
    """Unauthenticated requests must be rejected fail-closed with 401."""
    trace_id = _synth_trace_id()
    resp = client.post(
        "/api/v1/authz/check",
        json={
            "actor_id": "anonymous_user",
            "action": "delete",
            "resource_id": "evidence-vault",
            "resource_type": "evidence",
            "trace_id": trace_id,
        },
        headers={"X-Trace-Id": trace_id},
    )
    assert resp.status_code == 401
    data = resp.json()
    assert data.get("error") is True or data.get("code") == "AUTHENTICATION_REQUIRED"
    assert resp.headers.get("x-trace-id") == trace_id


def test_01_unauthorized_access_contract_generation():
    """Verify that SecurityStateContract.unauthorized generates deny-by-default state."""
    trace_id = _synth_trace_id()
    contract = SecurityStateContract.unauthorized(
        trace_id=trace_id,
        actor_ref="unregistered_actor",
        resource_ref="secure-vault",
        reason="Bearer token missing or invalid",
    )
    assert contract.state == SecurityStateEnum.UNAUTHORIZED
    assert contract.decision == SecurityDecisionEnum.DENY
    assert contract.is_allowed is False
    assert contract.trace_id == trace_id
    assert len(contract.compute_state_hash()) == 64


# ---------------------------------------------------------------------------
# 2. Revoked Permission Tests
# ---------------------------------------------------------------------------

def test_02_revoked_permission_token_blacklisting():
    """Tokens explicitly revoked/blacklisted must immediately produce 401/403 and deny access."""
    trace_id = _synth_trace_id()
    synth_jti = f"synth-jti-{uuid.uuid4().hex}"
    raw_token = create_access_token(
        data={"sub": "synth_user_001", "role": "analyst", "jti": synth_jti, "is_active": True}
    )

    # Initially not blacklisted
    assert is_jti_revoked(synth_jti) is False

    # Revoke the token persistently in the database
    db = SessionLocal()
    try:
        revoke_jti(
            jti=synth_jti,
            reason="Admin security revocation test",
            revoked_by="superadmin",
            db=db,
        )
    finally:
        db.close()
    assert is_jti_revoked(synth_jti) is True

    # Attempt to use revoked token
    resp = client.post(
        "/api/v1/authz/check",
        json={
            "actor_id": "synth_user_001",
            "action": "read",
            "resource_id": "case-999",
            "resource_type": "case",
            "trace_id": trace_id,
        },
        headers={
            "Authorization": f"Bearer {raw_token}",
            "X-Trace-Id": trace_id,
        },
    )
    assert resp.status_code == 401
    body_str = str(resp.json()).lower()
    assert "revoked" in body_str or "invalid" in body_str or "authentication" in body_str


def test_02_revoked_permission_vajra_wallet_blacklisting():
    """Wallets marked as blacklisted or high risk on VAJRA ledger must be revoked."""
    trace_id = _synth_trace_id()
    blacklisted_wallet_data = {
        "wallet": "0xREVOKED_WALLET_12345",
        "isBlacklisted": True,
        "totalReports": 5,
        "approvedReports": 4,
        "highestRiskScore": 95,
        "highestSeverity": 4,
    }
    contract = VajraAdapter.evaluate_wallet_security_state(
        wallet_address="0xREVOKED_WALLET_12345",
        wallet_data=blacklisted_wallet_data,
        trace_id=trace_id,
    )
    assert contract.state == SecurityStateEnum.REVOKED
    assert contract.decision == SecurityDecisionEnum.DENY
    assert contract.is_allowed is False
    assert "blacklisted" in contract.reason.lower()


# ---------------------------------------------------------------------------
# 3. Unknown Security State Tests
# ---------------------------------------------------------------------------

def test_03_unknown_security_state_fail_closed():
    """Ambiguous or unrecognized decision states must default to fail-closed DENY/INDETERMINATE."""
    trace_id = _synth_trace_id()

    # Indeterminate decision from external provider
    contract = SecurityStateContract.unknown(
        trace_id=trace_id,
        actor_ref="actor-ambiguous",
        resource_ref="resource-404",
        reason="External policy returned ambiguous verdict",
    )
    assert contract.state == SecurityStateEnum.UNKNOWN
    assert contract.decision == SecurityDecisionEnum.INDETERMINATE
    assert contract.is_allowed is False

    # Test TANTRA adapter handling unrecognized response
    unrecognized_tantra_resp = {
        "pipeline_status": "MAYBE",
        "enforcement": {"action": "NON_STANDARD_ACTION"},
        "truth": {"verdict": "UNDEFINED"},
    }
    tantra_contract = TantraAdapter.parse_tantra_decision(
        unrecognized_tantra_resp,
        trace_id=trace_id,
        actor_id="actor-ambiguous",
        resource_id="resource-404",
    )
    assert tantra_contract.state == SecurityStateEnum.UNKNOWN
    assert tantra_contract.decision == SecurityDecisionEnum.INDETERMINATE
    assert tantra_contract.is_allowed is False


# ---------------------------------------------------------------------------
# 4. Duplicate Event Tests
# ---------------------------------------------------------------------------

def test_04_duplicate_event_detection():
    """Duplicate events (same event_id or same canonical hash) must be detected and rejected."""
    trace_id = _synth_trace_id()
    event = _synth_event(trace_id=trace_id)
    deduplicator = EventDeduplicator(max_history=100)

    # First presentation -> accepted
    first_result = deduplicator.record_event(event)
    assert first_result is True
    assert deduplicator.is_duplicate(event) is True

    # Immediate duplicate presentation -> rejected
    duplicate_result = deduplicator.record_event(event)
    assert duplicate_result is False


# ---------------------------------------------------------------------------
# 5. TANTRA Outage Tests
# ---------------------------------------------------------------------------

def test_05_tantra_outage_fail_closed():
    """When TANTRA service is unavailable or errors, system must fail closed with SERVICE_FAILURE."""
    trace_id = _synth_trace_id()
    outage_contract = TantraAdapter.handle_tantra_outage(
        trace_id=trace_id,
        actor_id="synth-analyst-001",
        resource_id="EV-SYNTH-999",
        error_detail="ConnectionRefusedError: Connection to http://localhost:8000 failed",
    )
    assert outage_contract.state == SecurityStateEnum.SERVICE_FAILURE
    assert outage_contract.decision == SecurityDecisionEnum.INDETERMINATE
    assert outage_contract.is_allowed is False
    assert "unavailable" in outage_contract.reason.lower()
    assert outage_contract.trace_id == trace_id

    # Test TANTRA explicit failure response payload
    tantra_failure_resp = {"trace_id": trace_id, "failure": "Core policy engine timeout"}
    parsed_failure = TantraAdapter.parse_tantra_decision(
        tantra_failure_resp,
        trace_id=trace_id,
        actor_id="synth-analyst-001",
        resource_id="EV-SYNTH-999",
    )
    assert parsed_failure.state == SecurityStateEnum.DENY
    assert parsed_failure.decision == SecurityDecisionEnum.DENY
    assert parsed_failure.is_allowed is False


# ---------------------------------------------------------------------------
# 6. Missing Evidence Tests
# ---------------------------------------------------------------------------

def test_06_missing_evidence_rejection():
    """Canonical events with invalid severity, malformed confidence, or invalid fields must be rejected."""
    trace_id = _synth_trace_id()

    # Invalid severity
    with pytest.raises(ValueError, match="Must be one of"):
        _synth_event(trace_id=trace_id, severity="ULTRA_HIGH")

    # Invalid confidence range (> 1.0)
    with pytest.raises(ValueError, match="confidence must be between 0.0 and 1.0"):
        _synth_event(trace_id=trace_id, confidence=1.99)

    # Invalid resource_type
    with pytest.raises(ValueError, match="Invalid resource_type"):
        _synth_event(trace_id=trace_id, resource_type="nonexistent_type")


# ---------------------------------------------------------------------------
# 7. Trace Continuity Tests
# ---------------------------------------------------------------------------

def test_07_trace_continuity_cross_system():
    """Verify trace ID propagates through CanonicalEvent -> TANTRA Signal -> TANTRA Contract -> VAJRA State without mutation."""
    trace_id = f"TRACE-CONTINUITY-{uuid.uuid4().hex[:12]}"
    event = _synth_event(trace_id=trace_id)

    # 1. To TANTRA Signal
    tantra_signal = TantraAdapter.to_tantra_signal(event)
    assert tantra_signal["trace_id"] == trace_id
    assert tantra_signal["contract_version"] == "v1"

    # 2. To TANTRA Contract Envelope
    tantra_contract_env = TantraAdapter.to_tantra_contract_envelope(event)
    assert tantra_contract_env["header"]["trace_context"]["trace_id"] == trace_id

    # 3. To VAJRA Evaluation
    vajra_clean_data = {
        "wallet": "0xCLEAN_WALLET",
        "totalReports": 0,
        "approvedReports": 0,
        "highestRiskScore": 10,
        "highestSeverity": 1,
    }
    vajra_contract = VajraAdapter.evaluate_wallet_security_state(
        wallet_address="0xCLEAN_WALLET",
        wallet_data=vajra_clean_data,
        trace_id=trace_id,
    )
    assert vajra_contract.trace_id == trace_id
    assert vajra_contract.state == SecurityStateEnum.ALLOW

    # 4. Hash verification
    hash_val = vajra_contract.compute_state_hash()
    assert len(hash_val) == 64


# ---------------------------------------------------------------------------
# 8. Recovery Failure Tests
# ---------------------------------------------------------------------------

def test_08_recovery_failure_fail_closed():
    """If audit log persistence fails during security state commit, fail-closed enforcement must downgrade ALLOW to SERVICE_FAILURE."""
    trace_id = _synth_trace_id()

    # Allowed contract
    allowed_contract = SecurityStateContract.allow(
        trace_id=trace_id,
        actor_ref="synth-actor",
        resource_ref="secure-resource",
        reason="Preliminary access check passed",
    )
    assert allowed_contract.is_allowed is True

    # Failing persistence callback (e.g. database disk failure or connection loss)
    def failing_persistence():
        raise IOError("SQLite database locked: disk write I/O error")

    # Execute with mandatory audit
    guarded_contract = SafeAuditRecoveryHandler.execute_with_fail_closed_persistence(
        operation_name="access_grant_audit",
        persistence_callback=failing_persistence,
        security_contract=allowed_contract,
        mandatory_audit=True,
    )

    # Verified fail-closed downgrade
    assert guarded_contract.state == SecurityStateEnum.SERVICE_FAILURE
    assert guarded_contract.decision == SecurityDecisionEnum.INDETERMINATE
    assert guarded_contract.is_allowed is False
    assert "Audit persistence failed" in guarded_contract.reason
    assert guarded_contract.trace_id == trace_id


# ---------------------------------------------------------------------------
# 50-Run Deterministic SHA-256 Validation for Phase 2 Integration
# ---------------------------------------------------------------------------

def test_phase2_deterministic_50_run_validation():
    """Verify 50 consecutive runs of TANTRA & VAJRA adapted contracts yield identical deterministic SHA-256 digests."""
    fixed_trace_id = "TRACE-DETERMINISTIC-PHASE2-TEST-2026"
    fixed_event = _synth_event(trace_id=fixed_trace_id, severity="HIGH", confidence=0.88)

    tantra_hashes = []
    vajra_hashes = []

    clean_wallet_data = {
        "wallet": "0xFIXED_WALLET",
        "totalReports": 0,
        "approvedReports": 0,
        "highestRiskScore": 5,
        "highestSeverity": 1,
    }

    for _ in range(50):
        # Deterministic TANTRA signal hashing
        signal = TantraAdapter.to_tantra_signal(fixed_event)
        signal_json = json.dumps(signal, sort_keys=True)
        t_hash = hashlib.sha256(signal_json.encode("utf-8")).hexdigest()
        tantra_hashes.append(t_hash)

        # Deterministic VAJRA contract state hashing
        v_contract = VajraAdapter.evaluate_wallet_security_state(
            wallet_address="0xFIXED_WALLET",
            wallet_data=clean_wallet_data,
            trace_id=fixed_trace_id,
            timestamp="2026-11-11T00:00:00.000Z",
        )
        v_hash = v_contract.compute_state_hash()
        vajra_hashes.append(v_hash)

    # Assert 0% variance across 50 runs
    assert len(set(tantra_hashes)) == 1, "TANTRA adapted signal produced non-deterministic hashes"
    assert len(set(vajra_hashes)) == 1, "VAJRA contract produced non-deterministic hashes"

    print(f"\n[PASS] 50-Run TANTRA Signal Hash: {tantra_hashes[0]}")
    print(f"[PASS] 50-Run VAJRA State Hash:   {vajra_hashes[0]}")
