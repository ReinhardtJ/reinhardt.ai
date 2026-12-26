"""Follow the music folder and the playlists of a music server.

`playlists` holds the rules and knows neither databases nor Navidrome. `navidrome` and `index` are
the adapters on both sides, and `service` runs one sync. Dependencies only point to `playlists`.
"""
