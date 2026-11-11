"""
Cross-System Security Integration Bridge for BHIV Ecosystem.

Connects Cybercrime Backend with TANTRA (Constitutional Governance)
and VAJRA (Blockchain / Ledger) security state contracts.

Adheres strictly to:
- Sovereign data-control boundaries
- Deny-by-default and fail-closed posture
- End-to-end trace ID immutability
- Deterministic SHA-256 state hashing
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

from app.core.config import settings
from app.core.canonical_event import CanonicalSecurityEvent
from app.core.security_state import (
    SecurityDecisionEnum,
    SecurityStateContract,
    SecurityStateEnum,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TantraAdapter:
    """
    Adapter bridging Cybercrime CanonicalSecurityEvent to TANTRA
    Constitutional Convergence interfaces (api.py, input_signal_contract_v1.json, canonical_adapter.py).
    """

    SUPPORTED_CONTRACT_VERSIONS = {"v1", "v1.1"}

    @classmethod
    def to_tantra_signal(cls, event: CanonicalSecurityEvent) -> Dict[str, Any]:
        """
        Translates a CanonicalSecurityEvent into a TANTRA SignalInput payload
        conforming to TANTRA input_signal_contract_v1.json and api.py /signal.
        """
        # Ensure trace ID format aligns with TANTRA expectation while preserving original ID
        trace_id = event.trace_id or f"TRACE-{uuid.uuid4().hex[:12]}"

        # Calculate normalized confidence and severity score
        confidence = event.confidence if event.confidence is not None else 0.5
        severity_score_map = {
            "INFO": 0.1,
            "LOW": 0.25,
            "MEDIUM": 0.5,
            "HIGH": 0.8,
            "CRITICAL": 1.0,
        }
        score = severity_score_map.get(str(event.severity).upper(), 0.5)

        # Extract actor ID supporting both direct attribute and ActorModel
        actor_id = getattr(event, "actor_id", None)
        if not actor_id and hasattr(event, "actor"):
            actor_id = getattr(event.actor, "actor_id", None)
        actor_id = actor_id or "unknown_actor"

        # Extract resource properties
        resource_type = getattr(event.resource, "resource_type", "evidence")
        resource_id = getattr(event.resource, "resource_id", "unknown_resource")
        entity_id = f"{actor_id}:{resource_type}:{resource_id}"

        signal_body = {
            "entities": [
                {
                    "entity_id": entity_id,
                    "score": round(score, 4),
                }
            ],
            "ranking": [entity_id],
            "confidence": round(confidence, 4),
            "decision_state": "CONFIDENT" if confidence >= 0.7 else ("AMBIGUOUS" if confidence >= 0.4 else "LOW_CONFIDENCE"),
            "event_type": event.event_type,
            "action": event.action,
            "evidence_refs": getattr(event, "evidence_refs", None) or (getattr(event.resource, "evidence_refs", None) if hasattr(event, "resource") else []) or [],
        }

        return {
            "trace_id": trace_id,
            "signal": signal_body,
            "contract_version": "v1",
            "timestamp": event.timestamp if event.timestamp.endswith("Z") else f"{event.timestamp}Z" if not event.timestamp.endswith("+00:00") else event.timestamp.replace("+00:00", "Z"),
        }

    @classmethod
    def to_tantra_contract_envelope(cls, event: CanonicalSecurityEvent) -> Dict[str, Any]:
        """
        Translates a CanonicalSecurityEvent into TANTRA's CanonicalAdapter Contract envelope
        containing header, payload, and phase lineage.
        """
        trace_id = event.trace_id or f"TRACE-{uuid.uuid4().hex[:12]}"
        payload_data = event.model_dump()
        payload_json = json.dumps(payload_data, sort_keys=True)
        payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()

        return {
            "header": {
                "version": "1.0.0",
                "schema_owner": "signal_source",
                "trace_context": {
                    "trace_id": trace_id,
                    "parent_span_id": None,
                    "span_id": str(uuid.uuid4())[:8],
                    "correlation_id": event.event_id,
                    "origin_phase": "signal_source",
                },
                "timestamp": event.timestamp,
                "source_phase": "signal_source",
            },
            "payload": {
                "data": payload_data,
                "schema_version": "1.0.0",
                "payload_hash": payload_hash,
            },
            "lineage": [
                f"signal_source:{event.timestamp}"
            ],
        }

    @classmethod
    def parse_tantra_decision(
        cls,
        tantra_response: Dict[str, Any],
        *,
        trace_id: str,
        actor_id: str,
        resource_id: str,
    ) -> SecurityStateContract:
        """
        Harmonizes TANTRA pipeline evaluation into a SecurityStateContract.
        Interprets TANTRA verdict, enforcement_action, and pipeline_hash.
        Enforces strict deny-by-default on unrecognized or ambiguous responses.
        """
        if not isinstance(tantra_response, dict):
            return SecurityStateContract.unknown(
                trace_id=trace_id,
                actor_ref=actor_id,
                resource_ref=resource_id,
                reason="Invalid non-dict response from TANTRA",
            )

        # Check for explicit failure envelope
        if "failure" in tantra_response:
            return SecurityStateContract.deny(
                trace_id=trace_id,
                actor_ref=actor_id,
                resource_ref=resource_id,
                reason=f"TANTRA pipeline failure: {tantra_response.get('failure')}",
            )

        pipeline_status = tantra_response.get("pipeline_status")
        truth = tantra_response.get("truth", {})
        enforcement = tantra_response.get("enforcement", {})

        action = enforcement.get("action") or truth.get("enforcement_action")
        verdict = truth.get("verdict")
        pipeline_hash = truth.get("pipeline_hash")

        # Map TANTRA action to SecurityStateContract
        if action == "ALLOW" or (verdict == "PIPELINE_COMPLETE" and action in ("ALLOW", "PERMIT", None)):
            return SecurityStateContract.allow(
                trace_id=trace_id,
                actor_ref=actor_id,
                resource_ref=resource_id,
                reason="TANTRA constitutional policy evaluation permitted",
                details={"pipeline_hash": pipeline_hash, "tantra_verdict": verdict},
            )

        if action in ("REVOKE", "REVOKED"):
            return SecurityStateContract.revoked(
                trace_id=trace_id,
                actor_ref=actor_id,
                resource_ref=resource_id,
                reason=f"TANTRA constitutional policy revoked permission: {action}",
                details={"pipeline_hash": pipeline_hash},
            )

        if action in ("BLOCK", "DENY", "REJECT") or pipeline_status == "REJECTED":
            return SecurityStateContract.deny(
                trace_id=trace_id,
                actor_ref=actor_id,
                resource_ref=resource_id,
                reason=f"TANTRA constitutional policy denied action: {action or verdict}",
                details={"pipeline_hash": pipeline_hash},
            )

        # Unrecognized action -> fail-closed unknown/deny
        return SecurityStateContract.unknown(
            trace_id=trace_id,
            actor_ref=actor_id,
            resource_ref=resource_id,
            reason=f"Unrecognized TANTRA decision: action={action}, verdict={verdict}",
            details={"raw_response": tantra_response},
        )

    @classmethod
    def handle_tantra_outage(
        cls,
        *,
        trace_id: str,
        actor_id: str,
        resource_id: str,
        error_detail: str,
    ) -> SecurityStateContract:
        """
        Fail-closed handler when TANTRA service is unreachable or errors out.
        Returns SERVICE_FAILURE state with DENY decision.
        """
        return SecurityStateContract.service_failure(
            trace_id=trace_id,
            actor_ref=actor_id,
            resource_ref=resource_id,
            reason=f"TANTRA service unavailable: {error_detail}",
            details={"outage_at": _utc_now_iso()},
        )

    @classmethod
    def evaluate_live_tantra_decision(
        cls,
        event: CanonicalSecurityEvent,
        *,
        url: Optional[str] = None,
        timeout: float = 2.0,
    ) -> SecurityStateContract:
        """
        Executes a real outbound HTTP call to TANTRA endpoint (SEC-04 compliant).
        Propagates X-Trace-Id without mutation.
        If service is unavailable or times out, catches real network error and fails closed.
        Does not simulate or fake connections.
        """
        target_url = url or getattr(settings, "BHIV_TANTRA_URL", None) or "http://localhost:8001"
        if not target_url.endswith("/signal"):
            target_url = f"{target_url.rstrip('/')}/signal"

        trace_id = event.trace_id or f"TRACE-{uuid.uuid4().hex[:12]}"
        actor_id = getattr(event, "actor_id", None)
        if not actor_id and hasattr(event, "actor"):
            actor_id = getattr(event.actor, "actor_id", None)
        actor_id = actor_id or "unknown_actor"
        resource_id = getattr(event.resource, "resource_id", "unknown_resource")

        payload = cls.to_tantra_signal(event)
        headers = {
            "X-Trace-Id": trace_id,
            "Content-Type": "application/json",
            "User-Agent": "Cybercrime-Sovereign-Bridge/1.0",
        }

        try:
            with httpx.Client(timeout=timeout, verify=getattr(settings, "VALIDATE_CERTS", True)) as client:
                resp = client.post(target_url, json=payload, headers=headers)
            if 200 <= resp.status_code < 300:
                return cls.parse_tantra_decision(
                    resp.json(),
                    trace_id=trace_id,
                    actor_id=actor_id,
                    resource_id=resource_id,
                )
            return cls.handle_tantra_outage(
                trace_id=trace_id,
                actor_id=actor_id,
                resource_id=resource_id,
                error_detail=f"TANTRA upstream returned HTTP {resp.status_code}: {resp.text[:200]}",
            )
        except Exception as exc:
            return cls.handle_tantra_outage(
                trace_id=trace_id,
                actor_id=actor_id,
                resource_id=resource_id,
                error_detail=f"{type(exc).__name__}: {exc}",
            )

    @classmethod
    def check_live_tantra_health(
        cls,
        *,
        url: Optional[str] = None,
        timeout: float = 2.0,
    ) -> Dict[str, Any]:
        """Performs a real HTTP probe to TANTRA health endpoint."""
        base_url = url or getattr(settings, "BHIV_TANTRA_URL", None) or "http://localhost:8001"
        health_url = f"{base_url.rstrip('/')}/health"
        try:
            with httpx.Client(timeout=timeout, verify=getattr(settings, "VALIDATE_CERTS", True)) as client:
                resp = client.get(health_url)
            return {
                "url": health_url,
                "reachable": resp.status_code == 200,
                "status_code": resp.status_code,
                "data": resp.json() if resp.status_code == 200 else resp.text,
            }
        except Exception as exc:
            return {
                "url": health_url,
                "reachable": False,
                "error": f"{type(exc).__name__}: {exc}",
            }


class VajraAdapter:
    """
    Adapter bridging Cybercrime access control with VAJRA
    Blockchain / Ledger interfaces (BLOCKCHAIN_API.md, AI_FRAUD_INTEGRATION_GUIDE.md, kvstore.go).
    """

    @classmethod
    def evaluate_wallet_security_state(
        cls,
        *,
        wallet_address: str,
        wallet_data: Optional[Dict[str, Any]],
        trace_id: str,
        resource_id: str = "blockchain:transaction",
        timestamp: Optional[str] = None,
    ) -> SecurityStateContract:
        """
        Evaluates a wallet's risk and permission state based on VAJRA fraud data.
        If wallet_data is missing (outage/unreachable), fails closed.
        """
        # Fail-closed if VAJRA response is missing or errored
        if wallet_data is None:
            return SecurityStateContract.service_failure(
                trace_id=trace_id,
                actor_ref=wallet_address,
                resource_ref=resource_id,
                reason="VAJRA ledger/fraud endpoint unreachable",
                details={"actor": wallet_address},
                timestamp=timestamp,
            )

        # Validate wallet address format
        if not wallet_address or not isinstance(wallet_address, str) or len(wallet_address.strip()) < 3:
            return SecurityStateContract.unauthorized(
                trace_id=trace_id,
                actor_ref=wallet_address or "anonymous",
                resource_ref=resource_id,
                reason="Invalid wallet address identifier",
                timestamp=timestamp,
            )

        # Extract VAJRA fraud metrics (conforming to AI_FRAUD_INTEGRATION_GUIDE.md)
        approved_reports = wallet_data.get("approvedReports", 0)
        highest_risk_score = wallet_data.get("highestRiskScore", 0)
        highest_severity = wallet_data.get("highestSeverity", 0)
        is_blacklisted = wallet_data.get("isBlacklisted", False)

        # Revoked/Blacklisted check
        if is_blacklisted:
            return SecurityStateContract.revoked(
                trace_id=trace_id,
                actor_ref=wallet_address,
                resource_ref=resource_id,
                reason="Wallet address blacklisted on VAJRA ledger",
                details={"wallet_data": wallet_data},
                timestamp=timestamp,
            )

        # High risk threshold check (riskScore >= 75 or severity >= 4 or approvedReports > 0)
        if approved_reports > 0 or highest_risk_score >= 75 or highest_severity >= 4:
            return SecurityStateContract.deny(
                trace_id=trace_id,
                actor_ref=wallet_address,
                resource_ref=resource_id,
                reason=f"VAJRA fraud risk exceeded: reports={approved_reports}, score={highest_risk_score}, severity={highest_severity}",
                details={
                    "approvedReports": approved_reports,
                    "highestRiskScore": highest_risk_score,
                    "highestSeverity": highest_severity,
                },
                timestamp=timestamp,
            )

        # Clean wallet -> ALLOW
        return SecurityStateContract.allow(
            trace_id=trace_id,
            actor_ref=wallet_address,
            resource_ref=resource_id,
            reason="Wallet verified clean on VAJRA ledger",
            details={"highestRiskScore": highest_risk_score},
            timestamp=timestamp,
        )

    @classmethod
    def query_live_wallet_state(
        cls,
        *,
        wallet_address: str,
        trace_id: str,
        rpc_url: Optional[str] = None,
        resource_id: str = "blockchain:transaction",
        timeout: float = 2.0,
    ) -> SecurityStateContract:
        """
        Executes a real HTTP query against VAJRA fraud/wallet service.
        If service is unavailable or times out, catches real network error and fails closed.
        Does not simulate or fake connections.
        """
        base_rpc = rpc_url or getattr(settings, "BHIV_VAJRA_RPC_URL", None) or "http://localhost:8080/api"
        target_url = f"{base_rpc.rstrip('/')}/wallet-data/{wallet_address}"
        headers = {
            "X-Trace-Id": trace_id,
            "User-Agent": "Cybercrime-Sovereign-Bridge/1.0",
        }

        try:
            with httpx.Client(timeout=timeout, verify=getattr(settings, "VALIDATE_CERTS", True)) as client:
                resp = client.get(target_url, headers=headers)
            if 200 <= resp.status_code < 300:
                wallet_data = resp.json()
                return cls.evaluate_wallet_security_state(
                    wallet_address=wallet_address,
                    wallet_data=wallet_data,
                    trace_id=trace_id,
                    resource_id=resource_id,
                )
            # If 404 or other non-200, fail closed
            return cls.evaluate_wallet_security_state(
                wallet_address=wallet_address,
                wallet_data=None,
                trace_id=trace_id,
                resource_id=resource_id,
            )
        except Exception as exc:
            contract = cls.evaluate_wallet_security_state(
                wallet_address=wallet_address,
                wallet_data=None,
                trace_id=trace_id,
                resource_id=resource_id,
            )
            return contract

    @classmethod
    def check_live_vajra_health(
        cls,
        *,
        rpc_url: Optional[str] = None,
        timeout: float = 2.0,
    ) -> Dict[str, Any]:
        """Performs a real HTTP probe to VAJRA blockchain health endpoint."""
        base_rpc = rpc_url or getattr(settings, "BHIV_VAJRA_RPC_URL", None) or "http://localhost:8080/api"
        health_url = f"{base_rpc.rstrip('/')}/health"
        try:
            with httpx.Client(timeout=timeout, verify=getattr(settings, "VALIDATE_CERTS", True)) as client:
                resp = client.get(health_url)
            return {
                "url": health_url,
                "reachable": resp.status_code == 200,
                "status_code": resp.status_code,
                "data": resp.json() if resp.status_code == 200 else resp.text,
            }
        except Exception as exc:
            return {
                "url": health_url,
                "reachable": False,
                "error": f"{type(exc).__name__}: {exc}",
            }


class EventDeduplicator:
    """
    In-memory / cache-backed event deduplication engine.
    Detects replay attacks and duplicate event delivery using event_id and canonical hash.
    """

    def __init__(self, max_history: int = 1000):
        self._max_history = max_history
        self._seen_event_ids: Set[str] = set()
        self._seen_hashes: Set[str] = set()
        self._event_order: List[Tuple[str, str]] = []

    def is_duplicate(self, event: CanonicalSecurityEvent) -> bool:
        """Checks if an event has already been seen by event_id or canonical hash."""
        if event.event_id in self._seen_event_ids:
            return True
        event_hash = event.compute_canonical_hash()
        return event_hash in self._seen_hashes

    def record_event(self, event: CanonicalSecurityEvent) -> bool:
        """
        Records an event. Returns True if recorded successfully (new event),
        or False if it is a duplicate.
        """
        if self.is_duplicate(event):
            return False

        event_hash = event.compute_canonical_hash()
        self._seen_event_ids.add(event.event_id)
        self._seen_hashes.add(event_hash)
        self._event_order.append((event.event_id, event_hash))

        # Evict old entries if exceeding limit
        if len(self._event_order) > self._max_history:
            old_id, old_hash = self._event_order.pop(0)
            self._seen_event_ids.discard(old_id)
            self._seen_hashes.discard(old_hash)

        return True

    def clear(self) -> None:
        """Clears the deduplication cache."""
        self._seen_event_ids.clear()
        self._seen_hashes.clear()
        self._event_order.clear()


class SafeAuditRecoveryHandler:
    """
    Enforces fail-closed behavior when persistence or recovery failures occur.
    Guarantees that audit logging or storage failures cannot be exploited
    to grant unauthorized access.
    """

    @classmethod
    def execute_with_fail_closed_persistence(
        cls,
        *,
        operation_name: str,
        persistence_callback: Any,
        security_contract: SecurityStateContract,
        mandatory_audit: bool = True,
    ) -> SecurityStateContract:
        """
        Executes a persistence callback. If persistence fails:
        - If the contract was ALLOW and mandatory_audit is True: downgrades to SERVICE_FAILURE / DENY.
        - Preserves trace continuity and records error metadata.
        """
        try:
            persistence_callback()
            return security_contract
        except Exception as exc:
            # If audit persistence is mandatory and permission was allowed, fail closed
            if security_contract.is_allowed and mandatory_audit:
                return SecurityStateContract.service_failure(
                    trace_id=security_contract.trace_id,
                    actor_ref=security_contract.actor_ref,
                    resource_ref=security_contract.resource_ref,
                    reason=f"Audit persistence failed for {operation_name}: {type(exc).__name__}: {exc}",
                    details={"original_decision": security_contract.decision.value, "persistence_error": str(exc)},
                )
            # If already denied, retain denial with error note
            return security_contract
