"""Follow the music folder, and the playlists and listening data of a music server.

`rules` decides and knows neither databases nor Navidrome. `navidrome` is the adapter to the
server, `index`, `listening` and `state` are those to the catalog, and `service` runs one sync.
Dependencies only point to `rules`.
"""
