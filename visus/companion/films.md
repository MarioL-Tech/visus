# Film suggestions · proposed private adapter boundary

[Examples](films.example.json) are fictional, one object per message.
The first five form a success trace; the last is an alternative termination
before release. Not an endpoint, a batch, an extension to display.card or
a change to the TV wire format. No live provider or account is required.

A = trusted Visus adapter on the private computer. R = Relay.
Both must authenticate each other separately. Relay looks up the enrolled
TV and current pairing from the authenticated connection, **not** from
these IDs. The adapter binds that enrollment to independently verified
TV TLS identity and one live WSS link. Only disposable test enrollment exists.
Never send a phone token, WSS ticket, display bearer, owner session,
approval, preference or chat text in these messages.

| Direction | Type | Meaning |
| --- | --- | --- |
| A → R | film.request | One TV choice: 0 Make me laugh, 1 Unwind, 2 Keep me guessing, 3 Take me away. Not consent. |
| R → A | film.ready | After private Ask once and one successful isolated turn. No result text yet. |
| A → R | film.audience | After obtaining one fresh TV grant, snapshot the paired browser labels. Keep the bearer on A. |
| R → A | film.release | Only after private Show once for the exact ordered cards, destination, audience and up to 30 seconds of shared display. |
| A → R | film.receipt | One result for this delivery: accepted (Core 204), refused (adapter veto before POST or Core 400/401/409), unknown (possibly delivered). Never resend. |
| Either | film.cancel | Stop before release. No reason, model status or owner decision disclosed. |

Use the exact keys shown, strict UTF-8 JSON, no duplicate keys or unknown
versions. Limit each object to 16 KiB. IDs are independent random lowercase
hex values of the illustrated lengths (request has a films- prefix), never
credentials. Match the entire request, target and pairing tuple throughout.
Rotate pairing_id on re-enrollment; it is **not** the TV's in-memory browser
counter. A creates a fresh audience_id per grant, bound to that grant and
connection. Core invalidates the grant on audience change or restart.
One request permits one audience snapshot, never a second attempt.
Allow 0–32 sorted, unique uppercase hexadecimal labels (XXXX-XXXX-XXXX).
Refuse ambiguous or oversized audiences, never truncate. The private
preview must explain that bystanders and paired browsers may see the
cards and that focus moves to them for up to 30 seconds. Even zero
browsers means a shared TV.

Relay owns both private decisions and an isolated turn without tools,
memory or chat context. Keep all binding metadata out of the model.
Validate 1–4 cards using the Visus title/reason constraints (120/200
printable code points, nonempty, no surrounding whitespace). Relay freezes
the exact values before preview; A validates again and sends only the
cards object to Core. Nothing else crosses to the TV. No launch or URLs
as actions. Use the existing Visus picks UI, not a passive display card.

The adapter starts the private review clock **before requesting the TV
invitation**. The limit is 75 seconds or the grant’s `expiresIn`, whichever
is shorter, measured from that same start. Both the local event-loop
clock and suspend-inclusive `CLOCK_BOOTTIME` must be strictly within
the limit before sending the audience and at dispatch. Missing, invalid
or regressing clock readings block delivery. Core independently enforces
its own limits (210 seconds from selection, at most 90 seconds from grant).

The synthetic release clock is 1900000000000 UTC ms. `expires_at_ms` is
a **dispatch** cutoff, not the TV display lifetime. A release must have
1–10000 integer milliseconds left at validation against trusted UTC.
That remaining duration also caps both local clocks from validation;
it cannot extend review. Recheck UTC and both local limits immediately
before POST. Reaching any cutoff is too late.

An invalid release, including one already expired at validation, gets no
delivery receipt. If a valid release later fails the adapter’s dispatch
check, there is no POST. While the channel is current, the adapter tries
to send a matching `refused` receipt. The same status also covers Core
rejecting a POST; it does not prove the TV received a request. Once
issued, a POST keeps its own result even if review expires. No queue,
recovery or retry.

