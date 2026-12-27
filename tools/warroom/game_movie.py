"""A local, demand-driven H.264 fragmented MP4 stream. No audio or file output."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from fractions import Fraction
from pathlib import Path
from threading import Lock
from time import monotonic, sleep

from ledger import transaction, get

# Keep the source aspect ratio. H.264 4:2:0 needs even dimensions.
PRESETS = {"light": (1280, 830, 8), "smooth": (1600, 1038, 18), "fast": (1440, 934, 30)}
CLOCK = 24000
_gate = Lock()


class _Sink:
    """libavformat writes one small fMP4 fragment at a time."""
    def __init__(self):
        self.data = bytearray()

    def write(self, data):
        self.data.extend(data)
        return len(data)

    def writable(self):
        return True

    def flush(self):
        pass

    def take(self):
        chunk = bytes(self.data)
        self.data.clear()
        return chunk


class Encoder:
    def __init__(self, mode="smooth", codec="h264_nvenc"):
        import av
        self.width, self.height, self.rate = PRESETS[mode]
        self.name = codec
        self.out = _Sink()
        self.start, self.last = None, -1
        self.mux = av.open(self.out, "w", format="mp4", options={
            "movflags": "frag_every_frame+empty_moov+default_base_moof+skip_trailer",
            "flush_packets": "1"})
        try:
            s = self.video = self.mux.add_stream(codec, rate=self.rate)
            s.width, s.height, s.pix_fmt = self.width, self.height, "yuv420p"
            s.time_base = s.codec_context.time_base = Fraction(1, CLOCK)
            s.codec_context.gop_size = self.rate
            s.codec_context.max_b_frames = 0
            if codec == "h264_nvenc":
                s.options = {"preset":"p2", "tune":"ull", "zerolatency":"1", "delay":"0",
                             "rc-lookahead":"0", "rc":"constqp", "qp":"21",
                             "forced-idr":"1", "profile":"main"}
            elif codec == "libx264":
                s.options = {"preset":"ultrafast", "tune":"zerolatency", "threads":"2",
                             "crf":"22", "x264-params":"keyint=%d:scenecut=0" % self.rate}
            else:
                raise ValueError("unavailable codec")
            self.mux.start_encoding()
            self.init = self.out.take()
            pos = self.init.find(b"avcC")
            if pos < 0 or pos+8 > len(self.init) or self.init[pos+4] != 1:
                raise ValueError("bad MP4 initialization")
            self.mime = 'video/mp4; codecs="avc1.' + self.init[pos+5:pos+8].hex().upper() + '"'
        except Exception:
            self.close()
            raise

    def push(self, img, when):
        # Real elapsed time keeps the player's clock aligned during slow renders.
        if self.start is None:
            self.start = when
        t = max(self.last + 1, round((when - self.start) * CLOCK))
        frame = img.reformat(width=self.width, height=self.height, format="yuv420p")
        self.last = frame.pts = t
        frame.time_base = Fraction(1, CLOCK)
        for pkt in self.video.encode(frame):
            self.mux.mux(pkt)
        return self.out.take()

    def close(self):
        if self.mux is not None:
            mux, self.mux = self.mux, None
            try:
                mux.close()
            except Exception:
                pass
            self.out.take()


def _active(run, ident):
    with transaction(run, False) as db:
        return get(db,"local_id")==ident and get(db,"room",{}).get("online") is True


@contextmanager
def open_stream(run: Path, ident: str, mode: str):
    """One encoder for the one game. The HTTP handler owns its lifetime."""
    from video_source import source
    if mode not in PRESETS or not _gate.acquire(blocking=False):
        raise BlockingIOError("busy")
    try:
        if not _active(run,ident):
            raise RuntimeError("offline")
        with ExitStack() as stack:
            # Bind a fresh server thread to the game desktop before video drivers load.
            grab = stack.enter_context(source(run))
            first = grab()
            for codec in ("h264_nvenc", "libx264"):
                enc = None
                try:
                    enc = Encoder(mode,codec)
                    enc.push(first,monotonic())
                    break
                except Exception:
                    if enc is not None:
                        enc.close()
                    if codec == "libx264":
                        raise
            stack.callback(enc.close)
            del first
            yield enc, _chunks(run, ident, enc, grab)
    finally:
        _gate.release()


def _chunks(run, ident, enc, grab):
    interval = 1/enc.rate
    deadline = monotonic()+interval
    check = deadline+1
    while True:
        now = monotonic()
        if now < deadline:
            sleep(deadline-now)
        now = monotonic()
        if now >= check:
            if not _active(run, ident):
                return
            check = now+1
        # Drift forward on a slow frame instead of catching up with bursts.
        deadline = max(deadline+interval,now+interval*.92)
        image = grab()
        data = enc.push(image,monotonic())
        del image
        if data:
            yield data
