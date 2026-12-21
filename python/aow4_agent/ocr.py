"""Local Windows OCR. Coordinates always refer to the original game client."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from functools import cached_property, lru_cache
import re
import unicodedata

from . import GameError


def normalized(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).strip().casefold()


@dataclass(frozen=True)
class Line:
    text: str
    left: int
    top: int
    right: int
    bottom: int

    @property
    def x(self):
        return (self.left + self.right) // 2

    @property
    def y(self):
        return (self.top + self.bottom) // 2

    @property
    def point(self):
        return [self.x, self.y]

    def as_dict(self):
        return {"text": self.text, "at": self.point,
                "box": [self.left, self.top, self.right, self.bottom]}


def match(lines, needle, contains=False, nth=None):
    query = normalized(needle)
    if not query:
        raise GameError("empty_text", "A non-empty label is required.")
    matches = [s for s in lines if normalized(s.text) == query]
    if not matches and contains:
        matches = [s for s in lines if query in normalized(s.text)]
    matches.sort(key=lambda s: (s.y, s.x))
    if not matches or (nth is not None and not 1 <= nth <= len(matches)):
        raise GameError("not_found", "Label not visible.", label=needle, count=len(matches))
    if len(matches) > 1 and nth is None:
        raise GameError("ambiguous", "Multiple visible matches. Use --nth.",
                        matches=[s.as_dict() for s in matches])
    return matches[(nth or 1) - 1]


@lru_cache(maxsize=2)
def engine(lang):
    try:
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.globalization import Language
        from winrt.windows.storage.streams import DataWriter
        from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
        # These projections are needed for asynchronous results and iterable vectors.
        import winrt.windows.foundation.collections
    except ImportError as exc:
        raise GameError("ocr_missing", "Install requirements-agent.txt with this Python.",
                        reason=str(exc)) from exc
    obj = OcrEngine.try_create_from_language(Language(lang))
    if obj is None:
        raise GameError("language_missing", f"Windows OCR language {lang} unavailable.",
                        installed=[s.language_tag for s in OcrEngine.available_recognizer_languages])
    return obj, DataWriter, SoftwareBitmap, BitmapPixelFormat, OcrEngine.max_image_dimension


def read(image, area=None, zoom=1., lang="zh-Hans-CN"):
    obj, writer, bitmap, formats, maximum = engine(lang)
    x, y, r, b = area or (0, 0, *image.size)
    if r <= x or b <= y:
        return []
    scale = min(zoom, maximum / max(r - x, b - y))
    im = image.crop((x, y, r, b)).convert("L")
    if scale != 1:
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))))
    data = writer()
    data.write_bytes(im.tobytes())
    sw = bitmap.create_copy_from_buffer(data.detach_buffer(), formats.GRAY8, *im.size)

    async def run():
        return await obj.recognize_async(sw)

    try:
        result = asyncio.run(run())
        lines = []
        for line in result.lines:
            boxes = [v.bounding_rect for v in line.words]
            if not boxes:
                continue
            l0 = min(q.x for q in boxes)
            t0 = min(q.y for q in boxes)
            r0 = max(q.x + q.width for q in boxes)
            b0 = max(q.y + q.height for q in boxes)
            txt = re.sub(r"\s+", "", line.text)
            lines.append(Line(txt, x + round(l0 / scale), y + round(t0 / scale),
                              x + round(r0 / scale), y + round(b0 / scale)))
        return sorted(lines, key=lambda s: (s.y, s.x))
    finally:
        sw.close()
        data.close()


class Frame:
    """One immutable-in-use frame. Extra passes read the *same* pixels, never a later scene."""

    def __init__(self, image, reader=read):
        self.image = image
        self.w, self.h = image.size
        self.s = min(self.h / 1233, self.w / 1902)
        self.reader = reader
        self._cache = {}

    def at(self, x, y, anchor="lt"):
        """Offset relative to left/center/right and top/center/bottom of the reference layout."""
        ax = {"l": 0, "c": .5, "r": 1}[anchor[0]]
        ay = {"t": 0, "c": .5, "b": 1}[anchor[1]]
        return [round((x - 1902 * ax) * self.s + self.w * ax),
                round((y - 1233 * ay) * self.s + self.h * ay)]

    def region(self, l, t, r, b, anchor="lt"):
        return tuple(self.at(l, t, anchor) + self.at(r, b, anchor))

    def scan(self, box=None, zoom=1.0):
        key = (box, zoom)
        if key not in self._cache:
            self._cache[key] = self.reader(self.image, box, zoom)
        return self._cache[key]

    def crop(self, l, t, r, b, anchor="lt", zoom=2):
        return self.scan(self.region(l, t, r, b, anchor), zoom / self.s)

    @cached_property
    def lines(self):
        return self.scan()

    @cached_property
    def labels(self):
        return "\n".join(x.text for x in self.lines)

    def in_box(self, l, t, r, b, anchor="lt"):
        x0, y0, x1, y1 = self.region(l, t, r, b, anchor)
        return [s for s in self.lines if x0 <= s.x < x1 and y0 <= s.y < y1]

    def has(self, *labels):
        return any(t in self.labels for t in labels)

    def pixel(self, x, y, anchor="lt"):
        return self.image.getpixel(tuple(self.at(x, y, anchor)))[:3]
