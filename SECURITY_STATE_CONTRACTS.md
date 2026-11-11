# BHIV Cybersecurity — Standardized Security-State Contracts (v1.0.0)

**Document Identifier:** `SECURITY_STATE_CONTRACTS.md`  
**Owner:** Kaushlendra — Data/API Contracts & Security State  
**Project:** BHIV/BHQ Cybersecurity P0  
**Implementation Source:** [`cybercrime/backend/app/core/security_state.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/core/security_state.py)  
**Status:** **IMPLEMENTED, TESTED & PRODUCTION VERIFIED**

---

## 1. Scope and Authority Boundaries

To preserve strict architectural separation of concerns across the BHIV/BHQ ecosystem:
- **What Cybersecurity OWNS:** Access control state representation, authorization contracts (PDP/PEP), persistent session/token revocation, trace continuity, credential redaction, and canonical security audit trails.
- **What TANTRA OWNS:** Constitutional convergence, overarching governance rules, and causal decisioning. Cybersecurity enforces policies but does not override TANTRA constitutional invariants.
- **What VAJRA OWNS:** Decentralized ledger consensus, cryptographic wallet key pairs (secp256k1 / sr25519), on-chain transaction signing, and value custody. Cybersecurity evaluates threat risk scores but does not own wallet keys or execute ledger transfers.

---

## 2. Standardized Security States Taxonomy

Every security evaluation across the ecosystem maps into one of six canonical security states:

| State Enum | Decision Enum | HTTP Status | Standard Reason Code | Semantic Definition | Fail-Closed Policy |
|---|---|---|---|---|---|
| **`ALLOW`** | `ALLOW` | **200 OK** | `ACCESS_GRANTED` | Subject identity is verified and permissions explicitly permit the requested action on the resource. | N/A (Permitted) |
| **`DENY`** | `DENY` | **403 Forbidden** | `INSUFFICIENT_PERMISSIONS` | Subject identity is verified, but permissions do not grant the requested action under active policy. | Denied by default |
| **`UNAUTHORIZED`** | `DENY` | **401 Unauthorized** | `AUTHENTICATION_REQUIRED`<br>`INVALID_CREDENTIALS` | Subject identity is unverified, token is missing, expired, or signature is invalid. | Fails closed (401) |
| **`REVOKED`** | `DENY` | **403 Forbidden** | `ACCOUNT_DEACTIVATED`<br>`TOKEN_REVOKED` | Principal account has been deactivated (Tier 2) or token JTI has been permanently revoked (Tier 3). | Immediately blocked |
| **`UNKNOWN`** | `INDETERMINATE` | **400 Bad Request** | `UNKNOWN_SECURITY_STATE` | Context is ambiguous, resource identifier is malformed, or subject role is unrecognized. | Fails closed (Blocked) |
| **`SERVICE_FAILURE`** | `INDETERMINATE` | **503 Svc Unavailable**<br>500 Internal | `POLICY_UNAVAILABLE`<br>`DATABASE_ERROR` | PDP engine or policy store is unreachable. Guarantees fail-closed isolation across boundaries. | Fails closed (503) |

---

## 3. Pydantic Model Specification: `SecurityStateContract`

```python
class SecurityStateContract(BaseModel):
    contract_version: str = "1.0.0"
    state: SecurityStateEnum
    decision: SecurityDecisionEnum
    reason_code: str
    reason: str
    actor_ref: Optional[str] = None
    resource_ref: Optional[str] = None
    trace_id: str
    timestamp: str  # ISO 8601 UTC
    policy_ref: Optional[str] = "rbac_permissions_v1"
    status_code: int = 200
    details: Optional[Dict[str, Any]] = None
```

### 3.1 Field Constraints & Validation
1. **`contract_version`:** Must strictly equal `"1.0.0"`. Any deviation raises `ValidationError`.
2. **`trace_id`:** Mandatory non-empty string. Whitespace-only strings are rejected.
3. **`timestamp`:** Validated against ISO 8601 UTC regex (`YYYY-MM-DDTHH:MM:SS.sssZ`).
4. **`status_code`:** Aligned with RFC 9110 HTTP status codes (200, 401, 403, 400, 503).

---

## 4. Factory Methods for Clean Ingestion

To ensure developers and downstream services construct compliant contracts without manual dictionary munging, `SecurityStateContract` provides factory constructors:

```python
from app.core.security_state import SecurityStateContract

# 1. Access Allowed
contract = SecurityStateContract.allow(
    trace_id="trace-xyz-100",
    actor_ref="cc_usr_8882",
    resource_ref="evidence:EV-2026",
    reason="Investigator permitted to inspect evidence."
)

# 2. Access Denied (Unauthorized Action)
contract = SecurityStateContract.deny(
    trace_id="trace-xyz-100",
    actor_ref="cc_usr_8882",
    resource_ref="evidence:EV-2026",
    reason_code="SELF_BOUNDARY_VIOLATION",
    reason="Investigator cannot access unassigned case."
)

# 3. Authentication Required
contract = SecurityStateContract.unauthorized(
    trace_id="trace-xyz-100",
    reason_code="AUTHENTICATION_REQUIRED",
    reason="Bearer token missing from Authorization header."
)

# 4. Revocation Enforced
contract = SecurityStateContract.revoked(
    trace_id="trace-xyz-100",
    actor_ref="cc_usr_9996",
    reason_code="ACCOUNT_DEACTIVATED",
    details={"tier": "tier_2_deactivation", "revoked_by": "cc_usr_8881"}
)

# 5. Service Failure (Fail-Closed)
contract = SecurityStateContract.service_failure(
    trace_id="trace-xyz-100",
    reason_code="POLICY_UNAVAILABLE",
    status_code=503
)
```

---

## 5. Deterministic SHA-256 State Hashing Engine

A core requirement for verifiable auditability and cross-service consensus is deterministic state hashing.

The `compute_state_hash()` method guarantees identical digests given identical inputs:

```python
def compute_state_hash(self) -> str:
    payload_dict = self.model_dump(mode="json")
    canonical_str = json.dumps(payload_dict, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()
```

### Verification Proof (50 Consecutive Runs):
In [`test_phase1_p0_contracts.py::test_deterministic_50_run_state_hashing`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/test_phase1_p0_contracts.py), 50 consecutive runs of state hash computation produced 100% bitwise identical SHA-256 digests:
- **Verified State Digest:** `82c8b5356e0fb7e374baf568e9a4154bbc08c9a323b527b6dabc25ef0bf9c0d9`
- **Variance Across 50 Runs:** `0.00%` (Zero divergence)

---

## 6. Integration Contract for Rajaryan (Gateway & Architecture Lead)

For integration into the macro ecosystem runtime pipeline:
1. **Module Import:**  
   ```python
   from app.core.security_state import SecurityStateContract, SecurityStateEnum
   ```
2. **Gateway Response Mapping:**  
   When the upstream gateway receives an evaluation from `/api/v1/authz/check`, it can inspect `response.json()["security_state"]` to determine downstream routing.
3. **Trace Forwarding:**  
   The gateway must extract `X-Trace-Id` from incoming requests and supply it in `SecurityStateContract(trace_id=...)`. If omitted, generate a standard UUIDv4.
