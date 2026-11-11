# BHIV Cybersecurity — Phase 1 Repository Audit Report

**Document Identifier:** `REPOSITORY_AUDIT.md`  
**Assignee / Author:** Kaushlendra — Data/API Contracts & Security State  
**Project:** BHIV/BHQ Cybersecurity P0  
**Audit Date:** 2026-11-11  
**Audit Scope:** Deep Read-Only Inspection of Workspace Architecture, Components, Endpoints, Schemas, Dependencies, and Blockers  
**Status:** **COMPLETE**

---

## 1. Executive Summary

This repository audit establishes an authoritative technical baseline of the active Cybersecurity codebase located at `C:\Users\A\Documents\CyberSecurity`.

The primary project component is **`cybercrime`** (a FastAPI backend and React/Vite frontend for incident tracking, cryptocurrency wallet threat analytics, and access control), supported by **`fraud-evidence-system`** (an Express.js and React forensic portal with EVM smart contract anchoring). Downstream sovereign pillars (**TANTRA** for constitutional governance and **VAJRA** for blockchain trust/custody) reside in separate repositories with well-defined interface contracts.

All findings in this report reflect direct empirical inspection of the workspace code.

---

## 2. Backend Architecture and Folder Structure

```text
C:\Users\A\Documents\CyberSecurity
│
├── cybercrime/                               # Primary Cybersecurity Investigation Sub-System
│   ├── backend/                              # FastAPI Application (Python 3.12)
│   │   ├── app/
│   │   │   ├── api/v1/                       # API Route Modules (23 endpoints)
│   │   │   │   ├── endpoints/
│   │   │   │   │   ├── access.py             # POST /api/v1/access/revoke (3-tier revocation)
│   │   │   │   │   ├── authz.py              # POST /api/v1/authz/check (Central PDP)
│   │   │   │   │   ├── auth.py               # Authentication (login/register)
│   │   │   │   │   ├── incidents.py          # Incident analysis & wallet investigations
│   │   │   │   │   ├── cases.py, evidence.py # Case & evidence management
│   │   │   │   │   ├── wallets.py, risk.py   # Crypto wallet tracking & risk assessment
│   │   │   │   │   └── ...                   # Messages, audit, dashboard, etc.
│   │   │   │   ├── api.py                    # Root v1 Router mount point
│   │   │   │   └── schemas.py                # Core Pydantic request/response models
│   │   │   ├── core/                         # Sovereign Security & System Infrastructure
│   │   │   │   ├── canonical_event.py        # Canonical Security Event Schema (v1.0.0)
│   │   │   │   ├── security_state.py         # Standardized Security-State Contracts (v1.0.0)
│   │   │   │   ├── security.py               # JWT tokens, persistent JTI blacklist, fail-closed
│   │   │   │   ├── rbac.py                   # Role-Based Access Control policy loader
│   │   │   │   ├── error_responses.py        # Canonical error envelope builders (RFC 9110)
│   │   │   │   ├── sovereign_integrations.py # Outbound trace injection & downstream buffer
│   │   │   │   ├── audit_logging.py          # Structured JSON audit logging utilities
│   │   │   │   └── config.py                 # Pydantic BaseSettings environment configuration
│   │   │   └── db/                           # Database Persistence
│   │   │       ├── database.py               # SQLAlchemy engine & session factory
│   │   │       └── models.py                 # Relational models (User, Case, RevokedToken, AuditLog)
│   │   ├── event_buffer/                     # Durable disk buffer (events.jsonl) during outages
│   │   ├── evidence_storage/                 # Local forensic file repository
│   │   ├── main.py                           # Application entry point, PEP middleware, lifespan
│   │   ├── requirements.txt                  # Semver dependency definitions
│   │   ├── requirements-pinned.txt           # Exact pinned package versions
│   │   ├── test_phase1_p0_contracts.py       # Phase 1 P0 contract test suite (11 tests)
│   │   ├── test_phase3_sovereign_control.py  # Phase 3B security remediation test suite (22 tests)
│   │   └── test_phase4_cross_repo_integration.py # Phase 4 cross-repo integration test suite (7 tests)
│   ├── frontend/                             # Cybercrime Investigation Dashboard (React + Vite)
│   ├── Review_Packet/                        # System Overview, Run Book, FAQ, Data Models
│   ├── openapi.yaml                          # OpenAPI 3.0 contract specification
│   └── rbac-permissions.json                 # HTTP Gateway PEP route authorization policy
│
├── fraud-evidence-system/                    # Secondary Forensic Evidence Sub-System
│   ├── Backend/                              # Express.js / Node.js API (MongoDB + Mongoose)
│   │   ├── routes/                           # authRoutes, evidenceRoutes, caseRoutes
│   │   ├── models/                           # AuditLog, Case, Evidence, User
│   │   └── server.js                         # Express entry point (port 5050)
│   └── Frontend/                             # React forensic portal (port 3000)
│
├── product_context/                          # Audited Product Knowledge Context Dossier
│   ├── BHIV_CYBERSECURITY_PRODUCT_KNOWLEDGE_CONTEXT.txt
│   ├── BHIV_CYBERSECURITY_PRODUCT_KNOWLEDGE_CONTEXT.json
│   ├── BHIV_CYBERSECURITY_TASK_STATUS_REGISTER.md
│   ├── BHIV_CYBERSECURITY_AKASH_SIR_APPROVAL_SUMMARY.md
│   ├── BHIV_CYBERSECURITY_EVIDENCE_AND_VERIFICATION_REPORT.md
│   └── SECOND_AUDIT_REVIEW_REPORT.md
│
├── integration_test.py                       # Root workspace trace correlation test
└── investigation.db                          # Local SQLite database
```

