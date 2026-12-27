# Visus Core v1

The dashboard imports the TV compositor environment into the user manager
and starts visus-core.service as tv. Python asyncio/aiohttp shares the existing
Python session tools; no root daemon, shell-command API or AI service is needed.
Inspect the user journal in the TV session with
`journalctl --user -b -u visus-core.service`. A session restart closes managed
clients. Never start a second Core against a running TV profile.

## Local API

The default endpoint is `$XDG_RUNTIME_DIR/visus/core.sock` (0700 directory,
0077 umask, Linux peer UID checked). All code running as tv is trusted.
Examples in the TV session:

```sh
visusctl watch
# In another terminal:
visusctl app.status
visusctl app.launch '{"id":"jellyfin"}'
visusctl app.home '{}'
visusctl notification.show '{"text":"Hello from Visus"}'
```

POST /api/v1/action accepts application/json (128 KiB maximum), e.g. locally
`{"action":"media.control","data":{"command":"playpause"}}`. Results are
JSON objects. Handle 400 invalid input, 401 missing/expired authentication,
403 forbidden, 409 stale controls, 413 too large, 415 wrong content type and 503 unavailable.
Do not retry non-idempotent input automatically.

For an ordinary `app.launch` with just an ID, a missing client executable
returns HTTP 400 with the single error `App not installed. Check Settings → Applications.`
in the existing JSON error object. This is the same installation information
available from `app.status`. It does not confirm the state of any player.
Sharing still ends on a switch request. A missing executable at the initial
check leaves playback alone; a later failure can interrupt it.

`visusctl` still prints the response and returns zero on success, nonzero
on failure. For `app.launch` only, exit 42 distinguishes that exact canonical
400 response. Treat other failures generically. Older clients can return
1 for the same error; an older dashboard treats 42 as an ordinary failure.
An older phone page can already display the server's error text, but cannot
discard it when a newer launch or Home supersedes the request. Close old
remote tabs and reopen the remote after updating. A new page talking to an
older Core gets the generic error.

GET /api/v1/events upgrades to a read-only WebSocket. Use the same bearer
header as POST on HTTPS (a non-browser client supporting custom headers).
Local GET /api/v1/watch streams newline-delimited JSON. Local subscriptions
start with a snapshot; the dashboard reconnects on failure. Events have an
`event` field, e.g. `{"event":"active","active":"jellyfin"}`, volume, ha,
overlay, preferences, shortcuts or heartbeat. Navigation and power requests
are private to local subscribers. No replay: queues drop oldest after 64;
query status again after reconnect. The phone UI uses POST, not WebSockets.

`remote.state` is an authenticated read for the phone UI. It returns the
active client ID, background client ID (Spotify or empty, not playback state),
local volume (percent/muted or null if unavailable), and
whether a power request is awaiting confirmation. HTTPS callers also
receive their own browser pairing label in `deviceId`, not the list.
Pairing management and `remote.status` remain restricted to the TV socket.

For paired playback, read `remote.state` and keep its opaque `mediaView`
(32 lowercase hex characters) with the displayed `active` and `background`.
Send `remote.media` with exactly `command` and that `mediaView`. This is a
freshness check, not authorization. Never persist it, derive it from a label
or substitute a newer value for a queued command. A changed revision
doesn't describe why the target changed. No process or review identifier
is needed by the phone. A complete playback reply may update all three
fields together. After a partial player reply, interruption or conflict,
drop stale input and read fresh state before accepting another tap.

Paired `media.control` is rejected even for Stop. Reload old remote pages.
New pages disable playback controls with older Core versions: do not fall
back to the old action, which can ignore extra fields. Other remote input
and local TV commands do not acquire this precondition.

The TV keeps the configured Jellyfin server and Home Assistant URL local.
Paired HTTPS action results omit the setup fields `server`, `url` and
`token`, including status returned with Home and playback actions. Paired
Home Assistant events omit the same fields. Entity names and controls
remain visible to trusted paired remotes. This does not change pairing
itself or remove the requirement for local approval.

- See core/server.py REMOTE for the exact phone allowlist. App, system,
  HA, CEC and overlay schemas are in the linked guides. Configuration of
  accounts, pairing, shortcut writes and renderer events are Unix-only.
