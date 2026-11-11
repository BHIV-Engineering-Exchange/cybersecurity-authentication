"""
Phase 1 P0 Automated Contract & Schema Validation Test Suite
Owner: Kaushlendra — Data/API Contracts & Security State
Project: BHIV/BHQ Cybersecurity P0

Validates all 10 Phase 1 P0 contract requirements:
1. Valid canonical event payloads (with severity, confidence, evidence_refs)
2. Missing mandatory fields rejection
3. Invalid data types rejection
4. Invalid severity values rejection
5. Valid authorization decisions
6. Invalid authorization decisions
7. Revoked permission state representation
8. Missing trace ID rejection
9. Failure and unknown states representation
10. Existing API compatibility
11. 50 consecutive deterministic SHA-256 state hash runs
"""

import os
import uuid
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

# Ensure test secret key is configured before importing app
os.environ["SECRET_KEY"] = "test-secret-key-phase1-p0-verification"
os.environ["ALGORITHM"] = "HS256"

from main import app
from app.core.canonical_event import (
    CanonicalSecurityEvent,
    emit_canonical_event,
    ALLOWED_SEVERITIES,
    ALLOWED_ACTIONS,
    UUID4_REGEX,
    EVENT_TYPE_REGEX,
    ISO8601_REGEX,
)
from app.core.security_state import (
    SecurityStateContract,
    SecurityStateEnum,
    SecurityDecisionEnum,
)
from app.core.security import create_access_token

client = TestClient(app)


# -----------------------------------------------------------------------------
# 1. Valid Event Payloads
# -----------------------------------------------------------------------------
def test_valid_event_payload():
    """Verify creation of fully compliant Canonical Security Event with all Phase 1 P0 extensions."""
    test_trace = f"trace-p0-{uuid.uuid4().hex[:12]}"
    evt = emit_canonical_event(
        event_type="threat.detected",
        action="verify",
        actor_id="cc_usr_8882",
        role="investigator",
        resource_type="evidence",
        resource_id="EV-SEC-2026",
        case_id="CAS-SEC-01",
        evidence_refs=["EV-SUB-01", "EV-SUB-02"],
        outcome_status="SUCCESS",
        status_code=200,
        reason_code="OPERATION_COMPLETED",
        message="Threat verification completed successfully.",
        severity="HIGH",
        confidence=0.96,
        trace_id=test_trace,
        metadata={"threat_vector": "defi_drain", "risk_index": 0.88},
    )

    assert evt.schema_version == "1.0.0"
    assert UUID4_REGEX.match(evt.event_id)
    assert evt.event_type == "threat.detected"
    assert evt.severity == "HIGH"
    assert evt.confidence == 0.96
    assert evt.resource.evidence_refs == ["EV-SUB-01", "EV-SUB-02"]
    assert evt.trace_id == test_trace
    assert ISO8601_REGEX.match(evt.timestamp)


# -----------------------------------------------------------------------------
# 2. Missing Mandatory Fields
# -----------------------------------------------------------------------------
def test_missing_mandatory_fields():
    """Verify that omitting mandatory fields (event_type, trace_id, action, actor, resource) triggers ValidationError."""
    # Missing event_type
    with pytest.raises(ValidationError):
        CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=str(uuid.uuid4()),
            # event_type omitted
            trace_id="trace-123",
            actor={"actor_id": "cc_usr_1", "role": "investigator"},
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
        )

    # Missing trace_id
    with pytest.raises(ValidationError):
        CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=str(uuid.uuid4()),
            event_type="authz.check",
            # trace_id omitted
            actor={"actor_id": "cc_usr_1", "role": "investigator"},
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
        )

    # Missing actor
    with pytest.raises(ValidationError):
        CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=str(uuid.uuid4()),
            event_type="authz.check",
            trace_id="trace-123",
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
        )


# -----------------------------------------------------------------------------
# 3. Invalid Data Types
# -----------------------------------------------------------------------------
def test_invalid_data_types():
    """Verify rejection of invalid data types: non-UUID event_id, non-float confidence."""
    # Malformed non-UUID event_id
    with pytest.raises(ValidationError):
        CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id="NOT-A-UUID",
            event_type="authz.check",
            trace_id="trace-123",
            actor={"actor_id": "cc_usr_1", "role": "investigator"},
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
        )

    # Invalid non-numeric confidence
    with pytest.raises(ValidationError):
        CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=str(uuid.uuid4()),
            event_type="threat.detected",
            trace_id="trace-123",
            actor={"actor_id": "cc_usr_1", "role": "investigator"},
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
            confidence="NOT_A_FLOAT",  # type: ignore
        )

    # Confidence out of bounds (> 1.0)
    with pytest.raises(ValidationError):
        CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=str(uuid.uuid4()),
            event_type="threat.detected",
            trace_id="trace-123",
            actor={"actor_id": "cc_usr_1", "role": "investigator"},
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
            confidence=1.5,
        )


