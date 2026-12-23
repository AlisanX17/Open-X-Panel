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

ask_dns_provider(){
  local default
  default="$(state_get DNS_PROVIDER)"; [[ -n "$default" ]] || default=cloudflare
  say "DNS-01 publishes a TXT record at the DNS provider. It does not use inbound TCP port 80. The panel HTTPS port remains separately required."
  ask DNS_PROVIDER "DNS provider (cloudflare API or manual TXT)" "$default"
  case "$DNS_PROVIDER" in
    cloudflare)
      ask CF_API_TOKEN "Cloudflare API token (Zone:DNS:Edit for this zone only; hidden)" "" secret
      [[ -n "$CF_API_TOKEN" ]] || die "A Cloudflare API token is required."
      ;;
    manual) CF_API_TOKEN="" ;;
    *) die "Choose cloudflare or manual." ;;
  esac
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
  local kind="$1" https_port="${HTTPS_PORT:-443}"
  cat <<NGINX
# Managed by Open X Panel installer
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
  local kind="$1" cert="$R/etc/letsencrypt/live/$DOMAIN/fullchain.pem" cred="$R/etc/letsencrypt/openx-cloudflare.ini"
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
  [[ -s "$cert" && "$authenticator" == "dns-cloudflare" && "$DNS_PROVIDER" == cloudflare ]] || \
    [[ -s "$cert" && "$authenticator" == "manual" && "$DNS_PROVIDER" == manual ]] || issue=yes
  if [[ "$DNS_PROVIDER" == cloudflare ]]; then
    printf 'dns_cloudflare_api_token = %s\n' "$CF_API_TOKEN" | write_file "$cred" 600
    unset CF_API_TOKEN
    chmod 600 "$cred"
  fi
  if [[ "$issue" == yes ]]; then
    say "Requesting the SSL certificate for $DOMAIN"
    local -a args=(certonly --agree-tos --preferred-challenges dns -d "$DOMAIN")
    [[ ! -s "$cert" ]] || args+=(--force-renewal)
    if [[ -n "$EMAIL" ]]; then args+=(--email "$EMAIL"); else args+=(--register-unsafely-without-email); fi
    if [[ "$DNS_PROVIDER" == cloudflare ]]; then
      args+=(--non-interactive)
      args+=(--authenticator dns-cloudflare --dns-cloudflare-credentials "$cred" --dns-cloudflare-propagation-seconds 60)
      certbot "${args[@]}" || die "DNS-01 failed. Check the narrowly scoped API token, zone access, DNS delegation and propagation."
    else
      say "Certbot will display a _acme-challenge TXT name and value. Add it at your DNS provider, wait for propagation, then press Enter in Certbot."
      args+=(--manual --preferred-challenges dns --manual-public-ip-logging-ok)
      certbot "${args[@]}" || die "Manual DNS-01 failed. Check the TXT name/value and DNS propagation, then retry."
    fi
  fi
  if [[ "$DNS_PROVIDER" == cloudflare ]]; then
    systemctl enable --now certbot.timer >/dev/null 2>&1 || die "Could not enable Certbot's automatic renewal timer."
    txn_backup "$R/usr/local/sbin/openx-manual-cert-renew"; rm -f "$R/usr/local/sbin/openx-manual-cert-renew"
  else
    systemctl disable --now certbot.timer >/dev/null 2>&1 || true
    printf '#!/bin/sh\nset -eu\nexec certbot certonly --manual --preferred-challenges dns --manual-public-ip-logging-ok --keep-until-expiring -d %q\n' "$DOMAIN" | write_file "$R/usr/local/sbin/openx-manual-cert-renew" 700
  fi
  printf '#!/bin/sh\nsystemctl reload nginx\n' | write_file "$R/etc/letsencrypt/renewal-hooks/deploy/openx-reload.sh" 755
  render_site "$kind" https | write_file "$SITE" 644
  nginx_apply
  state_set DOMAIN "$DOMAIN"
  state_set DNS_PROVIDER "$DNS_PROVIDER"
}