Reject unexpected directions, out-of-order, duplicate or stale messages.
On logout, revocation, disconnect, withdrawal or timeout invalidate
pending work on both sides. If cancellation crosses release, discard
the release before POST; if already posted, report the actual receipt
or unknown. A lost receipt is unknown. Cancellation cannot recall a
submitted turn, in-flight POST or displayed cards.

## VR1 · optional reading study (tests only)

**Show once remains visual only.** No speech fields, grants, listeners
or audio operations are added to this exchange. Ordinary OK on Picks opens
Details. There is no Read button on the real TV. The two Python test files
below model a separate private decision and a possible local action.

- `tests/test_visus_read.py` runs the existing card validator and in-memory
  overlay with fictional cards. Its local stub defaults to visual only.
  An explicit index in the test owner's one `show` represents an additional
  permission for exactly that title and reason, not a second visual send.
  The opaque handles stand for one TV/session and presentation, audience
  generation and deliberately selected output generation. No model input.
- `tests/visus_read.py` attaches once at acceptance. The matching Details
  must be visible. Only simulated local **Down → Read once → fresh OK**
  can initiate a claim. Default selection is zero. A test supplying index
  one starts there; it does not demonstrate navigation. Moving away and
  back cannot restore permission. Missing or unverified output stays silent.
- The fixture checks the same decision object before each step, consumes
  it once before preparation, and checks through a separate simulated drain.
  Owner invalidation precedes the close wake. The driver supplies time and
  loss events; there is no autonomous timer. Stop, lost focus, a changed
  audience, output or scene retire reading without dismissing the cards.
  A missing result after a possible effect stays unknown. No retry.

Run `PYTHONPATH=tests python3 -B -m unittest test_visus_read` for the
standalone synthetic cases. The separate `exercise(review)` entry accepts a
reviewed in-process owner fixture. Neither exercise tests real consent,
rendering, physical input, bystanders, speech, audio routing or drain.
Discard markers count attempted output only. They cannot establish that
a physical device would stay silent after a route change.

## Exercising the Visus side

[`films.run_once`](films.py) is an injectable, one-request adapter on
the private host. It shares the existing WSS broker and HTTPS delivery
code, not the demo turn or the Tk approval callbacks. There is **no
production channel**. Do not connect this to Relay's demo, owner or
companion-device routes. It cannot authenticate an owner or enroll a TV.

The test channel implements:

- `current(target_id, pairing_id, origin)`: synchronous, fail closed;
  verify the enrolled binding and that this request is still authorized.
- `wait_closed()`: wake on disconnect, revocation, session loss or
  cancellation, including while waiting for TV input. Invalidate
  `current` first. The adapter closes the TV broker on early termination.
  Return normally on clean EOF. Preserve the first failure on both
  `wait_closed` and `exchange`, regardless of which completes first.
- `exchange(bytes)`: submit once and await exactly one response as bytes.
  The channel must reject unsolicited, duplicate and oversized frames
  before buffering, never reconnect, and propagate cancellation.
  FC1: signal clean frame-boundary loss with plain `EOFError` only after
  invalidating the binding. Truncated, invalid or unsolicited frames
  are `ValueError`; preserve unrelated I/O errors and timeouts. Once
  dispatch starts, losing Relay cannot replace the HTTPS outcome.
- `closed_reply()`: synchronous snapshot for validation only. On clean
  peer EOF return the one complete reply for the outstanding exchange,
  or `None` if incomplete or absent. Clear it before starting the next
  exchange, including before its open check. No snapshot for local
  cancellation or protocol errors. A buffered cancel means declined;
  malformed data still fails. Neither ready nor release grants any
  authority after EOF. This is a local convention, not a wire event.
- `send(bytes)`: best-effort terminal cancellation or receipt. Failure
  is not permission to resend. The caller owns channel teardown.

