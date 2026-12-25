"""Spotify Canvas + synced lyrics for Libre Panel.

A service keeps the playing track's lyrics (lrclib.net) and its Canvas (Spotify's
canvaz-cache endpoint) at hand; the `spotify_canvas_now` screen draws them.
Secrets are read from Libre Panel's private folder, never from config.toml.
"""
