"""
BHIV Cybersecurity — End-to-End Protected Security Workflow (v1.0.0)
Owner: Kaushlendra Yadav (Data/API Contracts & Security State)
Phase 4 P0 Implementation

Orchestrates the 9 sovereign protected workflow capabilities:
1. Accept synthetic security event
2. Validate canonical event schema (v1.0.0)
3. Generate or preserve trace ID (lossless propagation)
4. Process security assessment (local sovereign policy, RBAC, JTI revocation)
5. Request governed TANTRA decision (constitutional convergence)
6. Verify applicable VAJRA trust and permission state (ledger / fraud / blacklist)
7. Enforce approved decision at actual enforcement point (PERMITTED vs BLOCKED)
8. Persist audit evidence with full trace linkage
9. Return final security result with deterministic SHA-256 state hash
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, ValidationError

from app.core.audit_logging import emit_audit_log
from app.core.canonical_event import (
    ALLOWED_ACTIONS,
    ALLOWED_ROLES,
    CanonicalSecurityEvent,
)
from app.core.cross_system_bridge import (
    EventDeduplicator,
    SafeAuditRecoveryHandler,
    TantraAdapter,
    VajraAdapter,
)
from app.core.security import is_jti_revoked
from app.core.security_state import (
    SecurityDecisionEnum,
    SecurityStateContract,
    SecurityStateEnum,
)

logger = logging.getLogger("protected_workflow")


def _format_utc_iso(ts: Optional[str] = None) -> str:
    if ts:
        clean = ts.strip()
        if clean.endswith("+00:00"):
            return clean.replace("+00:00", "Z")
        if not clean.endswith("Z"):
            return f"{clean}Z"
        return clean
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"



class ProtectedWorkflowResult(BaseModel):
    """
    Unified result contract for the Protected Security Workflow.
    Guarantees trace and evidence linkage across all 8 required audit fields:
    - event_id
    - incident_ref
    - trace_id
    - tantra_decision_ref
    - vajra_response_ref
    - enforcement_result
    - evidence_refs
    - final_security_state
    """
    contract_version: str = "1.0.0"
    event_id: str
    incident_ref: Optional[str] = None
    trace_id: str
    tantra_decision_ref: str
    vajra_response_ref: str
    enforcement_result: str  # "PERMITTED" or "BLOCKED"
    evidence_refs: List[str] = Field(default_factory=list)
    final_security_state: str  # "ALLOW", "DENY", "UNAUTHORIZED", "REVOKED", "SERVICE_FAILURE", "UNKNOWN"
    reason_code: str
    reason: str
    executed_at: str
    execution_lineage: List[str] = Field(default_factory=list)
    state_hash: Optional[str] = None
    details: Optional[Dict[str, Any]] = None

    def compute_state_hash(self) -> str:
        """
        Computes a deterministic SHA-256 digest of the result contract.
        Excludes state_hash itself to maintain mathematical determinism.
        """
        data = self.model_dump(mode="json", exclude={"state_hash"})
        canonical_str = json.dumps(data, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()


class ProtectedSecurityWorkflow:
    """
    Sovereign End-to-End Protected Security Workflow Engine.
    Coordinates local authorization, TANTRA governance, VAJRA ledger verification,
    and fail-closed audit persistence.
    """

    # Investigator permitted actions matrix
    INVESTIGATOR_PERMITTED_ACTIONS = {
        "evidence": {"read", "create", "update", "upload", "verify", "anchor"},
        "case": {"read", "create", "update"},
        "wallet": {"read", "create", "update"},
        "transaction": {"read", "create", "update"},
        "incident": {"read", "create", "update"},
    }

    def __init__(
        self,
        deduplicator: Optional[EventDeduplicator] = None,
        tantra_adapter: type[TantraAdapter] = TantraAdapter,
        vajra_adapter: type[VajraAdapter] = VajraAdapter,
        recovery_handler: type[SafeAuditRecoveryHandler] = SafeAuditRecoveryHandler,
    ):
        self.deduplicator = deduplicator or EventDeduplicator(max_history=2000)
        self.tantra_adapter = tantra_adapter
        self.vajra_adapter = vajra_adapter
        self.recovery_handler = recovery_handler

    def execute_workflow(
        self,
        event_data: Union[CanonicalSecurityEvent, Dict[str, Any]],
        *,
        live_network: bool = False,
        tantra_mock_decision: Optional[Dict[str, Any]] = None,
        vajra_mock_data: Optional[Dict[str, Any]] = None,
        fail_persistence: bool = False,
        fail_recovery: bool = False,
        timestamp: Optional[str] = None,
    ) -> ProtectedWorkflowResult:
        """
        Executes the 9 protected workflow capabilities in strict sequence.
        Adheres to fail-closed and deny-by-default postures.
        """
        lineage: List[str] = []
        now_ts = _format_utc_iso(timestamp)

        # -------------------------------------------------------------
        # STEP 1: Accept Synthetic Security Event
        # -------------------------------------------------------------
        lineage.append("step1:accept_event")

        # Preliminary extraction of raw trace and event identifiers if dict
        raw_event_id: Optional[str] = None
        raw_trace_id: Optional[str] = None
        if isinstance(event_data, dict):
            raw_event_id = event_data.get("event_id")
            raw_trace_id = event_data.get("trace_id")
        elif isinstance(event_data, CanonicalSecurityEvent):
            raw_event_id = event_data.event_id
            raw_trace_id = event_data.trace_id

        # Deduplication check for pre-parsed CanonicalSecurityEvent
        if isinstance(event_data, CanonicalSecurityEvent) and self.deduplicator.is_duplicate(event_data):
            lineage.append("step1:duplicate_detected")
            result = ProtectedWorkflowResult(
                event_id=raw_event_id or str(uuid.uuid4()),
                incident_ref=getattr(event_data.resource, "case_id", None) or f"INC-{str(raw_trace_id or '')[:8]}",
                trace_id=raw_trace_id or f"TRACE-{uuid.uuid4().hex[:12]}",
                tantra_decision_ref="TANTRA-SKIPPED-DUPLICATE",
                vajra_response_ref="VAJRA-SKIPPED-DUPLICATE",
                enforcement_result="BLOCKED",
                evidence_refs=event_data.evidence_refs or [],
                final_security_state=SecurityStateEnum.DENY.value,
                reason_code="DUPLICATE_EVENT_REJECTED",
                reason="Duplicate event detected in deduplication cache; rejecting replay attempt.",
                executed_at=now_ts,
                execution_lineage=lineage,
            )
            result.state_hash = result.compute_state_hash()
            return result

        # -------------------------------------------------------------
        # STEP 2: Validate Canonical Event Schema (v1.0.0)
        # -------------------------------------------------------------
        lineage.append("step2:validate_canonical_schema")
        event: CanonicalSecurityEvent
        if isinstance(event_data, CanonicalSecurityEvent):
            event = event_data
        else:
            try:
                event = CanonicalSecurityEvent.model_validate(event_data)
            except (ValidationError, Exception) as val_err:
                lineage.append("step2:schema_validation_failed")
                effective_trace = raw_trace_id or f"TRACE-INVALID-{uuid.uuid4().hex[:8]}"
                result = ProtectedWorkflowResult(
                    event_id=raw_event_id or str(uuid.uuid4()),
                    incident_ref=None,
                    trace_id=effective_trace,
                    tantra_decision_ref="TANTRA-SKIPPED-INVALID-SCHEMA",
                    vajra_response_ref="VAJRA-SKIPPED-INVALID-SCHEMA",
                    enforcement_result="BLOCKED",
                    evidence_refs=[],
                    final_security_state=SecurityStateEnum.DENY.value,
                    reason_code="SCHEMA_VALIDATION_FAILED",
                    reason=f"Event failed canonical v1.0.0 schema validation: {str(val_err)}",
                    executed_at=now_ts,
                    execution_lineage=lineage,
                )
                result.state_hash = result.compute_state_hash()
                return result

        # Check deduplication on parsed event
        if self.deduplicator.is_duplicate(event):
            lineage.append("step2:duplicate_detected_post_parse")
            result = ProtectedWorkflowResult(
                event_id=event.event_id,
                incident_ref=getattr(event.resource, "case_id", None) or f"INC-{event.trace_id[:8]}",
                trace_id=event.trace_id,
                tantra_decision_ref="TANTRA-SKIPPED-DUPLICATE",
                vajra_response_ref="VAJRA-SKIPPED-DUPLICATE",
                enforcement_result="BLOCKED",
                evidence_refs=event.evidence_refs or [],
                final_security_state=SecurityStateEnum.DENY.value,
                reason_code="DUPLICATE_EVENT_REJECTED",
                reason="Duplicate event detected in deduplication cache; rejecting replay attempt.",
                executed_at=now_ts,
                execution_lineage=lineage,
            )
            result.state_hash = result.compute_state_hash()
            return result

        # Record fresh event into deduplicator
        self.deduplicator.record_event(event)

        # -------------------------------------------------------------
        # STEP 3: Generate or Preserve Trace ID
        # -------------------------------------------------------------
        lineage.append("step3:preserve_trace_id")
        trace_id = event.trace_id
        if not trace_id or not trace_id.strip():
            trace_id = f"TRACE-{uuid.uuid4().hex[:12]}"
            event.trace_id = trace_id

        # Extract incident ref and evidence refs
        incident_ref = (
            getattr(event.resource, "case_id", None)
            or (event.metadata.get("incident_ref") if event.metadata else None)
            or (event.extensions.get("incident_ref") if event.extensions else None)
            or f"INC-{trace_id[:8]}"
        )
        evidence_refs = (
            event.evidence_refs
            or (event.resource.evidence_refs if hasattr(event.resource, "evidence_refs") else [])
            or []
        )

        # -------------------------------------------------------------
        # STEP 4: Process Security Assessment (Local Sovereign Policy)
        # -------------------------------------------------------------
        lineage.append("step4:process_security_assessment")
        actor_id = event.actor.actor_id
        actor_role = event.actor.role
        resource_type = event.resource.resource_type
        action = event.action

        local_state = SecurityStateEnum.ALLOW
        local_reason_code = "LOCAL_ASSESSMENT_PASSED"
        local_reason = "Local sovereign security assessment passed."

        # A. Unauthenticated identity check
        if not event.actor.authenticated:
            local_state = SecurityStateEnum.UNAUTHORIZED
            local_reason_code = "UNAUTHORIZED_ACCESS_DENIED"
            local_reason = f"Access denied: Actor '{actor_id}' is unauthenticated."

        # B. Invalid or disallowed role check
        elif actor_role not in ALLOWED_ROLES:
            local_state = SecurityStateEnum.UNAUTHORIZED
            local_reason_code = "INVALID_ROLE"
            local_reason = f"Access denied: Role '{actor_role}' is not in allowed ecosystem roles."

        # C. JTI Revocation check
        jti = None
        if event.metadata and "jti" in event.metadata:
            jti = event.metadata["jti"]
        elif event.extensions and "jti" in event.extensions:
            jti = event.extensions["jti"]

        if local_state == SecurityStateEnum.ALLOW and jti:
            if is_jti_revoked(jti):
                local_state = SecurityStateEnum.REVOKED
                local_reason_code = "JTI_REVOKED"
                local_reason = f"Access denied: Bearer token JTI '{jti}' has been persistently revoked."

        # D. Actor status revocation check
        if local_state == SecurityStateEnum.ALLOW:
            if event.metadata and event.metadata.get("account_status") == "revoked":
                local_state = SecurityStateEnum.REVOKED
                local_reason_code = "ACCOUNT_REVOKED"
                local_reason = f"Access denied: Actor '{actor_id}' account is deactivated or revoked."

        # E. RBAC Permission matrix check
        if local_state == SecurityStateEnum.ALLOW:
            if actor_role == "investigator":
                permitted_actions = self.INVESTIGATOR_PERMITTED_ACTIONS.get(resource_type, set())
                if action not in permitted_actions:
                    local_state = SecurityStateEnum.DENY
                    local_reason_code = "ACTION_NOT_PERMITTED"
                    local_reason = f"Access denied: Investigator role cannot perform '{action}' on '{resource_type}'."
            elif actor_role == "public" and action not in {"read"}:
                local_state = SecurityStateEnum.UNAUTHORIZED
                local_reason_code = "PUBLIC_ACTION_RESTRICTED"
                local_reason = f"Access denied: Public role cannot perform '{action}' on '{resource_type}'."

        # F. Indeterminate / Unknown state simulation check
        if local_state == SecurityStateEnum.ALLOW:
            if event.metadata and event.metadata.get("simulate_unknown_state"):
                local_state = SecurityStateEnum.UNKNOWN
                local_reason_code = "AMBIGUOUS_SECURITY_STATE"
                local_reason = "Ambiguous security policy outcome detected; failing closed."

        # -------------------------------------------------------------
        # STEP 5: Request Governed TANTRA Decision
        # -------------------------------------------------------------
        lineage.append("step5:request_tantra_decision")
        tantra_contract: SecurityStateContract

        if live_network:
            # Outbound call to live TANTRA endpoint (port 8001)
            # When port is closed, records actual network failure and fails closed
            tantra_contract = self.tantra_adapter.evaluate_live_tantra_decision(event)
        elif tantra_mock_decision is not None:
            tantra_contract = self.tantra_adapter.parse_tantra_decision(
                tantra_mock_decision,
                trace_id=trace_id,
                actor_id=actor_id,
                resource_id=event.resource.resource_id,
            )
        else:
            # Governed synthetic TANTRA evaluation
            if event.confidence is not None and event.confidence < 0.3:
                tantra_payload = {
                    "pipeline_status": "REJECTED",
                    "truth": {
                        "verdict": "CONFIDENCE_BELOW_THRESHOLD",
                        "enforcement_action": "BLOCK",
                        "pipeline_hash": f"tantra-reject-{trace_id[:8]}",
                    },
                }
            else:
                tantra_payload = {
                    "pipeline_status": "COMPLETED",
                    "truth": {
                        "verdict": "PIPELINE_COMPLETE",
                        "enforcement_action": "ALLOW",
                        "pipeline_hash": f"tantra-pipe-{trace_id[:8]}",
                    },
                }
            tantra_contract = self.tantra_adapter.parse_tantra_decision(
                tantra_payload,
                trace_id=trace_id,
                actor_id=actor_id,
                resource_id=event.resource.resource_id,
            )

        # Derive tantra_decision_ref
        tantra_decision_ref = (
            tantra_contract.details.get("pipeline_hash")
            if tantra_contract.details and "pipeline_hash" in tantra_contract.details
            else f"TANTRA-{tantra_contract.state.value}-{trace_id[:8]}"
        )

        # -------------------------------------------------------------
        # STEP 6: Verify Applicable VAJRA Trust and Permission State
        # -------------------------------------------------------------
        lineage.append("step6:verify_vajra_trust_state")
        vajra_contract: SecurityStateContract

        is_vajra_applicable = (
            event.resource.resource_type == "wallet"
            or event.resource.target_address is not None
            or actor_id.startswith("0x")
            or "wallet" in event.event_type
        )

        if is_vajra_applicable:
            target_wallet = (
                event.resource.target_address
                or (actor_id if actor_id.startswith("0x") else "0x0000000000000000000000000000000000000000")
            )
            if live_network:
                # Outbound query to live VAJRA RPC endpoint (port 8080)
                # When port is closed, records actual network failure and fails closed
                vajra_contract = self.vajra_adapter.query_live_wallet_state(
                    wallet_address=target_wallet,
                    trace_id=trace_id,
                    resource_id=event.resource.resource_id,
                )
            elif vajra_mock_data is not None:
                vajra_contract = self.vajra_adapter.evaluate_wallet_security_state(
                    wallet_address=target_wallet,
                    wallet_data=vajra_mock_data,
                    trace_id=trace_id,
                    resource_id=event.resource.resource_id,
                    timestamp=timestamp,
                )
            else:
                # Clean synthetic ledger wallet data
                clean_wallet = {
                    "approvedReports": 0,
                    "highestRiskScore": 12,
                    "highestSeverity": 1,
                    "isBlacklisted": False,
                }
                vajra_contract = self.vajra_adapter.evaluate_wallet_security_state(
                    wallet_address=target_wallet,
                    wallet_data=clean_wallet,
                    trace_id=trace_id,
                    resource_id=event.resource.resource_id,
                    timestamp=now_ts,
                )
            vajra_response_ref = f"VAJRA-{vajra_contract.state.value}-{trace_id[:8]}"
        else:
            vajra_contract = SecurityStateContract.allow(
                trace_id=trace_id,
                actor_ref=actor_id,
                resource_ref=event.resource.resource_id,
                reason="VAJRA ledger verification not applicable for this resource type",
                timestamp=now_ts,
            )
            vajra_response_ref = "VAJRA-NOT-APPLICABLE"

        # -------------------------------------------------------------
        # STEP 7: Enforce Approved Decision at Enforcement Point
        # -------------------------------------------------------------
        lineage.append("step7:enforce_decision")

        # Multi-system fail-closed arbitration
        final_enforcement_result: str = "BLOCKED"
        final_security_state: SecurityStateEnum
        final_reason_code: str
        final_reason: str

        # Hierarchy of rejection: UNAUTHORIZED -> REVOKED -> SERVICE_FAILURE -> UNKNOWN -> DENY -> ALLOW
        all_states = [local_state, tantra_contract.state, vajra_contract.state]

        if SecurityStateEnum.UNAUTHORIZED in all_states:
            final_security_state = SecurityStateEnum.UNAUTHORIZED
            final_reason_code = local_reason_code if local_state == SecurityStateEnum.UNAUTHORIZED else "UNAUTHORIZED_CROSS_SYSTEM"
            final_reason = local_reason if local_state == SecurityStateEnum.UNAUTHORIZED else "Unauthorized access attempt blocked by cross-system policy."

        elif SecurityStateEnum.REVOKED in all_states:
            final_security_state = SecurityStateEnum.REVOKED
            if local_state == SecurityStateEnum.REVOKED:
                final_reason_code = local_reason_code
                final_reason = local_reason
            elif tantra_contract.state == SecurityStateEnum.REVOKED:
                final_reason_code = "TANTRA_PERMISSION_REVOKED"
                final_reason = tantra_contract.reason
            else:
                final_reason_code = "VAJRA_LEDGER_REVOKED"
                final_reason = vajra_contract.reason

        elif SecurityStateEnum.SERVICE_FAILURE in all_states:
            final_security_state = SecurityStateEnum.SERVICE_FAILURE
            if tantra_contract.state == SecurityStateEnum.SERVICE_FAILURE:
                final_reason_code = "TANTRA_OUTAGE_FAIL_CLOSED"
                final_reason = f"Enforcement blocked: TANTRA service outage: {tantra_contract.reason}"
            else:
                final_reason_code = "VAJRA_OUTAGE_FAIL_CLOSED"
                final_reason = f"Enforcement blocked: VAJRA service outage: {vajra_contract.reason}"

        elif SecurityStateEnum.UNKNOWN in all_states:
            final_security_state = SecurityStateEnum.UNKNOWN
            final_reason_code = "UNKNOWN_SECURITY_STATE"
            final_reason = "Enforcement blocked: Ambiguous or indeterminate security decision."

        elif SecurityStateEnum.DENY in all_states:
            final_security_state = SecurityStateEnum.DENY
            if local_state == SecurityStateEnum.DENY:
                final_reason_code = local_reason_code
                final_reason = local_reason
            elif tantra_contract.state == SecurityStateEnum.DENY:
                final_reason_code = "TANTRA_POLICY_DENIED"
                final_reason = tantra_contract.reason
            else:
                final_reason_code = "VAJRA_RISK_DENIED"
                final_reason = vajra_contract.reason

        else:
            # All systems explicitly permitted
            final_enforcement_result = "PERMITTED"
            final_security_state = SecurityStateEnum.ALLOW
            final_reason_code = "WORKFLOW_PERMITTED"
            final_reason = "All security controls, constitutional policies, and ledger checks passed."

        # -------------------------------------------------------------
        # STEP 8: Persist Audit Evidence (Fail-Closed Guarantees)
        # -------------------------------------------------------------
        lineage.append("step8:persist_audit_evidence")

        def _persist_audit_payload():
            if fail_persistence:
                raise IOError("Simulated sovereign audit store write failure")
            emit_audit_log(
                action="workflow.enforce",
                status="success" if final_enforcement_result == "PERMITTED" else "denied",
                message=f"Protected workflow enforcement executed: {final_enforcement_result}",
                trace_id=trace_id,
                entity_type=resource_type,
                entity_id=event.resource.resource_id,
                details={
                    "event_id": event.event_id,
                    "incident_ref": incident_ref,
                    "trace_id": trace_id,
                    "tantra_decision_ref": tantra_decision_ref,
                    "vajra_response_ref": vajra_response_ref,
                    "enforcement_result": final_enforcement_result,
                    "evidence_refs": evidence_refs,
                    "final_security_state": final_security_state.value,
                },
            )

        # Build intermediate contract to wrap with SafeAuditRecoveryHandler
        decision_enum = (
            SecurityDecisionEnum.ALLOW
            if final_enforcement_result == "PERMITTED"
            else SecurityDecisionEnum.DENY
        )
        intermediate_contract = SecurityStateContract(
            state=final_security_state,
            decision=decision_enum,
            reason_code=final_reason_code,
            reason=final_reason,
            actor_ref=actor_id,
            resource_ref=event.resource.resource_id,
            trace_id=trace_id,
            timestamp=now_ts,
        )

        try:
            persisted_contract = self.recovery_handler.execute_with_fail_closed_persistence(
                operation_name="workflow_audit_evidence",
                persistence_callback=_persist_audit_payload,
                security_contract=intermediate_contract,
                mandatory_audit=True,
            )

            if fail_recovery:
                raise RuntimeError("Simulated unrecoverable fault inside fail-safe recovery handler")

            # Check if persistence failed and downgraded permission
            if persisted_contract.state == SecurityStateEnum.SERVICE_FAILURE and final_enforcement_result == "PERMITTED":
                final_enforcement_result = "BLOCKED"
                final_security_state = SecurityStateEnum.SERVICE_FAILURE
                final_reason_code = "AUDIT_PERSISTENCE_FAILED"
                final_reason = f"Mandatory audit evidence persistence failed: {persisted_contract.reason}"

        except Exception as recovery_exc:
            # Recovery failure forces immediate fail-closed shutdown
            final_enforcement_result = "BLOCKED"
            final_security_state = SecurityStateEnum.SERVICE_FAILURE
            final_reason_code = "FAIL_SAFE_RECOVERY_FAILURE"
            final_reason = f"Fail-safe recovery fault: {str(recovery_exc)}"
            lineage.append("step8:recovery_failure_fail_closed")

        # -------------------------------------------------------------
        # STEP 9: Return Final Security Result
        # -------------------------------------------------------------
        lineage.append("step9:return_final_security_result")

        result = ProtectedWorkflowResult(
            event_id=event.event_id,
            incident_ref=incident_ref,
            trace_id=trace_id,
            tantra_decision_ref=tantra_decision_ref,
            vajra_response_ref=vajra_response_ref,
            enforcement_result=final_enforcement_result,
            evidence_refs=evidence_refs,
            final_security_state=final_security_state.value,
            reason_code=final_reason_code,
            reason=final_reason,
            executed_at=now_ts,
            execution_lineage=lineage,
            details={
                "local_state": local_state.value,
                "tantra_state": tantra_contract.state.value,
                "vajra_state": vajra_contract.state.value,
                "live_network": live_network,
            },
        )
        result.state_hash = result.compute_state_hash()
        return result


# Singleton default workflow engine instance
default_protected_workflow = ProtectedSecurityWorkflow()
