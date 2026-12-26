"""Offline release preflight for a standalone Visus checkout. No matched data in output."""

from collections import Counter
from contextlib import ExitStack
import ipaddress
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


def checkout_bytes(name):
    """Only for a source checkout, never for deduplicated store or build outputs."""
    parts = Path(name).parts
    if not parts or name.startswith("/") or ".." in parts or "/".join(parts) != name:
        raise ValueError

    def fingerprint(info):
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 2**20:
            raise ValueError
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    with ExitStack() as stack:
        def acquire(parent, component, flags):
            fd = os.open(component, os.O_RDONLY | os.O_NOFOLLOW | flags, dir_fd=parent)
            stack.callback(os.close, fd)
            return fd

        parent = acquire(None, ".", os.O_DIRECTORY)
        chain = []
        for component in parts[:-1]:
            child = acquire(parent, component, os.O_DIRECTORY)
            chain.append((parent, component, child))
            parent = child

        def current():
            return fingerprint(os.stat(parts[-1], dir_fd=parent, follow_symlinks=False))

        before = current()
        fd = acquire(parent, parts[-1], os.O_NONBLOCK | os.O_NOCTTY)
        if fingerprint(os.fstat(fd)) != before:
            raise ValueError
        data = os.read(fd, before[2] + 1)
        if len(data) != before[2] or fingerprint(os.fstat(fd)) != before or current() != before:
            raise ValueError
        for base, component, child in reversed(chain):
            entry = os.stat(component, dir_fd=base, follow_symlinks=False)
            if not os.path.samestat(entry, os.fstat(child)):
                raise ValueError
        return data


def text_flags(text):
    if re.search(r"/home/(?!tv(?:/|\b))[\w.-]+|/Users/[a-z][\w.-]+/|/run/user/\d+|/nix/store/\w{32}-", text):
        yield "local path"
    if re.search(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|\.ts\.net\b|ssh-(?:rsa|ed25519) ", text):
        yield "contact or identity"
    if re.search(r"(?i)\b(?:[a-f0-9]{2}:){5}[a-f0-9]{2}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----", text):
        yield "device or key"
    for value in re.findall(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", text):
        try:
            ip = ipaddress.IPv4Address(value)
        except ValueError:
            continue
        if ip.is_loopback or any(ip in net for net in DOCS):
            continue
        if any(ip in net and ip != net.network_address for net in PRIVATE):
            yield "private address"


DOCS = tuple(map(ipaddress.ip_network, ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")))
PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")))


def basic_image(data):
    # Check container metadata, not visual content or decoder correctness.
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        pos = 8
        while pos + 12 <= len(data):
            kind = data[pos+4:pos+8]
            pos += 12 + int.from_bytes(data[pos:pos+4], "big")
            if kind == b"IEND":
                return pos == len(data)
            if kind not in (b"IHDR", b"bKGD", b"IDAT"):
                return False
    if data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"):
        # APP segments and comments also occur between progressive scans.
        for marker in re.finditer(rb"\xff([\xe0-\xef\xfe])", data):
            if not data.startswith(b"\xff\xe0\x00\x10JFIF\x00", marker.start()):
                return False
        return True
    return False


def runtime_files(paths, modules):
    for folder in ("core", "remote", "dashboard"):
        expected = {p.removeprefix("visus/") for p in paths
                    if p.startswith("visus/" + folder + "/") and not p.endswith((".md", ".cjs"))}
        block = re.search(r"\b" + folder + r"Source = pkgs\.lib\.fileset\.toSource \{(.*?)\n  \};",
                          modules, re.S)
        if not block or not expected:
            return False
        actual = set(re.findall(r"^      \./(\S+)$", block[1], re.M))
        if actual != expected:
            return False
    return True


def check():
    # Keep examples fragmented so this source can scan itself.
    for sample in ("/home/" + "sample/docs", "role@" + "example.org",
                   str(PRIVATE[0][1]), "aa:bb:cc:" + "dd:ee:ff"):
        if not list(text_flags(sample)):
            raise ValueError
    if list(text_flags("127.0.0.1 192.0.2.10 /home/tv/Music")):
        raise ValueError
    if basic_image(b"\xff\xd8\xff\xe1test\xff\xd9"):
        raise ValueError

    paths = subprocess.check_output(["git", "ls-files", "-z"], stderr=subprocess.DEVNULL).decode().split("\0")[:-1]
    if "flake.nix" not in paths or "visus/core.nix" not in paths:
        raise ValueError
    failures = Counter()
    images = 0
    modules = ""
    for name in paths:
        p = Path(name)
        image = p.suffix in (".jpg", ".png")
        if not image and p.suffix not in {".nix", ".py", ".qml", ".md", ".js", ".cjs", ".html",
                            ".css", ".svg", ".webmanifest", ".lua", ".sh", ".patch"} and name not in {
                                ".gitignore", "flake.lock", "visus/companion/films.example.json",
                                "visus/picks-clock.cpp"}:
            failures["unreviewed type"] += 1
            continue
        try:
            raw = checkout_bytes(name)
            if image:
                images += 1
                if not basic_image(raw):
                    failures["image metadata"] += 1
                continue
            content = raw.decode("utf-8")
        except (OSError, ValueError):
            failures["unsafe or unreadable checkout input"] += 1
            continue
        if name in ("visus/core.nix", "visus/session.nix"):
            modules += content
        failures.update(set(text_flags(name + "\n" + content)))
        if p.suffix == ".nix" and re.search(r"\$\{\./(?:visus/)?(?:core|dashboard|remote)/?\}", content):
            failures["directory interpolation"] += 1
    if not runtime_files(paths, modules) or runtime_files(paths + ["visus/core/unlisted.py"], modules):
        failures["runtime manifest"] += 1
    print(len(paths), "tracked paths;", images, "images;", sum(failures.values()), "flags")
    for category, count in sorted(failures.items()):
        print(category, count)
    return bool(failures)


if __name__ == "__main__":
    try:
        sys.exit(check())
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit("incomplete checks 1")
