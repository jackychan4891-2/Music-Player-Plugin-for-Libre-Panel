"""The hand-off between the service (network, disk) and the screen (every frame).

Both live in the plugin host process, so the frames cross as bytes in a module
dict instead of through the pipe to the app: the screen decodes one small JPEG
per frame and pastes it, which is far cheaper than a 1920x480 RGBA picture
twenty times a second.
"""

from __future__ import annotations

import threading

_lock = threading.Lock()
_canvas: dict | None = None
_lyrics: dict | None = None
_backdrop: tuple[int, int, int] | None = None

# A decoded frame lives as long as the track, so remember a few.
_decoded: dict[bytes, object] = {}


def set_canvas(uri: str, fps: int, blobs: list[bytes], seconds: float) -> None:
    global _canvas
    with _lock:
        _canvas = {"uri": uri, "fps": fps, "blobs": blobs, "seconds": seconds, "i": 0}
        _decoded.clear()


def clear_canvas() -> None:
    global _canvas
    with _lock:
        _canvas = None
        _decoded.clear()


def canvas() -> dict | None:
    with _lock:
        return _canvas


def frame(canvas_state: dict, t: float):
    """The canvas picture at ``t`` seconds into the loop, decoded once and kept."""
    blobs = canvas_state["blobs"]
    if not blobs:
        return None
    index = int(t * canvas_state["fps"]) % len(blobs)
    blob = blobs[index]
    found = _decoded.get(blob)
    if found is None:
        import io

        from PIL import Image

        try:
            found = Image.open(io.BytesIO(blob)).convert("RGB")
        except Exception:
            return None
        if len(_decoded) > 40:
            _decoded.clear()
        _decoded[blob] = found
    return found


def set_lyrics(key: str, lines: list, title: str, artist: str) -> None:
    global _lyrics
    with _lock:
        _lyrics = {"key": key, "lines": lines, "title": title, "artist": artist}


def clear_lyrics() -> None:
    global _lyrics
    with _lock:
        _lyrics = None


def lyrics() -> dict | None:
    with _lock:
        return _lyrics


def set_backdrop(color: tuple[int, int, int]) -> None:
    """The colour the screen is drawing its backdrop with, for the ring to match."""
    global _backdrop
    with _lock:
        if _backdrop != color:
            _backdrop = color


def backdrop() -> tuple[int, int, int] | None:
    with _lock:
        return _backdrop
