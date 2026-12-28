# System settings

From Home, open **Menu → Settings**. Back from the Settings grid remembers
the highlighted category until the dashboard restarts. Returning only
highlights a tile; it does not reopen a dialog. Leaving from Power resets
the highlight to Display.

**Menu → Smart Home** opens room and device navigation without launching a
player. Close any open setup dialog first. **Menu → TV controls…** groups
HDMI source, input, wake and standby. It starts on **Back to menu**.
Back from that submenu returns to Quick settings; standby still needs
separate confirmation. Mute and the volume-key target stay in Quick settings.

In **Settings → Audio**, choose **Outputs** (all), **HDMI** or **Bluetooth**.
With one unambiguous match, OK requests it directly. With several listed,
OK opens a list on **Back** without changing anything. Use Up/Down, then
press OK again to request the highlighted output, or click a row directly.
Back cancels. Home leaves. If the list changes, go Back and reopen it to
see new outputs. The count includes disabled rows.

Letters stay with each software output for this visit to Audio only. A
nickname or an excerpt from a long name may help tell similar rows apart.
Letters don't identify physical ports. **Unavailable** means the original
output disappeared. **Ambiguous** means its system name was missing or
shared with another sink, possibly outside this list. Don't guess: check
the devices and reopen Audio for a fresh list. **No match** means there
was nothing to request.

**System default** shows what the system currently reports, not necessarily
what an app uses. **Last request** is separate and lasts until you leave
Audio. **Not current** can mean a delay or refusal. **Now default** only
means the reported default matches the request, not that it caused the
change or that sound reached the TV.

Leave card profile selection to WirePlumber. The HDMI priority rule ranks
existing sinks only. Active PipeWire links do not guarantee audible output.
Check the default sink with `wpctl status -n` and confirm sound by ear.

