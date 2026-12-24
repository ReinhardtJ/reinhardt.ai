#!/bin/bash
# omp (coding agent) and Tern (terminal server for the mobile and desktop apps), run directly on
# the host as the login user so omp can manage the server. Not a Coolify resource.
# Idempotent: safe to re-run. Run as that user, not root:  bash host/omp/setup.sh
#
# Afterwards (manual, see ../../README.md): enable lingering, log in to a model provider, pair devices.
set -euo pipefail

[ "$(id -u)" -ne 0 ] || { echo "run as the login user, not root"; exit 1; }
cd "$(dirname "$0")"

TAILNET_IP="$(tailscale ip -4)"
BIN="$HOME/.local/bin"
TERN_DIR="$HOME/.config/tern"
UNIT_DIR="$HOME/.config/systemd/user"

echo "== 1. Install Tern and omp (signed releases, into ~/.local)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
if [ ! -x "$BIN/tern" ]; then
  curl -fsSL https://stencil.so/tern.sh -o "$tmp/tern.sh"
  sh "$tmp/tern.sh"
fi
if [ ! -x "$BIN/omp" ]; then
  curl -fsSL https://omp.sh/install -o "$tmp/omp.sh"
  sh "$tmp/omp.sh"
fi

echo "== 2. omp approval rules (an existing config is kept)"
install -d -m 700 "$HOME/.omp" "$HOME/.omp/agent"
[ -e "$HOME/.omp/agent/config.yml" ] || install -m 600 config.yml "$HOME/.omp/agent/config.yml"

echo "== 3. Tern remote service, tailnet only"
install -d -m 700 "$TERN_DIR"
# Paired devices get their own key file, so their keys do not open sshd.
[ -e "$TERN_DIR/authorized_keys" ] || install -m 600 /dev/null "$TERN_DIR/authorized_keys"
[ -e "$UNIT_DIR/tern-remote.service" ] || "$BIN/tern" remote install --user
install -d "$UNIT_DIR/tern-remote.service.d"
cat > "$UNIT_DIR/tern-remote.service.d/tailnet.conf" <<CONF
# Written by host/omp/setup.sh: no relay, no public address discovery.
[Unit]
# The tailnet address may not exist yet at boot: keep retrying.
StartLimitIntervalSec=0

[Service]
ExecStart=
ExecStart=%h/.local/bin/tern remote serve --user --listen $TAILNET_IP:8376 --authorized-keys %h/.config/tern/authorized_keys --relay none --no-stun --no-portmap
Restart=always
RestartSec=5
CONF
systemctl --user daemon-reload
systemctl --user enable tern-remote.service
systemctl --user restart tern-remote.service

if [ "$(loginctl show-user "$USER" -p Linger --value)" != yes ]; then
  echo "   MISSING: sudo loginctl enable-linger $USER   (otherwise Tern stops at logout and does not start at boot)"
fi
echo "== done"
