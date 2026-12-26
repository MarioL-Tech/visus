# Visus overlays (API v1)

Visus Core holds a single, transient overlay. The dashboard renders it in a
Wayland overlay-layer window, independent of dashboard visibility. Passive
notifications take no keyboard focus or pointer input, reserve no screen space
and issue no playback commands. Explicitly focused overlays temporarily take
keyboard focus; a player configured to pause on focus loss may pause. They are
shown on Quickshell's default screen. Test with the TV host's actual compositor and
players. Qt's `offscreen` plugin doesn't provide a panel backend; use a headless
Wayland compositor for integration tests.

Use the authenticated Core action endpoint, `POST /api/v1/action` with JSON.
The examples below show the outer envelope for `show`, then just `data` for
subsequent actions. Read `overlay.status` with `{}` after reconnecting.

```json
{"action":"overlay.show","data":{"type":"volume","text":"70%","value":70,"duration":2000,"position":"bottom-right"}}
```

Every successful action returns `{"overlay": null}` or `{"overlay": {...}}`.
The object includes the normalized description, opaque `id`, integer `revision`
(starting at 1) and `remainingMs`. Expiry is monotonic. The renderer hides the
surface locally even if Core disconnects; Core drops expired state on the next
request. There is no separate broadcast on timeout or history of missed events.
A new `show` can replace a passive overlay. While a focused overlay is
visible, passive notices leave it unchanged and a second focused `show`
fails. Update the current ID and revision to change an interactive panel.
`notification.show` is always passive. Use `overlay.show` for confirmations.

## TV prompt priority

Core refuses new panels, updates and notification requests during a live
pairing code, phone power confirmation or sharing session. While pairing
or confirming phone power, it also suppresses Quick settings and internal
notices such as volume feedback. Volume commands still work. Paired clients
cannot directly edit or dismiss the system menu. Back still works.

The dashboard dismisses overlapping panels by ID and revision during
local power, pairing, revocation, incoming media approval, app settings
dialogs, Smart Home setup, wireless prompts, display preview and CEC
standby confirmation. This includes panels already in flight. A discarded
panel never waits in a queue for the next OK. Check the latest state before
sending an update. These focus rules do not change who can approve an action.

## Description

- `type`: `system` (default), `volume`, `network`, `ha` (Home Assistant),
  `media`, `confirmation`, `ui` or the restricted `picks` presentation below.
- `focus`: boolean. False by default; `ui` can opt in, `picks` requires true. `confirmation`
  always has focus and shows built-in Cancel/Confirm buttons, initially Cancel.
  Supply `text` but no custom controls or meter for confirmations.
- `position`: `top-left`, `top-right`, `bottom-left`, `bottom-right`, `center`.
  Default top right, or centered when focused.
- `duration`: integer milliseconds, 500–120000. Default 4000, or 30000 when focused.
- `title` (optional, 50 characters), `text` (160), `value` (optional integer
  0–100 progress/volume meter). Include `text` or at least one component.
- `components`: up to six rows in reading order. Each object has a `kind` and
  a unique `id` matching `[A-Za-z][A-Za-z0-9_-]{0,31}`. No nesting. All strings
  are nonblank, printable plain text. Long labels may be elided to fit the TV.

| Kind | Other fields | Interaction |
| --- | --- | --- |
| `text` | `text` (120 characters) | None |
| `image` | `asset` | None |
| `card` | `text`, optional `detail` (100) | None |
| `progress` | `text`, `value` (integer percent) | None |
| `button` | `text` | Select; requires focus |
| `recommendation` | `text`, optional `detail` and `asset` | Select; requires focus |
| `slider` | `text`, `value` (integer percent) | Left/right ±5; requires focus |
| `list`, `grid` | `items`: nonempty array of strings (48 each) | Select by index if focused |

A list uses one row per item, a grid two items per row. All other components
use one row each. `asset` is a closed local catalog: `aurora` (packaged photo),
`film`, `jellyfin`, `music` (Visus glyphs). No filesystem paths, remote URLs,
markup, arbitrary actions, dynamic QML or scripts are interpreted.

```json
{"action":"overlay.show","data":{"type":"ui","focus":true,"title":"Movie night","components":[
  {"kind":"recommendation","id":"pick","text":"Featured film","detail":"Jellyfin","asset":"jellyfin"},
  {"kind":"grid","id":"genre","items":["Comedy","Adventure","Drama","Mystery"]},
  {"kind":"slider","id":"rating","text":"Minimum rating","value":70},
  {"kind":"button","id":"more","text":"Show more"}
]}}
```

## Movie-night prototype

