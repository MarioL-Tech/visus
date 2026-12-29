# Visus applications

Core needs `pkgs.jellyfin-desktop`, `pkgs.google-chrome` (unfree, verified `google-chrome-stable` and bundled Widevine in the pin) and `pkgs.mpv` on PATH. Use the `tv` session's normal HOME, XDG and Wayland environment. No extra wrapper flags, browser policies or Jellyfin server service required. Load `AppSettings.qml` at 1920 × 1080; it signals `closed(bool goHome)`.

`Apps.handle` accepts `app.status`, `app.launch` (`id` = `jellyfin`, `youtube`, `netflix`, `prime`, `disney`, `spotify`, `joyn`, or local-only `browser`), `app.home`, `app.server` (`url`: string, empty to clear) and `app.reset` (`id`, `confirm`: true). The last two **must be local-only**: Jellyfin hosts can serve native client code and resetting a profile changes authentication. Return value includes `active` (id or empty), `server`, `apps` and `localInstalled`; status does not inspect cookies or tokens. Use `await apps.close()` on exit. Local mpv playback and quick-launch customization are handled separately by the dashboard.

Joyn opens the Austrian web player at https://www.joyn.at/ in its own Chrome profile. Use Apps → Quick launch to pin it without changing other slots.

The Jellyfin editor writes the reviewed JSON line to `visusctl app.server`
on stdin rather than exposing the address in the command line. The address
is still visible for review on the TV. Paired action responses omit the
saved server even when another command returns application status.

With phone control enabled, tap OK after reviewing the address, release
and wait for the G20S prompt. Check the full address or the explicit
clear message. Hold **physical G20S OK for 2–6 seconds**, then release
within 15 seconds of the prompt. Local F12 still works. Back, editing,
focus loss or a Core disconnect cancels the hold. A phone can start
the prompt but cannot approve it. This does not authorize profile resets.

### Local files and device sharing

From any Dock tile, press **Down** to jump to the Videos tile in Apps.
The row is **Videos · Music · Receive photo · Receive video**. Press OK
to open a folder or start the selected receiver. Down alone never starts
playback or accepts a transfer. From the Spotify widget, Down first returns
to the Dock. Back from a folder restores its tile; Back from Apps restores
the selected Dock shortcut.