The host must independently supply the enrolled TV origin, TLS trust,
one-use link and a trusted UTC `now_ms()` (no integer if uncertain).
IDs and a positive test callback alone do **not** establish trust.
Relay must enforce the two private approvals before issuing a release.
No adapter may interpret a TV selection as either decision.

### Starting one optional session

The private owner starts each session. There is no background listener
to enable on the computer and **no live ChatGPT command yet**. The
walkthrough below exercises the following path with disposable trust:

1. Authenticate privately and enroll the target before asking for a link.
   The owner-local `visusctl assistant.link` writes one ticket to a pipe.
   Close the writer immediately. Never forward the Core socket. Across
   machines the handoff itself needs a separately authenticated, confidential
   channel; an anonymous pipe only covers the local end.
2. The trusted host reads `link, tls = await actuarius.private_link(pipe,
   origin, certificate)` with a binary pipe and independently trusted
   destination. Supply these to `films.run_once` with the already bound
   channel, IDs and clock above. Do not retry. The connection checker uses
   the same reader but always declines; it consumes its own ticket.
3. Wait for **Ask Actuarius** on the TV. OK on a mood is always offline.
   The extra action expires after 90 seconds. Private Ask and Show decisions
   are separate. While **Sending request** is shown, use Back to withdraw
   this request. Stop is not ID-bound and can control media if it reaches
   Core before the selection. Home exits.
   The owner can also end the session with local `visusctl assistant.cancel`.

Real operation still needs Relay to authenticate the owner and enrolled
adapter, bind the session to this TV and pairing, propagate logout or
revocation, and authorize an isolated provider turn with no history, tools
or account data in the prompt. The model must never see tickets or audience
labels. Only private review of the exact cards and audience may release
them. The synthetic browser driver and debug binary are not substitutes.

### Restricted ticket handoff (off by default)

Nothing installs a key, changes sshd, enables a listener or starts a process
automatically. [The owner library](handoff.py) requires a trusted local
caller, not a TV, model or CLI argument, to supply one immutable `Binding`
from an enrollment. It contains the target and pairing IDs, canonical private
IPv4 HTTPS origin with port, independently verified TV certificate, dedicated
SSH known-hosts and identity paths and trusted absolute SSH executable.
Use protected, stable paths on the private computer, outside the checkout
and store for trust and credentials. Use the same IP for SSH and HTTPS.
No automatic host learning, inherited config, agent, forwarding, multiplexing
or retry. The TLS context trusts only the configured TV leaf or dedicated root.

After private enrollment and one explicit **Start** confirmation, the
trusted caller constructs one `handoff.Start(binding)` and awaits its
`run(channel, now_ms=trusted_clock)`. **Start does not pin the channel.**
It consumes the binding once, but the caller supplies the channel at run
time. Keep the same immutable binding and exact transport from claim
through ticket acquisition, dispatch and return. An observer may wrap
only that transport. A new channel with identical labels is not a substitute.
Never reconstruct a lost approval from status or recreate Start on
failure, reconnect or refresh.

The channel must already authenticate the binding. On owner loss,
invalidate `current` before waking `wait_closed`. The caller closes the
channel on exit. The adapter checks it before requesting a ticket and
again before WSS. After observed loss, discard any late ticket without
using it. Ending the attempt cannot undo issuance. Never retry or send a global
cancel from a failed Start. Relay and the provider never receive the ticket.

In the optional `--start` walkthrough, `TrialStart.claim` checks identity
and spends even a mismatched confirmed claim. `walk` wraps the original
channel in `Trace` and passes that observer to `Start.run`. This tests the
caller convention, not production authentication or how revocation
reaches another process. Both remain open.

The default walkthrough models Start after enrollment with a disposable
stand-in for SSH, not a human decision or proof of host configuration.

**Separate provisioning and review required before any real use:**

