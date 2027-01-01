#!/bin/bash
set -e

if [ -n "${STRIX_HOST_UID:-}" ] && [ "${STRIX_HOST_UID}" != "0" ] && [ "${STRIX_HOST_UID}" != "$(id -u)" ]; then
  exec sudo -E -- bash -c '
    set -e
    gid="${STRIX_HOST_GID:-$STRIX_HOST_UID}"
    old_uid="$1"
    old_gid="$2"
    export PATH="$3"
    shift 3
    sed -i "s|^pentester:x:${old_uid}:${old_gid}:|pentester:x:${STRIX_HOST_UID}:${gid}:|" /etc/passwd
    sed -i "s|^pentester:x:${old_gid}:|pentester:x:${gid}:|" /etc/group
    chown -R "${STRIX_HOST_UID}:${gid}" /home/pentester /app/certs
    chown "${STRIX_HOST_UID}:${gid}" /workspace
    exec setpriv --reuid "${STRIX_HOST_UID}" --regid "${gid}" --init-groups "$0" "$@"
  ' "$0" "$(id -u)" "$(id -g)" "$PATH" "$@"
fi

if [ "${STRIX_DISABLE_PROXY:-}" = "1" ]; then
  echo "Proxy disabled — skipping Caido and proxy configuration."
else

CAIDO_PORT=48080
CAIDO_LOG="/tmp/caido_startup.log"

if [ ! -f /app/certs/ca.p12 ]; then
  echo "ERROR: CA certificate file /app/certs/ca.p12 not found."
  exit 1
fi

# Caido enforces a Host allowlist (DNS-rebinding protection) and rejects requests
# whose Host header is a hostname it doesn't recognize. To reach Caido over a
# hostname (rather than an IP literal), set STRIX_CAIDO_ALLOWED_DOMAINS to a
# comma-separated list of hostnames to allow. Unset by default.
# See https://docs.caido.io/app/guides/domain_allowlist
CAIDO_UI_DOMAIN_ARGS=()
if [ -n "${STRIX_CAIDO_ALLOWED_DOMAINS:-}" ]; then
  IFS=',' read -ra _caido_domains <<< "${STRIX_CAIDO_ALLOWED_DOMAINS}"
  for _d in "${_caido_domains[@]}"; do
    [ -n "$_d" ] && CAIDO_UI_DOMAIN_ARGS+=(--ui-domain "$_d")
  done
fi

caido-cli --listen 0.0.0.0:${CAIDO_PORT} \
          --allow-guests \
          --no-logging \
          --no-sync \
          --no-open \
          "${CAIDO_UI_DOMAIN_ARGS[@]}" \
          --import-ca-cert /app/certs/ca.p12 \
          --import-ca-cert-pass "" > "$CAIDO_LOG" 2>&1 &

CAIDO_PID=$!
echo "Started Caido with PID $CAIDO_PID on port $CAIDO_PORT"

echo "Waiting for Caido API to be ready..."
CAIDO_READY=false
for i in {1..30}; do
  if ! kill -0 $CAIDO_PID 2>/dev/null; then
    echo "ERROR: Caido process died while waiting for API (iteration $i)."
    echo "=== Caido log ==="
    cat "$CAIDO_LOG" 2>/dev/null || echo "(no log available)"
    exit 1
  fi

  if curl -s -o /dev/null -w "%{http_code}" http://localhost:${CAIDO_PORT}/graphql/ | grep -qE "^(200|400)$"; then
    echo "Caido API is ready (attempt $i)."
    CAIDO_READY=true
    break
  fi
  sleep 1
done

if [ "$CAIDO_READY" = false ]; then
  echo "ERROR: Caido API did not become ready within 30 seconds."
  echo "Caido process status: $(kill -0 $CAIDO_PID 2>&1 && echo 'running' || echo 'dead')"
  echo "=== Caido log ==="
  cat "$CAIDO_LOG" 2>/dev/null || echo "(no log available)"
  exit 1
fi

sleep 2

echo "Caido is up — host bootstraps the guest token + project via the Python SDK."

echo "Configuring proxy settings..."

# Everything goes through Caido. Bulk scanners are the exception (see below):
# they overwhelm the single caido-cli process.
CAIDO_URL="http://127.0.0.1:${CAIDO_PORT}"
PROXY_VARS="AGENT_BROWSER_PROXY=${CAIDO_URL}
http_proxy=${CAIDO_URL}
https_proxy=${CAIDO_URL}
HTTP_PROXY=${CAIDO_URL}
HTTPS_PROXY=${CAIDO_URL}
ALL_PROXY=${CAIDO_URL}
NO_PROXY=localhost,127.0.0.1"

sudo tee /etc/wgetrc << EOF
use_proxy=yes
http_proxy=${CAIDO_URL}
https_proxy=${CAIDO_URL}
EOF

# Wrap each bulk scanner so it connects directly unless STRIX_PROXY_ALL=1.
# Their own proxy flags still work for a run that should be captured.
for scanner in ffuf nuclei httpx katana; do
  bin="$(command -v "$scanner" || true)"
  if [ -z "$bin" ] || [ -e "${bin}.real" ]; then
    continue
  fi
  sudo mv "$bin" "${bin}.real"
  sudo tee "$bin" > /dev/null << EOF
#!/bin/sh
if [ "\${STRIX_PROXY_ALL:-}" != "1" ]; then
  unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
fi
exec "${bin}.real" "\$@"
EOF
  sudo chmod 0755 "$bin"
done

{
  echo "$PROXY_VARS" | sed 's/^/export /'
  echo "export REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt"
  echo "export SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt"
} | sudo tee /etc/profile.d/proxy.sh

echo "$PROXY_VARS" | sudo tee /etc/environment

# Use POSIX `.` (not the bashism `source`) so these lines are safe when the rc
# files are read by a POSIX shell (e.g. `sh -lc`), which otherwise fails with
# "source: not found". `.` is understood by bash, zsh, and dash alike.
echo ". /etc/profile.d/proxy.sh" >> ~/.bashrc
echo ". /etc/profile.d/proxy.sh" >> ~/.zshrc

. /etc/profile.d/proxy.sh

echo "✅ Proxy configuration complete"

echo "Adding CA to browser trust store..."
sudo -u pentester mkdir -p /home/pentester/.pki/nssdb
sudo -u pentester certutil -N -d sql:/home/pentester/.pki/nssdb --empty-password
sudo -u pentester certutil -A -n "Testing Root CA" -t "C,," -i /app/certs/ca.crt -d sql:/home/pentester/.pki/nssdb
echo "✅ CA added to browser trust store"

fi

mkdir -p /workspace/.agent-browser-screenshots

if [ "${STRIX_SKIP_NUCLEI_UPDATE:-}" != "1" ] && command -v nuclei >/dev/null 2>&1; then
  (nuclei -ut -silent >/tmp/nuclei_update.log 2>&1 || true) &
fi

echo "✅ Container ready"

cd /workspace
exec "$@"