# -----------------------------------------------------------------------------
# 4. Invalid Severity Values
# -----------------------------------------------------------------------------
def test_invalid_severity_values():
    """Verify that unpermitted severity strings are rejected."""
    # Invalid severity string
    with pytest.raises(ValidationError):
        CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=str(uuid.uuid4()),
            event_type="threat.detected",
            trace_id="trace-123",
            actor={"actor_id": "cc_usr_1", "role": "investigator"},
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
            severity="EXTREME_DANGER",
        )

    # All permitted severities accepted (normalized to uppercase)
    for sev in ALLOWED_SEVERITIES:
        evt = CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=str(uuid.uuid4()),
            event_type="threat.detected",
            trace_id="trace-123",
            actor={"actor_id": "cc_usr_1", "role": "investigator"},
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
            severity=sev.lower(),
        )
        assert evt.severity == sev


# -----------------------------------------------------------------------------
# 5. Valid Authorization Decisions
# -----------------------------------------------------------------------------
def test_valid_authorization_decisions():
    """Verify standard representation of ALLOW decisions in SecurityStateContract."""
    trace = "trace-authz-allow-01"
    contract = SecurityStateContract.allow(
        trace_id=trace,
        actor_ref="cc_usr_8882",
        resource_ref="evidence:EV-TEST-100",
        reason_code="ACCESS_GRANTED",
        reason="Investigator has read access on assigned evidence.",
        policy_ref="rbac_permissions_v1",
    )

    assert contract.contract_version == "1.0.0"
    assert contract.state == SecurityStateEnum.ALLOW
    assert contract.decision == SecurityDecisionEnum.ALLOW
    assert contract.status_code == 200
    assert contract.actor_ref == "cc_usr_8882"
    assert contract.trace_id == trace


# -----------------------------------------------------------------------------
# 6. Invalid Authorization Decisions
# -----------------------------------------------------------------------------
def test_invalid_authorization_decisions():
    """Verify that invalid contract versions or invalid state enums are rejected."""
    # Invalid contract version
    with pytest.raises(ValidationError):
        SecurityStateContract(
            contract_version="2.0.0",
            state=SecurityStateEnum.ALLOW,
            decision=SecurityDecisionEnum.ALLOW,
            reason_code="ACCESS_GRANTED",
            reason="Access allowed.",
            trace_id="trace-123",
        )

    # Invalid state enum
    with pytest.raises(ValidationError):
        SecurityStateContract(
            contract_version="1.0.0",
            state="PERMITTED",  # type: ignore
            decision=SecurityDecisionEnum.ALLOW,
            reason_code="ACCESS_GRANTED",
            reason="Access allowed.",
            trace_id="trace-123",
        )


# -----------------------------------------------------------------------------
# 7. Revoked Permission State Representation
# -----------------------------------------------------------------------------
def test_revoked_permission_state_representation():
    """Verify standard representation of revoked permissions and deactivated sessions."""
    trace = "trace-revoke-999"
    contract = SecurityStateContract.revoked(
        trace_id=trace,
        actor_ref="cc_usr_9996",
        resource_ref="case:CAS-999",
        reason_code="ACCOUNT_DEACTIVATED",
        reason="Investigator account has been suspended by superadmin.",
        details={"revoked_by": "cc_usr_8881", "tier": "tier_2_deactivation"},
    )

    assert contract.state == SecurityStateEnum.REVOKED
    assert contract.decision == SecurityDecisionEnum.DENY
    assert contract.status_code == 403
    assert contract.reason_code == "ACCOUNT_DEACTIVATED"
    assert contract.details["tier"] == "tier_2_deactivation"


# -----------------------------------------------------------------------------
# 8. Missing Trace IDs
# -----------------------------------------------------------------------------
def test_missing_trace_ids():
    """Verify that empty, whitespace, or missing trace IDs trigger validation error."""
    # Empty string trace_id in SecurityStateContract
    with pytest.raises(ValidationError):
        SecurityStateContract.allow(trace_id="")

    # Whitespace-only trace_id in SecurityStateContract
    with pytest.raises(ValidationError):
        SecurityStateContract.allow(trace_id="   ")

    # Empty string trace_id in CanonicalSecurityEvent
    with pytest.raises(ValidationError):
        CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=str(uuid.uuid4()),
            event_type="authz.check",
            trace_id="   ",
            actor={"actor_id": "cc_usr_1", "role": "investigator"},
            action="read",
            resource={"resource_type": "evidence", "resource_id": "EV-1"},
            outcome={"status": "SUCCESS", "reason_code": "OK", "message": "ok"},
        )


