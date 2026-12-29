# Visus Remote

Open the TV's private HTTPS origin in a current mobile browser. Use a certificate the phone trusts, and dedicate this origin to the remote: all JavaScript on it can read the stored bearer token. Never expose the remote on public networks. Serve `index.html` at `/` and serve the JS, CSS, manifest and icon assets from that same origin. Do not serve tests. The TV remains responsible for authorization and power confirmation.

Scan the TV's QR code with the phone's camera. The page consumes the one-time pairing fragment, removes it from the address bar and remembers the returned token in browser local storage. Do not share links or pair on shared phones. Use the browser's Install or Add to Home Screen command. If the installed app uses separate storage, copy **a fresh QR link** from your camera without opening it and paste it into the installed app. Forget pairing clears only this browser; use the TV's revoke option for a lost device.

For the touchpad, first use **Home → Menu → Toggle pointer** on Visus.
Repeat to return to D-pad mode; typing and arrow keys work in either mode.
If the browser loses focus or reports a lost connection during a touchpad
gesture, lift your finger and start a new gesture after returning.
Opening a power, sharing or Forget pairing dialog ends a held arrow,
volume repeat or touchpad gesture. If this interrupts a desktop video
check before review, choose the file again. It isn't sent automatically.
Each file picker is for one selection only. If you cancel, change panels
or pair again, choose the file again. A native picker temporarily hiding
the browser is normal and does not by itself cancel your selection.

Tap **Touch & type** to move the pointer, tap to click, or send text to a focused TV field. The text field is visible; do not use it for secrets. Apps determine which input and playback controls they support. Only the public UI shell is cached. A network connection is required; the remote never replays requests after reconnecting.

**Check the cursor on the TV before tapping Send.** Keep that field
focused while **Sending**. Text can wait behind another command. If you
leave search or switch apps, it may go to a different field or nowhere.
The app name on the phone does not tell you which field has focus.

Editing the draft does not change or cancel text you already sent or
queued. You cannot send another draft while **Sending**. An acknowledgement
from Visus Core clears an unchanged draft, but does not prove that the
text appeared in the right place. **Check the TV before pressing Enter
or sending again**, even if the draft cleared or the reply never arrived.
The separate **Enter** button sends a key to the TV, not the draft.

With a keyboard focused on **Back**, **Remote → OK**
or **Touch & type → Enter**, release Enter and press again to send
another key. Holding it does not repeat these buttons. With the touchpad
focused, press Enter once per click. Sliding still moves the pointer.

The phone field holds 256 UTF-16 units (some symbols count as two).
If the browser reports typed text or a single-line paste before adding it
and lets the remote cancel the edit, text that won't fit is refused in full.
Check pasted text before sending: some browsers may omit or shorten
the reported text, so a cut-off paste can go undetected.
**Too long** means nothing from that edit was added. Edit the field,
check the result, then tap **Send**. This does not cancel an earlier
submission. Not every input method reports edits this way.

## Choosing YouTube from the phone

With a keyboard, press Enter once to open an app. Holding Enter on an
app button does not repeat the launch, even if the app is missing.

