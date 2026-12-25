#!/bin/bash
# Host setup for the server (Ubuntu 24.04, Docker, Tailscale, Coolify).
# Idempotent: safe to re-run. Run as root:  sudo STORAGEBOX_USER=uXXXXXX bash host/bootstrap.sh
#
# Prerequisites (manual, see ../README.md):
#   - Docker installed, Tailscale installed and logged in (`tailscale up`), key expiry disabled
#   - Coolify installed with the official install.sh AFTER step 3 of this script created the port override
#   - Storage Box SSH key placed at /srv/backrest/ssh/storagebox_ed25519 (from the password manager / new key)
#
# What this script does NOT manage: Coolify resources, secrets, Coolify's proxy config
# (paste ../coolify/proxy.docker-compose.yml into Coolify: Servers -> localhost -> Proxy).
set -euo pipefail

STORAGEBOX_USER="${STORAGEBOX_USER:?set STORAGEBOX_USER (e.g. u123456)}"
STORAGEBOX_HOST="${STORAGEBOX_HOST:-$STORAGEBOX_USER.your-storagebox.de}"

[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }

echo "== 1. Data layout"
install -d -m 755 /srv/data /srv/data/immich /srv/data/navidrome
install -d -m 700 /srv/backrest /srv/backrest/config /srv/backrest/data /srv/backrest/cache /srv/backrest/ssh
# Create this with the right owner up front: Docker would create a missing directory as root,
# and the container (user 1000) could then not write to it.
install -d -m 750 -o 1000 -g 1000 /srv/data/music-index
# Other service data dirs are created by the services themselves on first start.

echo "== 2. SSH hardening"
cat > /etc/ssh/sshd_config.d/10-no-password.conf <<'EOF'
# Key-only SSH. Daily access goes through Tailscale SSH; emergency access via the provider's rescue system.
PasswordAuthentication no
EOF
cat > /etc/ssh/sshd_config.d/20-coolify-root.conf <<'EOF'
# Coolify manages this host via root@host.docker.internal (key only).
# Root stays forbidden from everywhere else (PermitRootLogin no in sshd_config).
Match Address 127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8
    PermitRootLogin prohibit-password
Match all
EOF
sshd -t
systemctl reload ssh

echo "== 3. Coolify: dashboard ports on localhost only"
install -d /data/coolify/source
cat > /data/coolify/source/docker-compose.custom.yml <<'EOF'
services:
  coolify:
    ports: !override
      - "127.0.0.1:8000:8080"
      - "127.0.0.1:6001:6001"
      - "127.0.0.1:6002:6002"
EOF

echo "== 4. Tailnet-only access to the management UIs (tailscale serve, persists across reboots)"
if tailscale status >/dev/null 2>&1; then
  tailscale serve --bg --https=8443 http://127.0.0.1:8000   # Coolify dashboard (443 belongs to Traefik)
  tailscale serve --bg --https=6001 http://127.0.0.1:6001   # Coolify realtime (browser uses host:6001 when the URL has a port)
  tailscale serve --bg --https=6002 http://127.0.0.1:6002   # Coolify terminal
  tailscale serve --bg --https=9898 http://127.0.0.1:9898   # Backrest
  tailscale serve --bg --https=8765 http://127.0.0.1:8765   # Music Index
else
  echo "   tailscale not logged in, skipping (run 'tailscale up' and re-run this script)"
fi

echo "== 5. Backrest: SSH config for the Storage Box (restic sftp repository)"
cat > /srv/backrest/ssh/config <<EOF
Host storagebox
    HostName $STORAGEBOX_HOST
    User $STORAGEBOX_USER
    Port 23
    IdentityFile /root/.ssh/storagebox_ed25519
    IdentitiesOnly yes
    StrictHostKeyChecking yes
    ServerAliveInterval 60
    ServerAliveCountMax 240
EOF
if [ ! -s /srv/backrest/ssh/known_hosts ]; then
  ssh-keyscan -p 23 "$STORAGEBOX_HOST" 2>/dev/null > /srv/backrest/ssh/known_hosts
  echo "   known_hosts created via ssh-keyscan: compare fingerprints with the provider's documentation"
fi
chmod 600 /srv/backrest/ssh/config /srv/backrest/ssh/known_hosts
[ -f /srv/backrest/ssh/storagebox_ed25519 ] && chmod 600 /srv/backrest/ssh/storagebox_ed25519 \
  || echo "   MISSING: /srv/backrest/ssh/storagebox_ed25519"

echo "== done"
