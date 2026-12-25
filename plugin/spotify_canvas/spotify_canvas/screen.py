"""The screen: the canvas on the left, the words in their card on the right.

The service fills ``store``; this only draws what is there. When nothing has
changed, the same image goes back and the app sends nothing.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from libre_panel.plugins import Screen

from . import store

TEXT = "fonts/CircularSpotifyText-Book.otf"  # Spotify's own face, shipped in the theme folder
BOLD = "fonts/CircularSpotifyText-Bold.otf"
HEAD = "fonts/CircularSpotifyText-Medium.otf"


def _lift(color: tuple[int, int, int], part: float) -> tuple[int, int, int]:
    """A colour part of the way to white: words resting just off their own backdrop."""
    return tuple(round(c + (255 - c) * part) for c in color)  # type: ignore[return-value]


def _dim(color: tuple[int, int, int], part: float) -> tuple[int, int, int]:
    """Words on a coloured backdrop: a part-bright colour reads as a part-opposite
    one and costs no compositing pass over the whole frame."""
    return tuple(round(c * part) for c in color)  # type: ignore[return-value]


def _dark(color: tuple[int, int, int, int], part: float = 0.72) -> tuple[int, int, int]:
    """The cover's colour as Spotify takes it: the same hue, deep."""
    red, green, blue = color[:3]
    top = max(red, green, blue, 1)
    scale = min(1.0, 96.0 / top)
    return tuple(round(c * scale * part) for c in (red, green, blue))  # type: ignore[return-value]


