"""Exercise video framing in memory, without a game window or browser."""
import io
import unittest
from unittest.mock import patch

try:
    import av
except ImportError:
    av = None
import game_movie as movie


@unittest.skipUnless(av and "libx264" in av.codecs_available,"PyAV/x264 not installed")
class Movie(unittest.TestCase):
    def test_fragmented_h264_variable_capture_durations(self):
        encoder = movie.Encoder("light", "libx264")
        try:
            self.assertRegex(encoder.mime,r'^video/mp4; codecs="avc1\.[0-9A-F]{6}"$')
            blob=bytearray(encoder.init)
            self.assertIn(b"moov",blob)
            for i,at in enumerate([0,.084,.16,.24,.35,.425,.55,.62]):
                frame=av.VideoFrame(128,72,"bgr0")
                frame.planes[0].update(bytes([i*20])*frame.planes[0].buffer_size)
                blob.extend(encoder.push(frame,at))
            self.assertGreaterEqual(blob.count(b"moof"),6)
            with av.open(io.BytesIO(blob)) as f:
                self.assertEqual(len(f.streams.audio),0)
                self.assertEqual(f.streams.video[0].codec.name,"h264")
                times=[float(p.pts*p.time_base) for p in f.demux(video=0) if p.pts is not None]
                self.assertAlmostEqual(times[4],.35,places=3)
                self.assertTrue(all(x<y for x,y in zip(times,times[1:])))
            self.assertFalse(encoder.out.data)
        finally:
            encoder.close()

    def test_inactive_room_does_not_open_window(self):
        with patch("game_movie._active",return_value=False), patch("video_source.source") as grab:
            with self.assertRaises(RuntimeError):
                with movie.open_stream(None,None,"light"): self.fail()
            grab.assert_not_called()
            self.assertFalse(movie._gate.locked())

    def test_busy_and_invalid_mode(self):
        with patch("video_source.source") as grab:
            with movie._gate:
                with self.assertRaises(BlockingIOError):
                    with movie.open_stream(None,None,"smooth"): self.fail()
            with self.assertRaises(BlockingIOError):
                with movie.open_stream(None,None,"invalid"): self.fail()
            grab.assert_not_called()

if __name__=="__main__":unittest.main()
