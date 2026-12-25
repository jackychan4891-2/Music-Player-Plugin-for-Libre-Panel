"""Spotify Canvas: account token, track lookup, the mp4, and its frames.

Canvas comes from Spotify's own `canvaz-cache` endpoint, which answers a
`spotify:track:` uri with the looping video the app shows. Getting that uri is the
awkward part: the system's "what is playing" report (SMTC) has no track id, and
tokens minted from `sp_dc` carry no Web API quota, so the uri comes from a
Personal-tier app's own keys searching by title, artist and length.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CLIENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/127.0.0.0 Safari/537.36"
MOBILE = "Spotify/9.0.34.593 iOS/18.4 (iPhone15,3)"  # canvaz answers the video only for a client UA
SECRETS_REPO = "https://raw.githubusercontent.com/xyloflake/spot-secrets-go/refs/heads/main/secrets/secretDict.json"


def http(url: str, *, headers=None, data: bytes | None = None, method: str = "GET", timeout: float = 10.0):
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except Exception:
        return 0, b""


# -- the desktop token (sp_dc + a rotating TOTP) --------------------------------------------------


def totp(key: bytes, unix_seconds: float) -> str:
    counter = int(math.floor(unix_seconds / 30))
    digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    off = digest[19] & 0x0F
    value = int.from_bytes(digest[off : off + 4], "big") & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def desktop_token(sp_dc: str, cache: Path, log) -> str | None:
    """An access token for this account, kept in `cache` until it is nearly done."""
    try:
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved.get("until", 0) > time.time() + 120 and saved.get("token"):
            return saved["token"]
    except Exception:
        saved = None

    code, body = http(SECRETS_REPO, headers={"User-Agent": CLIENT}, timeout=8)
    if code != 200:
        log.warning("canvas: no TOTP secrets (%s)" % code)
        return None
    try:
        table = json.loads(body.decode("utf-8"))
        version = max(table, key=lambda v: int(v))
        key = "".join(str(int(value) ^ ((i % 33) + 9)) for i, value in enumerate(table[version])).encode()
    except Exception:
        log.warning("canvas: the TOTP secrets did not read as expected")
        return None

    cookies = f"sp_dc={sp_dc}"
    code, body = http(
        "https://open.spotify.com/api/server-time",
        headers={"User-Agent": CLIENT, "Cookie": cookies},
        timeout=8,
    )
    server = time.time()
    if code == 200:
        try:
            server = float(json.loads(body.decode("utf-8"))["serverTime"])
        except Exception:
            pass

    query = urllib.parse.urlencode(
        {
            "reason": "init",
            "productType": "mobile-web-player",
            "totp": totp(key, time.time()),
            "totpVer": version,
            "totpServer": totp(key, server),
        }
    )
    code, body = http(
        f"https://open.spotify.com/api/token?{query}",
        headers={
            "User-Agent": CLIENT,
            "Origin": "https://open.spotify.com",
            "Referer": "https://open.spotify.com/",
            "Cookie": cookies,
        },
        timeout=10,
    )
    if code != 200:
        log.warning("canvas: the token request answered %s" % code)
        return None
    try:
        token = json.loads(body.decode("utf-8"))["accessToken"]
    except Exception:
        return None
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"token": token, "until": time.time() + 3000}), encoding="utf-8")
    except Exception:
        pass
    return token


# -- the track uri ---------------------------------------------------------------------------------


def web_token(client_id: str, client_secret: str, cache: Path) -> str | None:
    """A catalog token from the app's own keys (client credentials, no browser login)."""
    try:
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved.get("until", 0) > time.time() + 120 and saved.get("token"):
            return saved["token"]
    except Exception:
        pass
    basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    code, body = http(
        "https://accounts.spotify.com/api/token",
        headers={"Authorization": f"Basic {basic}", "User-Agent": CLIENT, "Content-Type": "application/x-www-form-urlencoded"},
        data=b"grant_type=client_credentials",
        method="POST",
        timeout=10,
    )
    if code != 200:
        return None
    try:
        data = json.loads(body.decode("utf-8"))
        token = data["access_token"]
    except Exception:
        return None
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"token": token, "until": time.time() + int(data.get("expires_in", 3600)) - 300}), encoding="utf-8")
    except Exception:
        return token
    return token