- **Apps → YouTube** on the phone requests official YouTube directly.
- To use the TV’s [YouTube setting](../APPS.md#apps--youtube) for this
  session, tap **Remote** and use the D-pad and **OK** to select
  **Apps → YouTube** on the TV.

If the TV shows **FlowTube unavailable**, **Back** is selected. Tap **OK**
to return to Apps, or highlight **Official YouTube** and tap **OK** to
request it just this once. Neither choice changes the default.

## Delayed button presses

If you see **Slow connection. Input dropped.**, check the TV before
tapping again. The remote checks queued input before sending it. Both
the phone’s wall clock and the browser’s elapsed clock must show a wait
of zero to two seconds. A missing or invalid reading also drops the input.

These are browser checks, not a guaranteed deadline. Some elapsed clocks
pause during sleep, and the wall clock can change. The check cannot
recall a request already sent or limit how long it takes to reach the TV.

**Result unknown** means the TV may have acted but the remote could not
use its reply. The remote drops waiting input without resending the
command. Check the TV and the focused field before sending a kept draft
or tapping another control. A status refresh is not a receipt.

## Updating the phone remote

**Before reloading**, keep the remote open and the TV field focused
until **Sending** ends. Check the TV. If the result is unclear, postpone
the update. Never resend to test. Save any unsent draft separately.
Closing can lose the draft or drop queued input, but cannot recall a
sent command.

Once the updated TV is reachable, close all remote tabs and installed
app windows. Reopen online at the same trusted address in the same
paired browser profile or installed app. Do not use **Forget pairing**,
clear site data or reinstall to update.

**Check connection** refreshes TV status without retrying a command or
updating the page. A new cache doesn't replace an open page. An installed
app may resume an old window, and offline files may be out of date.
Cache 33 already checked typed text and single-line pastes for overflow
when the browser reported them. Cache 34 added the TV cursor note.
Seeing it doesn't prove all the scripts updated.

## Playback controls after an update

Older TV software cannot verify which player a tap was meant for, so
the six playback buttons stay dimmed until the TV is updated.

If controls change during a press, release and check the TV before acting.

**Control unavailable** means the TV could not safely send that command.
Use the app's own controls. **Playback result unknown** means the player
may already have acted. Check the TV before pressing again. Visus does
not try another player or send a keyboard shortcut as a substitute.

### Ask Actuarius: use Back to withdraw

While the TV shows **Sending request**, **Request unconfirmed** or
**Waiting for private review**, tap **Back** once, not **Stop**. Back
goes to the screen in focus when it arrives. On a pending Ask, it tells
the TV to withdraw that request. Returning to the mood does not confirm
cancellation.

The TV can accept the mood before **Sending request** changes. If the
phone’s playback controls match the pending review, **Stop** ends that
review instead of stopping music. A Stop with outdated controls is dropped
or rejected, not redirected. Don’t repeat it: before the TV accepts the
mood or after it accepts the Picks, a fresh Stop can close background music.

For [Picks already shown](../OVERLAYS.md#one-time-assistant-invitation),
**Back** leaves Details, then **Back** on the row dismisses it. This
doesn’t undo sharing.

## Connecting

The TV listener is disabled unless private HTTPS is configured. See
[Core setup](../CORE.md#optional-private-phone-access) for address, certificate,
DNS and firewall requirements. Open Settings → Phone remote → Pair phone.
Press OK for a connection check. Scan that QR code on the same home Wi-Fi.
It opens a live HTTPS test page without a pairing secret. If unreachable,
check the address reservation, network isolation and the TV listener.
Stop at certificate warnings and verify the TV certificate through a trusted
channel. Once connected, tap OK on Pair phone again and release. Wait
for the hold prompt. Hold physical G20S OK for 2–6 seconds, then release
within 15 seconds. Local F12 is also available. Scan the new QR code to
pair. Codes expire in 90 seconds. Leaving the screen cancels the link. Never accept a certificate warning.

The phone shows the active application and local audio level, not TV volume
or the title of a streaming video. It checks every five seconds when visible
and idle. Hold arrows or volume steps to repeat. Menu opens the TV sidebar;
Back dismisses it. Power requests require F12 at the TV. No microphone,
third-party scripts or remote relay are required.

## Remove one paired browser

Each pairing has an ID below **Check connection**. It is not a login
code. If a browser does not show it, reload the page and check the
connection. Browser profiles and installed apps can have separate IDs.

On the TV open **Settings → Phone remote → Paired devices**. Use
Left/Right to match the ID and check the pairing time. Tap OK, wait for
the removal prompt, then hold physical G20S OK for 2–6 seconds and
release. Alternatively press F12 twice on the TV keyboard. Back cancels.
Only that pairing and copies of its token are revoked. Other browsers
stay paired. If you cannot identify a lost device, use **Revoke all
devices** and press F12 twice, then pair your trusted devices again.
If the TV settings lose focus, start the two presses again.
**Forget pairing** clears local browser storage only.

## Send from a computer

Open the TV's private HTTPS address in a trusted desktop browser. Verify
the TV certificate first; do not click through warnings. Pair the PC
separately: use the G20S steps above, then copy the new QR link with a
trusted offline reader without opening it. Paste it into the pairing
field within 90 seconds. Never use a public QR decoding site. Pairing
grants full remote control, not just file transfer.

At browser widths of 860 pixels or more, **Send to Visus** accepts one
local file by drop or picker. Check the name and size, open **Receive
photo** or **Receive video** on the TV, then click **Send** and approve
on the TV. The name stays on the PC. The browser checks the MP4 index
position locally before making an offer, not codec compatibility. Keep
the tab open. Narrow windows still have **Apps → Send photo / Send video**.
This sends a selected file, not a folder or live screen.

## Share a computer screen (experimental)

This is a low-frame-rate presentation mode, not a video player. Use a
paired desktop browser at least 860 pixels wide, with display capture
and CompressionStream support. On Wayland the browser also needs a
working screen sharing portal. Pair only a trusted personal computer.

1. Stop other playback including Spotify. On the TV choose **Apps →
   Receive screen**, beside Quick launch. On the PC click **Share screen**.
2. Verify the sender and the live-screen prompt. Tap G20S OK, wait for
   the hold instruction, then hold OK for 2–6 seconds and release.
   Local F12 also works. Back declines.
3. Within 30 seconds click **Choose screen** on the PC and use the browser
   picker. Prefer a single non-sensitive window. Notifications and anything
   else in the chosen area can appear on the TV. Keep the sender page open
   and visible. A red **LIVE SCREEN** badge appears on the TV.
4. Press Back on the TV or **Stop sharing** on the PC. The sender stops
   capture when the browser reports going offline or no complete frame is
   confirmed for five seconds. If the tab is suspended, timers can run late:
   check the browser's capture indicator and stop it there if necessary.
   If the TV still shows the last frame, press Back or use **Retry stop**
   after reconnecting. Reconnecting never restarts sharing automatically.

Silent 960 × 540, at most four frames per second, up to 15 minutes. A
five-second stall ends the live session. Busy pictures can need substantial
Wi-Fi bandwidth. No phone screen capture, AirPlay, Miracast, Google Cast
or protected-content support is implied.

## Send one photo (prototype)

1. On Visus, open **Apps → Receive photo**. This opens a 90-second window.
2. On the paired phone, open **Apps → Send photo → Choose photo**. Select
   one JPEG or PNG up to 20 MiB. Keep the screen awake and this page open.
3. Check the sender IP and image dimensions on the TV. **Tap OK** and
   wait for the hold prompt. On the physical G20S, **hold OK for 2–6
   seconds and release** within the 15-second check. Alternatively press
   **F12 on the TV keyboard**. Back declines. The offer expires after
   30 seconds, even if you retry. The phone's OK can start the check but
   cannot approve it.
4. Press Back on the TV or **Stop showing** on the phone to dismiss.
   If the phone cannot confirm dismissal, press Back on the TV or reconnect
   and choose **Retry stop**. Closing the warning leaves dismissal unconfirmed.
   The TV closes the photo automatically after five minutes. While the
   dialog is open, it checks the session about every three seconds.
   **Photo session ended** means the TV no longer has this session.
   **TV status unavailable** means the photo may still be visible. The
   sender checks again without resending the image or dismissing it.

The browser prepares an RGB image up to 1920 × 1080. It sends dimensions
first and pixels only after approval. The original file, filename and EXIF
data stay on the phone. Content visible in the photo is visible to anyone
watching the TV. If disconnected, a partial transfer expires within 60
seconds; a completed image stays visible until dismissed or timed out.
Android and iPhone testing is still needed. If the phone only offers HEIC, export a JPEG first.

## Send video (experimental)

Use a trusted browser that has already paired with Visus. A PC can use
the same private remote page and paste a fresh pairing link from a trusted
QR reader. Keep that link private. No device platform is certified yet.

1. Stop other playback including background Spotify. On the TV, open
   **Apps → Receive video**. On the sender, open **Apps → Send video**
   and select one fast-start MP4 within 90 seconds. Start with a short,
   non-sensitive clip. Before asking the TV, the browser checks the size
   and reads up to 96 KiB locally to find the MP4 index. If the check
   fails, choose another clip or export a fast-start copy. Nothing is
   offered to the TV until this check passes. The check cannot guarantee
   codec support. The file bytes include embedded metadata.
2. Check the sender address and size. As for photos, tap OK, wait for
   the prompt, then hold OK on the physical G20S for 2–6 seconds and
   release. F12 on the TV keyboard also accepts. Back declines. Only
   the size goes in the offer, which expires after 30 seconds.
3. Keep the sender awake and the page open. OK on the TV pauses or resumes.
   Back, Home or **Stop video** ends sharing. If stopping is unconfirmed,
   use Back on the TV. No resume after disconnection. A pause can stall
   the stream and cause a timeout.

Limits are 2 GiB and two hours from approval. A stalled upload expires
after 45 seconds. The MP4 index must start within the first 96 KiB before
media data. Some camera files have the index at the end. Use a separate
fast-start export and keep the original. Sending all bytes does not confirm
decoding. This path has no guaranteed seeking, subtitles, live mirroring
or commercial casting. There is no cloud relay or TV media library import.

## Local smoke test

With Electron, Xvfb and the [isolation prerequisites](../SYSTEM.md#offline-keyboard-checks),
run from the repository root, never by launching Electron or Xvfb directly:

```sh
python3 -I -B tests/visus_display.py remote
```

The test uses an isolated browser session with mock HTTPS responses. It checks
pairing, persistence, button hit targets on three screen sizes, held keys, status
feedback, gestures, power cancellation, invalid links and revocation. Test installation,
physical touch, trusted TLS, connectivity and playback on the actual devices separately.
