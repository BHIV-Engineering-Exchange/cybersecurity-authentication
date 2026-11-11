"""
BHIV Cybersecurity — Standardized Security-State Contracts (v1.0.0)
Owner: Kaushlendra — Data, API & Access Control
Phase 1 P0 Implementation

Provides reusable, strongly-typed Pydantic contracts for representing:
- ALLOW and DENY decisions
- Unauthorized access (HTTP 401)
- Revoked permissions / deactivated sessions (HTTP 403)
- Unknown or ambiguous security states
- Authorization service failures (HTTP 503 / 500)
- End-to-end trace correlation and deterministic SHA-256 state hashing
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field, field_validator

ISO8601_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|\+00:00)$")


class SecurityStateEnum(str, Enum):
    """Enumeration of standardized security states across the BHIV ecosystem."""
    ALLOW = "ALLOW"
    DENY = "DENY"
    UNAUTHORIZED = "UNAUTHORIZED"
    REVOKED = "REVOKED"
    UNKNOWN = "UNKNOWN"
    SERVICE_FAILURE = "SERVICE_FAILURE"


class SecurityDecisionEnum(str, Enum):
    """Core coarse-grained decision outcomes."""
    ALLOW = "ALLOW"
    DENY = "DENY"
    INDETERMINATE = "INDETERMINATE"


class SecurityStateContract(BaseModel):
    """
    Unified, versioned security-state response contract.
    Enforces deterministic serialization, strict typing, and trace correlation.
    """
    contract_version: str = "1.0.0"
    state: SecurityStateEnum
    decision: SecurityDecisionEnum
    reason_code: str
    reason: str
    actor_ref: Optional[str] = None
    resource_ref: Optional[str] = None
    trace_id: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z")
    policy_ref: Optional[str] = "rbac_permissions_v1"
    status_code: int = 200
    details: Optional[Dict[str, Any]] = None

    @field_validator("contract_version")
    @classmethod
    def validate_contract_version(cls, v: str) -> str:
        if v != "1.0.0":
            raise ValueError(f"contract_version must be '1.0.0', got: {v}")
        return v

    @field_validator("trace_id")
    @classmethod
    def validate_trace_id(cls, v: str) -> str:
        if not v or not str(v).strip():
            raise ValueError("trace_id cannot be empty or whitespace")
        return str(v).strip()

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, v: str) -> str:
        if not ISO8601_REGEX.match(v):
            raise ValueError(f"timestamp must be ISO-8601 UTC formatted, got: {v}")
        return v

    def compute_state_hash(self) -> str:
        """
        Computes a deterministic SHA-256 digest of the security-state contract.
        Guarantees identical digests for identical inputs across runs.
        """
        payload_dict = self.model_dump(mode="json")
        canonical_str = json.dumps(payload_dict, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()

    @property
    def is_allowed(self) -> bool:
        """Convenience property for checking if access is allowed."""
        return self.state == SecurityStateEnum.ALLOW and self.decision == SecurityDecisionEnum.ALLOW

    @property
    def actor_id(self) -> Optional[str]:
        """Convenience accessor aliasing actor_ref."""
        return self.actor_ref

    @property
    def resource_id(self) -> Optional[str]:
        """Convenience accessor aliasing resource_ref."""
        return self.resource_ref

    # -------------------------------------------------------------------------
    # Factory Constructors for Standardized Security States
    # -------------------------------------------------------------------------

    @classmethod
    def allow(
        cls,
        *,
        trace_id: str,
        actor_ref: Optional[str] = None,
        resource_ref: Optional[str] = None,
        reason_code: str = "ACCESS_GRANTED",
        reason: str = "Access permitted under active security policy.",
        policy_ref: Optional[str] = "rbac_permissions_v1",
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[str] = None,
    ) -> SecurityStateContract:
        """Factory for authorized access (ALLOW, HTTP 200)."""
        payload: Dict[str, Any] = {
            "state": SecurityStateEnum.ALLOW,
            "decision": SecurityDecisionEnum.ALLOW,
            "reason_code": reason_code,
            "reason": reason,
            "actor_ref": actor_ref,
            "resource_ref": resource_ref,
            "trace_id": trace_id,
            "policy_ref": policy_ref,
            "status_code": 200,
            "details": details,
        }
        if timestamp is not None:
            payload["timestamp"] = timestamp
        return cls(**payload)

    @classmethod
    def deny(
        cls,
        *,
        trace_id: str,
        actor_ref: Optional[str] = None,
        resource_ref: Optional[str] = None,
        reason_code: str = "INSUFFICIENT_PERMISSIONS",
        reason: str = "Access denied: Subject lacks required privileges.",
        policy_ref: Optional[str] = "rbac_permissions_v1",
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[str] = None,
    ) -> SecurityStateContract:
        """Factory for policy authorization denial (DENY, HTTP 403)."""
        payload: Dict[str, Any] = {
            "state": SecurityStateEnum.DENY,
            "decision": SecurityDecisionEnum.DENY,
            "reason_code": reason_code,
            "reason": reason,
            "actor_ref": actor_ref,
            "resource_ref": resource_ref,
            "trace_id": trace_id,
            "policy_ref": policy_ref,
            "status_code": 403,
            "details": details,
        }
        if timestamp is not None:
            payload["timestamp"] = timestamp
        return cls(**payload)

    @classmethod
    def unauthorized(
        cls,
        *,
        trace_id: str,
        actor_ref: Optional[str] = None,
        resource_ref: Optional[str] = None,
        reason_code: str = "AUTHENTICATION_REQUIRED",
        reason: str = "Authentication required: Missing or invalid credentials.",
        policy_ref: Optional[str] = "rbac_permissions_v1",
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[str] = None,
    ) -> SecurityStateContract:
        """Factory for unauthenticated or invalid credential attempts (UNAUTHORIZED, HTTP 401)."""
        payload: Dict[str, Any] = {
            "state": SecurityStateEnum.UNAUTHORIZED,
            "decision": SecurityDecisionEnum.DENY,
            "reason_code": reason_code,
            "reason": reason,
            "actor_ref": actor_ref,
            "resource_ref": resource_ref,
            "trace_id": trace_id,
            "policy_ref": policy_ref,
            "status_code": 401,
            "details": details,
        }
        if timestamp is not None:
            payload["timestamp"] = timestamp
        return cls(**payload)

    @classmethod
    def revoked(
        cls,
        *,
        trace_id: str,
        actor_ref: Optional[str] = None,
        resource_ref: Optional[str] = None,
        reason_code: str = "ACCOUNT_DEACTIVATED",
        reason: str = "Access denied: Principal account or session token has been revoked.",
        policy_ref: Optional[str] = "rbac_permissions_v1",
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[str] = None,
    ) -> SecurityStateContract:
        """Factory for revoked permissions, deactivated accounts, or blacklisted JTIs (REVOKED, HTTP 403)."""
        payload: Dict[str, Any] = {
            "state": SecurityStateEnum.REVOKED,
            "decision": SecurityDecisionEnum.DENY,
            "reason_code": reason_code,
            "reason": reason,
            "actor_ref": actor_ref,
            "resource_ref": resource_ref,
            "trace_id": trace_id,
            "policy_ref": policy_ref,
            "status_code": 403,
            "details": details,
        }
        if timestamp is not None:
            payload["timestamp"] = timestamp
        return cls(**payload)

    @classmethod
    def unknown(
        cls,
        *,
        trace_id: str,
        actor_ref: Optional[str] = None,
        resource_ref: Optional[str] = None,
        reason_code: str = "UNKNOWN_SECURITY_STATE",
        reason: str = "Ambiguous or unrecognized subject/resource context; failing closed.",
        policy_ref: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[str] = None,
    ) -> SecurityStateContract:
        """Factory for unknown or ambiguous security context (UNKNOWN, HTTP 400)."""
        payload: Dict[str, Any] = {
            "state": SecurityStateEnum.UNKNOWN,
            "decision": SecurityDecisionEnum.INDETERMINATE,
            "reason_code": reason_code,
            "reason": reason,
            "actor_ref": actor_ref,
            "resource_ref": resource_ref,
            "trace_id": trace_id,
            "policy_ref": policy_ref,
            "status_code": 400,
            "details": details,
        }
        if timestamp is not None:
            payload["timestamp"] = timestamp
        return cls(**payload)

    @classmethod
    def service_failure(
        cls,
        *,
        trace_id: str,
        actor_ref: Optional[str] = None,
        resource_ref: Optional[str] = None,
        reason_code: str = "POLICY_UNAVAILABLE",
        reason: str = "Authorization service encountered an internal error or policy unavailable; failing closed.",
        status_code: int = 503,
        policy_ref: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        timestamp: Optional[str] = None,
    ) -> SecurityStateContract:
        """Factory for authorization service failures or database errors (SERVICE_FAILURE, HTTP 503/500)."""
        payload: Dict[str, Any] = {
            "state": SecurityStateEnum.SERVICE_FAILURE,
            "decision": SecurityDecisionEnum.INDETERMINATE,
            "reason_code": reason_code,
            "reason": reason,
            "actor_ref": actor_ref,
            "resource_ref": resource_ref,
            "trace_id": trace_id,
            "policy_ref": policy_ref,
            "status_code": status_code,
            "details": details,
        }
        if timestamp is not None:
            payload["timestamp"] = timestamp
        return cls(**payload)
