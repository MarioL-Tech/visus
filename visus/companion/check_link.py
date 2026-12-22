"""Private connection check only. No account, model, approval or TV reply."""
import asyncio
import json
import os
import ssl
import stat
import sys

import aiohttp

from actuarius import listen_once, unique


async def check(origin, certificate):
    if not stat.S_ISFIFO(os.fstat(sys.stdin.fileno()).st_mode):
        raise ValueError("A private pipe is required")
    # Use only independently verified trust material, never from the ticket.
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_verify_locations(cafile=certificate)
    tls.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN  # Allow a trusted leaf as well as a CA.
    line = sys.stdin.buffer.readline(1025)
    if len(line) > 1024 or not line.endswith(b"\n"):
        raise ValueError("Invalid link")
    link = json.loads(line, object_pairs_hook=unique)

    async def decline(_mood):
        return None  # Prove receipt without recording or printing the selection.

    async def blocked(_):
        raise RuntimeError("Not available in connection checks")

    print("On Visus, choose Apps → Ask AI, select a mood, then Down → Ask Actuarius → OK.", flush=True)
    async with asyncio.timeout(100):
        result = await listen_once(link=link, authorize=decline, turn=blocked,
                                   origin=origin, tls=tls, review=blocked)
    if result != "declined":
        raise RuntimeError("No mood received")
    print("Connection verified. No model request or film cards sent.")


if __name__ == "__main__":
    if sys.argv[1:] in (["-h"], ["--help"]):
        print("Usage: visus-check-link HTTPS_ORIGIN TRUSTED_CERTIFICATE_PEM < private-pipe\n"
              "Read a one-use ticket from a pipe. Check one TV mood without sending cards.")
        sys.exit(0)
    if len(sys.argv) != 3:
        sys.exit("Usage: check_link.py HTTPS_ORIGIN TRUSTED_CERTIFICATE_PEM < private-pipe")
    try:
        asyncio.run(check(*sys.argv[1:]))
    except (ValueError, TypeError, RecursionError, RuntimeError, OSError, aiohttp.ClientError):
        sys.exit("Check failed or expired. Verify the origin and certificate before requesting a fresh link.")
