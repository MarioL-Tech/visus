# System settings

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
| timeout | 0 | 0 (never), 5, 10, 15, 30, 60 minutes |

The Current wallpaper uses the existing `aurora` preference. Solid black uses
`solid`. Turning off interface animations stops the moving lines, focus
transitions and menu slides. The saver clock still changes position each minute.

The screensaver runs on Home, not over a foreground player or active
dialog. Start it manually from Menu on Home. Screen timeout powers down the
display independently; choose a longer timeout than the screensaver delay
if you want to see both.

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

For the single-TV setup, `system.display` returns the focused output, actual mode and scale plus advertised modes. `system.setDisplay` accepts `{output, mode, scale}` using those values or `{"mode":"auto"}`. The response includes a temporary `preview` identifier. Within 20 seconds send `{"preview":"…"}` to `system.confirmDisplay` or `system.cancelDisplay`. Only confirmation persists the selection to `~/.config/visus/output.json`; appearance is in `~/.config/visus/appearance.json`. A matching advertised mode on the same connector is restored on login/reconnection, otherwise the helper falls back to automatic mode. `Super+F` forces Full HD temporarily without reading the saved profile. If necessary remove the saved output profile as the TV user before restarting the session.

Mode detection checks compositor state, not the physical signal. Timeout rollback needs Core and the compositor to remain alive. An interrupted Core process can leave an unconfirmed mode active until the next session. Verify actual signal, color/overscan, fractional scaling, TV reconnect and timeout/wake on the NUC. Test locally without changing outputs: `python3 -B -m unittest discover -s tests -p test_visus_systeminfo.py -v`.