From the standalone Visus repository root in an isolated session with
`visusctl` on PATH, run `python3 examples/movie-night.py`. This example
uses fictional films and local illustrations. It needs no AI, network, account
or media server. Left/Right selects a card, OK opens details, Down then OK
requests another page, and Back returns to the row or dismisses the overlay.

`type: "picks"` accepts one to four `recommendation` components and optionally
one final `button`. Each recommendation may include a plain-text `reason`
(200 characters) for the details view. Card captions may be shortened;
open details for the wrapped plain-text title, metadata and reason.
Use `focus: true`, center position,
and no meter. Selection emits the component ID; it never launches media.
Replace the components via a revision-checked update to show another page.

Picks count time asleep, including in Details and on the optional More button.
An assistant row starts with 30 seconds; local rows keep their configured
duration. Only a successful update of a live revision starts a new lifetime.
Status, selection and reconnection never do. Other overlays still use awake
monotonic time. The separate offline Ask AI shelf is not a Core overlay.

Only the private Unix `visusctl watch` stream adds `layers.picksUntilBootMs`
for a live Picks row. This is the original Linux CLOCK_BOOTTIME deadline
for that ID and revision, rounded down to whole milliseconds. Compare it
only on the same boot, never to wall time or another machine's clock.
An expired, superseded or dismissed row has `overlay: null`; when retiring a
specific row, `layers.retiredPicks` names its ID and revision. Clear only that
ID through that revision, not a newer page or another panel. An untagged
clear or watch loss still clears the panel. Selection IDs in `layers.event`
are not permission to update a successor. The movie-night example stops
when its row is gone. Neither field is part of WebSockets or POST responses.

Update Core and dashboard together. With an old Core, invalid deadline
or unavailable local clock, the new dashboard refuses Core Picks. An old
dashboard still has only a relative timer. The new one rechecks before
display and input and periodically while visible. This cannot recall
bytes or frames already submitted, or guarantee the first frame on wake.

Only the local Core socket accepts raw picks, edits or direct dismissal. A
new row cannot interrupt an existing focused overlay, active pairing code or
phone power prompt. This is not a private channel: paired remotes can see
overlay events and navigate with keys. Do not send sensitive information.

## One-time assistant invitation

This is an integration API, not a connected AI service. A trusted local
broker can request one row via `visusctl assistant.invite` when private
HTTPS is configured. Capture its JSON output privately: `token` is a
secret, valid for `expiresIn` (90 seconds). Never put it in a prompt, URL,
shell argument, screen overlay or log. Keep it in the sending adapter,
not the model. A new invitation, Core restart or local
`visusctl assistant.cancel` invalidates the outstanding invitation.
Cancellation does not retract an already displayed row; use Back.

The grant also identifies the configured HTTPS `origin` and the `audience`
(paired browser labels, not tokens). Pairing or removing a browser invalidates
it, even if the original set is restored before delivery. Dismiss picks before
starting a new pairing. A label says nothing about who holds that browser
credential. Anyone nearby can see the screen; recipients may retain copies.
Never infer that a room is private from an empty list.

The adapter sends `POST /api/v1/assistant/picks` to the verified Visus
HTTPS origin with `Authorization: Bearer <token>` and
`Content-Type: application/json`. Example body:

```json
{"cards":[{"title":"Snow Moon","reason":"A quiet winter mystery for tonight."}]}
```

Send 1–4 cards. Only printable titles (1–120 characters) and reasons
(1–200) are accepted. Core supplies the heading, IDs, 30-second timeout,
local artwork and “Availability unknown”. The text is unverified and
visible to paired remotes. Before writing a queued Picks event, Core
rechecks the row ID, revision and remaining time. Expired or replaced
rows carry no card text. This cannot recall bytes already sent.
Never include private viewing data.

HTTP 204 consumes the invitation and means Core accepted the row, not
that anyone saw or selected it. Invalid content (400) and a busy TV
(409) do not consume it; 401 requires a fresh invitation. Do not retry
automatically. The token grants no event stream, status, input, launch,
pairing or media access. Phone tokens cannot submit a row. OK shows
details locally; selection is not sent back to the assistant. Each position
uses a distinct abstract illustration drawn on the TV, not a fetched poster
or a claim about the film. Titles and explanations remain plain text in the
approved order. Back returns to the selected card; Back again dismisses the
row. Opening details does not extend the display deadline.

### Actuarius companion trial

The [proposed Relay handoff](companion/films.md) includes synthetic
messages, not a live Relay endpoint. The adapter rejects ambiguous or
oversized audiences (more than 32 labels) rather than hiding viewers.

