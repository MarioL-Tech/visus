"""Trusted private host only. Nothing starts or reads configuration on import."""
import asyncio
from dataclasses import dataclass
import ipaddress
import os
import re
from urllib.parse import urlsplit

import actuarius
import films


@dataclass(frozen=True)
class Binding:
    # All fields are from the same independently provisioned enrollment.
    # No defaults or per-request overrides from the TV, model or wire.
    target_id: str
    pairing_id: str
    origin: str
    certificate: str
    known_hosts: str
    identity: str
    ssh: str

    def command(self):
        host = urlsplit(self.origin)
        address = str(ipaddress.IPv4Address(host.hostname))
        if not host.port or self.origin != f"https://{address}:{host.port}":
            raise ValueError("Expected the enrolled private TV origin")
        actuarius.private_address(address)
        paths = (self.certificate, self.known_hosts, self.identity, self.ssh)
        if len(set(paths)) != len(paths) or not all(
                re.fullmatch(r"/[A-Za-z0-9_./-]+", path) and os.path.normpath(path) == path
                for path in paths):
            raise ValueError("Expected distinct fixed absolute paths")
        return [
            self.ssh, "-F", "/dev/null", "-S", "none", "-nT", "-a", "-x",
            "-oBatchMode=yes", "-oConnectionAttempts=1", "-oConnectTimeout=5",
            "-oClearAllForwardings=yes", "-oTunnel=no", "-oPermitLocalCommand=no",
            "-oStrictHostKeyChecking=yes", "-oGlobalKnownHostsFile=/dev/null",
            "-oUserKnownHostsFile=" + self.known_hosts, "-oUpdateHostKeys=no",
            "-oVerifyHostKeyDNS=no", "-oIdentitiesOnly=yes", "-oIdentityAgent=none",
            "-oPreferredAuthentications=publickey", "-i", self.identity,
            "tv@" + address, "visus-film-link",
        ]


class Start:
    """Construct only for an explicit owner Start. Even a failed attempt is spent."""
    def __init__(self, binding):
        self._binding = binding

    async def run(self, channel, *, now_ms):
        binding, self._binding = self._binding, None
        if binding is None:
            raise RuntimeError("Start already used")
        return await films.run_once(
            channel, target_id=binding.target_id, pairing_id=binding.pairing_id,
            origin=binding.origin, now_ms=now_ms, acquire=lambda: _ticket(binding))


async def _ticket(binding):
    command = binding.command()
    tls = actuarius.tv_trust(binding.origin, binding.certificate)
    read, write = os.pipe()
    with os.fdopen(read, "rb") as pipe:
        with os.fdopen(write, "wb") as output:
            proc = await asyncio.create_subprocess_exec(
                *command, stdin=asyncio.subprocess.DEVNULL, stdout=output,
                stderr=asyncio.subprocess.DEVNULL, env={}, cwd="/")
        try:
            async with asyncio.timeout(12):
                ticket = await actuarius.read_ticket(pipe, binding.origin)
                if await proc.wait() != 0:
                    raise ConnectionError("Ticket handoff failed")
                return ticket, tls
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
