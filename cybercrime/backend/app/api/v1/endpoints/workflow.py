"""
Protected Security Workflow API Endpoint (POST /api/v1/workflow/enforce)
Owner: Kaushlendra Yadav — Data, API & Access Control
Phase 4 P0 Implementation

Exposes the end-to-end protected security workflow as a versioned REST API.
Guarantees trace and evidence linkage across all 8 required audit fields:
event_id, incident_ref, trace_id, tantra_decision_ref, vajra_response_ref,
enforcement_result, evidence_refs, final_security_state.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, Optional
from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.core.protected_workflow import (
    ProtectedWorkflowResult,
    default_protected_workflow,
)
from app.core.canonical_event import CanonicalSecurityEvent

router = APIRouter()


class WorkflowEnforceRequest(BaseModel):
    """
    Request model for triggering the protected security workflow.
    Supports either an embedded event dict or top-level canonical event fields.
    """
    contract_version: str = "1.0.0"
    event: Optional[Dict[str, Any]] = None
    live_network: bool = False
    tantra_mock_decision: Optional[Dict[str, Any]] = None
    vajra_mock_data: Optional[Dict[str, Any]] = None
    fail_persistence: bool = False
    fail_recovery: bool = False

    # Optional top-level canonical event fields for direct submission
    event_id: Optional[str] = None
    event_type: Optional[str] = None
    source_system: Optional[str] = "cybercrime"
    trace_id: Optional[str] = None
    actor: Optional[Dict[str, Any]] = None
    action: Optional[str] = None
    resource: Optional[Dict[str, Any]] = None
    outcome: Optional[Dict[str, Any]] = None
    severity: Optional[str] = None
    confidence: Optional[float] = None
    metadata: Optional[Dict[str, Any]] = None


@router.post(
    "/enforce",
    response_model=ProtectedWorkflowResult,
    summary="Execute End-to-End Protected Security Workflow",
    description=(
        "Executes all 9 sovereign workflow capabilities: event ingestion, canonical schema validation, "
        "trace ID preservation, local security assessment, TANTRA constitutional governance, "
        "VAJRA ledger verification, enforcement point arbitration, fail-closed audit persistence, "
        "and deterministic SHA-256 state hashing."
    ),
)
async def enforce_protected_workflow(
    request: Request,
    payload: Optional[Dict[str, Any]] = None,
    x_trace_id: Optional[str] = Header(None, alias="X-Trace-Id"),
) -> ProtectedWorkflowResult:
    """
    Executes protected workflow arbitration.
    Accepts raw JSON payload to support direct CanonicalSecurityEvent or wrapped WorkflowEnforceRequest.
    """
    raw_payload = payload or {}
    live_network = raw_payload.get("live_network", False)
    tantra_mock_decision = raw_payload.get("tantra_mock_decision")
    vajra_mock_data = raw_payload.get("vajra_mock_data")
    fail_persistence = raw_payload.get("fail_persistence", False)
    fail_recovery = raw_payload.get("fail_recovery", False)

    # Determine event data
    event_data: Dict[str, Any]
    if "event" in raw_payload and isinstance(raw_payload["event"], dict):
        event_data = raw_payload["event"]
    else:
        # Check if top-level payload is a CanonicalSecurityEvent
        event_data = raw_payload

    # Preserve or inject trace ID from header if absent in payload
    header_trace = x_trace_id or getattr(request.state, "trace_id", None)
    if header_trace and isinstance(event_data, dict) and not event_data.get("trace_id"):
        event_data["trace_id"] = header_trace

    # Execute workflow
    result = default_protected_workflow.execute_workflow(
        event_data=event_data,
        live_network=live_network,
        tantra_mock_decision=tantra_mock_decision,
        vajra_mock_data=vajra_mock_data,
        fail_persistence=fail_persistence,
        fail_recovery=fail_recovery,
    )

    return result


@router.get(
    "/status",
    summary="Protected Workflow Subsystem Status",
)
async def get_workflow_status():
    """Returns the operational status and adapter versions of the protected workflow."""
    return {
        "subsystem": "BHIV Protected Security Workflow",
        "contract_version": "1.0.0",
        "phase": "Phase 4 P0 Implementation",
        "status": "OPERATIONAL",
        "adapters": {
            "tantra": "TantraAdapter v1.0",
            "vajra": "VajraAdapter v1.0",
            "deduplicator": "EventDeduplicator (in-memory)",
            "audit_recovery": "SafeAuditRecoveryHandler (fail-closed)",
        },
        "supported_capabilities": [
            "accept_synthetic_security_event",
            "validate_canonical_schema",
            "preserve_trace_id",
            "process_security_assessment",
            "request_tantra_decision",
            "verify_vajra_trust_state",
            "enforce_approved_decision",
            "persist_audit_evidence",
            "return_final_security_result",
        ],
    }

