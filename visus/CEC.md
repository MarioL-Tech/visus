# HDMI-CEC on Visus

`core/cec.py` uses one persistent `cec-client` from `pkgs.libcec` on Visus Core's PATH. It runs as the session user, not root. The first adapter libCEC can discover must open and acquire a playback address before TV actions become available. Missing or inaccessible hardware is normal; discovery retries every 15 seconds after failure. The settings page checks on entry and on **Refresh status**. It does not require CEC for other Visus controls.

## On the TV host

1. Enable HDMI-CEC and remote control forwarding on the TV (often branded Anynet+, Simplink, BRAVIA Sync, etc.). HDMI video and audio alone do not indicate CEC support. If there is no native adapter, use a libCEC-compatible USB adapter in the HDMI path rated for the desired resolution and refresh rate.
2. If detection fails, inspect the device and session ACLs on the TV host. Linux CEC devices typically use `/dev/cec*`; Pulse-Eight USB adapters may use `/dev/ttyACM*`. The active `tv` session needs read/write access to the specific adapter. Avoid broad serial-device permissions or running Core as root. No extra groups or device permissions are assumed. Avoid a second client competing for the adapter.
3. Refresh status. Test **Use Visus HDMI** with another input selected, then arrows, OK, Exit and Root Menu on the TV remote. Test TV volume at a safe level, mute, input selection and standby/wake. Keep the original remote available: standby can stop CEC reception, and changing inputs can redirect keys away from Visus. Recheck after reconnecting the adapter.

## Remote power and system sleep

The TV session leaves idle sleep off. On this dedicated machine logind
handles Linux Power and Sleep keys system-wide, including the case power
button. Release for suspend; hold the **remote** key for about five seconds
for an orderly shutdown (systemd 260). Do not hold the case button: firmware
can cut power. A remote that emits only a short pulse cannot signal a hold.

Before sleep, `visus-tv-sleep.service` asks Core for TV standby as user
`tv`. After resume it requests TV wake only if Core sent standby. It retries
while the USB adapter reconnects. A missing adapter does not block sleep.
This follows system sleep, not shutdown or cold boot. Any wake source may
turn the TV back on. Check `journalctl -b -u visus-tv-sleep.service`.

The sleeping PC cannot run Visus to interpret another press. The receiver
must send a USB wake signal, the USB port must stay powered, and firmware
and Linux must allow wake for that receiver. Identify the exact receiver
before adding a device-specific wake rule; don't enable all USB devices.
Some receivers wake on any key or motion, or send Power again on resume.
IR-only TV power cannot suspend or wake the PC via USB. Keep access to
the case button for the first suspend test.

## Core contract and limits

The existing authenticated action API accepts the following empty-payload actions, also usable via `visusctl cec.status '{}'` in the TV session:

- `cec.status` queries TV power (logical address 0). `available` means an adapter is usable, **not** that the TV supports every command. `power` can be `unknown` or a transition state. Refresh after power changes.
- `cec.on` and `cec.standby` address the TV, not the TV host. Some TVs forward standby to other equipment. Visus does not automatically request wake or source activation on startup.
- `cec.source` requests active source for Visus. `cec.input` sends the TV's Input Select key, which may cycle inputs or open the TV's selector. Select there with the TV remote. No assumption is made about port numbers, and Visus does not impersonate a TV to route arbitrary HDMI paths.
- `cec.louder`, `cec.quieter`, `cec.mute` send TV remote key presses and releases, not PipeWire volume changes. TV firmware and audio routing determine whether they work.

`requested` means the client processed the command, not that the TV applied it. `busy` means the action was not submitted. No raw CEC commands are accepted. Incoming TV frames addressed to Visus can generate only arrows, Return, Back and Home. HDMI-CEC itself is unauthenticated: trust attached HDMI devices as physical keyboard users, not as authenticated API clients. TVs may consume keys locally.

Run `python3 -B -m unittest discover -s tests -p test_visus_cec.py -v` for simulated adapter tests. The protocol parser targets the pinned libCEC 7.1.1 console output. Tests do not verify hardware compatibility or TV behavior.