- Pin the TV SSH host key independently of the TV HTTPS certificate. Bind
  one dedicated public key to the TV session user and an immutable forced
  command invoking an absolute Python with `-IB` and [issue_link.py](issue_link.py),
  no arguments. The only accepted original command is `visus-film-link`.
  The helper uses the session UID's runtime directory and a fixed installed
  client. Its stdout must be a private pipe; verify this before enabling it.
  An sshd using socket pairs instead needs a reviewed pipe wrapper, not
  removal of the output guard. Never use a terminal, file or recording proxy.
- Enforce key restrictions at the server: no shell or subsystem, PTY, agent,
  X11, TCP or Unix socket forwarding, tunnels, user rc, client environment
  overrides or user-controlled startup scripts. A forced command alone cannot
  prevent forwarding-only connections. Verify the effective server policy
  separately; do not grant an unrestricted login or forward Core.
- The new privilege is repeatable issuance when idle, not general remote
  control. Core checks local `assistant.link` with `{"ifIdle":true}` atomically:
  no replacement of a live ticket, invitation or connected session. A ticket
  holder is trusted to enforce private review. It can receive a mood and
  request a display grant; the TV cannot attest that review happened.
- Revoke issuer access, terminate existing issuance connections, and run
  **TV-local** `visusctl assistant.cancel` to revoke outstanding authority.
  Removing a key alone cannot recall a ticket. If handoff fails after issue,
  discard the response and let the slot expire (at most 90 seconds) or
  cancel locally. Never send a global cancel from a failed start: it could
  invalidate another owner's request. Revocation cannot retract sent data.

### Transport regression

From the repository root with Python 3.11+, aiohttp and OpenSSL:

```sh
PYTHONPATH=tests python3 -B -m unittest \
  test_visus_core.CoreTest.test_film_channel_closure \
  test_visus_core.CoreTest.test_film_adapter \
  test_visus_core.CoreTest.test_film_examples
```

These use a synthetic channel, disposable pairings and loopback TLS.
They exercise the real Core receiver, not an authenticated Relay login.

For joint testing, use a trusted Relay checkout with its debug binary
built for `--films-fixture`. Run as a non-root user on Linux:

```sh
export RELAY_CHECKOUT=/path/to/atrium-relay
export VISUS_TEST_PARENT_NET=$(readlink /proc/self/ns/net)
unshare --map-current-user --net --keep-caps bash -ec '
  ip link set lo up
  exec setpriv --bounding-set=-all --inh-caps=-all --ambient-caps=-all \
    python3 -B tests/visus-films.py "${RELAY_CHECKOUT:?Set the path to a trusted checkout}"'
```

This uses Relay's disposable socketpair, synthetic owner session and
fictional turn plus Core's loopback WSS and HTTPS endpoints. It checks
logout, revocation and TV Back at both approvals, rejects late
decisions after Back and compares the single accepted row with
the private preview. No production enrollment, model or TV is involved.

## Walk through both interfaces

