import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which("openssl"), "Needs OpenSSL 3")
class PhoneCertificateTest(unittest.TestCase):
    def test_temporary_signer_and_stable_identity(self):
        script = Path(__file__).resolve().parents[1] / "visus/phone-tls.sh"
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            runtime = Path(tmp) / "run"
            state.mkdir()
            runtime.mkdir()
            tls = state / "tls"

            def prepare(ip):
                return subprocess.run(
                    ["bash", "-eu", script, ip], capture_output=True,
                    env={**os.environ, "STATE_DIRECTORY": str(state), "RUNTIME_DIRECTORY": str(runtime)},
                )

            first = prepare("192.0.2.1")
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertFalse(list(runtime.iterdir()))
            self.assertEqual({p.name for p in tls.iterdir()}, {"server.key", "server.pem", "Visus-LAN.crt"})
            self.assertEqual((tls / "server.key").stat().st_mode & 0o777, 0o640)
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(tls / "server.pem", tls / "server.key")
            ca = (tls / "Visus-LAN.crt").read_bytes()
            self.assertNotIn(b"PRIVATE KEY", ca)
            self.assertEqual(prepare("192.0.2.1").returncode, 0)
            self.assertNotEqual(prepare("192.0.2.2").returncode, 0)
            self.assertEqual((tls / "Visus-LAN.crt").read_bytes(), ca)
