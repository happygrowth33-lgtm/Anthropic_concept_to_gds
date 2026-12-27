"""Fast negative controls for the file boundaries in the package test."""

import random
import tempfile
import unittest
from pathlib import Path

import package_io as io


class PackageIO(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        rng = random.Random(1)
        self.inputs = {Path(f"model/{i}.bin"): rng.randbytes(io.NCH * io.PAGE) for i in range(2)}
        self.assertEqual(io.prepare(self.root, self.inputs), 2)
        for c in range(io.NCH):
            rows = (self.root / f"tx_{c}.hex").read_text().splitlines()
            # Return packets in reverse order to exercise ordering by address.
            self.rx(c).write_text("".join(f"{i} {rows[i]}\n" for i in reversed(range(len(rows)))))

    def rx(self, c):
        return self.root / f"rx_{c}.hex"

    def test_reorder(self):
        self.assertEqual(io.collect(self.root, self.inputs), self.inputs)

    def test_stripe_and_endianness(self):
        data = self.inputs[Path("model/1.bin")]
        tx = (self.root / "tx_13.hex").read_text().splitlines()
        self.assertEqual(bytes.fromhex(tx[64 + 5])[::-1], data[13 * 4096 + 320:13 * 4096 + 384])

    def test_bad_beat(self):
        rx = self.rx(7)
        original = rx.read_text().splitlines()
        addr, value = original[0].split()
        for error, replace in [
            ("missing", []), ("duplicate", [original[0]] * 2), ("bad", [f"128 {value}"]),
            ("short", [f"{addr} {value[:-2]}"]), ("mismatch", [f"{addr} {int(value, 16) ^ 1:0128x}"]),
        ]:
            with self.subTest(error=error):
                rx.write_text("\n".join(replace + original[1:]))
                with self.assertRaisesRegex(ValueError, error):
                    io.collect(self.root, self.inputs)

    def test_misrouted(self):
        self.rx(2).write_bytes(self.rx(3).read_bytes())
        with self.assertRaisesRegex(ValueError, "channel 2"):
            io.collect(self.root, self.inputs)

    def test_stale(self):
        log = self.root / "log"
        log.write_text("failed: none")
        with self.assertRaises(RuntimeError):
            io.publish(self.root, self.inputs, log)
        self.assertFalse((self.root / "summary.json").exists())
        io.prepare(self.root, self.inputs)
        self.assertFalse(self.rx(7).exists())

    def test_cached_responses_are_checked_again(self):
        log = self.root / "log"
        log.write_text("PACKAGE 16 channels, 32 writes, 32 reads, 2048 beats PASS\n"
                       "test_package.test_package passed\nfailed: none\n")
        dest = io.publish(self.root, self.inputs, log)
        self.assertTrue(io.matches(self.root, self.inputs))
        for name, data in self.inputs.items():
            self.assertEqual((dest / name).read_bytes(), data)
        self.assertFalse(io.matches(self.root, {Path("other"): bytes(32 * io.PAGE)}))
        self.rx(0).write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "missing"):
            io.publish(self.root, self.inputs, log)
        self.assertFalse(io.matches(self.root, self.inputs))
        self.assertFalse(any((dest / name).exists() for name in self.inputs))

    def test_frame_boundaries(self):
        data = [(1 << 633) | x for x in range(4)]
        frames = list(io.frames(data))
        self.assertEqual(len(frames), 2)
        for i, f in enumerate(frames):
            raw = f.to_bytes(256, "little")
            self.assertEqual(raw[:2] + raw[126:128] + raw[254:], bytes(6))
            payload = int.from_bytes(raw[2:126] + raw[128:254], "little")
            self.assertEqual(payload >> 1902, 3 if i == 0 else 5)
            for j in range(3):
                self.assertEqual((payload >> (j * 634)) & ((1 << 634) - 1), (data + [0, 0])[i * 3 + j])

    def test_incomplete_packet_trace(self):
        trace = self.root / "trace"
        trace.write_text("0 0 0 123\n0 0 1 456\n")
        with self.assertRaisesRegex(ValueError, "both streams"):
            io.packet_files(self.root, [trace])


if __name__ == "__main__":
    unittest.main()
