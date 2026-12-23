# shellcheck shell=bash
# Nginx site + Let's Encrypt. The domain is used for TLS only; it never touches the tunnel.
SITE="$R/etc/nginx/sites-available/openx.conf"
SITE_LINK="$R/etc/nginx/sites-enabled/openx.conf"
ACME_ROOT="$R/var/www/openx-acme"
OLD_LINK="$R/etc/nginx/sites-enabled/open-x-panel" # site of the former Docker installer

ask_domain(){
  ask DOMAIN "Domain for the panel on this relay server (used for HTTPS)" "$(state_get DOMAIN)"
  valid_domain "$DOMAIN" || die "Invalid domain."
  ask EMAIL "Let's Encrypt email (optional)" ""
}

check_dns(){
  local found found6
  found="$(getent ahostsv4 "$DOMAIN" | awk '{print $1}' | sort -u | tr '\n' ' ' || true)"
  [[ " $found " == *" $SELF_IP "* ]] && return 0
  warn "$DOMAIN resolves to '${found:-nothing}', not to $SELF_IP."
  found6="$(getent ahostsv6 "$DOMAIN" | awk '{print $1}' | sort -u | tr '\n' ' ' || true)"
  [[ -z "$found6" ]] || warn "$DOMAIN also has IPv6 answers: $found6 (remove stale AAAA records unless IPv6 reaches this server)."
  confirm IGNORE_DNS "Continue anyway?" || die "Fix the DNS A record and run again."
}

check_acme_http(){
  local token="openx-acme-check-$$" body="$ACME_ROOT/.well-known/acme-challenge/openx-acme-check-$$" response="" listeners="" attempt
  install -d -m 755 "$(dirname "$body")"
  printf '%s' "$token" >"$body"
  for attempt in {1..5}; do
    response="$(curl --noproxy '*' -sS --max-time 5 -H "Host: $DOMAIN" "http://127.0.0.1/.well-known/acme-challenge/$token" 2>&1 || true)"
    [[ "$response" != "$token" ]] || { rm -f "$body"; say "Local HTTP-01 webroot check passed; the certificate authority must reach this server on TCP port 80."; return 0; }
    sleep 0.2
  done
  rm -f "$body"
  listeners="$(ss -H -lntp 'sport = :80' 2>/dev/null || true)"
  warn "The local ACME probe did not return its test file (${response:0:160}). Port 80 listeners: ${listeners:-none}."
  warn "Continuing to Certbot; the certificate authority's external HTTP-01 check is authoritative."
}

nginx_apply(){ nginx -t >/dev/null 2>&1 || { nginx -t >&2 || true; die "Nginx rejected the configuration."; }; systemctl reload nginx; }
nginx_restore(){ nginx -t && systemctl reload nginx; }

domain_taken(){ # another enabled site already uses this server_name
  nginx -T 2>/dev/null | awk -v d="$DOMAIN" '
    /^# configuration file /{f=$4}
    $1=="server_name"{for(i=2;i<=NF;i++){n=$i; sub(";","",n); if(n==d && f !~ /openx\.conf|open-x-panel/) found=1}}
    END{exit !found}'
}

listen_on(){ # IPv4, plus IPv6 when the host has it: Let's Encrypt prefers an AAAA record
  printf '    listen %s;\n' "$*"
  if [[ -e "${OPENX_IF_INET6:-/proc/net/if_inet6}" ]]; then printf '    listen [::]:%s;\n' "$*"; fi
}