[`companion/actuarius.py`](companion/actuarius.py) runs on the trusted
computer, not the TV. It is an integration library, not a deployed service.
Apps → Ask AI still works offline. A separate **Ask Actuarius** action
appears only for a connected one-shot broker. The dashboard never holds
a Relay credential or calls a provider.

The owner-local `visusctl assistant.link` issues a one-use ticket valid
for 90 seconds. It requires the existing private HTTPS listener and a pipe
for stdout. Deliver the entire JSON line directly to the trusted computer
over an independently authenticated, confidential channel. Never paste
it into chat, pass it in arguments, display it, log it or save it to disk.
The bearer can receive one selected mood and then request a display grant
including the audience labels. **Only give it to the trusted owner broker.**
Core enforces scope but cannot verify that a person reviewed the text.

On the computer, `await actuarius.private_link(pipe, origin, certificate)`
reads one bounded JSON line followed by EOF from the private binary pipe.
It returns the ticket and a TLS context for the [scoped film adapter](companion/films.md).
Supply the private IPv4 HTTPS origin and certificate trust independently.
The pipe is not authentication. The client
uses `wss://<host>:8789/api/v1/assistant/link` and an Authorization bearer
header. No redirects, browser origins, URL credentials or automatic reconnect.
A link cannot submit cards or access phone APIs. Neither a presentation
token nor a phone token can open this connection. The first valid upgrade
consumes the link before I/O. Starting another pairing or removing a
browser can invalidate a request. `visusctl assistant.cancel` revokes the
outstanding ticket or closes the active broker. No link survives restart.

The same-machine fixture can instead use `/api/v1/assistant/films` on the
Unix socket. Only one broker, ticket or legacy invitation can be active.
A private dashboard event advertises a fresh offer ID for
90 seconds. Core rechecks that deadline when the key arrives, even if
the expiry callback is still queued. The local `assistant.ask` action requires the ID and a mood
index (0–3). Only the index goes to the broker; no room, history, account
or arbitrary prompt comes from the TV. Even a paired remote can navigate
to the button. The owner must separately authorize the mood before a turn.

The broker has 210 seconds for the request. After a successful turn it
sends the literal `invite` once on the same connection to begin the
review grant (at most 90 seconds, capped by the remaining request time).
Delivery still requires verified HTTPS. Back (`assistant.withdraw` with
that ID) targets this request even while the dashboard is sending it.
Stop does not carry the request ID: before Core selects the mood it can
still control media. Once selected, Stop, Home, timeout or broker disconnect
ends the request and invalidates any unused grant. This cannot recall data
already sent to a provider or retract displayed cards. Do not retry.
Only the dashboard's private Unix watch can receive the optional
`filmQuiet` flag on offer removal. It suppresses a transient footer for
local cancellation, focus handoff or accepted Picks, never conveys an
owner decision and is not part of snapshots, WebSockets or the film wire.
Never forward the general Core socket or the Relay owner session between
machines. Keep provider credentials and the decision UI on the private host.

**Connection-only check.** With Python 3.11+ and aiohttp, the receiving
end of the private pipe on the computer is:

```sh
python3 -B companion/check_link.py "$VISUS_ORIGIN" "$TRUSTED_PEM"
```

Run from the Visus module directory. The trusted sender must supply the
ticket on stdin, not a file or terminal. Use an independently verified
public TV certificate or dedicated LAN root in PEM format, never the TV
private key. Close the sending end after the one ticket. The check does
not use or change browser trust. Wait for the **Connection check only**
prompt after the verified WebSocket handshake. Select a mood
and press Down → Ask Actuarius → OK. The checker declines immediately
without printing the mood, making a model request or sending a card.
The button disappears. A successful check is not an authenticated Relay
login. There is no permanent TV-to-computer pairing or automated ticket
delivery.

The separate callback example `listen_once` is not a Relay connection.
For this example the private owner host must supply three operations to `recommend`:

1. `turn` submits a mood and optional short preference to a dedicated
   Actuarius room and returns the final event and turn. Use a fresh room
   without private history, memory or tools. Relay can store the prompt
   and send room context to its provider. Never share its owner credential
   with the TV. Provisional text, cached snapshots and other bots are refused.
2. `invitation` is a trusted asynchronous context manager for the intended
   TV. Serialize issuance and cancellation (Core has one outstanding slot).
   Obtain the grant privately after inference. Cancel any unused grant
   on exit, including denial, timeout or error. Do not log grant contents.
3. `review` must show the exact immutable preview as untrusted plain text
   through authenticated private Actuarius approval: target, viewers,
   paired browser labels, lifetime and each title and reason. Only an
   explicit owner decision for this preview can authorize one attempt.
   Never implement approval as model output, a TV button or a phone action.

