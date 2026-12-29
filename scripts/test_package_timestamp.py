"""Run with python scripts/test_package_timestamp.py. No Home Assistant needed."""

import os
import py_compile
import unittest
from calendar import timegm
from importlib.machinery import SourceFileLoader
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __package__:
    from .package import COMPONENT, write_member
else:
    from package import COMPONENT, write_member

PANEL = COMPONENT + "panel.py"
LEGACY_TIME = (2026, 1, 1, 0, 0, 0)


def panel_zip(version):
    """Recreate both version strings and the original 5,871-byte file size."""
    tag = "tplink-deco-sms-panel-v" + version.replace(".", "")
    url = f"/tplink_deco_sms_static/panel-{version}.js"
    data = f'_SCRIPT = "{url}"\nTAG = "{tag}"\n'.encode().ljust(5871)
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        write_member(archive, PANEL, data)
    return stream.getvalue()


class PackageTimestampTest(unittest.TestCase):
    def test_same_size_upgrade(self):
        old, new = panel_zip("0.1.2"), panel_zip("0.1.8")
        self.assertEqual(new, panel_zip("0.1.8"))
        with ZipFile(BytesIO(old)) as before, ZipFile(BytesIO(new)) as after:
            previous = before.getinfo(PANEL)
            current = after.getinfo(PANEL)
            self.assertEqual(previous.file_size, current.file_size)
            self.assertNotEqual(previous.date_time, current.date_time)
            self.assertLess(current.date_time, LEGACY_TIME)
            self.assertEqual(current.date_time[-1] % 2, 0)
            for timestamp in (LEGACY_TIME, previous.date_time):
                with self.subTest(timestamp=timestamp), TemporaryDirectory() as tmp:
                    path = Path(tmp) / "panel.py"
                    path.write_bytes(before.read(PANEL))
                    os.utime(path, (timegm(timestamp),) * 2)
                    py_compile.compile(
                        str(path),
                        doraise=True,
                        invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
                    )
                    path.write_bytes(after.read(PANEL))
                    os.utime(path, (timegm(current.date_time),) * 2)
                    code = SourceFileLoader("panel", str(path)).get_code("panel")
                    self.assertIn(
                        "/tplink_deco_sms_static/panel-0.1.8.js", code.co_consts
                    )
                    self.assertIn("tplink-deco-sms-panel-v018", code.co_consts)


if __name__ == "__main__":
    unittest.main()
