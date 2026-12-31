# Cycle 3 | Security and resume intake

Phase A remains open for deployment verification. Use synthetic data. Follow cycle2.md for local setup. Back up existing storage and run python main.py migrate as the database owner before restarting the API and worker. Migration 003 adds organization roles, tickets, renewal tokens and request counters. Migration 004 introduces audit signatures and PostgreSQL policies in scope.sql. SQLite uses service checks only.

## Accounts and permissions

Admins can create a custom role under Manage access, then invite an email using the exact role name. The three levels grant no bank access, read only, or read plus creation and intake. Built-in roles are reserved. Changing a custom role revokes its active sessions. Existing user reassignment, more granular permissions and SSO remain open.

Use the sign-in page recovery panel to request a reset or redeem an invitation. Both require a one-use code within 15 minutes and a password of at least 14 characters. Password reset revokes sessions and preserves an enrolled authenticator. The next login still needs MFA. In local mode without SMTP the code appears on the server terminal. Treat terminal access as privileged.

Session tokens expire after 15 minutes. A single-use refresh cookie rotates both tokens within a 30-minute renewal window and an eight-hour absolute limit. The UI checks for activity every ten minutes. Background timer throttling or competing tabs can require a new login. The API limits requests using database counters per IP and endpoint over 60 seconds, with five reset requests or 60 other auth attempts. Account lockout also applies. Validate proxy address handling and shared-office limits before rollout.

## Deployment controls

- Use TV_HTTPS=1 with actual TLS termination. This rejects HTTP, enables Secure cookies and HSTS, and requires SMTP configuration and a separate TV_AUDIT_KEY of at least 32 characters. Keep the default loopback host restriction for local use. Configure trusted hosts and proxy headers for a managed deployment. Never trust arbitrary forwarded headers.
- Configure TV_SMTP_HOST, TV_MAIL_FROM and optional TV_SMTP_PORT (587), TV_SMTP_USER and TV_SMTP_PASSWORD. STARTTLS certificate validation is required. Recovery always returns a generic message, but synchronous delivery can expose timing differences. Test delivery with a private mail sink before enabling outbound mail.
- Run the API under a non-owner PostgreSQL login without BYPASSRLS. api_role.sql describes the one-time grant setup in a dedicated database. Give only the API login that membership. Use separate migration and worker credentials. Policies apply to candidate and upload rows using transaction-local organization context. The local Compose database owner bypasses RLS. Do not promote it. The grants script has not been deployed.
- Supply the same independent TV_AUDIT_KEY to writers and run python main.py audit-check under a read-capable maintenance identity. Per-event signatures detect edits. Old unsigned records remain visible. Protection against wholesale deletion needs an independent immutable archive. Keep TECHVAULT_KEY separate for content encryption.

## Live scanning and parsing

On Windows set TV_SCAN_ENGINE to defender in the worker environment. Otherwise ClamAV remains the default. The Defender adapter creates an ephemeral plaintext copy in the local temp directory, disables automatic remediation for this scan only and requires a successful English clean verdict. Other responses block parsing. Use an encrypted local temp volume. Test via python check_live.py with a disposable database. Defender scanned the actual synthetic ZIP and its text member. The archive expanded and the member reached review. No malicious files were used. Live detection of a flagged sample and the ClamAV deployment are unverified.

See attributes.json for the 66 canonical keys, label aliases and recruitment fields restricted to explicit labels. The optional local model receives a constrained JSON schema. Rules work independently. All returned values carry a source substring, line number, offsets, method and an evidence label. Evidence labels are qualitative and uncalibrated. Unreported fields remain unknown. Exact substring matching cannot guarantee semantic accuracy. All results require human review. No automatic candidate mutation. Live model accuracy, ambiguous labels, repeated job histories and representative PDF and DOCX coverage still require evaluation.

## Evidence

- SQLite ran 20 tests with 19 passes and one PostgreSQL-only skip. Temporary PostgreSQL 19 ran all 20 successfully, including restricted-reader scope and migration reruns.
- Two additional mocked SMTP and model contract tests passed separately alongside the scanner protocol test. SMTP failure did not send mail. No live model was available. The 66-field test checks labeled fixture coverage and offsets only.
- Headless Edge passed sign-in, candidate creation, queueing and logout. New administration and recovery paths were exercised through API tests. Browser tests for those panels remain open.
- JavaScript syntax and Ruff F/I checks passed. Docker, PostgreSQL 16, live TLS and email, independent security assessment, external audit retention and full CI remain unverified. No release acceptance recorded.