# -----------------------------------------------------------------------------
# 9. Failure and Unknown States
# -----------------------------------------------------------------------------
def test_failure_and_unknown_states():
    """Verify proper handling and fail-closed status codes for service failures and unknown states."""
    trace = "trace-fail-100"

    # Authorization service failure (e.g. database down, policy unavailable)
    c_fail = SecurityStateContract.service_failure(
        trace_id=trace,
        reason_code="POLICY_UNAVAILABLE",
        reason="RBAC policy matrix unreachable.",
        status_code=503,
    )
    assert c_fail.state == SecurityStateEnum.SERVICE_FAILURE
    assert c_fail.decision == SecurityDecisionEnum.INDETERMINATE
    assert c_fail.status_code == 503

    # Ambiguous or unknown security state (fails closed with 400)
    c_unk = SecurityStateContract.unknown(
        trace_id=trace,
        reason_code="UNKNOWN_SECURITY_STATE",
        reason="Unrecognized subject context.",
    )
    assert c_unk.state == SecurityStateEnum.UNKNOWN
    assert c_unk.decision == SecurityDecisionEnum.INDETERMINATE
    assert c_unk.status_code == 400


# -----------------------------------------------------------------------------
# 10. Existing API Compatibility
# -----------------------------------------------------------------------------
def test_existing_api_compatibility():
    """Verify that POST /api/v1/authz/check remains fully functional with security_state contract."""
    # Generate investigator token
    token = create_access_token(
        data={"sub": "inv_phase4@bhiv.internal", "user_id": 8882, "role": "investigator"}
    )
    trace = f"trace-compat-{uuid.uuid4().hex[:12]}"
    payload = {
        "contract_version": "1.0.0",
        "subject": {
            "actor_id": "cc_usr_8882",
            "role": "investigator",
            "is_active": True,
        },
        "action": "read",
        "resource": {
            "type": "evidence",
            "id": "EV-COMPAT-01",
        },
    }

    r = client.post(
        "/api/v1/authz/check",
        json=payload,
        headers={"Authorization": f"Bearer {token}", "X-Trace-Id": trace},
    )

    assert r.status_code == 200
    data = r.json()
    assert data["contract_version"] == "1.0.0"
    assert data["decision"] == "ALLOW"
    assert data["security_state"] == "ALLOW"
    assert data["trace_id"] == trace


# -----------------------------------------------------------------------------
# 11. Deterministic 50-Run SHA-256 State Hashing
# -----------------------------------------------------------------------------
def test_deterministic_50_run_state_hashing():
    """
    Executes 50 consecutive runs of Canonical Event and Security State contract hashing.
    Asserts that given identical inputs, all 50 state hashes are 100% bitwise identical.
    """
    hashes_event = []
    hashes_contract = []

    fixed_timestamp = "2026-11-11T12:00:00.000Z"
    fixed_event_id = "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d"
    fixed_trace = "trace-deterministic-fixed-50"

    for i in range(50):
        # 1. Deterministic Event
        evt = CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=fixed_event_id,
            event_type="threat.detected",
            timestamp=fixed_timestamp,
            source_system="cybercrime",
            trace_id=fixed_trace,
            actor={"actor_id": "cc_usr_8882", "role": "investigator"},
            action="verify",
            resource={"resource_type": "evidence", "resource_id": "EV-DET-50"},
            outcome={"status": "SUCCESS", "reason_code": "OPERATION_COMPLETED", "message": "Verified."},
            severity="HIGH",
            confidence=0.95,
        )
        h_evt = evt.compute_canonical_hash()
        hashes_event.append(h_evt)

        # 2. Deterministic Security State Contract
        contract = SecurityStateContract(
            contract_version="1.0.0",
            state=SecurityStateEnum.ALLOW,
            decision=SecurityDecisionEnum.ALLOW,
            reason_code="ACCESS_GRANTED",
            reason="Access permitted under active policy.",
            actor_ref="cc_usr_8882",
            resource_ref="evidence:EV-DET-50",
            trace_id=fixed_trace,
            timestamp=fixed_timestamp,
            policy_ref="rbac_permissions_v1",
            status_code=200,
        )
        h_con = contract.compute_state_hash()
        hashes_contract.append(h_con)

    # Verify that all 50 runs produce identical hashes
    assert len(set(hashes_event)) == 1, f"Event hashes diverged across 50 runs: {set(hashes_event)}"
    assert len(set(hashes_contract)) == 1, f"Contract hashes diverged across 50 runs: {set(hashes_contract)}"

    print(f"\n[PASS] 50 Deterministic Event Hash: {hashes_event[0]}")
    print(f"[PASS] 50 Deterministic State Contract Hash: {hashes_contract[0]}")
