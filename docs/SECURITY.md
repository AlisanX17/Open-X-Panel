# Security notes

- The API exposes read-only host resource metrics only. It does not execute shell commands, manage network services, or provision VPN users/configurations.
- Keep `.env` outside version control. Never commit passwords, tokens, cookies, or database files.
- Use HTTPS in production and keep `COOKIE_SECURE=true`.
- Restrict `ALLOWED_HOSTS` to the exact hostnames used by your reverse proxy.
- Put the API behind a reverse proxy with TLS and an additional network access policy.
- Back up the persistent `openx-data` volume before upgrades.
- The initial admin password is supplied through the environment and is never written to the database.
- Login throttling is process-local; use an upstream rate limiter if deploying multiple API replicas.
- This starter does not yet include MFA, password rotation UI, or multi-admin roles. Do not expose it publicly until deployment-specific security review is complete.