The [isolated check](#offline-keyboard-checks)
`python3 -IB tests/visus_display.py tests/visus-audio.py` uses fictional
outputs at 720p. It checks selection, preference attempts, status labels
and layout, not audio routing.

`SystemSettings.qml` takes a `category` of `display`, `network` or `system`.
The dashboard applies the following preferences from the Core snapshot and
subsequent updates. Read them with `system.preferences` or `system.display`;
pass one or more fields to `system.setDisplay` to persist them.

| Field | Default | Choices |
| --- | --- | --- |
| homeLayout | classic | classic, dock |
| textSize | 90 | 80, 90, 100 percent |
| wallpaper | aurora | aurora, solid |
| animations | true | true, false |
| saver | 3 | 0 (off), 1, 3, 5, 10, 15 minutes |
| saverMusic | true | true (show playing track), false (clock only) |
| timeout | 0 | 0 (never), 5, 10, 15, 30, 60 minutes |

The mountain panorama uses the existing `aurora` preference in both Home
layouts. Solid black (`solid`) hides the panorama and page backgrounds;
the illustrated Settings tiles remain recognizable. Turning off animations
stops the moving lines, focus transitions and menu slides. The saver clock
still changes position each minute. Display shows a miniature of the saved
Home layout and wallpaper, not a live screenshot. Resolution, refresh
and scale still use a separate timed preview with rollback.

An appearance change can be saved even if the following monitor check
fails. Check the refreshed Display row and Home before pressing OK again:
another press can switch the layout back. Core keeps the error response,
but on this failure it also rereads the saved appearance. It sends a
complete, valid set of values to local watchers only, without retrying
the write. A subsequent appearance write attempt supersedes that update.
This ordering applies to changes made through the same Core, not external
file edits. The Display row can briefly show an older read; it does not
override a newer Home update. This does not confirm or cancel a mode preview.

`tests/visus-layout.py` replays temporary settings results through a
fictional watch and command client in the isolated display harness. It
checks the displayed Home layout, not a real monitor or a network service.

The screensaver runs on Home, not over a foreground player or active
dialog. Start it manually from Menu on Home. Screen timeout powers down the
display independently; choose a longer timeout than the screensaver delay
if you want to see both.

**Settings → Display → Screensaver music** controls the clock screen,
not playback. **Clock only** hides the Spotify logo, title and artist
even when tracks change. The date and time remain. It does not hide
Home, Now Playing or independent notifications after a wake or lock
the TV. **Show playing track** shows the title and artist on separate
lines only during active playback. With animations off the background
stays still and the clock changes position without sliding.

### Screensaver wake

The first press should only reveal Home. Home, Back, OK and Menu shortcuts
ask the local dashboard to dismiss the clock before forwarding anything to
Core. This works independently of window focus. The IPC call only dismisses
the saver or extends its guard. It grants no confirmation or other action.
If the dashboard fails to answer, OK is dropped to prevent a delayed launch.
Native key events, air mouse clicks, motion and idle resume share the guard.
Allow 450 ms of quiet before using a fresh button. If a Smart Home shortcut
opens setup during wake, its controls wait for the same quiet interval.
Back then returns to the selected Home shortcut in Classic or Dock.

A moving clock proves the dashboard is drawing. It does not prove that the
receiver or compositor delivered input. On older builds the clock could
remain visible over live controls. Stop sending commands if the clock stays
on screen. Check for an AuroraSaver visibility binding loop during separately
authorized diagnostics. Do not retry OK blindly or interrupt power.

For builds with the diagnostic getter, use the local TV session's
Quickshell IPC with the running dashboard path. The path is the
`VISUS_SHELL` value in the installed wake helper. Use `qs ipc ... show`
to check for the getter first. Older builds expose only `wake()`, which
changes state. Never run the wake helper itself to query status.

```sh
qs ipc -p "$VISUS_SHELL" show
qs ipc -p "$VISUS_SHELL" call screensaver status
```

The status JSON contains the requested `saving` flag, the clock item's
`visible` flag, dashboard window visibility (`dashboard`) and `guard`.
`exits` counts saver dismissals from any source. `ipcConsumed` counts
consumed IPC wake calls, including repeats during the guard. Both counters
reset with the dashboard. No keys, page content or timestamps are stored.
A persistent mismatch between `saving` and `visible` suggests a QML
visibility problem. A rising IPC count confirms Quickshell received and
consumed a request. An unchanged count alone cannot identify a failed
binding because another wake path may have dismissed the saver already.
Core overlay status does not report this clock.

Core dispatches `system.status`, `system.network`, `system.preferences`, `system.display`, `system.setDisplay`, `system.confirmDisplay`, `system.cancelDisplay` to `systeminfo.handle(action, data)` without the `system.` prefix. The service PATH in `core.nix` includes `nmcli`, `hyprctl` and `visus-display`. No admin permissions needed.

## Using the settings

Visus starts in D-pad mode. The cursor is hidden, relative mouse motion
is suppressed, and left/right clicks act as OK/Back. For a sign-in screen,
phone touchpad or air-mouse test, use **Home → Menu → Toggle pointer**
before opening the app. Repeat to switch back. **Super+P** also toggles
the pointer inside an app. This choice lasts only for the current session.

**Settings → System → Remote test** checks the focused dashboard, not the
raw USB device. Press each arrow and OK, hold an arrow, then move the air
mouse and click. Green means received. Some remotes send several presses
instead of auto-repeat. Back closes the test and clears the counters.
Keyboard, phone and CEC events also count; use only the remote during the
test. No typed text, device IDs or input history are saved.

This is not a key grab. Home, Menu, media and volume shortcuts still work
normally. Do not test Power here: it can switch off the TV or computer.
Keep a keyboard or paired phone handy in case Back is not mapped.

- Display: Up/Down selects rows. Left/Right stages a resolution, refresh rate or scale. Enter tests the staged combination. Enter again to keep it, or Back to revert. Core rolls the preview back after 20 seconds even if Quickshell closes. Selecting Automatic restores the original 4K60 → Full HD policy. Appearance changes apply immediately. Select Dashboard text and use Left/Right for 80%, 90% or 100%. This changes Visus, not text inside external apps. The dashboard always fits the TV canvas; changing output scale affects application UI and rendering, not the dashboard layout.
- Network: NetworkManager reports connection status, Ethernet and Wi-Fi adapters and all their IPv4/IPv6 addresses, including link-local addresses. A connected adapter does not prove internet access. Select Wi-Fi for the existing radio and connection controls.
- System: readings refresh every four seconds. CPU utilization samples `/proc/stat` over 250 ms. Memory used excludes `MemAvailable`. Storage is for `/` only, not a sum across Btrfs subvolumes. Temperature is the hottest available CPU package/core sensor; no compatible readable sensor means unavailable.

## Display safety and API

If the dashboard loses contact with Core during a preview, OK cannot keep
that preview after reconnection. Press Back to request rollback, then test
again. Core checks the 20-second deadline before and after reading the
current output, even if the rollback timer is still waiting to run.

For the single-TV setup, `system.display` returns the focused output, actual mode and scale plus advertised modes. `system.setDisplay` accepts `{output, mode, scale}` using those values or `{"mode":"auto"}`. The response includes a temporary `preview` identifier. Within 20 seconds send `{"preview":"…"}` to `system.confirmDisplay` or `system.cancelDisplay`. Only confirmation persists the selection to `~/.config/visus/output.json`; appearance is in `~/.config/visus/appearance.json`. A matching advertised mode on the same connector is restored on login/reconnection, otherwise the helper falls back to automatic mode. `Super+F` forces Full HD temporarily without reading the saved profile. If necessary remove the saved output profile as the TV user before restarting the session.

Mode detection checks compositor state, not the physical signal. Timeout rollback needs Core and the compositor to remain alive. An interrupted Core process can leave an unconfirmed mode active until the next session. Verify actual signal, color/overscan, fractional scaling, TV reconnect and timeout/wake on the TV host. Test locally without changing outputs: `python3 -B -m unittest discover -s tests -p test_visus_systeminfo.py -v`.

## Offline keyboard checks

All automated display checks, including previews, require the repository
launcher on Linux. Use a regular user with unprivileged user, PID, mount
and network namespaces, procfs, util-linux, Bash and iproute2. Keep the
checkouts, tools and any retained output outside /tmp, /run/user and
/dev/shm. Only use trusted tools on PATH. The launcher clears the desktop
environment, uses fresh temporary filesystems, disables mount propagation
and gives the test only loopback. Missing isolation means **skip the test**.
Never wrap a command in an external X server or run a GUI helper directly:
network isolation alone still shares X socket files and display locks.

Run the inert check first (Python standard library and Node, no GUI packages).
The second command repeats it and runs Tk, Sway and offline Electron
regressions inside nested isolation, with outer socket and lock sentinels.
It additionally needs tkinter, aiohttp, OpenSSL, Xvfb, xvfb-run, xauth,
Electron and the dashboard tools below.

```sh
python3 -I -B tests/visus_display.py isolation-check
python3 -I -B tests/visus_display.py isolation-check --regress
```

Use the repository root with Python 3, dbus-daemon, Sway, Quickshell
and wtype on PATH. The following tests launch a temporary headless TV
dashboard. They use synthetic inputs, dummy settings and stub commands.

For Core Picks tests, build the read-only Qt clock with the same Qt as
Quickshell. From the standalone flake use
`clock=$(nix build --no-link --print-out-paths .#visus-picks-clock)`.
For another checkout, call `picks-clock.nix` with that seat's package set.
The session launcher supplies this exact directory to Quickshell; it is
not a system-wide QML import path. Neither the Python tools check nor the
offline mood shelf tests that import. For any private Wayland fixture that
renders Core Picks, put `--picks-clock "$clock"` after its own arguments.
After the isolation check, run:

```sh
python3 -IB tests/visus_display.py tests/visus-picks.py --external --picks-clock "$clock"
python3 -IB tests/visus_display.py tests/visus-picks-expiry.py --picks-clock "$clock"
python3 -IB tests/visus_display.py tests/visus-picks-expiry.py --absent
```

The expiry fixture uses a fictional watch, injected elapsed times and a
private Wayland keyboard and pointer, not actual suspend. The last case
omits the clock and checks that another confirmation can still open.

- `python3 -I -B tests/visus_display.py tests/visus-wake-ipc.py` uses grim and a stub Core to check
  the status getter and wake dispatch without keyboard injection. Add
  `--idle` to wait for the real one-minute idle delay.
- `python3 -I -B tests/visus_display.py tests/visus-saver.py --picks-clock "$clock"` adds grim and checks a private Wayland
  pointer, repeated and held keys, compositor wake commands and safe
  activation after wake. It selects the second shortcut so a reset to
  the first would fail. In Classic and Dock, with animations on and off,
  it checks that rapid OK presses or Back only wake the screen and that
  a separate OK then activates the selected shortcut.
- `python3 -I -B tests/visus_display.py tests/visus-music.py` also needs dbus-next. A mock player
  withdraws and restores playback controls in Now Playing. The test
  checks progress, paused playback, clock-only mode, phone offer
  priority, fallback artwork and that OK still opens Spotify rather
  than skipping a track. It also checks focus when the generic ad
  label appears with Previous or Next selected, then music returns.
  At 80%, 90% and 100% text size it checks that a new widget leaves
  focus on Listen (Classic) or YouTube (Dock), and that losing the
  focused player restores that same tile without issuing a command.
  Add `--idle` for the real one-minute saver delay.
  This does not simulate Spotify's ad policy or verify audible playback.
- `python3 -I -B tests/visus_display.py tests/visus-prompts.py --picks-clock "$clock"` checks the Jellyfin address editor
  and protected prompts, including Spotify Chrome authorization.
- `python3 -I -B tests/visus_display.py tests/visus-settings.py --picks-clock "$clock"` checks Home Assistant address and
  masked token entry, cancellation and separate approval, then a synthetic
  room and device, Dock return, Settings selection and TV submenu Back.
- `python3 -I -B tests/visus_display.py tests/visus-wifi.py` uses a fake wireless adapter and a
  dummy stdin consumer to check password entry and confirmation. A change
  to the network name, security type, saved status or adapter, or a
  connection in progress at confirmation, clears the draft and requires
  a fresh selection. Add `--join` to run just the Wi-Fi editor and launch
  checks. They use a virtual keyboard burst and separately inject changes
  between confirmation and the stdin write.

  Confirming a new network freezes its masked field. Back, loss of focus
  or a detected change to the review before the write withholds the
  password. If startup is not confirmed within five seconds, the dashboard
  drops the draft and releases the controls. This does not undo a command
  already submitted or recall a password already written. Check the
  connection before deciding whether to start a new attempt.

These checks do not establish device connectivity or physical presence.

## G20S receiver check for maintainers

The dashboard receives the same Return key from some physical buttons and
from virtual input. Never authorize a sensitive action from its press count,
repeat flag or hold duration.

For an authorized hardware check, use **Settings → System → Remote test**
in D-pad mode with the pointer off. Close account pages and prompts first.
From a trusted administrator session on the x86-64 TV host, run the reviewed
`python3 -I -B visus_g20s.py --check` from the Visus module directory with existing
read access to the receiver. Do not grant the TV account input group access.
When Ready appears, tap OK once, release, pause, then hold OK for two
seconds and release. Use no other inputs during the 15-second check.

This optional test is outside the running TV service. It requires a single
HAOBO Technology USB receiver (4842:0001) on the PCI USB controller.
It opens matching interfaces read-only without grabbing them. Per-descriptor
filters select only Enter, keypad Enter, left click, OK and Select. The
summary contains the interface, event node, candidate button, duration
and repeat count. It writes no files and grants no permissions or approvals.

## Physical phone pairing confirmation

Pair phone first shows an HTTPS check QR. It grants no access. After
checking the connection, tap OK again to arm the pairing prompt. Wait
for the hold instruction. Hold physical G20S OK for 2–6 seconds and
release within 15 seconds. Back cancels. Local F12 is still available.
Only scan the second QR if you intend to give this phone control.

The TV runs `visus-phone-approval` on a dedicated local socket at
`/run/visus-phone-approval.sock`. It uses the same restricted receiver
checks as Chrome and media sharing. An advisory lock on the receiver
prevents multiple helpers counting the same hold. None grabs input from
Hyprland. The phone client refuses a Chrome reply. Leaving the check,
changing selection or losing focus disarms the current request. The
existing TV-only Core action issues the code. A phone cannot supply
approval flags. Revoke all devices still requires local F12 twice.

Run `python3 -I -B tests/visus_display.py tests/visus-phone-approval.py` with the private Sway
test dependencies to exercise the dashboard with a fixture socket.
This does not test the actual device node, group permissions or TLS.

## Remove one paired browser

Settings → Phone remote → Paired devices shows one browser ID and
pairing time at a time. Left/Right selects a pairing. OK requests a
fresh 2–6 second physical hold via `visus-revoke-approval` on its own
local socket. The answer applies only to the same focused ID. Moving,
losing focus, leaving or pressing Back cancels confirmation. Local F12
twice also works. The pairing, sign-in and sharing helpers cannot
confirm removal. Use `python3 -I -B tests/visus_display.py tests/visus-revoke.py` for the
private Wayland test with disposable IDs and a simulated hold socket.

## Physical photo and video confirmation

For an incoming offer, tap OK, wait for the hold instruction and use
the same physical hold as pairing. The separate `visus-share-approval`
helper only accepts the sharing reply. Back declines, F12 accepts, and
losing focus or replacing the offer cancels a pending check. Run
`python3 -I -B tests/visus_display.py tests/visus-share-approval.py` for the private socket test.

## Physical Jellyfin server confirmation

The Applications editor uses `visus-jellyfin-approval` and the separate
`/run/visus-jellyfin-approval.sock` with the shared receiver lock. No URL
is sent to this helper. Only a fresh Jellyfin reply while the same address
is under review can save or clear it. A changed draft, opening the keyboard,
Back, loss of focus or watch interruption disarms the check. Local F12
remains available. The same dialog, draft and protection must remain in
effect until the one address write to the client's stdin, including for
F12 and ordinary OK. Each attempt owns its own processes. A five-second
startup timer releases a missing executable, not a running approval;
there is no automatic resubmission.

After the write, Back dismisses the editor but cannot undo the request.
The row shows a pending change until that client exits. A successful
response supplies the saved address (including an explicitly empty one).
Missing or null readback means unknown, not cleared. Test this boundary
with `python3 -I -B tests/visus_display.py tests/visus-jellyfin-review.py`
using inert helpers. It counts stdin handoffs, not HTTP requests or
changes on disk. Test the surrounding prompts with
`python3 -I -B tests/visus_display.py tests/visus-prompts.py --picks-clock "$clock"` in the
private Wayland fixture, never against a real server or account.

## Physical Home Assistant Save confirmation

Only **Save and connect** can request `visus-ha-save-approval`. It uses
`/run/visus-ha-save-approval.sock`, the shared receiver lock and the same
measured KEY_SELECT hold as Jellyfin. No server or token goes to this helper.
The dashboard waits for a frame update opportunity with the hold instruction
in place before acknowledging readiness with one fixed byte (`A`). This
only arms the receiver; it cannot confirm Save or prove the screen was seen.
The press must start after acknowledgement. Allow up to two seconds to arm,
then release within 15 seconds. Only the matching one-shot reply is valid.

Save also checks for suspend by comparing elapsed Linux BOOTTIME and
monotonic intervals. Input timestamps remain monotonic. The dashboard
checks the same focused review and deadlines through the single stdin write.
On interruption start a new review. Never assume a submitted Save was undone.
See [setup and F12 fallback](HOMEASSISTANT.md). For the fictional form and
disposable approval socket, run
`python3 -I -B tests/visus_display.py tests/visus-ha-save.py` after the
isolation check. No hardware, actual server or real token is involved.

## Physical Chrome sign-in confirmation

Spotify, Prime Video, Disney+ and Joyn use the same physical hold.
The socket and success reply retain the original Spotify naming for
compatibility. The dashboard cancels a pending check if the app changes.

The supported G20S receiver must send KEY_SELECT for OK.
The TV user gets access to the request socket, never to the input group.
The system socket at `/run/visus-spotify-approval.sock` launches a short-lived
helper with a read-only device allowance for the udev link
`/dev/visus-g20s-select`. No listener is exposed over the network.
The receiver must match the USB ancestry, interface, identity and device
permissions checked by `visus_g20s.py`. The client sends no request fields.
All hold checks reject an incomplete input record or an overflow marker
anywhere in the same read as the release. Start a fresh check after
interrupted input; do not extend or reuse the previous hold.

Selecting Sign in with Chrome starts a 15-second check when phone control
is configured. A new press and release of physical OK lasting 2–6 seconds
is required. Repeats do not count. Loss of focus, Back or changing the
selection cancels the request. The answer only applies to this open Chrome
prompt. A keyboard F12 remains available. Other protected actions keep
their existing controls. The normal Google sign-in page remains unmodified.

After authorized activation, verify the receiver link and socket permissions.
Check cancellation, a short tap and repeated phone OK before the physical hold.
Stop when Chrome opens. Test real authentication separately with the owner.
Do not add the TV user to input or relax device ACLs to work around a failure.
