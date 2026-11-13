"""
Phase 4 P0 Protected Security Workflow Test Suite
Author: Kaushlendra Yadav (Data/API Contracts & Security State)

Verifies the 9 sovereign protected workflow capabilities and all 8 required negative scenarios:
1. Normal authorized operation (All 9 capabilities end-to-end)
2. Unauthorized access attempt (HTTP 401 / unauthenticated caller fail-closed)
3. Revoked permission (Persistent JTI revocation and VAJRA ledger blacklist fail-closed)
4. Unknown security state (Indeterminate decision fail-closed)
5. Duplicate event delivery (Replay attack prevention via EventDeduplicator)
6. TANTRA service outage (Real network probe failure on port 8001 fail-closed)
7. VAJRA service outage (Real network probe failure on port 8080 fail-closed)
8. Evidence persistence failure (Mandatory audit persistence fault fail-closed)
9. Fail-safe recovery failure (Recovery handler exception fail-closed)
10. Trace & evidence linkage continuity (8 required linkage fields verified)
11. 50-Run deterministic SHA-256 state hashing (0.00% variance)
12. FastAPI HTTP endpoint integration (/api/v1/workflow/enforce)

Uses synthetic data only. Never fabricates live connections.
"""

import os
import uuid
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient

os.environ["SECRET_KEY"] = "test-secret-key-phase4-p0-protected-workflow"
os.environ["ALGORITHM"] = "HS256"

from main import app
from app.core.canonical_event import CanonicalSecurityEvent
from app.core.cross_system_bridge import EventDeduplicator
from app.core.protected_workflow import (
    ProtectedSecurityWorkflow,
    ProtectedWorkflowResult,
    default_protected_workflow,
)
from app.core.security import revoke_jti, create_access_token, get_password_hash
from app.core.security_state import SecurityStateEnum
from app.db.database import Base, engine, SessionLocal
from app.db.models import User


client = TestClient(app)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    # Ensure test investigator exists for API route authorization
    inv = db.query(User).filter(User.id == 8892).first()
    if not inv:
        inv = User(
            id=8892,
            email="inv_p4_workflow@bhiv.internal",
            hashed_password=get_password_hash("InvestigatorP4!"),
            full_name="Phase4 Workflow Investigator",
            role="investigator",
            is_active=True,
        )
        db.add(inv)
        db.commit()
    yield
    db.close()


def _synth_trace_id() -> str:
    return f"TRACE-P4-{uuid.uuid4().hex[:12]}"


def _synth_event(
    trace_id: str,
    action: str = "upload",
    resource_type: str = "evidence",
    resource_id: str = "ev-001",
    actor_id: str = "cc_usr_101",
    role: str = "investigator",
    authenticated: bool = True,
    confidence: float = 0.95,
    severity: str = "HIGH",
    case_id: str = "CASE-2026-001",
    evidence_refs: list = None,
    metadata: dict = None,
) -> CanonicalSecurityEvent:
    refs = evidence_refs if evidence_refs is not None else ["sha256-hash-001", "sha256-hash-002"]
    return CanonicalSecurityEvent(
        schema_version="1.0.0",
        event_id=str(uuid.uuid4()),
        event_type="evidence.upload",
        timestamp=datetime.now(timezone.utc).isoformat(),
        source_system="cybercrime",
        trace_id=trace_id,
        actor={
            "actor_id": actor_id,
            "actor_type": "user",
            "role": role,
            "authenticated": authenticated,
        },
        action=action,
        resource={
            "resource_type": resource_type,
            "resource_id": resource_id,
            "case_id": case_id,
            "evidence_refs": refs,
        },
        outcome={
            "status": "SUCCESS",
            "status_code": 200,
            "reason_code": "PROPOSED",
            "message": "Proposed evidence upload action",
        },
        severity=severity,
        confidence=confidence,
        metadata=metadata or {},
    )


