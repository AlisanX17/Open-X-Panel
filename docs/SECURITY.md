# Security notes

- Passwords: PBKDF2-HMAC-SHA256 (310k iterations) with a random per-user salt; minimum 12 characters; unknown usernames take the same time as wrong passwords.
- Sessions: random token in an HttpOnly, SameSite=Strict, Secure cookie; only an HMAC digest is stored. Disabling a user, changing a role or resetting a password closes that user's sessions.
- CSRF: every state-changing API call must carry `X-Requested-With: OpenXPanel`.
- Login throttling per IP and per username (configurable). Real IP is read from `CF-Connecting-IP` when `TRUST_CF_HEADER=true`; the default is false; enable it only if every request arrives through Cloudflare. Throttling is process-local.
- RBAC: `admin` (everything) and `operator` (create/edit customers, plans, orders, payments; reports; own audit entries). Deletes, admin management, settings and the full audit log are admin-only.
- The last active main admin cannot be deleted, disabled or demoted.
- All SQL is parameterised. Search input is escaped for LIKE. CSV export neutralises spreadsheet formula injection.
- Audit log records logins, failures, all create/update/delete operations, password changes and settings changes. Passwords, tokens and logo data are never logged.
- سرویس پنل با کاربر غیر root (`openx`)، بدون capability و با `ProtectSystem=strict` در systemd اجرا می‌شود و فقط روی 127.0.0.1 گوش می‌دهد. دیتابیس در `/var/lib/openx/panel` است و پیش از هر migration در `backups/` پشتیبان گرفته می‌شود.
- The panel does not run shell commands or manage VPN/network services.
- Not included: MFA, distributed rate limiting. Put an additional access policy (e.g. Cloudflare Access) in front if the panel is public.


## نسخه ۲.۰.۰: agent و کانفیگ VPN
- agent با root اجرا می‌شود اما فقط روی Unix socket گوش می‌دهد (مالک کاربر سرویس پنل با مجوز 0600) و هر درخواست توکن ≥۳۲ نویسه دارد. توکن در `/etc/openx-agent/token` (مجوز 600) و `/etc/openx/panel.env` است.
- نام کلاینت فقط `[A-Za-z0-9_-]{1,32}` است و هیچ دستوری از طریق shell اجرا نمی‌شود.
- رابط مدیریت OpenVPN فقط روی 127.0.0.1 و با رمز است.
- فایل `.ovpn` شامل کلید خصوصی کاربر است؛ دانلود آن فقط برای مدیران واردشده است، با `Cache-Control: no-store`، و در Audit Log ثبت می‌شود.
- سرویس پنل بدون root و بدون capability اجرا می‌شود.


## Installer
- The pairing token contains the tunnel secret. Treat it as a password. Its 24h expiry is checked by the installer only; it cannot revoke a copied secret. To revoke, re-run the exit install with `OPENX_ROTATE_TOKEN=1` and then the relay install.
- The checksum in the token detects copy errors; it is not a signature.
- Secrets are passed through stdin or root-only files, never as process arguments.
- TLS uses DNS-01. The Cloudflare API token is requested without echo and stored only in `/etc/letsencrypt/openx-cloudflare.ini` with mode `0600`; Certbot receives only that file path in its process arguments. Create a token scoped to DNS edit on the panel's zone. Never use a global API key. The token is not written to installer logs, terminal output, or saved installer state.
- Manual DNS-01 does not support unattended renewal. Its renewal timer is disabled and the root-only `/usr/local/sbin/openx-manual-cert-renew` command must be run near expiry; an operator publishes each TXT value and confirms it in Certbot.
- DNS-01 needs no inbound TCP port 80. The panel HTTPS listening port is independent and remains configurable and required for users to reach the panel.