render_site(){ # render_site static|panel http|https
  local kind="$1" tls="$2" https_port="${HTTPS_PORT:-443}" suffix=""
  [[ "$https_port" == 443 ]] || suffix=":$https_port"
  cat <<NGINX
# Managed by Open X Panel installer
server {
$(listen_on 80)
    server_name $DOMAIN;
    location ^~ /.well-known/acme-challenge/ { root $ACME_ROOT; }
NGINX
  if [[ "$tls" == http ]]; then printf '    location / { return 404; }\n}\n'; return; fi
  cat <<NGINX
    location / { return 301 https://\$host$suffix\$request_uri; }
}
server {
$(listen_on "$https_port ssl http2")
    server_name $DOMAIN;
    ssl_certificate $R/etc/letsencrypt/live/$DOMAIN/fullchain.pem;
    ssl_certificate_key $R/etc/letsencrypt/live/$DOMAIN/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    server_tokens off;
    add_header Strict-Transport-Security "max-age=31536000" always;
NGINX
  if [[ "$kind" == static ]]; then
    printf '    location / { default_type text/plain; return 200 "OK\\n"; }\n}\n'; return
  fi
  cat <<NGINX
    client_max_body_size 10m;
    root $APP/current/web;
    index index.html;
    location /api/ {
        proxy_pass http://127.0.0.1:$API_PORT;
        proxy_http_version 1.1;
        proxy_set_header Host \$http_host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_connect_timeout 15s;
        proxy_send_timeout 1000s;
        proxy_read_timeout 1000s;
    }
    location ~ /\\. { deny all; }
    location / {
        add_header Strict-Transport-Security "max-age=31536000" always;
        add_header X-Content-Type-Options nosniff always;
        add_header X-Frame-Options DENY always;
        add_header Referrer-Policy same-origin always;
        try_files \$uri \$uri/ /index.html;
    }
}
NGINX
}

configure_site(){ # configure_site static|panel
  local kind="$1" cert="$R/etc/letsencrypt/live/$DOMAIN/fullchain.pem"
  local renewal="$R/etc/letsencrypt/renewal/$DOMAIN.conf" authenticator="" issue=no
  if domain_taken; then die "$DOMAIN is already served by another Nginx site."; fi
  txn_post nginx_restore
  txn_backup "$SITE"; txn_backup "$SITE_LINK"
  if [[ -L "$OLD_LINK" ]]; then txn_backup "$OLD_LINK"; rm -f "$OLD_LINK"; fi
  if [[ -L "$R/etc/nginx/sites-enabled/default" ]]; then
    txn_backup "$R/etc/nginx/sites-enabled/default"; rm -f "$R/etc/nginx/sites-enabled/default"
  fi
  install -d -m 755 "$ACME_ROOT"; install -d "$(dirname "$SITE_LINK")" "$(dirname "$SITE")"
  systemctl enable --now nginx >/dev/null
  ln -sfn "$SITE" "$SITE_LINK"
  if [[ -f "$renewal" ]]; then authenticator="$(sed -n 's/^authenticator = //p' "$renewal" | head -n1)"; fi
  [[ -s "$cert" && "$authenticator" == webroot ]] || issue=yes
  if [[ "$issue" == yes ]]; then
    render_site "$kind" http | write_file "$SITE" 644
    nginx_apply
    check_acme_http
    say "Requesting the SSL certificate for $DOMAIN"
    local -a args=(certonly --webroot -w "$ACME_ROOT" -d "$DOMAIN" --non-interactive --agree-tos --keep-until-expiring)
    [[ ! -s "$cert" ]] || args+=(--force-renewal)
    if [[ -n "$EMAIL" ]]; then args+=(--email "$EMAIL"); else args+=(--register-unsafely-without-email); fi
    certbot "${args[@]}" || die "HTTP-01 failed. Check that the domain resolves to this server and inbound TCP port 80 reaches it."
  fi
  txn_backup "$R/etc/letsencrypt/openx-cloudflare.ini"; rm -f "$R/etc/letsencrypt/openx-cloudflare.ini"
  txn_backup "$R/usr/local/sbin/openx-manual-cert-renew"; rm -f "$R/usr/local/sbin/openx-manual-cert-renew"
  printf '#!/bin/sh\nsystemctl reload nginx\n' | write_file "$R/etc/letsencrypt/renewal-hooks/deploy/openx-reload.sh" 755
  render_site "$kind" https | write_file "$SITE" 644
  nginx_apply
  systemctl enable --now certbot.timer >/dev/null 2>&1 || die "Could not enable Certbot's automatic renewal timer."
  state_set DOMAIN "$DOMAIN"
}
