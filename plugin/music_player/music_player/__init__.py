"""Music Player for Libre Panel: the song's Canvas video and its words in time.

A service keeps the playing track's lyrics (lrclib.net) and its Canvas (Spotify's
canvaz-cache endpoint) at hand; the `music_player_now` screen draws them.
Secrets are read from Libre Panel's private folder, never from config.toml.
"""