Run from the Visus repository root on Linux. Use a trusted Relay checkout
with a matching isolation-guarded film owner fixture, its dependencies cached
and its debug binary freshly built. For this test use a regular user,
the [display isolation prerequisites](../SYSTEM.md#offline-keyboard-checks),
Python 3.11+ with aiohttp, OpenSSL, dbus-daemon, Sway, Quickshell (`qs`),
wtype, grim, Electron, Xvfb, xvfb-run and xauth on PATH.

```sh
relay=/path/to/atrium-relay
(cd "$relay" && cargo build --locked --offline) || exit 1
preview=$(mktemp -d "$HOME/film-preview.XXXXXXXX")
bash tests/visus-film-tour.sh "$relay" --preview-dir "$preview/tv"
echo "Four fictional TV frames: $preview/tv"
bash tests/visus-film-tour.sh "$relay" --mode all
# One synthetic Start approval inside an extra socket/lock sentinel sandbox:
python3 -I -B tests/visus_display.py isolation-check --film-start "$relay"
```

Keep both checkouts and previews outside the launcher's temporary
filesystems. Never run the browser, compositor or owner driver directly.
This is an automated walkthrough, not a live account connection. The
launcher starts a separate loopback network, a headless TV and a private
owner browser on a different display. The owner fixture signs in via a
one-use code piped to stdin. After enrollment the real local Visus client
issues a TV link through a separate pipe to the adapter. Neither pipe
crosses a physical network. Do not copy codes or open another review.
Only the optional TV preview is saved. Use a new directory outside the
repository and remove it after viewing.

1. **Ask AI → Unwind → OK** opens local picks without contacting Relay.
2. The browser enrolls this disposable target. **Down → Ask Actuarius → OK**
   sends one mood. Once Core acknowledges it, the TV shows **Waiting for
   private review**, not an owner decision. Back targets this request;
   Stop cancels a review still pending in Core. Home exits.
3. The browser clicks **Ask once** for one fictional answer, then reviews
   the two suggestions and shared audience before clicking **Show once**.
4. The TV displays those exact suggestions in order. **Right → OK** opens
   details only. **Back** returns to the selected card, then dismisses.
   An accepted receipt means Core accepted the row, not that anyone saw it.

`--mode all` repeats approval and checks denial and logout at each decision,
Back, Stop, Home, Quick settings, a competing window and a changed audience.
Each run gets a fresh session. Interruptions before release must not send
cards or replay the request. Cancellation cannot recall a turn or disclosure
already sent. Normal offline picks require none of these test services.

### Optional offline Pi proposals

The default tour still uses the fixed fictional turn. With a trusted
Relay checkout supporting sandboxed proposals (tested with the fixture
sources at `43bef249`), opt in separately for either mood:

```sh
bash tests/visus-film-tour.sh "$relay" --proposal pi1
bash tests/visus-film-tour.sh "$relay" --proposal pi2
bash tests/visus-film-tour.sh "$relay" --proposal pi2 --mode deny-show
```

These modes use Relay's local package discovery for Pi 1.10.0 and
Bubblewrap inside the isolated launcher. They require the cached Nix
runtime and a working sandbox. There is no unsandboxed fallback, account
lookup or real inference. The private browser checks the exact fictional
pair for Unwind or Keep me guessing. The tour waits for the private
proposal and audience stages, compares the ordered release with Core
and checks the visible plain-text labels and both explanations in a
temporary, instrumented copy of the dashboard. Each explanation requires
its own OK. Denying Show must leave the TV without a row or receipt.

### Optional private Start walkthrough

This requires a **Start-capable** Relay fixture and matching owner driver.
Use a reviewed test checkout and its corresponding debug binary. The
default tour does not require this extension.

```sh
bash tests/visus-film-tour.sh "$relay" --start --mode all
bash tests/visus-film-tour.sh "$relay" --start --proposal pi1
bash tests/visus-film-tour.sh "$relay" --start --proposal pi2
bash tests/visus-film-tour.sh "$relay" --start --proposal pi2 --mode deny-show
```

In the private browser, **Enroll once** identifies the disposable destination.
It does not issue a ticket. **Start once** is a separate decision for that
adapter, TV and pairing. The automated test observes the browser's confirmed
Start, then checks the exact local binding and live channel before requesting
one ticket through the stand-in. Only then can the TV request a mood.
**Ask once** permits the fictional proposal, and **Show once** releases the
reviewed pair. Neither enrollment nor Start replaces either review.

With `--start`, `--mode all` adds five zero-issuance cases to the normal
eleven: deny Start, log out before Start, substitute the adapter ID,
substitute a different channel carrying the same public IDs, or lose the
channel just after confirmation. A second claim cannot restart the attempt.
Logout during Ask or Show must withdraw the connected offer. The browser
driver's stage output is test synchronization only, never production
authorization. No adapter ID or Start message is added to the film wire.
