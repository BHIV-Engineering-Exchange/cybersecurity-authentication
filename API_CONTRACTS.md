# BHIV Cybersecurity — Standardized API & Event Contracts (v1.0.0)

**Document Identifier:** `API_CONTRACTS.md`  
**Owner:** Kaushlendra — Data/API Contracts & Security State  
**Project:** BHIV/BHQ Cybersecurity P0  
**Version:** `1.0.0`  
**Status:** **ACTIVE & VERIFIED**

---

## 1. Overview & Architectural Scope

This specification defines the formal, versioned API and event contracts implemented across the BHIV Cybersecurity layer. It governs:
1. **Canonical Security Event Schema (v1.0.0):** Standardized format for all audit, threat, and access control events.
2. **Policy Decision Point (PDP) Contract:** `POST /api/v1/authz/check`.
3. **Access Revocation Contract:** `POST /api/v1/access/revoke`.
4. **RFC 9110 Error Envelope Contract:** Standardized error structures with correlation IDs.
5. **Distributed Trace Propagation Contract:** Inbound/outbound `X-Trace-Id` headers.

---

## 2. Canonical Security Event Schema (v1.0.0)

**Source Path:** [`cybercrime/backend/app/core/canonical_event.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/core/canonical_event.py)

### 2.1 Complete Field Specification

| Field Name | Type | Required? | Validation Rules & Constraints | Description |
|---|---|---|---|---|
| `schema_version` | `str` | Yes | Must equal `"1.0.0"`. | Immutable contract version. |
| `event_id` | `str` | Yes | Must match UUIDv4 regex. | Unique globally identifier for the event. |
| `event_type` | `str` | Yes | Lowercase dot-notated regex (`^[a-z0-9_]+(\.[a-z0-9_]+)+$`). | Action category (e.g. `threat.detected`, `authz.decision`, `evidence.upload`). |
| `timestamp` | `str` | Yes | ISO 8601 UTC string (`YYYY-MM-DDTHH:MM:SS.sssZ`). | Exact UTC time of event emission. |
| `source_system` | `str` | Yes | Must be in `{"cybercrime", "fraud-evidence-system", "tantra", "vajra", "external_gateway"}`. | Originating system identifier. |
| `trace_id` | `str` | Yes | Non-empty string; supports up to 64 chars. | Distributed correlation trace identifier. |
| `request_id` | `str` | No | Optional UUIDv4 or hop identifier. | Single HTTP request correlation ID. |
| `actor` | `ActorModel` | Yes | Strongly typed sub-model. | Identifies acting user, service, or system. |
| `action` | `str` | Yes | Must be in `ALLOWED_ACTIONS` (`create`, `read`, `update`, `delete`, `login`, `logout`, `freeze`, `unfreeze`, `upload`, `download`, `verify`, `anchor`, `execute`, `escalate`, `revoke`). | Operation performed. |
| `resource` | `ResourceModel` | Yes | Strongly typed sub-model. | Identifies target entity, case, or evidence. |
| `outcome` | `OutcomeModel` | Yes | Status in `{"SUCCESS", "DENIED", "ERROR", "WARNING"}`. | Execution result, status code, reason code. |
| `severity` | `str` | No | Allowed: `{"INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"}` (case-insensitive). | Threat or event severity level. |
| `confidence` | `float` | No | Float between `0.0` and `1.0` inclusive. | Detection or risk score confidence. |
| `policy_reference` | `PolicyReferenceModel`| No | Sub-model containing `policy_id`, `rule_name`. | Evaluated security policy. |
| `metadata` | `dict` | No | Arbitrary JSON dictionary. | Context payload (automatically scrubbed). |
| `extensions` | `dict` | No | Optional dictionary for ecosystem extensions. | Downstream metadata. |

### 2.2 Sub-Models Breakdown

#### `ActorModel`
```json
{
  "actor_id": "cc_usr_8882",
  "actor_type": "user",
  "role": "investigator",
  "display_name": "Senior Investigator",
  "authenticated": true,
  "auth_method": "bearer_jwt"
}
```
* Permitted `actor_type`: `user`, `service`, `system`, `anonymous`.
* Permitted `role`: `public`, `user`, `investigator`, `admin`, `superadmin`, `service_agent`.

#### `ResourceModel`
```json
{
  "resource_type": "evidence",
  "resource_id": "EV-SEC-2026",
  "case_id": "CAS-SEC-01",
  "target_address": "0x742d35Cc6634C0532925a3b844Bc454e4438f44e",
  "integrity_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "evidence_refs": ["EV-SUB-01", "EV-SUB-02"]
}
```
* Permitted `resource_type`: `evidence`, `case`, `wallet`, `transaction`, `user`, `policy`, `system_config`, `artifact`.

#### `OutcomeModel`
```json
{
  "status": "SUCCESS",
  "status_code": 200,
  "reason_code": "OPERATION_COMPLETED",
  "message": "Threat verification completed successfully."
}
```

### 2.3 Recursive Secret Scrubbing Rules
[`sanitize_security_metadata()`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/core/canonical_event.py#L41-L70) unconditionally sanitizes payloads before logging or serialization:
1. Any dictionary key containing substrings `password`, `passwd`, `secret`, `private_key`, `secret_key`, `api_key`, `mnemonic`, `seed_phrase`, `token`, `salt` has its value replaced with `"[REDACTED]"`.
2. Any string beginning with `"Bearer "` or `"Basic "` is replaced with `"Bearer [REDACTED]"` or `"Basic [REDACTED]"`.
3. Any three-part dot-separated string beginning with `"eyJ"` (raw JWT) is replaced with `"[REDACTED_JWT]"`.

---

## 3. Central Policy Decision Point (PDP) API Contract

**Route:** `POST /api/v1/authz/check`  
**Handler:** [`cybercrime/backend/app/api/v1/endpoints/authz.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/authz.py)  
**Security:** Requires Bearer JWT in `Authorization` header.

