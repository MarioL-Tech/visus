# Visus

A remote-first TV shell for a dedicated Linux seat. The [Quickshell dashboard](visus/dashboard/README.md)
and [phone remote](visus/remote/README.md) talk to the unprivileged [Core](visus/CORE.md).
The right-side quick settings menu is a native overlay, not part of Jellyfin.

See the [roadmap](docs/roadmap.md) for open tasks and device test criteria.

## What belongs here

- `visus/dashboard/`: QML, icons and the supplied aurora artwork.
- `visus/core/`: app lifecycle, input, overlays, API and hardware adapters.
- `visus/remote/`: smartphone app and offline browser test.
- `visus/hyprland.lua`, `display.py`, `pair.py`: compositor and seat helpers.
- `visus/tv.nix`: dedicated NixOS TV seat, audio and locked TV account.
- `visus/graphics.nix`: optional Intel acceleration packages.
- `visus/phone.nix`: optional LAN-only phone access and runtime TLS setup.

## NixOS

Use a **dedicated TV machine**. This configuration takes over greetd, logs
in a locked, non-admin `tv` user automatically, starts Hyprland, enables
[Power-key suspend](visus/CEC.md#remote-power-and-system-sleep) but not
idle sleep, and enables NetworkManager, Bluetooth and PipeWire/WirePlumber.
Do not install over a desktop display manager or an existing personal
`tv` account. Keep boot, disks, hardware configuration, administrator
access, Wi-Fi credentials and state version in your host configuration.

For a checkout named `visus` next to your NixOS configuration, import
[the example](examples/tv.nix) or copy its settings into your host module.
With a flake input named `visus`, use `visus.nixosModules.default` instead
of the TV file and optionally `visus.nixosModules.intelGraphics`. The
modules use the host's nixpkgs; tested with x86_64 NixOS 26.05. Google
Chrome requires unfree package permission. Build before switching.

For an existing TV seat, `visus.nixosModules.session` (or `default.nix`)
only installs the session and Core. Supply the TV user, audio, graphics
and network yourself. Do not combine it with the dedicated seat module.

Phone access is **off by default**. See the example for the optional
iptables configuration, also available as `visus.lib.phoneLAN`. Reserve
the chosen private address and restrict access to a trusted LAN. After
activation and reboot, securely transfer only the public certificate
`/var/lib/visus-phone/tls/Visus-LAN.crt` from the TV. Verify its fingerprint
before trusting it on the phone. Never transfer server.key. The signing key
is discarded; arrange certificate replacement and re-trust before the
365-day server certificate expires. See [pairing](visus/remote/README.md).

## Before redistribution

Choose a code license and verify redistribution rights for the reference
backdrop (`visus/dashboard/aurora.jpg`), service marks and third-party
material. Replace assets if necessary. No license for those assets is implied.

## Checks

From this directory with Python 3.11+, aiohttp and OpenSSL:

    python3 -B -m unittest discover -s tests -p 'test_visus*.py'
    Hyprland --verify-config -c "$PWD/visus/hyprland.lua"

See [applications](visus/APPS.md), [system](visus/SYSTEM.md),
[HDMI-CEC](visus/CEC.md), [Home Assistant](visus/HOMEASSISTANT.md)
and [overlays](visus/OVERLAYS.md) for integration details. Test the UI in an
isolated Wayland session with temporary HOME and mocked system commands.
The dashboard can change network, audio, display and power state.
