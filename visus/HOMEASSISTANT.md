# Smart Home on Visus

From Home, use **Menu → Smart Home** or the lightbulb on the Dock.
A configured TV starts on **All rooms**. Press Up for server settings
or Down to select a device. OK opens its actions; press OK separately
to apply one. Back returns to devices, then to the dashboard. Without
a configured server, the first selection is Home Assistant settings.

No Home Assistant server runs on Visus. If you skip setup, Visus makes no Home Assistant requests.
The status schema below describes local access. Paired HTTPS clients get
entity state but not the configured URL, including on the event stream.

1. On the existing Home Assistant server, create a dedicated **non-admin** user. Review which devices, scripts and scenes that user can access. Scripts and scenes can trigger more consequential operations than their names suggest. Treat people with TV or paired remote access as trusted users of those controls.
2. In that account’s profile, under **Security → Long-lived access tokens**, create a token for Visus. Keep it private. Do not paste it into a command line, issue, Git file, Nix expression or screenshot.
3. On the TV, open **Smart Home → Home Assistant settings**. Enter the HTTPS origin (for example `https://ha.example.org:8123`) and the token. Select a field with Up/Down, then press OK for its TV keyboard. The token keyboard shows the character count. Each selected key is visible to anyone watching, so enter the token in private. Done returns to the form. Back discards address edits or clears the token. Physical typing is still available directly in the fields. Move down to **Save and connect** and confirm separately.
   - With phone control enabled, check the **entire** server address. Tap OK, release and wait for the Save prompt. Then hold **physical G20S OK for 2–6 seconds** and release within 15 seconds. A phone can request the prompt but cannot confirm. If the address does not fit, review it in the editor and use local F12 instead.
   - Local F12 still saves directly. **Forget server** still requires two local F12 presses when protected. A G20S hold cannot confirm Forget. With phone control disabled on entry, use OK as before.
   - Saving replaces the previous configuration, even if the server is offline. The token must be entered again on every save.
4. Editing either field, leaving Save or pressing Back cancels the hold. Losing focus or the Core connection also clears the unsaved token and cancels any pending Forget confirmation. If the prompt cannot arm within two seconds, or Save cannot start within the original review window, the TV drops that approval. There is no automatic retry. Check the current configuration and review the server again before a fresh attempt. Cancellation cannot recall a request already sent.
5. Check for **Connected**. Left/Right changes rooms, including Favorites; Up/Down selects a device. Enter opens actions, including adding or removing a favorite. Enter applies the chosen action. Back closes the list; Home returns to the dashboard.

HTTPS with a trusted certificate matching the hostname is required. Plain HTTP, redirects, URL credentials, paths and query strings are unsupported. A reverse proxy must pass `/api/websocket` upgrades and `/api/services/` requests. Do not disable certificate validation to work around an untrusted CA. A private endpoint is sufficient; this integration needs no inbound firewall opening.

If another app covers the panel or Core disconnects, open device actions close.
Wait for a fresh device list and check the state before deciding what to do.
A refreshed list can reorder devices
without changing the selection. A different server address, device name,
room, availability or action list closes the menu instead. This checks
what the TV last displayed, not the physical identity of a device.

## Checking a Toggle

For a light or switch, check the entity ID above the actions, especially
when names repeat. **Toggle** reverses the state at execution; it does not
request a specific on/off value. After OK, **Last Toggle** follows that ID,
not the cursor. It keeps the original name, room and last reported state
from before the request. Long labels can be shortened on screen.

- **Command accepted** means the service returned HTTP 200 through Core.
  **HA reports** is a separate reading from Core’s cache. It may still show
  the old value or reflect someone else’s action. Neither proves what
  happened at the device.
- **Result unknown** means the command may have acted. Check the device or
  Home Assistant. Do not Toggle again to test it.
- **Comparison interrupted** means the TV stopped comparing this request
  with the list, for example after a failed refresh, observed disconnect,
  rename, room change or disappearance. A matching row returning does not
  restart the comparison. Check the current list separately. Changes between
  refreshes, including a reconnect or reuse of the same ID, can go unseen.

The next deliberate Toggle replaces this result. Opening server settings or
leaving the panel clears it, not any command already sent.

## Security and API

The TV form passes settings to `visusctl ha.configure` over stdin. Core must authorize configuration **only on its same-user Unix socket**, never over the paired remote API. The token lives in the `tv` user's `~/.config/visus/homeassistant.json` (atomic replacement, mode `0600`). It is not encrypted at rest; protect the TV account and backups. **Forget server** removes the local file and favorites; separately revoke the token on the server. Changing origins clears favorites.

Core actions return a snapshot or an `error` string. `ha.status` returns `url`, `connected`, `message` and `entities`, not credentials or raw attributes. `ha.favorite` toggles a known `entity_id`. `ha.control` takes `entity_id` and a `command` string from that entity’s current `actions`. Only predefined services and parameters are permitted. `ha.configure` accepts `url` and `token`, or `forget: true`. No API accepts arbitrary Home Assistant service requests.

## Capabilities and checks

- Lights, switches and switch-based plugs toggle. Scenes and scripts run. Temperature and humidity sensors show reported units. Climate supports advertised HVAC modes and single target temperature steps within reported bounds, not dual setpoints. Media controls depend on advertised playback, volume and power features.
- Core subscribes to WebSocket `state_changed` events before requesting the initial snapshot. REST commands do not update the UI optimistically: verify the resulting state. The TV refreshes Core's local cache every 1.5 seconds while this page is open. Area assignments use entity then device area, falling back to **Other** when unavailable. Registry changes refresh on reconnect. Hidden/disabled entries are omitted when registry access is available.
- On transport failure, controls are disabled and Core retries after 1–60 seconds. Invalid authentication stops retries; replace the token. On a dedicated test instance, check disconnect/reconnect, external changes, a safe light toggle, favorite persistence after restart and one unavailable entity. Never test a script or scene without reviewing its effects.
- Offline regression tests (Python 3.11+ with `aiohttp`): `python3 -m unittest discover -s tests -p test_visus_ha.py -v`. They mock both network transports and use a temporary settings directory.
