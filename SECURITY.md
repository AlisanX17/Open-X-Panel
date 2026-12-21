# Security notes

- Passwords: PBKDF2-HMAC-SHA256 (310k iterations) with a random per-user salt; minimum 12 characters; unknown usernames take the same time as wrong passwords.
- Sessions: random token in an HttpOnly, SameSite=Strict, Secure cookie; only an HMAC digest is stored. Disabling a user, changing a role or resetting a password closes that user's sessions.
- CSRF: every state-changing API call must carry `X-Requested-With: OpenXPanel`.
- Login throttling per IP and per username (configurable). Real IP is read from `CF-Connecting-IP` when `TRUST_CF_HEADER=true`; keep the API reachable only through Cloudflare Tunnel/loopback so the header cannot be spoofed. Throttling is process-local.
- RBAC: `admin` (everything) and `operator` (create/edit customers, plans, orders, payments; reports; own audit entries). Deletes, admin management, settings and the full audit log are admin-only.
- The last active main admin cannot be deleted, disabled or demoted.
- All SQL is parameterised. Search input is escaped for LIKE. CSV export neutralises spreadsheet formula injection.
- Audit log records logins, failures, all create/update/delete operations, password changes and settings changes. Passwords, tokens and logo data are never logged.
- The container runs as non-root with a read-only filesystem and no capabilities; the database is on the `openx-data` volume. A consistent backup is written to `/data/backups` before each migration.
- The panel does not run shell commands or manage VPN/network services.
- Not included: MFA, distributed rate limiting. Put an additional access policy (e.g. Cloudflare Access) in front if the panel is public.


## نسخه ۲.۰.۰: agent و کانفیگ VPN
- agent با root اجرا می‌شود اما فقط روی Unix socket گوش می‌دهد (مالک uid 10001 با مجوز 0600) و هر درخواست توکن ≥۳۲ نویسه دارد. توکن در `/etc/openx-agent/token` (مجوز 600) و `.env` است.
- نام کلاینت فقط `[A-Za-z0-9_-]{1,32}` است و هیچ دستوری از طریق shell اجرا نمی‌شود.
- رابط مدیریت OpenVPN فقط روی 127.0.0.1 و با رمز است.
- فایل `.ovpn` شامل کلید خصوصی کاربر است؛ دانلود آن فقط برای مدیران واردشده است، با `Cache-Control: no-store`، و در Audit Log ثبت می‌شود.
- کانتینر پنل همچنان بدون root، `read_only` و با `cap_drop: ALL` اجرا می‌شود.
