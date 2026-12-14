# iShield Key Enterprise Manager — Enterprise CMS Roadmap

> **Status:** Proposed architecture / development roadmap — not an implemented enterprise release.
> **Baseline:** Windows portable MVP v0.1.0, 2026-11-30 ([`e08d2db`](https://github.com/august710828/ishield-key-enterprise-manager-mvp/commit/e08d2db0615fb0c7e600b1c2b603bb7c9272730d)).
> **Revision:** 2026-12-14 · Independent prototype, not an official Swissbit product or endorsement.

## 1. Project vision

An on-premises, centrally managed lifecycle platform for physical security keys, starting with compatible Swissbit iShield Key devices. It connects physical asset inventory with enterprise identity information, while leaving authentication and credential enforcement to the identity provider and relying services.

The project complements existing device management utilities and identity platforms rather than replacing them. The existing portable Windows application remains the local device interface; a new central server provides organization-wide visibility, assignment, access control and auditability.

**Design principles:** local hardware operations; no credential secrets in the CMS; read-only identity integration by default; least privilege; explicit evidence and source tracking; minimal change to the existing MVP.

## 2. Current implementation and target scope

| Capability | Portable MVP v0.1.0 | Enterprise pilot (proposed) |
| --- | --- | --- |
| Device detection and serial inventory | Implemented in source | Retain and harden |
| Asset registration, assignment and return | Local SQLite | Central authoritative inventory |
| Activity history | Local events | Actor-attributed, append-only audit trail |
| Discoverable Passkey RP inventory | Local, PIN-dependent | Disabled in enterprise mode pending security validation |
| Password output interval | Local device write operation | Disabled by default in enterprise mode |
| Windows portable packaging; EN / zh-Hant UI | Implemented in source/build script | Retain, validate package provenance |
| Central synchronization | Not implemented | Required |
| Role-based access control | Not implemented | Required |
| Microsoft Entra SSO and user directory | Not implemented | Required |
| Entra FIDO2 registration inventory | Not implemented | Optional read-only pilot extension |
| Backup, restore and CSV export | Not implemented | Required |
| Remote device reset, PIV/OTP provisioning | Not implemented | Out of scope |

Existing source: [server.py](https://github.com/august710828/ishield-key-enterprise-manager-mvp/blob/e08d2db0615fb0c7e600b1c2b603bb7c9272730d/server.py), [index.html](https://github.com/august710828/ishield-key-enterprise-manager-mvp/blob/e08d2db0615fb0c7e600b1c2b603bb7c9272730d/index.html), [central manager draft](https://github.com/august710828/ishield-key-enterprise-manager-mvp/blob/e08d2db0615fb0c7e600b1c2b603bb7c9272730d/CENTRAL_MANAGER_PLAN.md).

Implementation statements above are based on static source review, not hardware or production acceptance tests.

## 3. Target architecture

```mermaid
flowchart TB
    subgraph IDP[Enterprise identity boundary]
        E[Microsoft Entra ID]
        G[Microsoft Graph read-only API]
    end
    U[IT administrator / operator / auditor]
    subgraph C[Customer-managed central CMS]
        P[HTTPS reverse proxy]
        API[Central web console and API]
        R[Authorization and audit]
        S[Agent enrollment and sync]
        I[Entra connector]
        DB[(PostgreSQL)]
        P --> API
        API --> R
        API --> S
        API --> I
        API --> DB
        R --> DB
        S --> DB
        I --> DB
    end
    subgraph W[Windows endpoint - local trust boundary]
        L[Portable local UI / agent]
        Q[(SQLite cache and outbox)]
        D[Device adapter / approved iKMcli]
        K[Physical iShield Key]
        L --> Q
        L --> D
        D --> K
    end
    U -->|HTTPS| P
    API <-->|OIDC sign-in| E
    I -->|Read-only Graph calls| G
    L -->|Outbound HTTPS / agent mTLS| P
```

- **Central CMS:** owns inventory, assignment, policy, authorization, audit and directory integration. It does not run iKMcli or receive device PINs.
- **Portable agent:** owns local observations, device interaction and durable outbound event delivery. It is launched on demand in the pilot; no background service or remote-command channel is required.
- **Entra ID:** authenticates CMS users and manages its own authentication registrations. The CMS does not become a FIDO server or an identity provider.
- **Deployment:** single customer / single Entra tenant, private network or customer-controlled cloud. No multi-tenant SaaS in the first release. PostgreSQL is not exposed to endpoints.

## 4. Asset lifecycle and evidence model

```mermaid
stateDiagram-v2
    [*] --> InStock
    InStock --> Assigned: Issue
    Assigned --> InStock: Return
    Assigned --> Lost: Report loss
    Lost --> InStock: Recover and inspect
    InStock --> Maintenance: Quarantine / inspect
    Maintenance --> InStock: Clear for reuse
    Maintenance --> Retired: Decommission
    InStock --> Retired: Decommission
    Lost --> Retired: Close asset record
```

A return updates the asset record only; it does not erase credentials. Reissue requires an independently documented device sanitization / account-revocation procedure where applicable. A lost, quarantined or retired asset is not proof that the physical key or any relying-party credentials have been disabled.

Maintain independent states for:

| Dimension | Examples |
| --- | --- |
| Asset lifecycle | In stock, assigned, lost, maintenance, retired |
| Device observation | Last seen timestamp, source endpoint, stale / unknown |
| Identity registration | Observed in Entra, not observed, unknown, stale |
| Serial-to-method evidence | Unverified, user-declared, operator-confirmed |

Operator confirmation is a documented workflow assertion, not cryptographic proof of a serial-to-credential relationship. AAGUID identifies an authenticator type/model; it is not a per-device serial. Do not infer ownership from a workstation observation or silently change an assignment when a key moves between endpoints.

## 5. Data model and synchronization

### 5.1 Central data

| Entity | Essential fields / constraints |
| --- | --- |
| `organizations` | organization ID, configured Entra tenant ID |
| `users` | organization, Entra tenant + object ID, display name, UPN, department, account status, last sync |
| `assets` | UUID, organization, vendor namespace, canonical serial, original serial, label, assignment, lifecycle state, version |
| `agents` | UUID, organization, certificate binding, status, last heartbeat, version |
| `observations` | event UUID, asset, agent, observed-at, received-at, source, approved device metadata |
| `audit_logs` | event ID, actor type/ID, operation, target, sanitized before/after, server timestamp, request ID, result |
| `role_scopes` | user/role, approved organizational or departmental scope |
| `idp_methods` (optional) | user, provider method ID, AAGUID, model, created time, sync status |
| `asset_method_links` (optional) | asset, method, evidence level, confirmer, confirmation time |

Enforce unique `(organization_id, vendor_namespace, canonical_serial)` and unique event IDs scoped to the organization. Retain original serial for display. Use explicit lifecycle transitions, foreign keys and optimistic version checks for central mutations. Do not trust tenant or actor IDs supplied by the client; derive them from authenticated identity. Treat serials as inventory identifiers, not cryptographic device identities.

### 5.2 Endpoint data and synchronization contract

Keep local SQLite; add a versioned schema, a minimal asset cache and a durable `sync_outbox` table. Preserve pending events when offline; protect endpoint data using OS access controls and the customer's disk-encryption policy.

```mermaid
sequenceDiagram
    participant K as iShield Key
    participant A as Portable agent
    participant Q as SQLite outbox
    participant C as Central CMS
    participant D as PostgreSQL
    A->>K: Read device metadata
    K-->>A: Serial and supported metadata
    A->>Q: Commit observation and event atomically
    A->>C: Authenticated event batch
    C->>C: Validate agent, schema and scope
    C->>D: Transaction: deduplicate and persist
    D-->>C: Durable result
    C-->>A: Per-event acknowledgement
    A->>Q: Mark acknowledged events
```

Synchronization rules:

- Agents upload observations only; the CMS alone changes central assignments and lifecycle state.
- Use one-time, short-lived enrollment codes to bind a device-generated certificate to an agent; use revocable, rotating agent credentials with TLS verification. Prefer a non-exportable key in the Windows certificate store where supported. Never embed shared credentials in a portable package.
- Use UUID event IDs, bounded batches, persistent retries with exponential backoff and jitter. Acknowledge only after durable server commit. Same event ID + different payload is rejected and audited.
- Preserve observation and receipt timestamps separately. Late events may add history but must not regress `last_seen` or overwrite newer authoritative state; quarantine unreasonable clock skew.
- Use a strict allowlist schema; reject unknown fields and never upload arbitrary CLI output, local paths, PINs or credentials.
- Start with serial-only observations; model/firmware and pseudonymous endpoint metadata may be added only when reliable and necessary. Device RP-domain inventory is local-only by default and remains separately gated.
- No offline central assignment changes. Display last-sync and pending status. Use a read-only cache if central inventory visibility is required.
- Migrate existing SQLite via a read-only export, dry-run conflict report, deduplication and explicit operator resolution. Preserve historical events as imported legacy data, not verified enterprise audit records.

### 5.3 Proposed API (not implemented)

| Method / route | Actor | Purpose |
| --- | --- | --- |
| `POST /api/v1/agents/enroll` | Enrollment principal | Register agent |
| `POST /api/v1/agents/heartbeat` | Agent | Report version and liveness |
| `POST /api/v1/sync/events` | Agent | Submit approved observations |
| `GET /api/v1/assets` | Authorized user | Scoped inventory |
| `POST /api/v1/assets` | Admin / operator | Register asset |
| `PATCH /api/v1/assets/{id}` | Admin / operator | Version-checked assignment / lifecycle |
| `GET /api/v1/audit` | Authorized user | Scoped audit |
| `GET /api/v1/directory/users` | Authorized user | Select assignees |
| `POST /api/v1/connectors/entra/sync` | Admin | Trigger directory refresh |
| `POST /api/v1/agents/{id}/revoke` | Admin | Disable agent credential |

Use a versioned OpenAPI contract, paginated queries, validated fields, standardized error codes, request IDs and response redaction. No generic device-command execution API.

## 6. Identity and access management

### 6.1 RBAC

| Permission | Admin | Operator | Auditor | Agent |
| --- | --- | --- | --- | --- |
| Read assets | All | Scoped | Read-only scope | No |
| Register, issue, return, mark lost | Yes | Scoped | No | No |
| Export assets | Yes | Scoped | Scoped | No |
| Read audit | Yes | Scoped | Scoped | No |
| Manage roles, enroll/revoke agents | Yes | No | No | No |
| Configure connector | Yes | No | No | No |
| Upload observations / heartbeat | No | No | No | Own identity only |
| Change device PIN / reset remotely | No | No | No | No |

Start with three human roles and a separate machine identity; employee self-service can be added later. Default deny, enforce authorization and object scope at the API, and test cross-scope access. Browser sessions use secure, HttpOnly cookies, appropriate SameSite settings, CSRF protection and bounded expiration. Account removal and role changes must invalidate access within a documented and tested interval.

### 6.2 Microsoft Entra integration

Use a single-tenant application registration with OIDC authorization code flow + PKCE, validated issuer/audience/tenant/signature/expiration, state and nonce. Use Entra app roles for the coarse role and CMS-managed department scope for fine-grained access. Conditional Access and MFA remain Entra policy controls.

Separate the interactive CMS sign-in application from the unattended Graph connector identity. Use certificate-based client credentials (or managed identity where applicable), admin consent and narrowly scoped read permissions. Do not expose Graph tokens or secrets to the browser or agent.

| Feature | Microsoft Graph v1.0 | Proposed application permission |
| --- | --- | --- |
| Directory sync | `GET /users` with selected fields | `User.Read.All` |
| Optional FIDO2 inventory | `GET /users/{id}/authentication/fido2Methods` | `UserAuthMethod-Passkey.Read.All` |
| Registration creation / deletion | Not enabled in pilot | None |

Use stable `(tenant_id, object_id)` identity rather than mutable UPN. Handle pagination, 429/Retry-After, failures, stale records, and deleted/disabled users. Restrict displayed/exported data to authorized scopes. Application permissions have tenant-wide reach; customer approval and connector isolation are required, and filtering within the CMS does not narrow the Graph token itself. Verify permissions in the target tenant and national cloud before enablement.

Physical serial numbers are not a documented standard property of the Graph FIDO2 method resource. Registration mapping requires a controlled issuance/registration workflow and evidence; do not automatically match on AAGUID or registration time alone. Store only required metadata; method IDs are sensitive identifiers and must not be confused with PINs or raw device credential IDs.

## 7. Security and privacy requirements

The existing portable MVP is a local prototype and must not be exposed as an enterprise web server. Enterprise use requires security hardening before deployment.

| Gate | Required control |
| --- | --- |
| SEC-01 | Local UI/API: loopback binding, session capability, Host/Origin validation, CSRF protection, static file allowlist and strict request validation |
| SEC-02 | Sensitive operations: disabled by default; approved adapter and safe PIN input required; no PIN in process arguments, environment, central requests, logs or storage |
| SEC-03 | Safe diagnostics: redact exceptions, command lines, raw output and sensitive identifiers; use structured error codes |
| SEC-04 | Device integrity: verified CLI provenance, fixed trusted executable path, operation lock, revalidate device binding, no automatic wrong-PIN retries |
| SEC-05 | Central API: HTTPS, independent agent authentication, revocation, rate limits, schema validation, server-side RBAC and scope |
| SEC-06 | Data protection: least-privileged DB roles, protected secrets, encrypted transport/backups, documented retention, audit integrity, privacy-aware exports |
| SEC-07 | Release: reproducible or traceable build, pinned dependencies, checksums/signatures, SBOM, third-party license review and test evidence |

### PIN release policy

The baseline's PIN-dependent inventory passes a PIN through an iKMcli command argument. Process monitoring and Windows audit policy can record arguments. Keeping the PIN out of SQLite is therefore not sufficient. Never weaken endpoint monitoring to accommodate this flow.

Preferred resolution: verify whether the supported vendor CLI or SDK provides a protected interactive input, stdin or authenticated local IPC mechanism. If unavailable, evaluate a supported CTAP2/SDK adapter separately. None of these interfaces is confirmed for the bundled CLI today. Even protected input is not a guarantee against a compromised endpoint.

**Fail closed:** if a safe, tested interface is unavailable, the enterprise build must reject PIN-dependent inventory at the backend, including direct API calls. Serial inventory and central lifecycle management remain fully independent. Do not place device PINs, private keys, OTP seeds, static passwords, raw CLI output or raw device credential IDs in central data or telemetry. Never allow a central server to request a device PIN.

RP-domain history can reveal employee activity. If added later, require explicit organization approval, clear notice, purpose limitation, scoped access, retention/deletion policy and applicable legal/privacy review. Device enumeration lists only discoverable credentials; an absent RP is not proof of revocation.

## 8. Minimal implementation strategy

Keep the existing HTML/JavaScript and Windows packaging approach. Extract device access into a narrow adapter rather than rewriting iKMcli integration. Add a central application with FastAPI, PostgreSQL, SQLAlchemy/Alembic and mature Microsoft authentication libraries. Use Docker Compose for the single-server pilot behind an HTTPS proxy; keep deployment choices configurable. These are proposed technologies, not dependencies already installed in the MVP.

```text
agent/                         # portable Windows endpoint
  device_adapter.py            # approved read-only device operations
  local_store.py               # SQLite migration and durable outbox
  sync_client.py               # enrollment and authenticated delivery
  local_api.py                 # hardened local UI/API
  index.html                   # reuse existing UI patterns
  build_portable.ps1
cms/                           # separate central application
  main.py
  inventory.py
  sync_api.py
  auth.py
  rbac.py
  audit.py
  database.py
  connectors/entra.py
shared/schemas.py
migrations/
tests/
deploy/compose.yml
```

### Milestones

| Milestone | Deliverable | Estimate (engineer-days) |
| --- | --- | ---: |
| P0 — hardening | Local security gates, disable PIN-dependent and device-write routes in enterprise mode | 4 |
| P1 — central inventory | Data model, lifecycle API, import/export | 6 |
| P1 — access control | Entra sign-in, scoped RBAC, central audit | 6 |
| P1 — endpoint sync | Enrollment, revocation, outbox, duplicate/conflict tests | 5 |
| P1 — directory | Graph user sync, stale/deleted account handling | 3 |
| P1 — pilot release | Integration tests, packaging, deployment, backup/restore | 5 |
| P2 — registration evidence | Optional Graph FIDO2 read-only inventory and evidence links | 3 |
| | **Core pilot / optional extended pilot** | **29 / 32** |

Indicative planning range: 25–40 engineer-days, not a delivery commitment. Excludes vendor CLI changes, external security testing, HA, formal certification, and production support. No PIN-dependent functionality is promised within this estimate. Central API routes must not be exposed before authentication and authorization are enforced.

## 9. Pilot acceptance criteria

Proposed lab: three Windows endpoints, ten physical keys, three human roles and one Entra test tenant. Use synthetic data and non-production credentials only. All items below are pending validation.

### Inventory and sync

- [ ] Same canonical serial across endpoints produces one asset; namespace/organization uniqueness is enforced by the DB.
- [ ] A successful online observation becomes visible centrally within 30 seconds under agreed test conditions.
- [ ] A 24-hour outage followed by reconnection delivers all queued observations exactly once in effect, including lost-ack retries.
- [ ] Stale/out-of-order events cannot overwrite assignments or regress last-seen time.
- [ ] Concurrent assignment updates detect stale versions; invalid lifecycle transitions are rejected.
- [ ] SQLite import is reconciled against source counts and conflict reports; no silent merges.

### Identity and authorization

- [ ] Unauthorized API calls return 401; authenticated but unauthorized requests return 403 (or scoped 404 where appropriate).
- [ ] Operators cannot read or modify out-of-scope assets; auditors cannot mutate records.
- [ ] Invalid/foreign-tenant tokens and missing app roles are rejected; disabled users and removed roles lose access within a tested, documented window.
- [ ] Agent credentials are individually revocable; revoked agents cannot upload; agents cannot invoke human administration endpoints.
- [ ] Entra directory sync handles pagination, throttling, renames, disabled/deleted users, failures and stale data.
- [ ] Optional FIDO2 inventory distinguishes provider observations from physical asset evidence; ambiguous matches stay unverified.

### Security and privacy

- [ ] Enterprise mode rejects PIN-dependent and unapproved device-write API requests when no safe implementation is enabled.
- [ ] If PIN inventory is enabled in a later release, test with a synthetic PIN and inspect process arguments, Windows audit, EDR, API responses, logs, telemetry, local/central databases and synchronization traffic; no PIN leakage in inspected surfaces.
- [ ] Wrong PIN never triggers automatic retries; concurrent operations and device hot-swap are handled safely if PIN features are enabled.
- [ ] Unauthorized loopback calls, cross-origin mutations and non-allowlisted file access are rejected.
- [ ] Invalid certificates, oversized requests, unknown sync fields and raw CLI payloads are rejected safely.
- [ ] Audit records attribute mutations to the correct actor, include outcome and cannot be altered by ordinary CMS administrators.

### Release and operations

- [ ] Clean, supported Windows workstation runs the approved portable build without installing Python; privilege and hardware prerequisites are documented.
- [ ] Test 1,000 synthetic assets and 10,000 events; paginated inventory API P95 < 2 seconds under an agreed, recorded load profile.
- [ ] Backup and restore to a clean central environment demonstrated; target pilot RPO 24h / RTO 4h, subject to customer agreement.
- [ ] Customer can deploy the central server using documented HTTPS and firewall configuration; database is not publicly reachable.
- [ ] CLI version, provenance, redistribution rights, dependency inventory and license notices reviewed; release artifacts and hashes verified.

## 10. Out of scope and publication status

Not a FIDO server, IAM replacement, remote hardware lock/reset system, universal credential inventory, private-key backup utility, or automated PIV/OTP provisioning service. Production readiness, hardware compatibility, cryptographic/security certification and vendor endorsement are not claimed.

The baseline README, central-manager draft and packaging script need reconciliation regarding third-party binary redistribution. Confirm the applicable Swissbit terms before distributing any package containing iKMcli; use customer-supplied CLI if redistribution rights are not established. The project itself must have an explicit license decision before it is described as open source or offered for redistribution. A public GitHub repository alone does not grant such permission.

Open validation items: exact bundled CLI version and supported PIN interfaces; Windows and USB/NFC compatibility; package-to-commit provenance; Entra tenant permissions; implementation/test results. No repository source, release or branch is changed by this roadmap.

## 11. References

- [Microsoft identity platform authorization code flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow)
- [Microsoft Entra application roles](https://learn.microsoft.com/en-us/entra/identity-platform/howto-add-app-roles-in-apps)
- [Microsoft Graph — List users](https://learn.microsoft.com/en-us/graph/api/user-list?view=graph-rest-1.0)
- [Microsoft Graph — List FIDO2 authentication methods](https://learn.microsoft.com/en-us/graph/api/fido2authenticationmethod-list?view=graph-rest-1.0)
- [Microsoft Graph — FIDO2 authentication method resource](https://learn.microsoft.com/en-us/graph/api/resources/fido2authenticationmethod?view=graph-rest-1.0)
- [Microsoft — Windows command-line process auditing](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/component-updates/command-line-process-auditing)
- [Swissbit download center](https://www.swissbit.com/en/my-swissbit/download-center)

---

## 繁體中文摘要

本專案定位為**企業實體安全金鑰生命週期管理平台（Hardware Security Key Lifecycle Management）**，並非 Swissbit 官方產品，也不取代 Entra ID 或 FIDO Server。

以 2026/11/30 免安裝版為基礎，保留 Windows EXE、iKMcli 裝置讀取、SQLite 與雙語介面。新增中央 Web/API、PostgreSQL、端點註冊與同步、角色權限、企業稽核、Entra SSO 與使用者目錄同步。第一階段採單一企業 Tenant、自架部署；端點僅回報核准的裝置中繼資料，中央負責資產指派與生命週期。Entra FIDO2 唯讀清冊作為選配擴充。

**安全原則：**PIN、私鑰、OTP 種子及靜態密碼不得進入中央系統。現有 PIN 命令列傳遞需改為經驗證的安全方式；未解決前，企業模式須在後端停用 PIN 盤點及未核准裝置寫入。不得停用 EDR 或安全稽核作為替代方案。實體序號不可單靠 AAGUID 與 Entra 註冊自動對應；遺失標記也不代表實體金鑰或登入憑證已停用。

**規劃工時：**核心企業 PoC 約 29 工程人日，含選配 Entra FIDO2 唯讀清冊約 32 工程人日；實際工期依實機驗證、原廠介面及授權結果調整。本文為待開發規格，所有驗收項目均尚未通過測試。
