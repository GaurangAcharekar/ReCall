import tempfile
import unittest
from pathlib import Path
import csv
from recall import Store

class StoreTests(unittest.TestCase):
    def test_full_lifecycle_and_reload(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(d)
            image = Path(d) / 'image.png'; image.write_bytes(b'test-image')
            t = s.snapshot('Coding', 'Fix parser', 'Inspect input', 'Empty values?', str(image))
            image.unlink()
            self.assertTrue(Path(t['attachment']).exists())
            t['status'] = 'Active'; s.save()
            loaded = Store(d)
            self.assertEqual(loaded.tasks[0]['status'], 'Active')
            loaded.snapshot('Coding', 'Fixed parser', 'Run tests', '', task=loaded.tasks[0])
            self.assertEqual(len(loaded.tasks), 1)
            self.assertEqual(loaded.tasks[0]['status'], 'Paused')
            loaded.event(t, 'ready_to_resume', 2.5)
            with (Path(d) / 'events.csv').open() as f: rows = list(csv.DictReader(f))
            self.assertEqual(rows[0]['seconds'], '2.5')
    def test_invalid_snapshot_does_not_create_task(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(d)
            for title, step in [('', 'Continue'), ('Task', '   ')]:
                with self.assertRaises(ValueError): s.snapshot(title, '', step, '')
            self.assertEqual(s.tasks, [])
    def test_missing_attachment_preserves_existing_task(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(d); t = s.snapshot('Task', '', 'Continue', '')
            with self.assertRaises(OSError): s.snapshot('Changed', '', 'Do more', '', '/missing/image.png', t)
            self.assertEqual(t['title'], 'Task')


class CaptureEncodingTests(unittest.TestCase):
    def test_png_colors_rows_and_checksums(self):
        import struct
        import zlib
        from window_capture import write_png
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'screen.png'
            # Top row: red then green; bottom row: blue then white (BGRA).
            raw = bytes([0,0,255,0, 0,255,0,0, 255,0,0,0, 255,255,255,0])
            write_png(p, 2, 2, raw)
            png = p.read_bytes()
            self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
            offset = 8; chunks = {}
            while offset < len(png):
                size = struct.unpack('>I', png[offset:offset+4])[0]
                kind = png[offset+4:offset+8]
                body = png[offset+8:offset+8+size]
                crc = struct.unpack('>I', png[offset+8+size:offset+12+size])[0]
                self.assertEqual(crc, zlib.crc32(kind+body) & 0xffffffff)
                chunks[kind] = body; offset += size+12
            self.assertEqual(struct.unpack('>II', chunks[b'IHDR'][:8]), (2, 2))
            self.assertEqual(zlib.decompress(chunks[b'IDAT']), bytes([0,255,0,0,0,255,0, 0,0,0,255,255,255,255]))
    def test_invalid_pixel_data_is_rejected(self):
        from window_capture import write_png
        with self.assertRaises(ValueError): write_png('unused.png', 2, 2, b'bad')

if __name__ == '__main__': unittest.main()
