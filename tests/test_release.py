"""Offline checks for release artifacts, reproducibility, and dataset boundaries."""
import contextlib
import csv
import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from tools import dataset, quote, verify


class ResearchTests(unittest.TestCase):
    def test_release(self):
        with contextlib.redirect_stdout(io.StringIO()):
            verify.verify_weights()
            verify.verify_results()

    def test_drawdown(self):
        self.assertAlmostEqual(verify.drawdown([1, 1.25, .75, 1.6]), -.40)
        self.assertEqual(verify.drawdown([1, 2]), 0)

    def test_quote(self):
        row = [""] * 31
        row[1:5] = ["示例", "600519", "110", "100"]
        row[30] = "20261225150000"
        payload = ('v_sh600519="' + "~".join(row) + '";').encode("gb18030")
        output = quote.parse(payload)
        self.assertAlmostEqual(output[quote.symbol("600519")][3], .1)
        self.assertEqual(quote.symbol("000001"), "sz000001")
        self.assertEqual(quote.symbol("920001"), "bj920001")
        self.assertEqual(quote.parse(b'v_sh600519="bad";'), {})
        with self.assertRaises(ValueError):
            quote.symbol("../bad")

    def test_model_files(self):
        manifest = verify.load(verify.ROOT / "ai_v2/manifest.json")
        self.assertAlmostEqual(sum(manifest["formula"]), 1.)
        w = verify.load(verify.ROOT / "ai_v2/models/final/blend.json")
        self.assertEqual(len(w["keys"]), 10)
        self.assertAlmostEqual(sum(w["weights"]), 1., places=5)
        for item in verify.read(verify.R / "splits.csv"):
            self.assertLess(item["last60"], item["end"])
            if item["fold"] != "final":
                self.assertLess(item["end"], item["forecast"])
            m = verify.load(verify.ROOT / "ai_v2/models" / item["fold"] / "experts_143.json")
            self.assertEqual(m["last_signal"]["60"], item["last60"])


class ArchiveTests(unittest.TestCase):
    def create(self, path, extra="reports/schema.csv", damaged=False):
        content = io.StringIO()
        rows = csv.writer(content)
        rows.writerow(["relative_path", "bytes", "sha256"])
        names = ["data/ashare.duckdb", "raw/quant.duckdb", extra]
        with zipfile.ZipFile(path, "w") as z:
            for name in names:
                z.writestr(name, b"abcd")
                rows.writerow([name, 4, hashlib.sha256(b"abcd").hexdigest() if not damaged else "0"*64])
            z.writestr("DATASET.csv", content.getvalue())

    def test_valid_no_overwrite(self):
        with TemporaryDirectory() as root, contextlib.redirect_stdout(io.StringIO()):
            base = Path(root)
            archive = base / "data.zip"
            self.create(archive)
            dataset.process(archive, True, base)
            self.assertEqual((base/"raw/quant.duckdb").read_bytes(), b"abcd")
            with self.assertRaises(FileExistsError):
                dataset.process(archive, True, base)

    def test_path_and_corruption(self):
        with TemporaryDirectory() as root:
            base = Path(root)
            archive = base / "data.zip"
            for path in ["../bad.py", "ai/report.py", "reports/x.txt", "DATA/schema.csv", "ai_v2/raw/../file"]:
                self.create(archive, path)
                with self.assertRaises(ValueError):
                    dataset.process(archive, True, base)
            self.create(archive, damaged=True)
            with self.assertRaises(ValueError):
                dataset.process(archive, True, base)
            self.assertFalse((base/"data").exists())


if __name__ == "__main__":
    unittest.main()