def search_uri(title: str, artist: str, duration: float | None, keys: dict, cache: Path, log) -> str | None:
    """`spotify:track:...` for the playing track, from a title/artist/length match."""
    if not keys.get("client_id") or not keys.get("client_secret"):
        return None
    slot = cache.parent / "uri.json"
    want = f"{title}|{artist}|{int(duration or 0)}"
    try:
        saved = json.loads(slot.read_text(encoding="utf-8"))
        if saved.get("key") == want and saved.get("uri"):
            return saved["uri"]
    except Exception:
        pass

    token = web_token(keys["client_id"], keys["client_secret"], cache.parent / "web_token.json")
    if not token:
        log.info("canvas: the Web API refused the app's keys")
        return None
    query = " ".join(part for part in (f"artist:{artist}" if artist else "", f"track:{title}" if title else "") if part)
    params = urllib.parse.urlencode({"type": "track", "limit": "8", "q": query})
    code, body = http(
        f"https://api.spotify.com/v1/search?{params}",
        headers={"Authorization": f"Bearer {token}", "User-Agent": CLIENT},
        timeout=10,
    )
    if code != 200:
        log.info("canvas: search answered %s" % code)
        return None
    try:
        items = json.loads(body.decode("utf-8"))["tracks"]["items"]
    except Exception:
        return None

    fold = lambda value: "".join(ch for ch in str(value).casefold() if ch.isalnum())
    best, gap = None, 1e9
    for item in items or []:
        if fold(item.get("name")) != fold(title):
            continue
        names = {fold(a.get("name")) for a in item.get("artists") or []}
        if fold(artist) not in names:
            continue
        length = (item.get("duration_ms") or 0) / 1000.0
        distance = abs(length - float(duration)) if duration else 0
        if distance <= gap:
            best, gap = item.get("uri"), distance
    if not best and items:
        best = items[0].get("uri")
    if best:
        try:
            slot.write_text(json.dumps({"key": want, "uri": best}), encoding="utf-8")
        except Exception:
            pass
    return best


# -- the video -------------------------------------------------------------------------------------


def varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def proto_string(field: int, text: str) -> bytes:
    body = text.encode("utf-8")
    return varint((field << 3) | 2) + varint(len(body)) + body


def proto_read(buffer: bytes) -> list[tuple[int, bytes | int]]:
    """The two wire types this response uses: 0 (varint) and 2 (length-delimited)."""
    out: list[tuple[int, bytes | int]] = []
    i = 0
    while i < len(buffer):
        key = 0
        shift = 0
        while i < len(buffer):
            byte = buffer[i]
            i += 1
            key |= (byte & 0x7F) << shift
            if not byte & 0x80:
                break
            shift += 7
        field, wire = key >> 3, key & 7
        if wire == 2:
            size = 0
            scale = 1
            while i < len(buffer):
                byte = buffer[i]
                i += 1
                size += (byte & 0x7F) * scale
                scale *= 128
                if not byte & 0x80:
                    break
            out.append((field, buffer[i : i + size]))
            i += size
        elif wire == 0:
            value = 0
            scale = 1
            while i < len(buffer):
                byte = buffer[i]
                i += 1
                value += (byte & 0x7F) * scale
                scale *= 128
                if not byte & 0x80:
                    break
            out.append((field, value))
        else:
            break
    return out


def canvas_url(track_uri: str, token: str, log) -> str | None:
    """The mp4 of the track's Canvas, None when the track has none."""
    body = proto_string(1, proto_string(1, track_uri))
    code, data = http(
        "https://spclient.wg.spotify.com/canvaz-cache/v0/canvases",
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": MOBILE,
            "Accept": "application/protobuf",
            "Accept-Language": "en",
            "Content-Type": "application/x-protobuf",
        },
        data=body,
        method="POST",
        timeout=10,
    )
    if code != 200 or not data:
        return None
    for field, value in proto_read(data):
        if field != 1 or not isinstance(value, bytes):
            continue
        parts = dict(proto_read(value))
        found = parts.get(2)
        if isinstance(found, bytes) and found.startswith(b"http"):
            return found.decode("utf-8", "replace")
    return None


def ffmpeg_path() -> str | None:
    """The ffmpeg the download carries (beside the app, beside the plugin host), else PATH."""
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    candidates: list[Path] = []
    try:
        from libre_panel.bundled import tools_folders

        candidates += list(tools_folders())
    except Exception:
        pass
    here = Path(sys.executable or "").resolve().parent
    candidates += [here / "tools", here.parent / "tools"]
    for folder in candidates:
        found = folder / name
        if found.exists():
            return str(found)
    return shutil.which("ffmpeg")


def frames_dir(data_dir: Path, track_uri: str, fps: int, size: int) -> Path:
    safe = track_uri.replace(":", "_")
    return data_dir / "canvas" / f"{safe}-{fps}-{size}"


def extract(video: Path, out: Path, fps: int, size: int, ffmpeg: str) -> tuple[int, float]:
    """Decode the canvas into `out` as `size`x`size` JPEGs; (frames, seconds)."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    plan = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
        "-vf", f"fps={fps},scale={size}:{size}:force_original_aspect_ratio=increase,crop={size}:{size}",
        "-q:v", "4", "-an", str(out / "f-%03d.jpg"),
    ]
    hidden = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        subprocess.run(plan, timeout=120, check=True, creationflags=hidden,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    except Exception:
        return 0, 0.0
    made = sorted(out.glob("f-*.jpg"))
    if not made:
        return 0, 0.0
    seconds = len(made) / float(fps)
    return len(made), seconds
