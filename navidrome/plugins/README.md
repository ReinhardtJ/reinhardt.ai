# Navidrome plugins

Coolify deploys from `/navidrome` with **Preserve repository during deployment** enabled.
Compose mounts this directory read-only at `/opt/plugins` and sets `ND_PLUGINS_FOLDER`
to that path. Keep `/data/plugins` writable. NaviBeat creates its key-value store under
`/data/plugins/navibeat-mixes` when enabled. The store, permissions, settings and
playlists persist under `/data`.

## NaviBeat Mixes 0.9.35

The unmodified [release package](https://github.com/nenadjokic/navibeat-mixes/releases/download/v0.9.35/navibeat-mixes.ndp)
is the build for Navidrome 0.64 and newer.
[Corresponding source and build instructions](https://github.com/nenadjokic/navibeat-mixes/tree/v0.9.35)
· [GPL v3](navibeat-mixes.LICENSE)

Verify the package from this directory with `sha256sum -c SHA256SUMS`. For upgrades,
check Navidrome compatibility, compare the new checksum with the upstream release,
and update the package, checksum and source links together. Keep the filename
`navibeat-mixes.ndp` so Navidrome retains the plugin's identity.

After first deployment or a package change, open **Settings → Plugins → NaviBeat Mixes**,
review permissions, select the intended accounts and enable the plugin. On Navidrome
0.65.0, the CLI's `plugin edit --users` needs the user ID from `navidrome user list`.
It accepts a username but NaviBeat then finds no users. Wrapped sharing is off by
default. Mixes with fewer than ten eligible songs are skipped by default.