On the next row, **Receive screen** sits beside Quick launch. From the
Dock press Down twice, then Right and OK. A [paired computer](remote/README.md#share-a-computer-screen-experimental)
can request a silent live presentation. Only approve a sender you
recognize. Back stops the session.

**Apps → Ask AI** defaults to an offline film guide. From the Dock,
press Down twice, Right twice, then OK. Choose a mood with Left/Right
and press OK for four curated films. OK opens the highlighted film’s
details. Back restores the card, then the mood, then the Apps tile.
This sends no request to an assistant or streaming service, and no title
starts playback. Availability is unknown. The landscape transitions,
camera movement, card entrances and detail zoom follow Settings →
Display → Animations. The four backgrounds and 16 original film
illustrations in `dashboard/scenes/` are packaged locally, not fetched
from streaming providers. Film art is numbered in shelf order, starting
at zero. Keep it aligned with the titles in `dashboard/AskAI.qml`.

Only while the [one-use broker](OVERLAYS.md#actuarius-companion-trial)
is connected, **Down → Ask Actuarius → OK** requests the selected mood.
OK on the mood itself still opens offline films. If the local request client
has not started and is not running after five seconds, **Sending request**
changes to **Request unconfirmed**. OK does not send again. In either state,
use **Back** or click the button to request withdrawal. Returning to the
mood does not prove cancellation.
Stop is a media control and can still close background music if it reaches
Core before the selection. **Waiting for private review** means Core
acknowledged the request, not that anyone approved it.
The owner has to allow the turn privately
and then review any suggestions before sharing. Neither action can be
approved on the TV. No broker starts automatically on the TV host.

If a review ends while you are still waiting here, the footer briefly
reads **Session ended · OK for offline picks**. This says nothing about
the private decision or delivery. Back quietly restores the mood. Stop
also cancels while Core has a pending review, but does not target a request ID.
Moving to another mood or opening a shelf clears the hint.

Run `python3 -I -B tests/visus_display.py tests/visus-picks.py` with the private Wayland test
dependencies and grim. It checks both motion settings, four moods,
focus restoration and cancellation with a disposable Core stub.
Add `--ask-startup` for a missing client and stale offers,
`--ask-ack` for delayed client replies and withdrawal, or `--ask-pointer`
for gestures across changing offers. Use `--return-hint --picks-clock "$clock"`
with the packaged Picks clock for footer, interruption and replacement checks.

In Videos or Music, use **Up/Down** for one file and **Left/Right**
for five files. The counter shows the current position. OK plays the
highlighted file; a new arrival never starts playback by itself. The
dashboard lists matching extensions, not subfolders or hidden files.
Core rejects symlinks. An allowed extension does not guarantee decoding.

After you move to a file, Visus follows its name if new files change the
order. If the selection disappears and other files remain, use Down to
choose again. This tracks a name within the open folder, not the contents
of a file replaced under the same name.

During local playback, **OK** pauses or resumes. **Left/Right** seeks
ten seconds rather than jumping to the nearest keyframe. **Back**,
**Home** and **Stop** close the player. Reopening an unfinished video
resumes it during the same Core session. Finishing the video clears the
position. Music starts from the beginning. When the player finishes or
rejects a file, the folder stays on the selected row. Repeated OK presses
while the player starts do not restart it. Home and Stop still return Home.
Leaving a folder, losing the Core connection, opening an interactive
panel or switching to a streaming app withdraws a launch still waiting
to reach Core. A passive notification does not. Once submitted, use Home
or Stop to end playback; cancelling a local command cannot recall a
request Core has already received.

Classic uses the same Apps grid. **Quick launch** is below the media row.
The six saved pins and their order are unchanged. Receiving still requires
a configured remote and TV approval; stop Spotify before receiving video.

Run `python3 -I -B tests/visus_display.py tests/visus-dock.py` with grim and the private Sway test
dependencies in SYSTEM.md. It uses empty fixture files and a stub Core, not real playback
or transfers.

Run `python3 -I -B tests/visus_display.py tests/visus-library.py` with the same dependencies.
It checks empty folders, late arrivals, unsupported extensions,
rapid movement, visible selection and exact playback requests in two
102-file libraries. It does not test mpv or saved playback positions.

Add `--continuity` with aiohttp and dbus-next to exercise the dashboard
and local Core together in Classic and Dock. A private MPRIS fixture and
simulated processes check focus, startup failures and that Spotify stays
paused after handoff. No audio is played; this cannot establish audible
continuity or hardware decoding.

For real playback, pass the built system's bindings to
`python3 -I -B tests/visus_display.py tests/visus-playback.py "$out/etc/visus/mpv-input.conf"`.
This needs Python 3.11+, aiohttp, the private Sway test tools, grim,
FFmpeg with libx264 and mpv with wlshm. It generates an H.264 movie,
a WAV and a damaged file. It uses software decoding and silent audio
output, not the TV's GPU, speakers or personal media.

### Chrome Browser

Open **Apps → Chrome Browser** or pin it in Quick launch. Chrome opens a
local help page. Its persistent `visus/chrome/browser` profile is shared
by people using this TV. Avoid saving passwords. It has no access to the
Spotify profile through Visus. Use the dedicated sign-in below to sign
into Spotify for playback.

- **Menu → OK** opens Address or search. The draft is visible. Use
  **Space** between search terms or start an empty address with
  `https://`. The last row also has `www.`, `.com` and `.at`.
  **Back** discards the draft. **Done** fills Chrome’s address bar.
  Review it and press **OK** separately. Never enter secrets here.
- **Menu → Down → OK** toggles the pointer. Repeat to return to D-pad
  mode. Scroll down and Scroll up follow the pointer in the menu.
- **Down / Up** move forward or backward through Chrome's native tab order,
  including links and fields. **OK** activates the focused control.
  **Left** goes to the previous page. **Back** closes a Visus menu or
  keyboard first. On the page, **Back** exits to Visus even with no
  history. **Home** exits directly, including from the Visus keyboard.
- **Right** or **Menu → Type in focused field** opens a local masked draft
  for the selected field. **#+=** shows punctuation. **Back** discards the
  draft. **Done** inserts it without pressing Enter. The keyboard times out
  after two minutes. Selected keys are visible to people nearby.
- **Menu** also provides Next tab and previous/next field. Use the air
  mouse when a site lacks keyboard focus. The phone cannot control
  full Chrome sessions.

All regular Chrome sessions keep the address bar and use native Wayland
input. No Visus page script or debugging connection is installed. The
dashboard passes a draft to a short-lived local helper over stdin. It
checks the foreground Chrome process and window before typing. This cannot
verify the origin, active tab or field inside that window. Check them before
opening the keyboard. Cancel if a page changes or a prompt appears.

Run `python3 -I -B tests/visus_display.py tests/visus-browser.py` with aiohttp, dbus-daemon, Sway,
swaymsg, grim, Quickshell, wtype and google-chrome-stable. It uses disposable
profiles, local fixtures and a Sway adapter for the Hyprland bindings.
It exercises the wake helper, temporary binding failures, tab switching,
scrolling, pointer mode, address entry, Back and Home with simulated input. If arrows are unavailable on the TV, open Menu for
Next field, Previous field, Toggle pointer or Close sign-in / Close browser.

### Prime Video, Disney+ and Joyn sign-in

Close any active player, including background music. Choose **Settings →
Applications → the service → Sign in with Chrome**. When phone control
is enabled, tap OK, release and wait for the prompt. Hold physical G20S
OK for 2–6 seconds and release. Back cancels.

Choose Sign in on the official homepage. Use the Chrome controls above,
including Right for the masked keyboard. Verify the address and focused
field before typing. Stop at warnings or unfamiliar redirects. Follow
provider challenges directly. Only use a TV code if the official app
offers one. Home closes Chrome. Open the service normally to check the
session. Each service reuses its own profile. Anyone using the TV may
retain access. Avoid saving passwords or enabling sync.

### Cookie prompts

On recognized banners use the arrows to highlight the provider's control.
If focus is outside the banner, OK moves into it. Check the highlighted
choice before pressing OK to activate it. In Preferences, Up/Down can
reveal more controls inside a scrollable panel. Visus does not choose
or save settings for you.

For YouTube, embedded dialogs and other prompts that handle their own
keys, try **Menu → Next field** or **Previous field** to move one step,
then OK on the desired choice. **Menu → Toggle pointer** is available
if the site does not support keyboard focus.

### Netflix, Prime Video, Disney+ and Joyn

On recognized catalog grids Visus selects one link per poster and keeps
essential navigation, search, login, form, carousel and playback controls.
Secondary buttons such as sharing and card options are skipped. Unrecognized
layouts, dialogs and fullscreen playback are not filtered as catalog grids.

Left/Right follows native horizontal scrolling rows, revealing the next
focusable card. At the end, a visible side arrow can receive focus; press
OK to activate it. Visus does not click it automatically. Use Up/Down
to change rows. Recognized shelves remember the column across shorter
rows. The ice-blue outline follows the whole card when its wrapper is
known. Left from the first poster enters a visible left navigation menu
when Visus recognizes its links. Up/Down stays in that menu and Right
returns to the poster. OK activates the site's focused link.

If a catalog refreshes while you browse, the outline follows the
selected poster when Visus can still identify it. If the site reuses
that link for a different title, or replaces the whole shelf and Visus
keeps your column, the first OK only highlights the new choice.
Check the title, release OK and press again to open it.
If the page shifts and the outline is missing or on the wrong card,
OK redraws it without opening anything. Release OK and check the
outlined title before pressing again.

If the row disappears while loading, release OK. When the titles
return, use an arrow to highlight a card, then press OK. Visus
doesn't guess which copy of a repeated title to select across the gap.

If scrolling hides a D-pad-selected link, its outline disappears.
OK first tries to reveal it without opening it. Release OK and press
again to follow the visible link. A newly opened modal blocks activation
of the old link behind it. If the site leaves focus on the poster,
the next arrow enters the dialog without activating a choice. When a
details panel closes, Visus tries to reveal the original poster even if
the shelf scrolled back to the start. A new focus chosen by the site
takes priority. If the poster link or page changed, use an arrow to
select again and check the outline before pressing OK.
If details open with a button already focused, release the poster's
OK before pressing it again to use the button.

**Netflix:** On a recognized profile picker, Left/Right moves between
profiles rather than edit buttons. On supported sliding rows, move to
the side arrow and press OK once to change pages. Visus highlights the
first visible poster going forward or the last going back. Press OK again
to open it. Up/Down counts columns on the visible page of each row.

**Searching with the remote.** In the managed players, focus the site's
search box and press **OK** to open the in-page keyboard. This works on
recognized Netflix, Prime Video, Disney+, Joyn Austria and Spotify searches.
If the keyboard doesn't appear or you lose track of focus, cancel the
search rather than typing blindly. There is no separate Menu search draft.

The in-page keyboard edits the search box directly. Typing replaces
selected text. Back closes the keyboard without submitting. If the site
replaces the input, the keyboard closes rather than moving your draft.
Release OK and check which field is focused before starting a new edit.

On Netflix, Prime Video, Disney+ and Joyn, holding Escape to close the
keyboard won't clear the query through repeated keydowns while the same
search box stays active and eligible. A new Back goes to the page as
usual and may clear the box. Separate remote commands count as new presses.

**Netflix search:** Open the site's Search and focus its text box.
On recognized browse and search pages, OK opens the in-page keyboard.
Back or Done closes it without submitting. Down moves to a result
when the catalog exposes one. Search is separate from sign-in
and does not handle profile PINs.

**Prime Video:** Left/Right moves between title links, skipping preview
and rental buttons inside recognized cards. Up/Down follows the visible
column even after scrolling a row. At a row arrow, OK changes pages;
wait for the outline to return to a title before pressing OK again.
An amber outline means Prime marked the card “Unentitled”. Check the
offer on the detail page: sign-in, a trial or payment may be needed.
Blue is the default focus color, not a guarantee of included playback.

**Prime Video search:** On supported catalog pages, focus the header
search box and press OK. Type with arrows and OK, then choose **Search**
at the bottom right to submit. Back closes the keyboard and leaves the
text in the box. This applies only to the managed player's recognized
Prime search form, not Amazon sign-in or checkout.

**Disney+:** In recognized collection rows, Left/Right moves between
brand hubs or titles. Up/Down follows the visible column after a row
scrolls. Press OK to open the highlighted link. A brand link elsewhere
on the page, such as in the footer, is not treated as a collection tile.
Left/Right in a numeric PIN field stays under Disney's control.

**Disney+ search:** On a recognized search page, focus the search box
and press OK. Back or Done keeps the query without submitting it. Down
from the box goes to the first visible poster in a recognized result
grid rather than the poster nearest the middle of the box. Expanded
suggestions keep their own Up/Down controls.

**Joyn Austria:** Left/Right moves between live channels or on-demand
titles. Up/Down follows the visible column across recognized rows.
OK on a row arrow changes pages; OK on a channel or title opens Joyn's
own link. Moving the highlight alone does not select a channel.

**Joyn search:** On Suche, focus the search box and press OK. Type
with the arrows and OK. Back or Done closes the keyboard without
clearing the query. Down enters the first visible series or film row.
Use Left/Right for posters and Up from the top row to edit the query.
When Joyn opens its consent dialog, the site handles that dialog.

If OK opens a detail view by adding a history entry in the same document,
Back can return to the same poster after a short loading delay. When the
same film appears on several shelves, Visus needs a distinct shelf ID
and a single matching poster there. If the match is unclear, use an
arrow to select a poster and check the outline before pressing OK.
A new key or pointer press cancels pending restoration. Full reloads,
changed links and unloaded shelves can lose the selection. Sliders that
move cards with CSS transforms still depend on the site's own controls.

Up/Down searches beyond the visible screen and scrolls to reveal the
selected control, not by a fixed number of pixels. At the end of the
catalog the selection should stay put. If pointer scrolling moved the
selection off screen, the next vertical arrow first recovers a visible
control. This also applies to the adapted Spotify player. Rows the site
has not yet loaded cannot be selected by this mechanism.

When a modal disappears and the site leaves focus on the document body,
Visus tries to restore the previous control. A destination selected by
the site takes precedence. Left/Right stays native in PIN and password
fields. Large visible videos retain arrow controls during playback and
when paused with native controls or fullscreen. Provider-specific overlays,
embedded players and sign-in redirects can still need the pointer.

### Spotify on Home

Use an arrow to open the left sidebar. On Spotify's compact layout,
Browse spans the available card rows even when the desktop controls
are missing. Up/Down selects Browse, Search,
Library, Player or Login when available. Right or OK enters the section.
Left/Right moves across a shelf; Up/Down changes shelves and remembers
the column even across a shorter row. Left at the first item opens the
sidebar. OK activates the original Spotify control. Player starts on
play/pause when available and includes only previous, play/pause and next.

**Your Library:** Open the Visus sidebar, select **Library** below Search,
then press Right or OK. Up/Down moves between loaded items. OK activates
Spotify's row action, not the artwork's play button. Back from a playlist
returns to the selected library row if Spotify still has it loaded.

On desktop playlists, **Right** on a track moves directly to the title in
an open, recognized Now Playing panel. **Left** returns to the track.
OK follows Spotify's own title link, which may open the album.
On TV layouts, Now Playing is capped at about 25% of the screen and
the docked Your Library column at about 22%. This leaves Spotify's saved
widths, collapsed and expanded Library views, and the Visus menu alone.

**Search:** Choose Search, then press OK on the search field to open
the in-page keyboard. If it doesn't open, stop rather than typing through
the Menu. Spotify updates results as you type. Done or Back
closes the keyboard without clearing the query. If suggestions appear,
press Down and OK on the matching search term to open the full results.
Use the arrows to highlight a result and OK to open it.
If OK detects that the highlighted link now points somewhere else,
pressing OK again won't open it. Use the arrows to move away and back,
check the title, then press OK.
Back from a playlist or album returns to the selected result. From the
top row, Up returns to the search field. A mint outline marks the selected
card or track. Visus enlarges the player layout, including artwork and
titles, at TV resolutions without replacing Spotify's own controls.

Back returns to the selected card after a supported page change within
Spotify, or opens the sidebar. This history is in memory only. Full page
reloads, sign-in redirects and cards Spotify hasn't loaded may lose the
selection. Text editing, dialogs and fullscreen playback keep their own
controls. The adaptation depends on Spotify's website, not a playback API.

**Spotify email sign-in.** Highlight Login and press **Right** when
the email shortcut is available, then OK on Spotify's Log in
button in the normal Visus player. The email field gets an ice-blue
outline. Use Up/Down to switch fields or buttons and OK on a field to
open the on-screen keyboard. If the page loses focus, OK on the page
background returns to the first visible login field and opens the keyboard.
In pointer mode, click the field. Handle any consent prompt first.
Open original and Google pages have no in-page keyboard. In the separate
Chrome sign-in session use Right for the local masked keyboard.
Choose letters with arrows and OK. Shift toggles capitals, #+= switches
symbols, and Erase deletes a character. Done or Back closes the keyboard
without undoing the edits. Press Down to highlight Continue and OK to
activate it. Spotify may advance automatically on a completed code.

The keyboard edits the site's own input directly. It does not read the
field, copy its contents to Core or submit the form. Password masking is
provided by the site. Anyone watching the TV can still see the selected
keys. Sign-in fields are supported only on Spotify's own top-level login page.

### Spotify with Google

If the normal Spotify player has reached Google, leave that window
without typing. The in-page keyboard ends at the Spotify boundary.
Use the separate Chrome session below for the TV keyboard on Google.

Use this route only on a trusted TV. Chrome can retain Google as well as
Spotify sessions in the shared TV profile. Home closes the sign-in window
without signing out. Do not enable Chrome sync or save passwords on a
shared device.

1. In Spotify's Visus sidebar, highlight **Login** and press **OK**.
   The managed player closes and Visus shows **Sign in with Chrome**.
   Alternatively, stop Spotify and open **Settings → Applications →
   Spotify → Sign in with Chrome**.
2. Confirm on the TV.
   With phone control enabled, tap OK, release and wait for the G20S
   prompt. Hold OK on the physical G20S for 2–6 seconds, then release
   within the 15-second window. Back cancels. If the check fails, try
   again with a fresh press. Local F12 remains available. Without phone
   control, use OK as before. Leave Fresh profile alone.
3. Check that the address bar shows `https://accounts.spotify.com`.
   Use Down and Up to focus **Continue with Google**. Press **OK** to
   activate it. OK sends Enter and can submit a form, so check focus
   first. Menu → Toggle pointer enables the air mouse.
   Left goes to the previous page. Back from the page or Home closes
   sign-in and keeps the Spotify profile.
4. Check for `https://accounts.google.com` and focus the intended field.
   Press **Right** to open the masked TV keyboard.
   Visus cannot see which control is focused.
   Select keys with the arrows and OK. **Done** inserts the draft without
   Enter. **Back** discards it. People nearby can see the keys you select.
   Check the address and focus again before pressing **OK** on Next
   to continue. A physical keyboard's Enter retains its native behavior.
   Stop at any security warning or unexpected account creation prompt.
   Never use the Visus search keyboard for secrets.
5. Wait for Google to return to Spotify and verify that the web player
   shows your account. Choose **Menu → Return to Spotify**. Visus asks
   Chrome to close normally so it can save the session, then reopens the
   managed player. If Chrome stays open, check its window and try again.
   Check the correct account and TV controls. If needed, use Menu → Toggle
   pointer on Home to return to D-pad mode.

The local command `app.spotifySignIn` takes an empty object. It starts
regular Chrome at [Spotify login](https://accounts.spotify.com/en/login)
with the existing Spotify profile, without app mode, kiosk, debugging or
page scripts. The fixed return destination is `https://open.spotify.com/`.
Visus does not check the login result or transfer cookies. The managed
player has one isolated, empty signal for showing the approval screen;
it cannot supply a URL or authorize sign-in.

Run `python3 -I -B tests/visus_display.py tests/visus-browser.py --spotify-return` with the browser
test dependencies plus KWin, Hyprland, xkbcli, busctl, playerctl and mpv
with Wayland SHM. It uses private Wayland and D-Bus sessions, F12 approval
and a loopback dummy cookie, not an account. A silent WAV exercises
Chrome's MPRIS pause, switching to a second Chrome and local mpv playback.

[Google's browser guidance](https://support.google.com/accounts/answer/7675428)
lists several possible reasons for rejection. The cause on Visus is unknown.
[Spotify's Google login help](https://support.spotify.com/us/article/google-login-help/)
describes an optional Spotify password fallback. Visus never changes one.

### Original Spotify player

If the sidebar or arrow controls interfere, choose **Settings → Applications
→ Spotify → Open original**. If Spotify is already running, close it with
Stop first. This opens the same official URL and Chrome profile without
the Visus page scripts or browser debugging pipe. Use the air mouse or
phone touchpad. Home keeps that session running; Stop followed by a normal
launch restores the TV controls. **Fresh profile** is unrelated and is
not needed. Only the local API accepts `app.launch` with
`{"id":"spotify","original":true}`.

For controls outside the D-pad shortcuts, such as Spotify's Queue,
use **Menu → Next field** or **Previous field**. This clears the old
D-pad selection. Check the browser focus outline before pressing OK.

Home leaves the official Spotify web player running. Press Up, then OK on
the track to see Now Playing. Select Open Spotify to return to the same
browser, or Back for Home. Stop on Spotify closes it. Close Spotify
before resetting its profile or receiving a video from a phone.

While a widget command is pending, repeated OK does not queue more
commands. Stop can replace a pending toggle. Leaving Now Playing or
losing a skip control cancels a skip that the dashboard has not sent
yet. If another controller pauses or resumes first, the dashboard also
drops a pending toggle so it does not reverse that change. This cannot
recall a command already sent to Core.

If Home or Now Playing says **Play unconfirmed** or **Pause unconfirmed**,
the request may already have worked. Don't press Play/Pause again to check.
From the Home widget, select the track title and press OK. In Now Playing,
move right to **Open Spotify** and press OK. Check the player there. Opening
Spotify is separate from asking it to play or pause.

Opening another app or playing a local file pauses the TV's Spotify
session first. Browsing local folders alone doesn't pause it. Home,
Stop on the other player, or the end of a film brings the paused player
back to the widget. Select Play yourself to resume. Opening Spotify
directly also leaves playback paused. The queue and position stay in
the original browser, not in Visus storage.

If another controller requests Play while Spotify is hidden, Visus asks
that browser to pause again. Returning Home waits up to three seconds for
an outstanding pause confirmation before restoring the widget. If the
watch disconnects or the pause fails, Visus closes that browser instead.
This does not prevent an external controller from starting music again
after the handoff.

If Chrome has no local media session (for example, playback is on a
different device), Visus closes that window as before. If a local session
cannot confirm pause, the switch is cancelled. Stop Spotify explicitly
and retry. Losing control of a hidden player can also close it; queue
retention isn't guaranteed after a browser exit or reboot.

Home covers the display as a Wayland layer, not a second tiled window.
Spotify keeps its full viewport underneath. The offline `--spotify-return`
test checks this during startup and again after the player has settled.

The dashboard matches the parked Chrome PID to its exact MPRIS bus name.
If play/pause becomes unavailable while focused, focus moves to the track.
Changing the background browser closes Now Playing and clears any selected
playback command. If the widget disappears, focus returns to the previous
Home tile or dock entry. When there is no matching media session, OK on
the title reopens Spotify and the widget skips play/pause.

Home shows a read-only progress bar only when the player supplies a
position and a positive duration. It adds no remote stops or seek
actions. The widget and Now Playing share one timer, which stops while
paused or under the screensaver. An incoming sharing prompt keeps its
own full-screen controls; OK does not pass through to music. To hide
song details while idle, see [Screensaver music](SYSTEM.md).

Progress and controls depend on that session's capabilities. Chrome can
report both skip commands during an ad. Now Playing hides them for the
observed “Advertisement” title with no artist or album. Other ad labels
may differ. Spotify still decides what playback commands are allowed.
Artwork comes
only from Chrome's local temporary cover, never from a metadata network
URL. Chrome may provide a browser icon instead of an album cover.
The dashboard does not use a Spotify API, change ads or grant extra skips.
Test playback, ad transitions and account restrictions with a real session.

### Apps → YouTube

The tile shows its destination under the title. **FlowTube is not installed
or launched by this version.** When FlowTube is preferred but unavailable,
highlighting YouTube shows **FlowTube unavailable · OK for options**.
Press OK to review the choices. **Back** starts selected and returns to
Apps without launching anything. Press Down and OK on **Official YouTube**
to request it just this once. There is no automatic fallback. The next
visit to the tile still uses the owner's preference.

The owner can set `services.visus.appsYouTube` in the NixOS configuration:

- `"flowtube"` (default when omitted): prefer the native TV client.
- `"official"`: request official YouTube directly.
- `"ask"`: choose for each launch, starting on Back.

This setting takes effect at dashboard session start. It is not a Display
preference. Neither OK nor a pointer click saves a choice. A paired phone
can navigate the same Apps menu, but cannot change the default.
Home shortcuts, the shortcut picker, Settings → Applications → Open,
the phone's direct YouTube button and `app.launch` with ID `youtube` still
refer to official YouTube. No profile or login is shared with another client.

The positive FlowTube cases in `tests/visus-youtube.py` use a marker in a
disposable dashboard copy. They do not prove native playback. A real route
requires a separately pinned TV build with reviewed dependencies, isolated
storage and no desktop bridge or LAN sync, plus verification of remote input,
window ownership, media support and return to Home. A project page or a
stock desktop executable on PATH is not a TV client.

### Official YouTube

Official YouTube opens https://www.youtube.com/tv with a SMART-TV user agent in the YouTube profile only. Desktop Chrome otherwise redirects to the regular site. This is the TV layout of YouTube, not the YouTube TV subscription service. Choose guest or pair your account, then use Search and the on-screen keyboard with arrows and OK. Recheck the user agent when upgrading Chrome; this interface depends on YouTube continuing to support it.

For a fresh YouTube TV profile, open **More options → Watch as guest**
if offered. On the signed-out Home screen, move Up to Search and
press OK. Use YouTube's own keyboard, then highlight Search and press
OK. In the guest check, Back from results restored the query and a
second Back returned to YouTube Home. The remote Home key exits the app.

To seek in YouTube TV, pause the video. With Play highlighted, press
**Up** to focus the timeline, **Left/Right** to preview and **OK** to
resume at that position. Chrome can advertise seeking yet pause instead
of applying a ten-second jump. Visus omits those two Quick settings
entries for YouTube. Phone and receiver seek commands show a reminder
instead of changing playback or pressing OK on an unknown control.

Run `python3 -I -B tests/visus_display.py tests/visus-browser.py --youtube` with the browser test
dependencies, KWin, Hyprland, xkbcli and grim. A local page replaces
YouTube in a temporary Chrome profile. The test checks the TV user
agent, left and right picture edges, native Right/OK/Back and Home
over two launches. It does not pair an account or test online playback.

## Jellyfin regression

Run `python3 -I -B tests/visus_display.py tests/visus-jellyfin.py` as a regular user with Python
3.11+, aiohttp, unshare (user, PID, mount and network namespaces), ip, dbus-daemon,
headless Sway, wtype, grim, Mesa software OpenGL, FFmpeg with libx264,
Jellyfin Server/Web 10.11.11 and **Visus's patched Jellyfin Desktop
2.0.0** on PATH. Use the Desktop path from the built system's
`etc/systemd/user/visus-core.service`, not stock Jellyfin Desktop.

The test starts a private server and Qt inspection port on isolated
loopback, creates two libraries and signs in with a disposable account.
It seeds the saved Desktop preference, then uses Wayland keys to check
TV layout recovery, library and poster focus, details, Back and relaunch.
Add `--video` to check an embedded forced SubRip cue appearing and
clearing against generated blue video. This separate rendering check
fails if the picture is black even when the subtitle itself is visible.
Headless software rendering can exhibit that failure on its own.
This tests neither a historical client database nor the TV's decoder,
speaker output or subtitle settings. Never enable the inspection port
on the TV or point the fixture at a personal profile.

## Setup and sign-in

- Under Applications, set **Jellyfin server** to a trusted base address such as `https://media.example.org/jellyfin/` or `http://media.example.org:8096`. Press Down in the address field to open the TV keyboard. Choose the scheme and type the address with arrows and OK. Shift toggles capitals. Back discards the keyboard draft. Done returns to the editor for review. Saving is a separate action and keeps the existing local confirmation requirement. Use HTTPS whenever possible: HTTP exposes credentials and media in transit. No credentials, tokens, query strings or fragments belong in this field. Saving is offline; open Jellyfin to check connectivity and sign in. Clearing the address restores the client's server picker, **not** a logout.
- Jellyfin Desktop 2.0.0 runs with `--tv --fullscreen`. This reuses the current default profile in `$XDG_DATA_HOME/jellyfin-desktop` (normally `~/.local/share/jellyfin-desktop`). The integration follows upstream `src/main.cpp` and the version 7 `jellyfin-desktop.conf`, updating only `sections.main.userWebClient`. Recheck this schema before upgrading the client. The default hardware decoding mode is mpv `auto-copy`; existing video settings are preserved.
- Each streaming website opens in Google Chrome kiosk/app mode with a separate persistent directory in `$XDG_DATA_HOME/visus/chrome/<id>`. This isolates cookies between clients, **not** the OS user. Everyone with the TV or its paired controls may access signed-in accounts. The Chrome sandbox stays enabled. Kiosk mode hides browser controls but is not a security boundary or URL filter; provider links and login pop-ups can open other content.
- For a real logout, use the service's account menu or revoke the device at the provider. To start over locally, close the app with Home, choose its name in Applications, then **Fresh profile → Archive and reset**. This moves the previous profile into `visus-archives` beside its old directory. Jellyfin retains its server address and other profiles. Nothing is automatically purged; archives may contain active sessions and use disk space. Never export them or commit them. An administrator can restore a profile with Visus stopped by moving the current directory aside and renaming the matching archive to the original directory name. Do not start a second unmanaged instance against the same profile.

If the TV loses focus or its connection to Core while **Archive and reset**
is highlighted, the selection returns to **Cancel**. This does not undo
a request already submitted.

## Remote navigation in web players

Jellyfin Desktop uses Jellyfin Web's own TV navigation in the signed-in library. The Visus build checks the first `/web/` or `/web/index.html` load (including subpaths), sets the local layout preference to TV, and reloads at most once if needed to restore the native client integration or apply the layout. It disables Qt's compiled QML disk cache for this client only, not profile storage. `core/jellyfin-focus.js` highlights the selected card without intercepting keys. Only the bundled server picker uses the generic arrow handler; enter an address before moving down to Connect.

Netflix, Prime Video, Disney+, Spotify and Joyn use `core/navigation.js`. Arrows move the ice-blue outline to a visible, focusable control in that direction; OK activates it. Use left/right to leave a language selector. In a populated text box, left/right edit the text; use up/down to leave. YouTube retains its own TV controls.

The Visus-only Jellyfin build loads this script in a Qt WebEngine application world. For Chrome, Core uses an anonymous debugging pipe inherited by the browser, **not** a TCP listener. It runs the packaged navigation script only on the launcher site's HTTPS origin in an isolated world. The shared keyboard in `core/login.js` handles Spotify Accounts and the Netflix login form in their respective managed players. Never forward debugging commands or page content to the remote. Other provider sign-in redirects, embedded frames, non-focusable cards, custom carousels and playback controls can still need the air mouse or phone touchpad. Full-size playing videos keep their native arrow handling.

**Netflix sign-in.** On the Netflix login page, finish any cookie prompt first. Use Up/Down to select the email or mobile number field, then OK to open the keyboard. Choose characters with arrows and OK. Done or Back leaves edits in the field. Move down to the password field if shown. Press OK on Continue only when ready. Anyone watching the TV can see the keys being selected. Use the provider's own controls for challenges, codes and profile PINs. The keyboard is limited to the main `www.netflix.com` login page, including localized paths such as `/at-en/login`.

**Cookie prompts.** Use an arrow to enter a recognized banner, then move between the site's choices. Check the focus outline before pressing OK. Visus does not choose for you. If a banner is embedded, or the site handles its own navigation, try **Menu → Next field** or **Previous field**. Each moves browser focus once. Press OK separately on the intended choice. If focus is unclear, use **Menu → Toggle pointer**. During browser playback HDMI actions are under **Menu → TV controls…**.

The managed streaming players and Spotify Accounts handle recognized top-level prompts only. Embedded frames, redirects, YouTube and the separate Chrome sign-in window keep their own page controls. Jellyfin is unchanged.

Run `python3 -I -B tests/visus_display.py navigation` for the offline focus test. Recheck actual navigation on each service after browser or client upgrades.

For Jellyfin, test an existing signed-in profile as well as a fresh setup. A working Connect button is not a library test. On a test server with at least two libraries and two movies, start with a saved Desktop layout, launch from Visus, move right and left across My Media, open Movies with OK, then move to another title and open its details. Repeat after Home and relaunch with no mouse input. Check that the selected card stays outlined between phone keypresses, sign-in persists, and the page does not keep reloading.

The generic **Menu → Search keyboard** and its Type action were removed.
A site could replace the intended field while the menu was open. Use
**OK** on a recognized search box. The Chrome Browser address bar, local
server address editors and the phone's explicit text input are separate.
Phone text still goes to the currently focused window.

Run `python3 -I -B tests/visus_display.py tests/visus-keyboard.py` after
the isolation check, with aiohttp, dbus-next, dbus-daemon, Sway, Quickshell
(`qs`), wtype and Electron available. It checks that Menu leaves an offline
field untouched and Next/Previous field still work. In-page search is
covered by `tests/visus-navigation.cjs`.

## Playback limitations and checks on the TV host

Google Chrome includes Widevine; playback still depends on the provider, region, account, DRM provisioning, codec, HDCP and current Linux browser support. Expect SD or HD caps for some protected titles; neither 1080p nor UHD/HDR is guaranteed by a 4K output mode. Chrome requests `AcceleratedVideoDecodeLinuxGL`; actual GPU decoding depends on Intel drivers, codec and DRM. Some streams will fall back to software decoding. Verify CPU load, dropped frames, audio sync and resolution during playback, not just launch.

Check sign-in persistence across Home, relaunch and reboot. Test Home while playing, profiles independently, credential entry and any provider challenges. Jellyfin has native TV navigation. The browser services are normal web players, **not** TV-certified apps. Site-specific keyboard shortcuts, Tab, pointer or touchpad may be needed for login, menus, ads and playback. The launcher cannot force a site to accept directional navigation or retain expired credentials.
