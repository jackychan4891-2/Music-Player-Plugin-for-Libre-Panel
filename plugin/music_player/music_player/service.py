"""The service: watches what is playing, gets the lyrics and the Canvas, opens the theme.

One worker per track so a slow network never holds up the panel: the lyrics and
the Canvas arrive on their own and the screen draws whatever is ready.
"""

from __future__ import annotations

import shutil
import threading
import urllib.request
from pathlib import Path

from libre_panel.plugins import Service

from . import canvas as canvas_api
from . import lights
from . import lyrics as lyrics_api
from . import store
from .secrets import read_secrets

THEME = "music-player"
IDLE_SECONDS = 30.0  # (a paused Spotify is still a song people want to see, for a while)


class MusicPlayerService(Service):
    name = "music_player"
    api = 1
    options = {
        "fps": ("int", 12),
        "size": ("int", 432),
        "canvas": ("bool", True),
        "lyrics": ("bool", True),
        "lyrics_sources": ("list", ["lrclib", "netease"]),
        "theme": ("bool", True),
        "ring": ("bool", True),
    }

    def __init__(self, host, options):
        super().__init__(host, options)
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._track: tuple[str, str, int] | None = None
        self._last_seen = 0.0
        self._taken = False
        self._given_up = False  # (a theme picked in the app: the takeover stays off)
        self._chosen = ""  # (what config.toml asked for when the theme was taken)
        self._config_at = 0.0  # (the file's age, so only a real change is read)
        self._line = ""
        self._source = ""  # (which site the words came from)
        self._ring = lights.Ring()
        self._ring_color: tuple[int, int, int] | None = None
        self._ring_at = 0.0

    # -- the service lifecycle ----------------------------------------------------------------

    def start(self) -> None:
        self.host.want("media.*")
        self._stop.clear()
        threading.Thread(target=self._loop, name="music-player", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        if self._worker:
            self._worker.join(timeout=1.0)
        store.clear_canvas()
        store.clear_lyrics()
        self._ring.hide(self.host.log)
        self._ring_color, self._ring_at = None, 0.0
        if self._taken:
            self.host.restore_theme()
            self._taken = False

    def summary(self):
        song = self._track
        ready = store.canvas()
        words = (store.lyrics() or {}).get("lines") or []
        return {
            "track": f"{song[0]} — {song[1]}" if song else "",
            "canvas": f"{len(ready['blobs'])} frames" if ready else "none",
            "lyrics": f"{len(words)} lines from {self._source}" if words else "none",
            "theme": THEME if self._taken else ("picked over" if self._given_up else "off"),
        }

    # -- watching -------------------------------------------------------------------------------

    def _loop(self) -> None:
        while not self._stop.is_set():
            snapshot = self.host.snapshot()
            if snapshot is None:
                self._stop.wait(1.0)
                continue

            title = str(snapshot.value("media.title") or "")
            artist = str(snapshot.value("media.artist") or "")
            state = str(snapshot.value("media.state") or "")
            duration = snapshot.value("media.duration")
            seconds = int(round(float(duration))) if isinstance(duration, (int, float)) else 0

            if title and state == "Playing":
                self._last_seen = _now()
                track = (title, artist, seconds)
                if track != self._track:
                    self._track = track
                    self._begin(title, artist, str(snapshot.value("media.album") or ""), seconds, track)
                self._take()
            else:
                if title and self._track == (title, artist, seconds):
                    self._last_seen = _now()
                if self._taken and _now() - self._last_seen > IDLE_SECONDS:
                    self._release()

            self._watch_choice()
            self._publish_line(snapshot)
            self._publish_ring()
            self._stop.wait(0.25)

    def _take(self) -> None:
        if self._taken or self._given_up or not self.options.get("theme", True):
            return
        self._taken = True
        self._remember_choice()
        self.host.show_theme(THEME, "fade")

    def _remember_choice(self) -> None:
        """What the app itself was told to show, so a later change of it is noticed."""
        path = lights.config_file()
        self._chosen = _theme_in(path)
        try:
            self._config_at = path.stat().st_mtime
        except OSError:
            self._config_at = 0.0

    def _watch_choice(self) -> None:
        """A theme picked in the app is what its owner wants: let go, and stay gone.

        A service's theme request outranks ``theme = "..."`` in config.toml, which is
        where the app's own picker writes (``rust/app/src/mainloop.rs``), so without
        this the panel never moves again. Picking ``Music Player`` there, or restarting,
        brings the takeover back.
        """
        path = lights.config_file()
        try:
            stamp = path.stat().st_mtime
        except OSError:
            return
        if stamp == self._config_at:
            return
        self._config_at = stamp
        said = _theme_in(path)
        if not said or said == self._chosen:
            return  # (the ring's own writes, and a config touched for another reason)
        self._chosen = said
        if said == THEME:
            self._given_up = False
            return
        if not self._taken:
            return
        self._given_up = True
        self.host.log.info("theme: the app asks for %s — the takeover lets go" % said)
        self._release()

    def _release(self) -> None:
        if not self._taken:
            return
        self._taken = False
        self._ring.hide(self.host.log)
        self._ring_color, self._ring_at = None, 0.0
        self.host.restore_theme("fade")

    # -- the ring -------------------------------------------------------------------------------

    def _publish_ring(self) -> None:
        """The LEDs in the colour the screen is painting, while the theme is up."""
        if not self.options.get("ring", True) or not self._taken:
            return
        color = store.backdrop()
        if color is None:
            return
        last = self._ring_color
        # A new colour is worth a config write and the ring's restart; a shade off it is not.
        if last is not None and max(abs(a - b) for a, b in zip(color, last)) < 10:
            return
        if last is not None and _now() - self._ring_at < 8.0:
            return
        if self._ring.show(color, self.host.log):
            self._ring_color, self._ring_at = color, _now()
            self.host.log.info("ring: the backdrop colour")

    # -- one track ------------------------------------------------------------------------------

    def _begin(self, title, artist, album, duration, track) -> None:
        store.clear_canvas()
        store.clear_lyrics()
        self._source = ""
        self.host.publish_state("music_player.now", {"title": title, "artist": artist, "album": album, "duration": duration})
        self.host.publish("music_player.canvas", "", "", "Canvas")
        self._worker = threading.Thread(
            target=self._gather, args=(title, artist, album, duration, track), daemon=True
        )
        self._worker.start()

    def _gather(self, title, artist, album, duration, track) -> None:
        keys = read_secrets()
        data = self.host.data_dir
        if self.options.get("lyrics", True):
            try:
                source, lines = lyrics_api.find(
                    title, artist, album, duration or None,
                    sources=tuple(self.options.get("lyrics_sources") or ()),
                    cache=data / "lyrics", log=self.host.log,
                )
            except Exception as error:
                self.host.log.info("lyrics failed: %s" % error)
                source, lines = "", []
            if self._track != track or self._stop.is_set():
                return
            self._source = source
            if lines:
                self.host.log.info("lyrics: %s, %d lines" % (source, len(lines)))
                store.set_lyrics(track, lines, title, artist)
                self.host.publish_state(
                    "music_player.lyrics", [[line[0], line[1]] for line in lines if line[1]]
                )
            else:
                self.host.log.info("no synced lyrics for %s — %s" % (artist, title))

        if not self.options.get("canvas", True) or not keys.get("sp_dc"):
            return
        token = canvas_api.desktop_token(keys["sp_dc"], data / "token.json", self.host.log)
        if not token or self._track != track or self._stop.is_set():
            return

        uri = canvas_api.search_uri(
            title, artist, float(duration or 0), keys, data / "tracks", self.host.log
        )
        if not uri or self._track != track or self._stop.is_set():
            return

        url = canvas_api.canvas_url(uri, token, self.host.log)
        if not url or self._track != track or self._stop.is_set():
            return

        fps = max(4, min(30, int(self.options.get("fps") or 12)))
        size = max(64, int(self.options.get("size") or 432))
        out = canvas_api.frames_dir(data, uri, fps, size)
        ffmpeg = canvas_api.ffmpeg_path()

        if not self._ready(out, fps, size):
            if not ffmpeg:
                self.host.log.warning("canvas: no ffmpeg to decode the video")
                return
            video = data / "canvas" / f"{uri.replace(':', '_')}.mp4"
            if not self._download(url, video):
                self.host.log.info("canvas: the video did not download")
                return
            made, seconds = canvas_api.extract(video, out, fps, size, ffmpeg)
            video.unlink(missing_ok=True)
            if not made:
                self.host.log.info("canvas: the video did not decode")
                return
            self._prune(data, keep=5)

        blobs = [path.read_bytes() for path in sorted(out.glob("f-*.jpg"))]
        if self._track != track or self._stop.is_set():
            return
        store.set_canvas(uri, fps, blobs, len(blobs) / float(fps))
        self.host.publish("music_player.canvas", len(blobs), "frames", "Canvas")
        self.host.publish_state("music_player.canvas", {"uri": uri, "frames": len(blobs), "fps": fps})

    def _ready(self, out: Path, fps: int, size: int) -> bool:
        """Frames decoded earlier for this track, still on disk (a restart is instant)."""
        if not out.is_dir():
            return False
        first = out / "f-001.jpg"
        if not first.exists():
            return False
        try:
            blobs = [path.read_bytes() for path in sorted(out.glob("f-*.jpg"))]
        except Exception:
            return False
        store.set_canvas(out.name, fps, blobs, len(blobs) / float(fps))
        return True

    def _download(self, url: str, target: Path) -> bool:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            request = urllib.request.Request(url, headers={"User-Agent": canvas_api.CLIENT})
            with urllib.request.urlopen(request, timeout=20) as answer:
                data = target.with_suffix(".part")
                data.write_bytes(answer.read())
                data.replace(target)
            return target.stat().st_size > 1024
        except Exception:
            return False

    def _prune(self, data: Path, keep: int) -> None:
        root = data / "canvas"
        try:
            folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
        except Exception:
            return
        for old in folders[keep:]:
            shutil.rmtree(old, ignore_errors=True)

    # -- the line now ---------------------------------------------------------------------------

    def _publish_line(self, snapshot) -> None:
        found = store.lyrics()
        position = snapshot.value("media.position")
        line = ""
        if found and found["lines"] and isinstance(position, (int, float)):
            index = _line_at(found["lines"], float(position))
            line = str(found["lines"][index][1]) if index >= 0 else ""
        if line != self._line:
            self._line = line
            self.host.publish("music_player.lyric", line, "", "Lyric")


def _theme_in(path) -> str:
    """The ``theme`` config.toml asks the app to show; "" when it cannot be read."""
    try:
        import tomllib

        with open(path, "rb") as handle:
            return str(tomllib.load(handle).get("theme") or "")
    except Exception:
        return ""


def _now() -> float:
    import time

    return time.monotonic()


def _line_at(lines: list, position: float) -> int:
    import bisect

    return bisect.bisect_right([line[0] for line in lines], position) - 1
