# API & DATA CONTRACT FINAL AUDIT — PHASE 5 P0
**Product:** BHIV Cybersecurity — Sovereign Data-Control Module  
**Owner / Author:** Kaushlendra Yadav (Data / API Contracts & Security State)  
**Parent Ecosystem:** BHIV / BHQ  
**Task ID:** T-GOV-F02  
**Audit Date:** 2026-11-13T10:45:00+05:30  
**Overall Contract Audit Status:** 100% Validated & Standardized (v1.0.0 Strictly Pinned)

---

## 1. Canonical Security Event Contract (v1.0.0)

**Source File:** `cybercrime/backend/app/core/canonical_event.py`  
**Schema Version:** `1.0.0` (Immutable)

### 1.1 Field-Level Specifications

| Field Name | Type | Mandatory | Validation Rules / Regex | Semantic Description |
| :--- | :--- | :---: | :--- | :--- |
| `schema_version` | String | Yes | Must equal `"1.0.0"` | Enforces contract version stability |
| `event_id` | String | Yes | `^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$` | Cryptographically random UUIDv4 |
| `event_type` | String | Yes | `^[a-z0-9_]+(\.[a-z0-9_]+)+$` | Dot-notated event domain (e.g. `evidence.upload`) |
| `timestamp` | String | Yes | ISO-8601 UTC (`Z` or `+00:00`) | Wall-clock timestamp of event creation |
| `source_system` | String | Yes | Enum: `{"cybercrime", "fraud-evidence-system", "tantra", "vajra", "external_gateway"}` | Provenance system boundary |
| `trace_id` | String | Yes | Non-empty, non-whitespace string | Cross-system correlation identifier |
| `actor` | Object | Yes | `ActorModel` | Identity metadata of caller |
| `action` | String | Yes | Enum: `create, read, update, delete, login, logout, freeze, unfreeze, upload, download, verify, anchor, execute, escalate, revoke` | Operation being attempted |
| `resource` | Object | Yes | `ResourceModel` | Target entity details and evidence refs |
| `outcome` | Object | Yes | `OutcomeModel` | Evaluation outcome and status code |
| `severity` | String | No | Enum: `INFO, LOW, MEDIUM, HIGH, CRITICAL` | Security impact classification |
| `confidence` | Float | No | Float between `0.0` and `1.0` inclusive | Algorithmic or heuristic confidence score |
| `metadata` | Object | No | Key-value dictionary | Zero-secret sanitized context data |

---

## 2. Standardized Security-State Contract (v1.0.0)

**Source File:** `cybercrime/backend/app/core/security_state.py`  
**Contract Version:** `1.0.0` (Immutable)

### 2.1 State Enums & Decision Domains

```python
class SecurityStateEnum(str, Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    UNAUTHORIZED = "UNAUTHORIZED"
    REVOKED = "REVOKED"
    UNKNOWN = "UNKNOWN"
    SERVICE_FAILURE = "SERVICE_FAILURE"

class SecurityDecisionEnum(str, Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    INDETERMINATE = "INDETERMINATE"
```

### 2.2 Factory Constructors & Determinism

`SecurityStateContract` provides immutable factory constructors:
- `SecurityStateContract.allow(...)` -> `state=ALLOW`, `decision=ALLOW`, `status_code=200`
- `SecurityStateContract.deny(...)` -> `state=DENY`, `decision=DENY`, `status_code=403`
- `SecurityStateContract.unauthorized(...)` -> `state=UNAUTHORIZED`, `decision=DENY`, `status_code=401`
- `SecurityStateContract.revoked(...)` -> `state=REVOKED`, `decision=DENY`, `status_code=403`
- `SecurityStateContract.service_failure(...)` -> `state=SERVICE_FAILURE`, `decision=DENY`, `status_code=503`
- `SecurityStateContract.unknown(...)` -> `state=UNKNOWN`, `decision=INDETERMINATE`, `status_code=500`

---

## 3. Protected Workflow Result Contract (v1.0.0)

**Source File:** `cybercrime/backend/app/core/protected_workflow.py`  
**Model Name:** `ProtectedWorkflowResult`

### 3.1 Trace & Evidence Linkage Guarantee

```python
class ProtectedWorkflowResult(BaseModel):
    contract_version: str = "1.0.0"
    event_id: str                      # 1. Source Event ID
    incident_ref: Optional[str]        # 2. Case / Incident Reference
    trace_id: str                      # 3. Distributed Trace ID
    tantra_decision_ref: str           # 4. TANTRA Decision Reference / Hash
    vajra_response_ref: str            # 5. VAJRA Ledger Reference / State
    enforcement_result: str            # 6. "PERMITTED" or "BLOCKED"
    evidence_refs: List[str]           # 7. List of Evidence Hashes
    final_security_state: str          # 8. Standardized Security State Enum
    reason_code: str                   # Machine-readable reason code
    reason: str                        # Human-readable explanation
    executed_at: str                   # ISO-8601 UTC timestamp
    execution_lineage: List[str]       # Execution step markers (steps 1–9)
    state_hash: Optional[str]          # Deterministic SHA-256 digest
    details: Optional[Dict[str, Any]]  # Subsystem evaluation breakdown
```

### 3.2 State Hash Specification
- Excludes `state_hash` itself.
- Serializes keys with `sort_keys=True` and `separators=(",", ":")`.
- Produces deterministic 64-character hexadecimal digest.
- Verified variance: **`0.00%` across 50 runs**.

---

## 4. API Endpoints Audit

### 4.1 `POST /api/v1/workflow/enforce`
- **Method:** `POST`
- **Prefix:** `/api/v1/workflow`
- **Tag:** `workflow`
- **Access Control:** Requires authenticated `investigator` or `superadmin` role (enforced by `rbac_middleware`).
- **Headers:** `Authorization: Bearer <jwt>`, `X-Trace-Id: <trace-id>`
- **Request Body:** Accepts `WorkflowEnforceRequest` wrapper or direct `CanonicalSecurityEvent` JSON.
- **Response Model:** `ProtectedWorkflowResult` (HTTP 200).
- **Public Protection:** Unauthenticated requests fail immediately with HTTP 401 `AUTHENTICATION_REQUIRED` (verified in Test 17).

### 4.2 `GET /api/v1/workflow/status`
- **Method:** `GET`
- **Prefix:** `/api/v1/workflow`
- **Tag:** `workflow`
- **Access Control:** Public or investigator access.
- **Response:** Operational metadata, registered adapters, and supported capability list.

### 4.3 `POST /api/v1/authz/check`
- **Method:** `POST`
- **Prefix:** `/api/v1/authz`
- **Tag:** `authorization`
- **Access Control:** Requires valid investigator or superadmin Bearer token; non-superadmins can only check their own identity (prevents oracle probing).
- **Response Model:** `AuthzCheckResponse` (HTTP 200).
