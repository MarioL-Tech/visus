"""Synthetic checkout-only tests. Never read or edit an existing checkout fixture."""

from contextlib import chdir, redirect_stdout
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import public_source as audit


class Inputs(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = tmp / "source"
        root.mkdir()
        self.enterContext(chdir(root))
        self.outside = tmp / "sentinel"
        self.outside.write_bytes(b"synthetic outside data")
        files = {"flake.nix": b"", "visus/core.nix": b"", "visus/session.nix": b""}
        for folder, leaf in (("core", "sample.py"), ("remote", "sample.js"), ("dashboard", "sample.jpg")):
            module = "session" if folder == "dashboard" else "core"
            files[f"visus/{module}.nix"] += (
                f"{folder}Source = pkgs.lib.fileset.toSource {{\n      ./{folder}/{leaf}\n  }};\n"
            ).encode()
            files[f"visus/{folder}/{leaf}"] = b"\xff\xd8\xff\xd9" if leaf.endswith(".jpg") else b""
        self.files = files
        for name, content in files.items():
            p = Path(name)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
        self.enterContext(patch.object(audit.subprocess, "check_output",
                                       return_value=("\0".join(files) + "\0").encode()))

    def scan(self, refused, count=1):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(audit.check(), refused)
        lines = output.getvalue().splitlines()
        self.assertRegex(lines[0], r"^6 tracked paths; [01] images; \d+ flags$")
        expected = [f"unsafe or unreadable checkout input {count}"] if refused else []
        if "runtime manifest 1" in lines and refused:
            expected.append("runtime manifest 1")
        self.assertCountEqual(lines[1:], expected)

    def test_denial_and_recovery(self):
        real_read = os.read
        sentinel = self.outside.stat()

        def guarded(fd, size):
            self.assertFalse(os.path.samestat(sentinel, os.fstat(fd)))
            return real_read(fd, size)

        self.enterContext(patch.object(os, "read", guarded))
        self.scan(False)
        for name in ("visus/core.nix", "visus/dashboard/sample.jpg"):
            p = Path(name)
            for substitute in ("hard", "symbolic", "fifo"):
                p.unlink()
                if substitute == "hard":
                    p.hardlink_to(self.outside)
                elif substitute == "symbolic":
                    p.symlink_to(self.outside)
                else:
                    os.mkfifo(p)
                self.scan(True)
                p.unlink()
                p.write_bytes(self.files[name])
                self.scan(False)

    def test_races(self):
        real_open, real_read = os.open, os.read
        for name in ("visus/core.nix", "visus/dashboard/sample.jpg"):
            p = Path(name)
            for moment in ("open", "read", "ancestor"):
                replacement = Path("replacement")
                replacement.write_bytes(self.files[name])
                original = p.stat()
                moved = Path("moved")

                def opening(component, flags, **kwargs):
                    if moment == "open" and component == p.name:
                        replacement.replace(p)
                    return real_open(component, flags, **kwargs)

                def reading(fd, size):
                    if os.path.samestat(original, os.fstat(fd)):
                        if moment == "read":
                            replacement.replace(p)
                        elif moment == "ancestor":
                            p.parent.rename(moved)
                            p.parent.symlink_to(moved.absolute())
                    return real_read(fd, size)

                with patch.object(os, "open", opening), patch.object(os, "read", reading):
                    # Replacing the product directory invalidates all five children.
                    self.scan(True, 5 if moment == "ancestor" and p.parent == Path("visus") else 1)
                if moment == "ancestor":
                    p.parent.unlink()
                    moved.rename(p.parent)
                    replacement.unlink()
                self.scan(False)


if __name__ == "__main__":
    unittest.main()