- `app.spotifySignIn` is local-only and accepts no parameters. It opens
  [Spotify sign-in](APPS.md#spotify-with-google) in regular Chrome.
  During launch and sign-in the phone action API allows status reads and
  volume controls only. Use the physical remote or TV keyboard. Home closes
  the sign-in process. Normal Spotify playback still continues on Home.
- `app.chromeSignIn` is local-only and accepts only `id` set to `prime`,
  `disney` or `joyn`. The same full browser restrictions apply. It opens
  the fixed homepage in the selected service's own profile.
- `app.launch` with just `{"id":"browser"}` is local-only and opens
  [Chrome Browser](APPS.md#chrome-browser) with an independent profile.
  The same restrictions on phone actions apply. Local `handset.browser`
  maps compositor keys only while regular Chrome is active and no Visus
  overlay owns focus. Chrome keyboard drafts never pass through Core.
- Next field and Previous field retain the browser process selected before
  waiting for Core. They do not send Tab or Shift+Tab if the player moved
  to the background, was replaced, or a focused panel took over.
- input.key takes key Up/Down/Left/Right/Return/Back/BackSpace/Escape/Tab/Home/Menu.
  input.text takes printable text; input.pointer takes integer dx/dy or
  click:true. These affect the focused window, not a sandboxed app.
- volume.control takes command up/down/mute; remote.media (local: media.control) takes playpause,
  forward, rewind, previous, next or stop. During a pending Ask Actuarius
  review already selected in Core, Stop (including handset Stop) cancels
  the review instead of closing background music. Stop is not addressed to
  a request ID. If it arrives before Core receives the selection, it may
  still control media. Use Back to withdraw that specific request even
  while the dashboard says Sending. Stop itself uses local process control.
  mpv uses its private IPC socket. Quick settings
  remembers which process and player role its transport controls describe.
  If that changes, a stale choice only dismisses the menu. A direct control
  waiting in Core during a switch fails instead of controlling the replacement.
  Phone controls also check the original player and Stop context on arrival
  and after waiting for the media lock. Starting or ending a review changes
  that context even if the same music player remains parked. A matching
  review Stop is consumed immediately, without waiting for media.
  Separately, Core verifies an MPRIS recipient at activation. Managed
  Chrome clients use an exec launcher; original Spotify launches Chrome
  directly. Both require the exact Chromium instance name **and** the bus
  owner's PID matching the live child pinned at launch by a Linux pidfd.
  Jellyfin Desktop requires one MPRIS name owned by its launched process.
  A wrapper that forks a different player, sign-in or the full browser
  cannot supply this binding. The navigation pipe is not a media channel.
  Core checks the operation's capabilities, owner and role again before
  sending to the unique connection on that same bus, never to a transferable
  name. A late name switch cannot redirect the method to its successor.
  This identifies a process and connection, not a tab, track or audible output.

  Without verification, Play/Pause, Previous, Next and ±10 s are unavailable.
  YouTube seek still shows the native timeline hint. A button can remain
  visible: dispatch is gated on each press, not a cached availability poll.
  **Control unavailable** means no playback command was sent. **Playback
  result unknown** means an attempt may have taken effect without a confirmed
  reply. Check the player before acting again. No automatic retry, generic
  player selection or synthetic media key. A matching reply confirms method
  acceptance only.
  Local media.play
  requires folder Videos or Music and a single supported filename, not a URL.
  If a request waits for the media lock, Core rechecks the original player
  and whether another launch, Home or Stop completed first. A stale selection
  is rejected even when Home kept the same background browser. A focused
  Core dialog also blocks a new file start. Opening and dismissing a dialog
  while the request waits does not revive it. Passive notices do not count.
  The local Spotify widget's `spotify.control` requests use these checks
  too, in addition to the parked player PID. A fresh press after returning
  Home can still control that browser.
  Home and Now Playing send `play` or `pause` according to the icon at
  activation. Core targets that operation at the parked Chromium instance
  even if another controller has since reached the requested state. The
  older local `playpause` command and the phone's separate generic toggle
  still toggle. The phone cannot call `spotify.control`.
  Core rejects both dashboard commands while sharing is open or a phone
  power confirmation is pending. Opening a receiver invalidates requests
  still waiting for the lock, even if the receiver closes again.
  These checks do not cancel a player start already in progress.
  For local videos only, mpv saves the start position under the private
  `$XDG_RUNTIME_DIR/visus/resume` directory. This is session state, not
  a permanent watch history. mpv checks modification time, not file
  contents; replacing a file while preserving its timestamp may reuse
  its position. A forced kill may lose progress. Phone streams and
  browser players do not use these resume files.
- During a switch away from local Spotify, Core watches the exact
  Chromium MPRIS instance, requests pause only if playing, and waits
  for Paused before launching the next player. The Spotify window
  moves to the hidden `visus-music` workspace. It is not exposed as
  a controllable widget while another player owns the screen. Foreground
  media commands require their own owner. An outside Play request triggers
  another pause; this is reactive, not audio isolation. If the watcher
  loses the pinned owner or fails, Core closes the hidden player. Incoming phone video still
  requires stopping Spotify first.
- power takes command reboot or poweroff. It displays a time-limited request;
  it does not execute systemctl. Local F12 confirms phone requests, Back
  cancels. The phone key allowlist cannot send F12. logind still decides.
  CEC standby is a separate TV command, not TV host shutdown.

## Optional private phone access

Leave /etc/visus/remote.json absent to disable TCP entirely. An administrator
can provision a stable private IPv4 address, matching private DNS and trusted
TLS certificate externally. Example runtime file (not a Nix expression). Replace the documentation-only
address with an allowed private address before use:

```json
{"address":"192.0.2.10","hostname":"tv.example.org","cert":"/run/visus-tls/fullchain.pem","key":"/run/visus-tls/key.pem"}
```

Use a dedicated certificate; only root and tv should be able to read its key.
Keep files out of the store and Git. The hostname must resolve to that address
on the phone. Use only a trusted LAN or private VPN. Allow TCP 8789 only
on the intended private interface from approved phone addresses, never via
a public reverse proxy, port forwarding or a blanket firewall opening.
Only the optional phone.nix module adds a scoped firewall rule. The service loads files on
startup, retries failed binds every 30 seconds, and needs a new session after
certificate renewal or configuration changes. TLS or DNS failures are not a
reason to disable certificate validation.

Settings → Phone remote → Pair phone. OK requests a QR for the
uncached HTTPS page `/connection-check` with no token or pairing state.
Stop at any certificate warning. Once HTTPS works, tap OK again and
release. Wait for the pairing prompt, hold physical G20S OK for 2–6
seconds and release within 15 seconds. Local F12 remains available.
Scan the new pairing QR within 90 seconds.
If another app covers Home, the dashboard clears the image and discards
late image replies. Start with the connection check again. Hiding an image
does not revoke a code already issued. If QR generation itself fails,
Core clears that attempt without cancelling a newer code. Core also
rejects images for expired, cancelled or replaced codes after encoding.
POST /api/v1/pair exchanges the one-use fragment code in a JSON code field
for a token. The browser remembers it; Core stores SHA-256 digests in
~/.config/visus/devices.json. Tokens persist until revoked. On the TV use
Paired devices to remove one browser, or Revoke all devices and confirm
with F12 twice if you cannot identify a lost device. Forgetting browser
storage alone does not revoke a token. Pair only trusted household members:
they can type and click in apps, control HA, change settings, see events and
use logged-in sessions. Do not enter secrets via phone input. With HTTPS
configured, F12 also confirms local account changes and power actions.
Open Applications and Smart Home setup forms switch to local approval
if the Core watch disconnects or phone access becomes enabled. A later
snapshot cannot relax approval on that form. Reopen the settings page
to use standalone OK confirmation after phone access is disabled.

Loss of the watch also cancels pending Chrome and pairing holds, clears
the phone code and selected device list from the screen, disarms removal
and Forget server, and clears an unsaved Home Assistant token. The address
and selected form row stay available for review. Wait for a new snapshot,
then repeat the check or enter the token again. This cannot cancel a
command already submitted or invalidate an already issued pairing code;
its normal expiry still applies.

The local `remote.status` response includes `devices` (ID and pairing time).
The label is derived from the existing stored digest, not a credential,
device fingerprint or authenticated hardware identity. No store migration
is needed. Local `remote.revokeOne` takes exactly `{"id":"AAAA-BBBB-CCCC"}`.
Missing or ambiguous matches fail without changing access. A successful
removal invalidates the outstanding pairing code, wakes event subscribers
to recheck access and ends transfers owned by that pairing. The separate
local `remote.revoke` still takes an empty object and removes all pairings.
Already dispatched actions cannot be undone. Copies of the same browser
token are one pairing and lose access together.

## Extensions

Core.hardware registers explicit HardwareAdapter implementations. CEC is
the first one. Keep discovery asynchronous, return unavailable when absent,
clean up on close, validate each handle action, and review phone access
separately. Forward remote buttons through hardware_key. Ordinary USB HID
remotes and touchscreens can use compositor keyboard/pointer events directly.
Future capture cards and external video sources should enumerate approved
devices and use the exclusive media lifecycle including Home. A future
microphone adapter needs explicit consent, a recording indicator and stop
control. None of these future capture or microphone adapters is enabled.

### One-photo receiver

See the [phone flow](remote/README.md#send-one-photo-prototype). Local actions
`photo.open`, `photo.approve` and `photo.close` and private `photo` events
drive the TV viewer. The latter two actions require the current session ID.
For both photos and videos, OK arms a one-shot check on the local
`/run/visus-share-approval.sock`, distinct from pairing and Chrome sign-in.
The dashboard requires a fresh physical G20S hold and release while the
same offer has focus, or local F12. Core checks the offer ID and deadline
again. Neither approval action is exposed to the phone. No new network
listener is used. On paired HTTPS, POST to `/api/v1/photo/` plus:

- `offer`: JSON width and height only. Returns an opaque ID and chunk size.
- `status` or `cancel`: JSON id. Sessions are bound to the offering token.
- `chunk`: after approval only, uncompressed application/octet-stream RGB24
  with X-Visus-Photo and X-Visus-Offset headers. Exact 96 KiB chunks except
  the last, in order, at most 6,220,800 bytes of pixels. No remote file paths.

Core writes one mode-0600 binary PPM with its own header under the private
session runtime directory. Back, Home, revoke, timeout or shutdown remove
the file. Startup clears leftover receiver files after a crash.

Before writing a private watch event, Core drops receiver updates that
no longer match the session, phase, progress and current image. Initial
snapshots retain the other fields and refresh their receiver state instead.
Closing a transfer cannot recall bytes already delivered to a client.
Late chunks must still match both the pairing and the open transfer.
Offers have no transfer ID yet. Core checks that the same receiver
session is still open after reading the body. Closing and reopening
the same receiver during that read returns 409; a fresh offer is required.

### Selected video stream

See [Send video](remote/README.md#send-video-experimental). The local
`video.open` action reserves the same exclusive receiver as photos.
Private `photo` snapshots include `video: true`. The ID-checked local
approve and close actions are shared. Paired HTTPS POSTs under
`/api/v1/video/` use the same operations with an offer containing only
integer `bytes` and ordered 96 KiB binary chunks carrying `X-Visus-Video`
and `X-Visus-Offset`. No paths, URLs, filenames or player options.

Core checks the MP4 header and streams to stdin with backpressure.
Header checks only filter formats. Treat all input as untrusted. The
decoder runs as the session user under bubblewrap with new namespaces,
no network, no home or session bus, read-only Nix store, private temporary
storage, fixed bindings and access to the Wayland and Pulse sockets.
It requires prlimit, bubblewrap, a local Wayland display, Pulse-compatible
sound and the absolute unwrapped mpv path in `VISUS_STREAM_PLAYER`.
There is no unsandboxed fallback. Decoding uses software. Verify resource
use, audio and compositor integration on the TV host before wider use.

### Live screen (experimental)

Local `screen.open` reserves the same exclusive receiver. The paired
`/api/v1/screen/` routes use the same token, offer ID, approval and
cancellation rules, with `{"format":"rgb24-deflate-960x540"}` as the
only offer. A photo or video session cannot receive screen chunks.
After approval, the sender has 30 seconds to start. Each new picture is a
separate zlib stream of exactly 960 × 540 RGB24 pixels, carried in
ordered binary chunks of at most 96 KiB with `X-Visus-Screen` and
`X-Visus-Offset` (cumulative payload bytes across the session).

If the offer reply includes `repeatFrame: true`, the sender compares all
RGB pixels against the last confirmed picture. When identical, it sends
a single zero byte as the entire next chunk instead of another compressed
picture. This is only valid between complete frames in a live session.
The byte advances the offset and renews the stall deadline without
replacing the picture or extending the 15-minute limit. Inside a zlib
stream, zero bytes are always data. Older clients can send full frames.

Core bounds the compressed input and decoded output and rejects extra
data after each stream. Only complete frames replace the private PPM.
Frame starts must be at least 180 ms apart. A partial frame or a live
screen without a new frame or repeat expires after five seconds, subject to the
Core polling interval. The session ends after 15 minutes at most.
Back, Home, sender cancellation and revocation also clear the receiver.
There is no recording history, audio, input forwarding to the sender,
new network listener, or automatic reconnect.

Run `python3 -I -B tests/visus_display.py tests/visus-screen.py` with the private Wayland test
dependencies, aiohttp, openssl, Electron and grim. It uses a pinned
temporary loopback certificate and a generated canvas, not a real desktop.

### External AI

External generative UI must use the bounded [overlay protocol](OVERLAYS.md),
not executable markup. Interaction events are data, not permission to execute
an action. Do not give an AI the TV account or a phone token. A trusted
local integration can invite a single [assistant suggestion row](OVERLAYS.md#one-time-assistant-invitation)
over the existing private HTTPS listener. There is no model, library access
or automatic recommendation request. The optional
[film request broker](OVERLAYS.md#actuarius-companion-trial) can use a
single-use WSS link over the same private listener. Only the same-user
Unix socket can issue that link or submit the TV's mood selection.
Phone pairing cannot open a broker. No broker starts by default.