class NowPlayingScreen(Screen):
    name = "spotify_canvas_now"
    api = 1
    label = {"en": "Music Player now playing"}
    options = {
        "canvas": ("int", 432),
        "x": ("int", 24),
        "y": ("int", 24),
        "radius": ("int", 18),
        "lines": ("int", 4),
        "lyric_size": ("int", 42),
        "card": ("bool", True),
        "backdrop": ("bool", True),
    }
    moving = True

    def __init__(self, context, options):
        super().__init__(context, options)
        self._flat: tuple[tuple[int, int, int], Image.Image] | None = None
        self._square: tuple[int, Image.Image] | None = None
        self._mask: Image.Image | None = None
        self._mask_key: tuple[int, int] | None = None
        self._layout: tuple | None = None  # (lyrics key, box, tops, rows)
        self._still: Image.Image | None = None
        self._signature: tuple | None = None
        self._scroll: float | None = None
        self._moment: float | None = None
        self._position: float | None = None

    # -- pieces kept between frames ----------------------------------------------------------------

    def _background(self, color: tuple[int, int, int, int]) -> Image.Image:
        """One colour off the cover, a little deeper at the bottom (as the app's is)."""
        if not self.options.get("backdrop", True):
            store.set_backdrop((8, 9, 12))
            return Image.new("RGB", self.context.size, (8, 9, 12))
        base = _dark(color)
        store.set_backdrop(base)  # (the ring is set to this, so the two are the same colour)
        if self._flat is not None and self._flat[0] == base:
            return self._flat[1]
        width, height = self.context.size
        flat = Image.new("RGB", (1, height))
        for y in range(height):
            part = 1.0 - 0.28 * (y / height)
            flat.putpixel((0, y), tuple(round(c * part) for c in base))  # type: ignore[arg-type]
        out = flat.resize((width, height))
        self._flat = (base, out)
        return out

    def _square_image(self, cover: Image.Image | None, side: int) -> Image.Image | None:
        if cover is None:
            return None
        stamp = id(cover)
        if self._square is not None and self._square[0] == stamp:
            return self._square[1]
        source = cover.convert("RGB")
        short = min(source.size)
        left = (source.width - short) // 2
        top = (source.height - short) // 2
        cropped = source.crop((left, top, left + short, top + short)).resize((side, side), Image.LANCZOS)
        self._square = (stamp, cropped)
        return cropped

    def _corner_mask(self, side: int, radius: int) -> Image.Image:
        if self._mask_key != (side, radius):
            mask = Image.new("L", (side, side), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, side - 1, side - 1], radius=radius, fill=255)
            self._mask, self._mask_key = mask, (side, radius)
        return self._mask

    # -- the card ------------------------------------------------------------------------------------

    def _card(self, brush: ImageDraw.ImageDraw, box, base: tuple[int, int, int]) -> None:
        """The panel the words sit on, as the app draws it: a deeper square of the
        cover's colour, its own title and a hairline."""
        if not self.options.get("card", True):
            return
        left, top, right, bottom = box
        brush.rounded_rectangle(
            [left, top, right, bottom],
            radius=20,
            fill=_lift(_dark(base), 0.10),
            outline=_dim((255, 255, 255), 0.07),
            width=1,
        )
        brush.text((left + 28, top + 22), self.context.t("Lyrics"), font=self.context.font(HEAD, 22),
                   fill=_dim((255, 255, 255), 0.62))  # fmt: skip
        brush.line([(left + 28, top + 58), (right - 28, top + 58)], fill=_dim((255, 255, 255), 0.10), width=1)

    # -- words ---------------------------------------------------------------------------------------

    def _rows(self, text: str, size: int, width: int, wrap: bool) -> list[str]:
        """A line as it fits: one row, or two when it is long and the app wraps it."""
        font = self.context.font(BOLD, size)  # (measured at the heaviest weight, so the active line fits)
        if self._measure(text, font) <= width:
            return [text]
        if not wrap:
            while text and self._measure(text + "…", font) > width:
                text = text[:-1]
            return [text + "…"] if text else [""]
        words = text.split(" ")
        out: list[str] = []
        for word in words:
            if not out:
                out.append(word)
                continue
            join = f"{out[-1]} {word}"
            if self._measure(join, font) <= width:
                out[-1] = join
            else:
                out.append(word)
        if len(out) > 2:  # (two rows is what the card holds: the rest gets an ellipsis)
            rest = " ".join(out[1:])
            while rest and self._measure(rest + "…", font) > width:
                rest = rest[:-1]
            out = [out[0], f"{rest}…" if rest else ""]
        return out

    def _measure(self, text: str, font) -> float:
        return font.getlength(text)

    def _layout_rows(self, lines: list, box) -> tuple[list[float], list[list[list[str]]], list[int]]:
        """Where every line begins (its top, its rows, the size of each row)."""
        size = int(self.options.get("lyric_size") or 42)
        inner = box[2] - box[0] - 56
        tops: list[float] = []
        rows: list[list[str]] = []
        kinds: list[int] = []
        y = 0.0
        for line in lines:
            text = str(line[1])
            here = self._rows(text, size, inner, wrap=True)
            height = len(here) * size * 1.24 + size * 0.18
            tops.append(y)
            rows.append(here)
            kinds.append(size)
            y += height
        return tops, rows, kinds

    def _words(self, brush: ImageDraw.ImageDraw, lyrics: dict, position: float, box, base, now: float) -> None:
        """Left-aligned, wrapped, and the block slides up to each line as the app's does."""
        lines = [line for line in lyrics["lines"] if str(line[1])]
        if not lines:
            return
        size = int(self.options.get("lyric_size") or 42)
        inner = (box[0] + 28, box[1] + 74, box[2] - 28, box[3] - 30)
        key = (lyrics["key"], inner[2] - inner[0], size)
        if self._layout is None or self._layout[0] != key:
            tops, rows, kinds = self._layout_rows(lines, inner)
            self._layout = (key, tops, rows, kinds)
        _, tops, rows, _kinds = self._layout

        count = max(1, int(self.options.get("lines") or 4))
        index = _line_at(lines, position)
        lead = (inner[3] - inner[1] - size * 1.24) / 2  # (the active line rests in the middle of the box)
        target = max(0.0, tops[index] - lead)
        if self._scroll is None or (self._position is not None and position + 2.0 < self._position):
            self._scroll = target  # (a new song, or a seek: no long slide across it)
        else:
            step = 1.0 if self._moment is None else max(0.0, min(0.2, now - self._moment))
            self._scroll += (target - self._scroll) * min(1.0, step * 6.0)
        self._moment, self._position = now, position

        height = size * 1.24
        book = self.context.font(TEXT, size)
        bold = self.context.font(BOLD, size)
        quiet = _lift(_dark(base), 0.34)  # (a shade off the backdrop itself, as the app's are)
        for row in range(max(0, index - 1), min(len(lines), index + count)):
            here = rows[row]
            top = inner[1] + tops[row] - self._scroll
            if top + height * len(here) > box[3] - 6 or top < inner[1]:
                continue
            start = float(lines[row][0])
            if row == index:
                colour = _dim((255, 255, 255), 0.4 + 0.6 * _part((position - start) / 0.35))
                font = bold
            else:
                colour = quiet
                font = book
            for n, text in enumerate(here):
                brush.text((inner[0], top + n * height), text, font=font, fill=colour)

    # -- the frame -----------------------------------------------------------------------------------

    def render(self, snapshot, now: float) -> Image.Image:
        width, height = self.context.size
        side = int(self.options.get("canvas") or 432)
        left = int(self.options.get("x") or 24)
        top = int(self.options.get("y") or 24)
        radius = int(self.options.get("radius") or 18)

        title = str(snapshot.value("media.title") or "")
        playing = str(snapshot.value("media.state") or "") == "Playing"
        canvas_state = store.canvas()
        lyrics = store.lyrics()
        raw = snapshot.value("media.position")
        position = float(raw) if isinstance(raw, (int, float)) else 0.0
        cover = self.context.image("media.cover")
        base = self.context.color("@cover")

        frames = len(canvas_state["blobs"]) if canvas_state else 0
        # A paused song is a still picture: the frame is then held, and nothing redraws.
        animating = bool(frames) and playing
        signature = (
            title,
            playing,
            canvas_state["uri"] if canvas_state else None,
            frames,
            lyrics["key"] if lyrics else None,
            round(position * 10) / 10 if lyrics else None,
        )
        if not animating and signature == self._signature and self._still is not None:
            return self._still

        frame = self._background(base).copy()
        brush = ImageDraw.Draw(frame)

        phase = now if playing else position
        picture = store.frame(canvas_state, phase) if frames else None
        if picture is None:
            picture = self._square_image(cover, side)  # (the cover resteth: no zoom, no drift)

        if picture is not None:
            slot = Image.new("RGB", (side, side))
            slot.paste(picture, (0, 0))
            frame.paste(slot, (left, top), self._corner_mask(side, radius))

        card = (left + side + 44, 20, width - 24, 316)
        if title:
            self._card(brush, card, base)
        if lyrics and lyrics["lines"]:
            self._words(brush, lyrics, position, card, base, now)
        elif title:
            brush.text((card[0] + 28, card[1] + 84), self.context.t("No lyrics"),
                       font=self.context.font(HEAD, 26), fill=_dim((255, 255, 255), 0.45))  # fmt: skip

        if not animating:
            self._signature = signature
            self._still = frame
        return frame

    def close(self) -> None:
        self._flat = None
        self._square = None
        self._still = None
        self._layout = None


def _part(value: float) -> float:
    return max(0.0, min(1.0, value))


def _line_at(lines: list, position: float) -> int:
    import bisect

    times = [float(line[0]) for line in lines if str(line[1])]
    return max(0, bisect.bisect_right(times, position) - 1)
