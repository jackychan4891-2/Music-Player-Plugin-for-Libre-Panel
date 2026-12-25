"""The ring, in the colour the screen paints its backdrop with.

The ring of the Lian Li Universal Screen only reads ``[services.lightring]`` out of
``config.toml`` (``rust/services/src/lightring.rs``) and a plugin has no way to send it
frames, so the colour travels the one route the app watches: the file, which it reads
again when it changes. Two keys of that one section are written, the file is put back
as it was when the theme lets go, and nothing is written while it is not showing.
"""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path

SECTION = "[services.lightring]"
KEY = re.compile(r"^(mode|color)\s*=")


def config_file() -> Path:
    from .secrets import settings_dir

    return settings_dir() / "config.toml"


def _block(lines: list[str]) -> tuple[int, int] | None:
    """The section's header and the line after its last one, or None when it has none."""
    start = next((i for i, line in enumerate(lines) if line.strip() == SECTION), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    return start, end


def _line(key: str, color: str) -> str:
    value = "color" if key == "mode" else color
    return f'{key} = "{value}"'


def _placed(text: str, color: str) -> str:
    """``text`` with the section's mode and colour set, every other line as it was."""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    span = _block(lines)
    if span is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", SECTION, _line("mode", color), _line("color", color)]
        return nl.join(lines) + nl
    start, end = span
    seen: set[str] = set()
    for i in range(start + 1, end):
        found = KEY.match(lines[i].strip())
        if found and not lines[i].strip().startswith("#"):
            lines[i] = _line(found.group(1), color)
            seen.add(found.group(1))
    lines[end:end] = [_line(key, color) for key in ("mode", "color") if key not in seen]
    return nl.join(lines)


class Ring:
    """Writes the backdrop colour into ``config.toml`` and takes the file back."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config_file()
        self._before: str | None = None
        self._last: str | None = None
        self._color = ""

    def show(self, color: tuple[int, int, int], log) -> bool:
        """Set the ring to ``color``; True when the file was written."""
        wanted = "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, c)) for c in color))
        if wanted == self._color:
            return False
        text = self._read()
        if text is None:
            return False
        if self._before is None:
            self._before = text
        out = _placed(text, wanted)
        if out == text:
            self._color = wanted
            return False
        if not self._write(out, log):
            return False
        self._last, self._color = out, wanted
        return True

    def hide(self, log) -> None:
        """The file as it was before the first write, and only while nobody else has touched it."""
        self._color = ""
        if self._before is None:
            return
        text, before, last = self._read(), self._before, self._last
        self._before = self._last = None
        if text is None or text == before or last is None or text != last:
            return
        self._write(before, log)

    # -- the file -------------------------------------------------------------------------------

    def _read(self) -> str | None:
        """The file as it stands, its own line endings kept (so a write changes two lines)."""
        try:
            with open(self.path, "r", encoding="utf-8", newline="") as handle:
                return handle.read()
        except OSError:
            return None

    def _write(self, text: str, log) -> bool:
        """A whole file, put in place at once, and only when it still parses."""
        try:
            tomllib.loads(text)
        except Exception as error:
            log.warning("ring: the config would not parse with it (%s)" % error)
            return False
        temp = self.path.with_name(f"{self.path.name}.ring")
        try:
            temp.write_text(text, encoding="utf-8", newline="")
            os.replace(temp, self.path)
            return True
        except OSError as error:
            log.warning("ring: config.toml could not be written (%s)" % error)
            try:
                temp.unlink()
            except OSError:
                pass
            return False
