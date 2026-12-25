"""Synced lyrics from free sources, tried in order and kept on disk.

lrclib.net is made by people who set the timing by hand, and is the best of them for
Western pop. NetEase (music.163.com) ships the labels' own files, which reach further
into Japanese, Korean and Chinese than lrclib does. Neither needs an account or a key.

The first source that has the track wins. Its words are then kept in the plugin's data
folder, so a song played again is on the panel at once and no site is asked twice.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

LRCLIB = "https://lrclib.net/api/"
NETEASE = "https://music.163.com/api/"
AGENT = "LibrePanel-spotify-canvas-plugin/1.0 (personal desktop use)"
# NetEase answers a browser, and nothing else
BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

# [mm:ss.xx] and any number of stamps on one line
LINE = re.compile(r"^(?:\[(\d{1,3}):([0-5]?\d(?:\.\d{1,3})?)\]\s*)+(.*?)\s*$")
STAMP = re.compile(r"\[(\d{1,3}):([0-5]?\d(?:\.\d{1,3})?)\]")
META = re.compile(r"^\[(ar|ti|al|by|offset|length|re|ve):", re.I)
# what a file's opening lines often are: 作词 : X, Guitar: Nile Rodgers, Lyrics by ...
CREDIT = re.compile(
    r"^(?:[\u4e00-\u9fff]{2,4}|OP|SP|LRC)\s*[:：]"
    r"|^(?:words?|lyrics?|lyricist|music|composer|arrang(?:er|ement)|producer|recorded"
    r"|mixed|engineer|guitar|bass|drums|piano|keys?|vocal[s]?|弦乐|人声)\s*(?:by|[:：])",
    re.I,
)


def get(url: str, timeout: float = 8.0, web: str = "") -> dict | list | None:
    """The JSON at ``url``; ``web`` is the site it is asked from, as a browser would be."""
    if web:
        headers = {"User-Agent": BROWSER, "Referer": web, "Accept": "application/json"}
    else:
        headers = {"User-Agent": AGENT, "Accept": "application/json"}
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return json.loads(answer.read().decode("utf-8", "replace"))
    except Exception:
        return None


def parse_lrc(text: str, title: str = "") -> list[list[float | str]]:
    """LRC text as [[seconds, line], ...] in time order.

    A line with no words in it is a pause and goes; so does a credit, which is not sung,
    and the song's own name, which some files write as the first line.
    """
    out: list[list[float | str]] = []
    want = (title or "").casefold()
    for raw in (text or "").splitlines():
        raw = raw.strip()
        if not raw or META.match(raw):
            continue
        stamps = STAMP.findall(raw)
        if not stamps:
            continue
        found = LINE.match(raw)
        body = found.group(3).strip() if found else ""
        if not body or CREDIT.match(body):
            continue
        for minutes, seconds in stamps:
            here = int(minutes) * 60.0 + float(seconds)
            if want and here < 6.0 and body.casefold() == want:
                continue
            out.append([here, body])
    out.sort(key=lambda line: line[0])
    return out


def lrclib(title: str, artist: str, album: str = "", duration: float | None = None) -> list:
    """lrclib's own record of the track, or the closest thing its search finds."""
    params: dict[str, str] = {"track_name": title, "artist_name": artist}
    if album:
        params["album_name"] = album
    if duration:
        params["duration"] = str(int(round(duration)))
    exact = get(LRCLIB + "get?" + urllib.parse.urlencode(params))
    if isinstance(exact, dict) and exact.get("syncedLyrics"):
        return parse_lrc(exact["syncedLyrics"], title)

    found = get(LRCLIB + "search?" + urllib.parse.urlencode({"q": f"{artist} {title}"}))
    if not isinstance(found, list):
        return []
    return _closest(found[:12], title, duration, lambda row: str(row.get("name") or ""),
                    lambda row: row.get("syncedLyrics") or "", lambda row: row.get("duration") or 0)


def netease(title: str, artist: str, album: str = "", duration: float | None = None) -> list:
    """The file NetEase has for the track it thinks is meant."""
    asked = f"{artist} {title}".strip() if artist else title
    found = get(
        NETEASE + "search/get?" + urllib.parse.urlencode({"type": 1, "limit": 10, "offset": 0, "s": asked}),
        web="https://music.163.com/",
    )
    rows = (((found or {}).get("result") or {}).get("songs") or []) if isinstance(found, dict) else []
    want = (artist or "").casefold()
    picked: list = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        sung = f"{row.get('artist') or ''} " + " ".join(
            str(one.get("name") or "") for one in (row.get("artists") or [])
        ).casefold()
        if want and want not in sung and not (sung and sung in want):
            continue  # (a cover, or another song of the same name: its timing is not this one's)
        picked.append(row)
    # (words are asked for one row at a time: only the best few are worth the calls)
    return _closest(picked[:4], title, duration, lambda row: str(row.get("name") or ""),
                    lambda row: _netease_lyric(row), lambda row: float(row.get("duration") or 0) / 1000.0)


def _netease_lyric(row: dict) -> str:
    said = get(
        NETEASE + "song/lyric?" + urllib.parse.urlencode({"id": int(row.get("id") or 0), "lv": 1, "kv": 1, "tv": -1}),
        web="https://music.163.com/",
    )
    if not isinstance(said, dict):
        return ""
    return str((said.get("lrc") or {}).get("lyric") or "")


def _closest(rows: list, title: str, duration, name, words, length) -> list:
    """The row whose title fits and whose length is nearest, no more than 15 s off."""
    want = (title or "").casefold()
    best: list = []
    best_gap = 1e9
    for row in rows:
        if not isinstance(row, dict):
            continue
        here = name(row).casefold()
        if want and want not in here and here not in want:
            continue
        gap = abs(float(length(row) or 0) - float(duration or 0))
        if duration and gap > 15:
            continue  # (another song, or another edit of it: the timing would drift)
        given = words(row)
        if not given:
            continue
        if gap <= best_gap:
            best, best_gap = parse_lrc(given, want), gap
    return best


SOURCES = {"lrclib": lrclib, "netease": netease}
ORDER = ("lrclib", "netease")


def _key(title: str, artist: str, duration) -> str:
    """A file name for the track, so the same words are not asked for twice."""
    whole = f"{artist} {title} {int(round(float(duration or 0)))}".casefold()
    return re.sub(r"[^a-z0-9一-鿿]+", "-", whole).strip("-")[:120] or "track"


def find(title: str, artist: str, album: str = "", duration: float | None = None,
         sources: tuple[str, ...] = (), cache: Path | None = None, log=None) -> tuple[str, list]:
    """(``source``, [[seconds, line], ...]) — "" and [] when no source has the track."""
    named = [name for name in sources if name in SOURCES] or list(ORDER)
    file = None
    if cache is not None and title:
        file = Path(cache) / f"{_key(title, artist, duration)}.json"
        try:
            kept = json.loads(file.read_text(encoding="utf-8"))
        except Exception:
            kept = None
        if isinstance(kept, dict) and isinstance(kept.get("lines"), list) and kept["lines"]:
            return str(kept.get("source") or "kept"), [[float(one[0]), str(one[1])] for one in kept["lines"]]

    for name in named:
        try:
            lines = SOURCES[name](title, artist, album, duration)
        except Exception as error:
            if log is not None:
                log.info("lyrics: %s did not answer (%s)" % (name, error))
            continue
        if lines:
            if file is not None:
                try:
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text(json.dumps({"source": name, "lines": lines}), encoding="utf-8")
                except Exception:
                    pass
            return name, lines
    return "", []
