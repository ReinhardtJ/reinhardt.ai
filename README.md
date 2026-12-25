# reinhardt.ai

Infrastructure for [reinhardt.ai](https://reinhardt.ai) and self-hosted services on a single VPS
(Ubuntu 24.04, arm64), managed with [Coolify](https://coolify.io).
Everything except secrets is declared in this repo; Coolify only points at it.

## Services

| Service | Directory | Public URL | Notes |
|---|---|---|---|
| Website (Obsidian Publish) | `obsidian-proxy/` | https://reinhardt.ai | nginx in front of Obsidian Publish, config baked into the image |
| Immich | `immich/` | https://immich.reinhardt.ai | photo library, pinned release, see compose header for upgrades |
| Navidrome | `navidrome/` | https://navidrome.reinhardt.ai | music server |
| Backrest | `backrest/` | tailnet only (`:9898`) | restic backups of `/srv/data` and `/data/coolify` to an SFTP Storage Box |
| Music Index | `music-index/` | tailnet only (`:8765`) | read-only catalog of the music collection (Python, SQLite, Svelte), see [its README](music-index/README.md) |

Management and private UIs (Coolify dashboard, Backrest, Music Index) are never public: they listen on `127.0.0.1` and are published
into the tailnet with `tailscale serve`.

**omp and Tern** run directly on the host as the login user, not in Coolify, because omp manages the server itself.
Tern (UDP 8376, tailnet address only) serves omp and shell sessions to the Tern apps; Tailscale SSH works as well.
Setup and approval rules are in `host/omp/`.

`archive/` holds retired stacks (AFFiNE, Khoj) for reference. They are not deployed.

## How it fits together

- **Routing and TLS:** Coolify's Traefik proxy. Domains are declared as Traefik labels in each compose file;
  the domain field in Coolify stays empty. Certificates come from Let's Encrypt (`certresolver=letsencrypt`).
- **Data:** bind mounts under `/srv/data/<service>`, outside of this repo.
- **Config files:** baked into images via a `Dockerfile`. Navidrome uses the official image and mounts
  [plugins from Git](navidrome/plugins/) read-only. Enable **Preserve repository during deployment**
  in Coolify under General → Build pipeline for this resource.
- **Health:** every service has a healthcheck, Coolify shows healthy/unhealthy and notifies via Telegram.
- **Backups:** Backrest runs restic nightly at 04:00 (prune/check weekly). Immich and Navidrome write consistent
  database dumps before that (Immich: daily DB dump into `library/backups`, Navidrome: 03:30),
  Coolify backs up its own database at 03:00. The Music Index has no dump: Backrest uploads its live SQLite file
  directly. That is safe as long as nothing writes to it meanwhile, so do not run imports or edits around 04:00.
- **Host setup:** `host/bootstrap.sh` (SSH hardening, port lockdown, `tailscale serve`, directory layout).
- **Proxy config:** `coolify/proxy.docker-compose.yml` is a reference copy of Coolify's Traefik config
  (adds a 1 h read timeout so large Immich uploads do not fail with 502).

## Rebuild from scratch

1. Install Docker and Tailscale, `tailscale up`, disable key expiry for the host in the Tailscale admin console.
2. `sudo STORAGEBOX_USER=<user> bash host/bootstrap.sh`
3. Install Coolify with the official `install.sh` (the port override from step 2 is picked up automatically).
   Afterwards: create the admin account, enable auto-update, Telegram notifications, daily instance backup (local).
4. Coolify → Servers → localhost → Proxy: paste `coolify/proxy.docker-compose.yml`, restart the proxy.
5. Put the Storage Box SSH key at `/srv/backrest/ssh/storagebox_ed25519`.
6. Deploy Backrest (step 7), recreate its repository as in `backrest/config.example.json`,
   restore `/srv/data` and `/data/coolify/backups` from the latest snapshot.
7. For each service create a Coolify resource: *Git repository* (public, this repo, branch `master`),
   build pack *Docker Compose*, *Build settings → Base directory* `/<service>`, no domain. Set the secrets below, deploy.
8. omp and Tern: `bash host/omp/setup.sh` as the login user, then `sudo loginctl enable-linger <user>`.
   Start `omp` and log in to a model provider, pair a phone with `tern remote pair`.

## Secrets (stored in the password manager, set in Coolify / Backrest UI)

| Where | Name |
|---|---|
| Coolify: immich | `DB_PASSWORD` (letters and digits only) |
| Coolify: navidrome | `LASTFM_APIKEY`, `LASTFM_SECRET` |
| Coolify: music-index | `MUSIC_UI_HOST` (not secret: the host's tailnet DNS name) |
| Coolify | admin login, `/data/coolify/source/.env` (contains `APP_KEY`) |
| Backrest | UI login, restic repository password, Telegram bot token |
| Host | Storage Box SSH key |