---

## 3. Existing API Endpoints and Integrations

### 3.1 Cybercrime Backend (`/api/v1`)
The backend provides 23 endpoint modules mounted under `/api/v1`:

| Endpoint Prefix | Primary Actions | Auth & Security Enforcement | Source Reference |
|---|---|---|---|
| `/api/v1/authz/check` | Evaluates subject authorization requests against active RBAC policy. | **Enforced (HTTP 401/403)**; Anti-probing defense; Binds to DB truth. | [`authz.py:L66-224`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/authz.py#L66-L224) |
| `/api/v1/access/revoke` | Administrative multi-tier revocation (Tier 1 permission, Tier 2 deactivation, Tier 3 JTI blacklist). | **Superadmin only**; Authenticated principal attribution. | [`access.py:L50-207`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/access.py#L50-L207) |
| `/api/v1/auth/*` | User authentication: `/login`, `/register`, `/me`. | Public login/register; Bearer token required for `/me`. | [`auth.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/auth.py) |
| `/api/v1/incidents/*` | Report analysis, threat vector detection, wallet risk profiling. | Investigator / Superadmin role enforcement. | [`incidents.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/incidents.py) |
| `/api/v1/cases/*` | Case file creation, status update, evidence association. | Investigator / Superadmin. | [`cases.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/cases.py) |
| `/api/v1/evidence/*` | Forensic file upload, SHA-256 hashing, verification. | Investigator / Superadmin. | [`evidence.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/evidence.py) |
| `/api/v1/wallets/*` | Wallet tracking, flagging, risk scoring, threat history. | Investigator / Superadmin. | [`wallets.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/wallets.py) |
| `/api/v1/system/health` | Comprehensive subsystem telemetry (DB, storage, queue buffer). | Public read (`GET`). | [`system_health.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/endpoints/system_health.py) |

### 3.2 Outbound Integrations
- **BHIV Core / TANTRA Handoff:** Handled by [`sovereign_integrations.emit_core_event()`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/core/sovereign_integrations.py#L203-L240). Propagates `traceId`, `caseId`, `evidenceId`, `riskScore`, and strips credentials before egress.
- **Failover Disk Buffer:** If downstream BHIV Core or Bucket is unreachable, events are safely appended to [`event_buffer/events.jsonl`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/event_buffer/events.jsonl) without halting the request.

---

## 4. Pydantic Models and Event Schemas

1. **`CanonicalSecurityEvent` (v1.0.0):**  
   Defined in [`canonical_event.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/core/canonical_event.py). Enforces UUIDv4 `event_id`, ISO 8601 UTC `timestamp`, `source_system`, `trace_id`, strongly-typed `actor` (`ActorModel`), `action`, `resource` (`ResourceModel`), `outcome` (`OutcomeModel`), `severity`, `confidence`, and recursive secret scrubbing (`sanitize_security_metadata()`).
2. **`SecurityStateContract` (v1.0.0):**  
   Defined in [`security_state.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/core/security_state.py). Provides standardized representations for `ALLOW`, `DENY`, `UNAUTHORIZED`, `REVOKED`, `UNKNOWN`, and `SERVICE_FAILURE` states, with deterministic SHA-256 state hashing.
3. **Application API Schemas:**  
   Defined in [`schemas.py`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/app/api/v1/schemas.py). Includes `UserBase`, `CaseBase`, `EvidenceBase`, `WalletBase`, `TransactionBase`, and `AuditLogResponse`.

---

## 5. Security and Authorization Architecture

- **Dual-Tier PEP/PDP Gateway:**
  - **PEP (Policy Enforcement Point):** Implemented in `main.py:L628-837` (`rbac_middleware`). Intercepts all incoming requests, checks `user.is_active` (returns HTTP 403 `ACCOUNT_DEACTIVATED` if deactivated), evaluates method and path against `rbac-permissions.json`, and enforces investigator self-boundary isolation.
  - **PDP (Policy Decision Point):** Implemented in `authz.py:L66-224` (`POST /api/v1/authz/check`). Provides cross-service zero-trust evaluation with anti-probing defense.
- **Persistent JTI Revocation:**
  - `models.py:L430-438` defines `RevokedToken`.
  - `security.py:L63-137` implements `revoke_jti()` and `is_jti_revoked()`.
  - **Fail-Closed Guarantee:** If database query fails, `is_jti_revoked()` returns `True`, preventing unauthorized access.

---

## 6. Existing Dependency Files and Package Versions

- **Declared Manifest:** [`cybercrime/backend/requirements.txt`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/requirements.txt) defines semver ranges (e.g. `fastapi>=0.115.0,<0.116.0`, `pydantic>=2.9.0,<3.0.0`).
- **Active Environment (Python 3.12.10):**
  - `fastapi 0.162.0`
  - `uvicorn 0.54.0`
  - `pydantic 2.14.1` (pydantic-core 2.50.1, pydantic-settings 2.16.1)
  - `cryptography 50.0.1`
  - `pytest 7.4.4` (pytest-asyncio 0.23.3)
  - `SQLAlchemy 2.0.31`
- **Pinned Production Manifest:** Created at [`requirements-pinned.txt`](file:///c:/Users/A/Documents/CyberSecurity/cybercrime/backend/requirements-pinned.txt) matching exact verified versions.

---

## 7. Existing Tests and Test Coverage

| Test File | Count | Scope | Pass Rate |
|---|---|---|---|
| `test_phase1_p0_contracts.py` | 11 | Phase 1 P0 event schemas, security states, 50-run SHA-256 | **100% (11/11 PASSED)** |
| `test_phase3_sovereign_control.py` | 22 | Phase 3B security remediations (SEC-01 to SEC-08) | **100% (22/22 PASSED)** |
| `test_phase4_cross_repo_integration.py` | 7 | Cross-repo trace, status codes, buffering | **100% (7/7 PASSED)** |
| **Combined Core Suite** | **40** | **Comprehensive Data/API & Security State Coverage** | **100% (40/40 PASSED in 7.39s)** |
| `integration_test.py` | 2 | Root workspace trace correlation (Case A & B) | **100% (2/2 PASSED)** |

---

## 8. Missing Functionality and Technical Blockers

1. **T-GOV-F02 External Modules:**  
   The candidate modules `evaluation_engine/rule_engine.py`, `task_selector/review_orchestrator.py`, and `integrations/local_llm_client.py` do not exist in this repository.
2. **Parikshak Evaluation Database:**  
   Exact `incorrect_logic` failure logs and database connection to Parikshak are not available in the local workspace.
3. **External Repository Perimeter Security:**  
   - TANTRA `api.py` endpoints are unauthenticated (requires Bearer token / mTLS).
   - Fraud Evidence `auth.js:L29` returns HTTP 403 on missing auth headers instead of RFC 9110 HTTP 401.
   - Fraud Evidence `evidenceRoutes.js` omits required schema fields on upload.

---

## 9. Reusable Modules Summary

- **Event Engine:** `cybercrime/backend/app/core/canonical_event.py`
- **Security State:** `cybercrime/backend/app/core/security_state.py`
- **Policy Enforcement:** `cybercrime/backend/main.py` (`rbac_middleware`)
- **Policy Decision:** `cybercrime/backend/app/api/v1/endpoints/authz.py`
- **Session Revocation:** `cybercrime/backend/app/api/v1/endpoints/access.py`
- **Persistence & Blacklisting:** `cybercrime/backend/app/core/security.py`

**Audit Conclusion:** The repository possesses a fully hardened, verified sovereign access-control and canonical event core. Phase 1 P0 implementation builds directly upon these reusable modules without duplicate infrastructure.