### 3.1 Request Payload (`AuthzCheckRequest`)
```json
{
  "contract_version": "1.0.0",
  "subject": {
    "actor_id": "cc_usr_8882",
    "role": "investigator",
    "is_active": true
  },
  "action": "read",
  "resource": {
    "type": "evidence",
    "id": "EV-TEST-100",
    "owner_id": "cc_usr_8882"
  },
  "context": {
    "ip_address": "127.0.0.1"
  }
}
```

### 3.2 Response Payload (`AuthzCheckResponse`)
```json
{
  "contract_version": "1.0.0",
  "decision": "ALLOW",
  "security_state": "ALLOW",
  "reason_code": "ACCESS_GRANTED",
  "reason": "Investigator has read access on evidence.",
  "trace_id": "trace-authz-998877",
  "evaluated_at": "2026-11-11T12:00:00.000Z",
  "policy_applied": "rbac_permissions_v1"
}
```

### 3.3 Security Invariants & Anti-Probing Rules
1. **Unauthenticated Reject (SEC-01):** Missing `Authorization` header immediately returns HTTP 401 `AUTHENTICATION_REQUIRED`.
2. **Anti-Probing & Oracle Defense (SEC-01):** Non-superadmin callers who supply a `subject.actor_id` different from their authenticated token identity are rejected with HTTP 403 `FORBIDDEN`.
3. **Database Ground-Truth Binding:** Evaluated active status and role are queried directly from the server database, ignoring spoofed client-supplied JSON parameters.
4. **Deny-by-Default:** Initial state is `decision = "DENY"`, `reason_code = "DENIED_BY_DEFAULT"`.

---

## 4. Access Revocation API Contract

**Route:** `POST /api/v1/access/revoke`  
**Handler:** [`cybercrime/backend/app/api/v1/endpoints/access.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/access.py)  
**Security:** Restricted strictly to `role == "superadmin"`.

### 4.1 Request Payload (`AccessRevokeRequest`)
```json
{
  "contract_version": "1.0.0",
  "revocation_type": "user_deactivation",
  "target": {
    "user_id": 9996,
    "jti": null
  },
  "reason": "Compromised investigator credentials detected.",
  "requested_by": "cc_usr_8881"
}
```
* Supported `revocation_type`:
  - `"role_permission"`: Tier 1 permission retraction.
  - `"user_deactivation"`: Tier 2 real-time user deactivation (`is_active = False`).
  - `"token_invalidation"`: Tier 3 persistent JTI blacklisting.

### 4.2 Response Payload (`AccessRevokeResponse`)
```json
{
  "contract_version": "1.0.0",
  "revocation_id": "rev-d8e7c6b5a4",
  "status": "revoked",
  "revocation_type": "user_deactivation",
  "target_identifier": "cc_usr_9996",
  "timestamp": "2026-11-11T12:00:00.000Z",
  "details": {
    "user_id": 9996,
    "previous_status": true,
    "current_status": false
  }
}
```

---

## 5. RFC 9110 Standardized Error Envelope

All error responses across the gateway conform to the structured error envelope:

```json
{
  "error": true,
  "code": "ACCOUNT_DEACTIVATED",
  "status_code": 403,
  "message": "Account is deactivated. Access denied.",
  "trace_id": "trace-corr-776655",
  "request_id": "req-11223344",
  "timestamp": "2026-11-11T12:00:00.000Z",
  "details": []
}
```

### Standard Status Code Matrix:
* **HTTP 401 (`AUTHENTICATION_REQUIRED`, `INVALID_CREDENTIALS`):** Caller is anonymous or supplied an invalid/expired token.
* **HTTP 403 (`INSUFFICIENT_PERMISSIONS`, `ACCOUNT_DEACTIVATED`, `SELF_BOUNDARY_VIOLATION`):** Caller identity is verified, but privileges are denied or account is revoked.
* **HTTP 422 (`VALIDATION_FAILED`):** Malformed Pydantic payload, bad data types, or invalid schema version.
* **HTTP 503 (`POLICY_UNAVAILABLE`):** RBAC policy file missing or authorization persistence unavailable (fails closed).

---

## 6. Distributed Trace Propagation Contract

1. **Ingress:** `request_context_middleware` extracts `X-Trace-Id` from incoming HTTP headers. If absent, generates a standard UUIDv4 (36 chars).
2. **Response:** Injects `X-Trace-Id` and `X-Request-Id` into outgoing HTTP response headers on both success and error paths.
3. **Egress:** `_post_json()` injects `X-Trace-Id` into outbound HTTP headers and JSON bodies (`traceId`).
4. **MDU Compatibility:** MDU accepts trace IDs up to 64 characters. Cybersecurity trace validation accepts any non-empty string, ensuring 100% bidirectional compatibility.