class TestPhase4ProtectedWorkflow:
    """End-to-End Protected Security Workflow Verification Suite."""

    def test_01_normal_authorized_operation(self):
        """Scenario 1: Full 9 capabilities pass under normal authorized operation."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id, action="upload", resource_type="evidence")
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        result = workflow.execute_workflow(event)

        assert isinstance(result, ProtectedWorkflowResult)
        assert result.contract_version == "1.0.0"
        assert result.enforcement_result == "PERMITTED"
        assert result.final_security_state == "ALLOW"
        assert result.reason_code == "WORKFLOW_PERMITTED"
        assert result.trace_id == trace_id
        assert result.event_id == event.event_id
        assert result.incident_ref == "CASE-2026-001"
        assert "sha256-hash-001" in result.evidence_refs
        assert result.state_hash is not None
        assert len(result.state_hash) == 64
        # Verify lineage contains all 9 capability steps
        assert "step1:accept_event" in result.execution_lineage
        assert "step2:validate_canonical_schema" in result.execution_lineage
        assert "step3:preserve_trace_id" in result.execution_lineage
        assert "step4:process_security_assessment" in result.execution_lineage
        assert "step5:request_tantra_decision" in result.execution_lineage
        assert "step6:verify_vajra_trust_state" in result.execution_lineage
        assert "step7:enforce_decision" in result.execution_lineage
        assert "step8:persist_audit_evidence" in result.execution_lineage
        assert "step9:return_final_security_result" in result.execution_lineage

    def test_02_unauthorized_access_attempt(self):
        """Scenario 2: Unauthenticated identity fails closed with UNAUTHORIZED."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id, authenticated=False)
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        result = workflow.execute_workflow(event)

        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "UNAUTHORIZED"
        assert result.reason_code == "UNAUTHORIZED_ACCESS_DENIED"
        assert result.trace_id == trace_id
        assert "step4:process_security_assessment" in result.execution_lineage
        assert "step7:enforce_decision" in result.execution_lineage

    def test_03_revoked_permission_jti(self):
        """Scenario 3A: Revoked JWT token (JTI) in database fails closed with REVOKED."""
        trace_id = _synth_trace_id()
        test_jti = f"revoked-jti-{uuid.uuid4().hex[:10]}"
        revoke_jti(jti=test_jti, reason="Compromised credentials audit", revoked_by="sec-admin")

        event = _synth_event(trace_id, metadata={"jti": test_jti})
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        result = workflow.execute_workflow(event)

        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "REVOKED"
        assert result.reason_code == "JTI_REVOKED"
        assert result.trace_id == trace_id

    def test_04_revoked_permission_vajra_blacklist(self):
        """Scenario 3B: Blacklisted wallet in VAJRA ledger fails closed with REVOKED."""
        trace_id = _synth_trace_id()
        event = _synth_event(
            trace_id,
            action="update",
            resource_type="wallet",
            resource_id="0xdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
            metadata={"target_address": "0xdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef"},
        )
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        vajra_blacklist_data = {
            "approvedReports": 12,
            "highestRiskScore": 99,
            "highestSeverity": 5,
            "isBlacklisted": True,
        }
        result = workflow.execute_workflow(event, vajra_mock_data=vajra_blacklist_data)

        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "REVOKED"
        assert "VAJRA" in result.reason_code or "REVOKED" in result.reason_code
        assert result.trace_id == trace_id

    def test_05_unknown_security_state(self):
        """Scenario 4: Ambiguous or indeterminate security state fails closed."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id, metadata={"simulate_unknown_state": True})
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        result = workflow.execute_workflow(event)

        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "UNKNOWN"
        assert result.reason_code == "UNKNOWN_SECURITY_STATE"
        assert result.trace_id == trace_id

    def test_06_duplicate_event_delivery(self):
        """Scenario 5: Replay of identical event is blocked by EventDeduplicator."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id)
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        # First execution -> PERMITTED
        res1 = workflow.execute_workflow(event)
        assert res1.enforcement_result == "PERMITTED"

        # Replay attempt -> BLOCKED
        res2 = workflow.execute_workflow(event)
        assert res2.enforcement_result == "BLOCKED"
        assert res2.reason_code == "DUPLICATE_EVENT_REJECTED"
        assert "step1:duplicate_detected" in res2.execution_lineage

    def test_07_tantra_live_outage(self):
        """Scenario 6: Real network call against closed TANTRA port (8001) fails closed."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id)
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        # live_network=True executes real HTTP call against port 8001
        result = workflow.execute_workflow(event, live_network=True)

        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "SERVICE_FAILURE"
        assert "TANTRA" in result.reason_code or "OUTAGE" in result.reason_code or "SERVICE_FAILURE" in result.reason_code
        assert result.trace_id == trace_id

    def test_08_vajra_live_outage(self):
        """Scenario 7: Real network call against closed VAJRA port (8080) fails closed."""
        trace_id = _synth_trace_id()
        event = _synth_event(
            trace_id,
            action="update",
            resource_type="wallet",
            resource_id="0x1234567890123456789012345678901234567890",
        )
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        # live_network=True executes real HTTP call against port 8080
        result = workflow.execute_workflow(event, live_network=True)

        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "SERVICE_FAILURE"
        assert "OUTAGE" in result.reason_code or "SERVICE_FAILURE" in result.reason_code

    def test_09_evidence_persistence_failure(self):
        """Scenario 8: Mandatory audit persistence error downgrades PERMITTED to SERVICE_FAILURE."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id)
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        result = workflow.execute_workflow(event, fail_persistence=True)

        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "SERVICE_FAILURE"
        assert result.reason_code == "AUDIT_PERSISTENCE_FAILED"
        assert result.trace_id == trace_id

    def test_10_fail_safe_recovery_failure(self):
        """Scenario 9: Exception inside recovery handler results in fail-closed BLOCKED state."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id)
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        result = workflow.execute_workflow(event, fail_recovery=True)

        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "SERVICE_FAILURE"
        assert result.reason_code == "FAIL_SAFE_RECOVERY_FAILURE"
        assert "step8:recovery_failure_fail_closed" in result.execution_lineage

    def test_11_trace_and_evidence_continuity(self):
        """Verifies full linkage across all 8 required audit keys without truncation or loss."""
        trace_id = _synth_trace_id()
        test_case_id = "CASE-GOV-2026-XYZ"
        test_evidence_refs = ["doc-hash-111", "doc-hash-222", "doc-hash-333"]
        event = _synth_event(
            trace_id,
            case_id=test_case_id,
            evidence_refs=test_evidence_refs,
        )
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        result = workflow.execute_workflow(event)

        # 1. event_id
        assert result.event_id == event.event_id
        # 2. incident_ref
        assert result.incident_ref == test_case_id
        # 3. trace_id
        assert result.trace_id == trace_id
        # 4. tantra_decision_ref
        assert result.tantra_decision_ref.startswith("tantra-pipe-") or result.tantra_decision_ref.startswith("TANTRA-")
        # 5. vajra_response_ref
        assert result.vajra_response_ref in ("VAJRA-NOT-APPLICABLE", f"VAJRA-ALLOW-{trace_id[:8]}")
        # 6. enforcement_result
        assert result.enforcement_result == "PERMITTED"
        # 7. evidence_refs
        assert result.evidence_refs == test_evidence_refs
        # 8. final_security_state
        assert result.final_security_state == "ALLOW"

    def test_12_deterministic_sha256_stability_50_runs(self):
        """Verifies 0.00% hash variance across 50 runs with identical inputs."""
        fixed_trace = "TRACE-DETERMINISM-FIXED-001"
        fixed_ts = "2026-11-11T16:00:00.000000Z"
        fixed_event_id = "11111111-2222-4333-8444-555555555555"

        event = CanonicalSecurityEvent(
            schema_version="1.0.0",
            event_id=fixed_event_id,
            event_type="evidence.verify",
            timestamp=fixed_ts,
            source_system="cybercrime",
            trace_id=fixed_trace,
            actor={
                "actor_id": "cc_usr_auditor",
                "actor_type": "user",
                "role": "investigator",
                "authenticated": True,
            },
            action="verify",
            resource={
                "resource_type": "evidence",
                "resource_id": "ev-fixed-999",
                "case_id": "CASE-DETERMINISM-01",
                "evidence_refs": ["hash-fixed-1"],
            },
            outcome={
                "status": "SUCCESS",
                "status_code": 200,
                "reason_code": "PROPOSED",
                "message": "Proposed evidence verification",
            },
            severity="HIGH",
            confidence=0.98,
        )

        hashes = set()
        for _ in range(50):
            # Use fresh deduplicator per run so event is evaluated cleanly
            wf = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())
            res = wf.execute_workflow(event, timestamp=fixed_ts)
            hashes.add(res.state_hash)

        # Strict assertion: Exactly 1 unique hash across 50 runs (0.00% variance)
        assert len(hashes) == 1, f"Expected 1 unique hash, got {len(hashes)}: {hashes}"
        actual_hash = list(hashes)[0]
        # Verify actual state is included and NOT an empty-string SHA-256 placeholder
        assert actual_hash == "eff45101963a9c100420212413ab3c7d4ad8f700550e852645bf9867da5459f6"
        assert actual_hash != "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

    def test_13_api_endpoint_workflow_enforce(self):
        """Verifies POST /api/v1/workflow/enforce API endpoint behavior."""
        trace_id = _synth_trace_id()
        token = create_access_token(data={"user_id": 8892, "role": "investigator", "sub": "inv_p4_workflow@bhiv.internal"})
        payload = {
            "contract_version": "1.0.0",
            "event": {
                "schema_version": "1.0.0",
                "event_id": str(uuid.uuid4()),
                "event_type": "evidence.upload",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "source_system": "cybercrime",
                "trace_id": trace_id,
                "actor": {
                    "actor_id": "cc_usr_8892",
                    "actor_type": "user",
                    "role": "investigator",
                    "authenticated": True,
                },
                "action": "upload",
                "resource": {
                    "resource_type": "evidence",
                    "resource_id": "ev-api-test",
                    "case_id": "CASE-API-001",
                    "evidence_refs": ["ref-1"],
                },
                "outcome": {
                    "status": "SUCCESS",
                    "status_code": 200,
                    "reason_code": "PROPOSED",
                    "message": "API workflow test",
                },
                "severity": "MEDIUM",
                "confidence": 0.90,
            },
        }

        resp = client.post(
            "/api/v1/workflow/enforce",
            json=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "X-Trace-Id": trace_id,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["contract_version"] == "1.0.0"
        assert data["enforcement_result"] == "PERMITTED"
        assert data["final_security_state"] == "ALLOW"
        assert data["trace_id"] == trace_id
        assert data["incident_ref"] == "CASE-API-001"
        assert "ref-1" in data["evidence_refs"]
        assert data["state_hash"] is not None

    def test_14_api_endpoint_workflow_status(self):
        """Verifies GET /api/v1/workflow/status endpoint."""
        token = create_access_token(data={"user_id": 8892, "role": "investigator", "sub": "inv_p4_workflow@bhiv.internal"})
        resp = client.get("/api/v1/workflow/status", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "OPERATIONAL"
        assert data["contract_version"] == "1.0.0"
        assert "tantra" in data["adapters"]
        assert "vajra" in data["adapters"]

    def test_15_low_confidence_event_denial(self):
        """Verifies that an event with low confidence (< 0.3) is rejected by constitutional policy."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id, confidence=0.20)
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        result = workflow.execute_workflow(event)
        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "DENY"
        assert result.reason_code == "TANTRA_POLICY_DENIED"
        assert result.trace_id == trace_id

    def test_16_tantra_explicit_policy_denial(self):
        """Verifies that explicit TANTRA constitutional denial results in fail-closed BLOCKED outcome."""
        trace_id = _synth_trace_id()
        event = _synth_event(trace_id)
        workflow = ProtectedSecurityWorkflow(deduplicator=EventDeduplicator())

        tantra_denial = {
            "pipeline_status": "REJECTED",
            "truth": {
                "verdict": "CONSTITUTIONAL_POLICY_VIOLATION",
                "enforcement_action": "BLOCK",
                "pipeline_hash": f"tantra-deny-{trace_id[:8]}",
            },
        }
        result = workflow.execute_workflow(event, tantra_mock_decision=tantra_denial)
        assert result.enforcement_result == "BLOCKED"
        assert result.final_security_state == "DENY"
        assert result.reason_code == "TANTRA_POLICY_DENIED"
        assert result.trace_id == trace_id

    def test_17_unauthorized_public_enforcement_rejected(self):
        """Verifies that public callers without Bearer token are rejected with 401."""
        trace_id = _synth_trace_id()
        payload = {"contract_version": "1.0.0", "event": {"trace_id": trace_id}}
        resp = client.post("/api/v1/workflow/enforce", json=payload)
        assert resp.status_code == 401
        data = resp.json()
        assert data.get("code") == "AUTHENTICATION_REQUIRED" or data.get("detail")

