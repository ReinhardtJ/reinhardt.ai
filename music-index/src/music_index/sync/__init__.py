"""Follow the music folder and the playlists of a music server.

`playlists` holds the rules and knows neither databases nor Navidrome. `navidrome`, `index`
and `state` are the adapters to the server and the catalog, and `service` runs one sync. Dependencies only point to `playlists`.
"""