Configure the origin and TLS trust independently of the grant. No redirects,
resends or offline queue. Treat unknown outcomes as possibly delivered.
The callbacks in the test simulate the broker and owner, not live permissions.

[`companion/review.py`](companion/review.py) supplies the optional desktop
`authorize` and `review` callbacks. Use them **only on the private owner computer**, on the
main thread of an already authenticated Actuarius session. The dialog does
not authenticate anyone. Never run it on a shared or mirrored desktop.
Both steps decline on displays smaller than 664 × 516, before requesting
a turn or presenting the disclosure review.
The host must cancel the pending task if the owner session ends. It must
serialize invitations even though the dialog refuses concurrent reviews.
There is no new network listener or permanent connection to Relay.

**Ask once** permits one turn with the displayed mood and optional private
viewing preference. Decline, Escape or 22 seconds without a decision sends
nothing. Do not type sensitive information: Relay stores the prompt and
the provider sees the room context. This is not consent to show the answer.

The dialog shows the target, paired browser labels, disclosure warning
and exact plain-text film cards. Scroll to the bottom, check the text and
audience acknowledgement, then select **Show once**. Closing, Escape,
Decline or a 70-second timeout refuses. A changed pairing invalidates the
grant even if the old preview is still open. The standalone preview
is disabled; use the isolated review check below.

To reproduce the optional Linux test with a trusted, locally built Relay
checkout, follow Relay's provider test prerequisites (including the pinned
Pi runtime, Bubblewrap, and exported `ATRIUM_PI_ROOT`). Use Python 3.11+
with aiohttp, OpenSSL and util-linux. The test executes Relay's test helpers
and debug binary, and adapts the simulated provider reply in a temporary
copy. Run from this repository's root:

```sh
export RELAY_CHECKOUT=/path/to/atrium-relay
export VISUS_TEST_PARENT_NET=$(readlink /proc/self/ns/net)
unshare --map-current-user --net --keep-caps bash -ec '
  ip link set lo up
  exec setpriv --bounding-set=-all --inh-caps=-all --ambient-caps=-all \
    python3 -B tests/visus-actuarius.py "${RELAY_CHECKOUT:?Set the path to a trusted checkout}"'
```

This command is headless only. Do not attach a desktop or add
`--desktop`. No live model is used.

For automated dialog tests with Python's tkinter, aiohttp, OpenSSL and
Xvfb available, use the [private launcher](SYSTEM.md#offline-keyboard-checks):

```sh
python3 -I -B tests/visus_display.py review
```

## Changes and events

Use the latest `id` and `revision` for every change. An unknown field, stale
revision, invalid value or expired id rejects the request without applying it.

- `overlay.update`: `{"id":"…","revision":1,"component":"pick","patch":{"text":"Another film"}}`.
  Omitting `component` patches the description instead, e.g. replace the entire
  `components` array. The merge is shallow and revalidated atomically. Component
  ids/kinds and top-level type/focus cannot be patched in place. A successful
  patch increments the revision and restarts the timeout.
- `overlay.dismiss`: `{"id":"…","revision":2}`. Back/Escape also dismiss a
  focused overlay. Dismissal and expiry are not affirmative decisions.
- `overlay.event`: sent by the local renderer, not accepted from paired phones.
  The result includes `event` alongside `overlay`. On `/api/v1/events`, filter
  for `{"event":"overlay","layers":{...}}` and read `layers.event` when present.
  Example `layers.event`: `{"id":"…","revision":2,"component":"genre","value":1}`.
  List/grid indices start at zero. Buttons and recommendations omit `value`.
  Slider changes send the new percentage and increment the snapshot revision;
  the event references the prior revision. `confirmation` uses `component` =
  `decision` and a boolean `value`, then closes. Other selections stay visible.

These events describe interactions, **not authority**. Never use a generated
confirmation as a power prompt or proof of human approval. A future client must
correlate known ids and revisions, authorize operations separately, and avoid
putting secrets in visible or broadcast content. No AI, arbitrary commands,
remote image fetcher, media search or implicit action dispatcher runs here.

Run `python3 -m unittest tests.test_visus_overlays -v` from the repository root.


After [clock setup and isolation checks](SYSTEM.md#offline-keyboard-checks), run
`python3 -I -B tests/visus_display.py tests/visus-prompts.py --picks-clock "$clock"` from either repository root with
dbus-daemon, Sway, Quickshell (`qs`) and wtype on PATH. The test uses a
temporary home, a private bus, a headless compositor, simulated Core events
and a stub for systemctl. It exercises interruption, Back, expiry and
reconnection without requesting a real power or account action.
