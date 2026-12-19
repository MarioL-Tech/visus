# Visus roadmap

Visus should be usable from the sofa with arrows, OK, Back and Home. Keep
the TV useful without a phone, an AI connection or a subscription to Spotify
Premium. This is the backlog for the reusable Visus app, not the NUC host.

**Next milestone:** start Spotify Free, return to a quieter Home screen,
control music from the widget, let the screensaver start, then open a film
without overlapping audio. Verify this on the NUC before calling it done.

Only open work is listed. A prototype is not a finished feature. Check off
a task after recording the test, device and outcome; distinguish a simulated
player from a signed-in service. Keep credentials and personal libraries out
of test fixtures and screenshots.

## 1. Finish Spotify Free and background playback

The local prototype adds a TV sidebar and shelf navigation to the official web player,
keeps Chrome alive on Home and reads playback metadata through MPRIS.
The widget and idle flow were exercised with a local audio fixture. This
does not establish that Spotify Free stays playing in a real session.

- [ ] **Test the signed-in flow first.** Play a track on a Free account,
  press Home, browse Settings, wait through a track change and an ad, then
  reopen Spotify. Confirm uninterrupted audio, the same queue and position,
  one browser process and no repeat login.
- [ ] Check the [Spotify sidebar](../visus/core/spotify.js) on a signed-in
  account. The [offline Electron fixture](../tests/visus-navigation.cjs)
  covers Browse, Search, Library and Player, Back to the sidebar, OK to
  restore focus, hidden controls, one stop per track, skipping secondary
  actions, Right/OK entry, search results, login, player controls,
  dialogs, keeping a column across shorter rows, grid focus redirection
  and asynchronous Back restoration. An isolated guest run with the
  consent banner excluded from the test verified opening an artist and
  returning to the same highlighted card. Verify Spotify's real sidebar,
  search suggestions and changing playlists with the TV remote.
- [ ] Make home mixes, saved albums, playlists and search results readable
  at TV distance. Verify [Now Playing](../visus/dashboard/NowPlaying.qml)
  with real Spotify Free playback, including ad transitions, unavailable
  controls and fallback artwork. Keep sign-in, ads, consent
  and playback in the official player. Do not rely on Premium-only APIs.
- [ ] Complete a real Spotify Free sign-in with the remote. The public
  Accounts page was checked for email focus, keyboard and Continue focus.
  Continue with Google was checked up to keyboard and Next focus on the
  public identifier page. Mario reports “This browser or app may not be
  secure” during Google sign-in. The cause is unknown. A comparison with
  **Open original** is still pending. Stop at any security warning and
  preserve the existing profile and Google's checks.
  Offline tests cover email symbols, editing,
  passwords, code fields and leaving the keyboard off on Google consent.
  Check multi-step challenges, redirects, dialogs, offline recovery and logout.
  Settings → Applications → Spotify → Open original bypasses both Visus
  scripts for one browser session. An isolated Chrome fixture verified
  launch from Settings, profile reuse and background audio after Home.
  Stop and launch normally to restore the TV controls.
- [ ] Validate [the widget](../visus/dashboard/SpotifyWidget.qml) with
  the G20S and phone: reopen, pause/resume and close. Check unavailable
  controls, missing or long metadata, no audio session, multiple MPRIS
  players, browser exit and Core reconnect. Never control another app.

The phone distinguishes background Spotify from an idle dashboard. Quick
settings offer pause and close, and app settings explain Stop before reset.
Tested Now Playing with generated Chrome media in headless Sway at 1080p
and 4K: local cover, progress, pause/resume, previous/next when supported,
long metadata, Back, reopening and Stop. Not an authenticated Spotify test.

- [ ] Verify and document audio handoff. The prototype closes Spotify when
  another streaming client or local playback starts. Decide whether to
  pause and retain the queue instead. Never resume unexpectedly or mix
  audio with a film or incoming stream.

## 2. Simplify Home and finish the screensaver

**Visual direction — first reference:** let the landscape fill the screen.
Place a light clock and date at upper left, one optional widget at upper
right and a single row of floating shortcuts near the bottom. Keep the
mountains visible. Use the existing ice-blue focus instead of large panels.

The optional [Aurora Dock](../visus/dashboard/HomeDock.qml) is under Settings
→ Display → Home layout. Classic is still the default. Compared both layouts
in headless Sway at 1080p and 4K, including the dock with a Chrome audio
fixture, pause/resume and focus changes. Local screenshots: `previews/`.

**18 December 2026 · Local dashboard review.** The dock separates the six
pinned apps from Apps, Smart Home and Settings. Apps gives the logos more
space. Settings uses thin separators and reserves the ice-blue panel for
focus. Classic remains the default. Local screenshots are in
`previews/aurora-review/{1080p,4k}/`.

In headless Sway at 1920 × 1080 and 3840 × 2160 with simulated Core,
network and volume data, checked Classic at 90%, the dock and launcher at
100%, and Classic at 80% with motion off. Videos → Down reached Receive
photo and Up returned to Videos. Back restored Videos from the library,
the selected slot from the shortcut picker, Quick launch from the editor,
Audio from its controls and Apps on Classic. The 12-action quick menu fit
at 100%. The display values and music controls were fixtures. Audio,
notifications and physical remote timing remain unverified.

- [ ] Repeat the focus routes on the NUC. Check the last quick-menu action
  for overscan, read the Settings descriptions from the sofa and try held
  arrows with animations on and off.
- [ ] Compare both layouts from the sofa on the NUC and choose the default.
- [ ] Preserve pinned apps and order. Make Apps, local media, device
  streaming, Smart Home and Settings discoverable without duplicate rows.
  Keep volume and power in quick settings. Test every route without a mouse.
- [ ] Let the optional widget slot show Spotify, an incoming device or
  a pinned household note. Define priority, dismissal and privacy rules.
  Leave it empty when unused. Only show weather with a configured source.
- [ ] Check contrast over bright skies, overscan, long German labels and
  all text sizes. Keep focus stable when a widget appears or disappears.
- [ ] Finish [AuroraSaver.qml](../visus/dashboard/AuroraSaver.qml). Verify
  the three-minute default, Off, manual start, saved delay, screen timeout,
  reduced motion and a wake key that does not activate the item underneath.
- [ ] On the NUC, run an extended idle test with music. Check the moving
  clock, subtle sky movement, track changes, GPU load and display wake.
  Never cover video, an incoming stream, pairing or a confirmation prompt.
  Update [display settings](../visus/SYSTEM.md) with the actual behavior.

## 3. Optimize every media client

Use [the launcher](../visus/core/apps.py) and [input handler](../visus/core/navigation.js).
Prefer a service's own TV controls. Scope web adaptations to the provider;
do not change DRM, credentials or other apps' profiles.

For **each** row, test a real signed-in launch, browsing across and between
rows, Search, OK, playback, pause/seek, subtitles where available, Back,
Home and relaunch. Record the last working client version and any remaining
pointer-only steps. A landing page or a successful build is not sufficient.

The [offline browser tests](../tests/visus-navigation.cjs) simulate Netflix,
Prime Video, Disney+ and Joyn. They cover clipped horizontal rows, disabled
items, skipping secondary actions on recognized poster grids,
restoring focus after a dialog, paused video controls, language and
PIN inputs, dynamic cards and avoiding automatic button activation. Real
Chromium arrow events traverse six rows down and up, including a nested
scroll panel, a sticky header and recovery after manual scrolling.
Electron 42 offline fixtures for all four providers also passed a three-card
row → one-card row → third column round trip, scrolling a clipped shelf,
whole-card focus, left menu entry and return, and OK → details → Back
after a delayed redraw. Back stayed with the simulated paused player.

- [ ] Repeat that sequence with the G20S on each signed-in NUC catalog.
  Check whether the provider exposes a usable left menu, whether Back
  reloads the document and whether the same poster remains highlighted.
  Verify account flows, playback controls and DRM separately on the NUC.

| Open task | Provider-specific work |
| --- | --- |
| [ ] Netflix | Check profile selection, language dropdowns, carousels, episode selection, next episode and playback menus. |
| [ ] Prime Video | Separate included titles from rentals and purchases. Test detail pages, season selectors and X-Ray. Never automate a purchase. |
| [ ] Joyn Austria | Make live channels, guide, catch-up and on-demand rows navigable. Check regional availability and return from ads. |
| [ ] Disney+ | Test profile/PIN screens, brand hubs, consent dialogs, continuous rows and audio/subtitle selection. |
| [ ] YouTube | Retest the TV layout with account pairing, guest mode, search keyboard, queue and Back after Chrome changes. |
| [ ] Jellyfin | Keep the working native TV layout. Add a repeatable signed-in regression for library → title → details → Back, including an old desktop profile. |
| [ ] Spotify Free | Complete the background, search and Now Playing checks in section 1. |
| [ ] Local video and music | Test long libraries, unsupported formats, resume, playback controls and audio handoff to/from Spotify. |

- [ ] Fix shared edge cases: clipped and off-screen cards, focus trapped in
  dialogs, dynamically loaded rows, text editing, held arrows and restoring
  focus after the on-screen keyboard. Add offline fixtures for regressions.
- [ ] Measure startup, dropped frames, audio sync and actual decoded
  resolution on the target Intel GPU. Document provider and HDCP limits;
  a 4K desktop is not evidence of 4K streaming.

## 4. Stream from personal devices to Visus

The [phone remote](../visus/remote/README.md#send-one-photo-prototype)
can send one JPEG or PNG as scaled pixels to the [photo receiver](../visus/core/photos.py).
Tested locally over loopback HTTPS with Electron, Quickshell and headless
Sway: a generated 2400 × 1350 image was displayed at 1920 × 1080 after
F12 approval. Back removed the temporary file. No video, live screen
mirroring or commercial app handoff is implemented.

- [ ] Inventory senders: Android phone, iPhone, tablet, Linux laptop and
  Windows PC. Record desired media, OS versions and which devices can be
  tested. Start with a local photo or video from a paired phone.
- [ ] Test photos over real Wi-Fi from Android and iPhone. Check portrait
  orientation, HEIC export, cancellation, phone sleep and reconnecting.
  Evaluate a local approval option for households without a TV keyboard.
- [ ] Prototype sending a single user-selected video over paired HTTPS.
  Bound size, duration, concurrent streams and temporary storage;
  validate media before opening it with a fixed player. Reject arbitrary
  paths, network fetches and commands. Clean up after failure or revocation.
- [ ] Compare browser WebRTC sharing, AirPlay receivers, Miracast and
  DLNA against actual sender support, audio, latency and Wi-Fi hardware.
  Check Wi-Fi Direct coexistence with the NUC's LAN connection. Publish
  a tested compatibility table before choosing additional receivers.
- [ ] Investigate official app handoff separately. Do not promise Chromecast
  compatibility, AirPlay video or protected screen mirroring. When blocked,
  offer to open the corresponding TV app instead.
- [ ] Require explicit receiver opt-in, local-network-only discovery,
  per-device permissions, visible active sharing and immediate TV-side
  disconnect. Test refusal, unknown senders, network loss and reconnection.
  No public listener, cloud relay or router port forwarding.

## 5. Let an external AI recommend media and create overlays

**Visual direction — second reference:** a dim background, small luminous
assistant indicator, short heading and a horizontal row of up to four
poster cards. Show a title, year, runtime, provider and one short reason
where known. Keep a single readable response line below the cards.

The [local demo](../examples/movie-night.py) uses the [overlay API](../visus/OVERLAYS.md)
and [a four-card row](../visus/dashboard/Picks.qml). In headless Wayland,
tested navigation, details, another page and dismissal. A fullscreen Chrome
fixture received the next arrow key after Back. No live AI or catalog is connected.

- [ ] Connect opaque artwork IDs to a trusted poster source, never model-supplied
  paths or URLs. Test the illustrated fallback, long text and empty results.
  Verify focus return over real players on the NUC.
- [ ] Add an optional external assistant connection with a revocable,
  overlay-only identity. Do not give the AI a full phone token. Separate
  recommendation requests, presentation, user selection and launch permission.
- [ ] Start catalog lookup with the external Jellyfin server, read-only and
  opt-in. Respect the current profile and parental limits. Ask before
  sharing history, preferences or library metadata. Mark unverified
  availability as unknown; never invent subscription access.
- [ ] Resolve a user-selected ID to a trusted app or details page. Offer
  search when deep links are unsupported. No automatic purchases, account
  changes, power commands or arbitrary QML, JavaScript or shell execution.
- [ ] Support passive notices and explicitly requested interactive panels.
  Protect pairing, power and other system prompts from replacement. Test
  timeout, stale revisions, duplicate events, cancellation, malicious
  payloads and assistant disconnection. Keep normal TV controls offline.
- [ ] Evaluate push-to-talk only after verifying microphone hardware and
  consent. Provide a visible listening state and cancel action. No
  always-on capture by default.

## 6. Hardware, integration and release checks

- [ ] Verify [phone pairing](../visus/CORE.md) over home Wi-Fi on Android
  and iPhone, including certificate trust, installed PWA storage, expiry,
  revocation and reconnection. Keep host-specific TLS and firewall rules
  in the NixOS repository.
- [ ] Run [Remote test](../visus/SYSTEM.md#using-the-settings) with the
  G20S Pro on the NUC. Basic navigation works per Mario. Verify that
  motion no longer moves focus in D-pad mode, then test OK, repeat, Back
  and Home → Menu → Toggle pointer with the air mouse and phone touchpad.
  Separately test Home/Menu in fullscreen.
- [ ] Verify [Power](../visus/CEC.md#remote-power-and-system-sleep): identify USB
  vs IR, press/release vs a short pulse, logind power-switch tag, and the
  receiver's wake capability. Test suspend, wake without immediate re-sleep,
  TV standby/wake via CEC, Wi-Fi recovery and five-second orderly shutdown.
- [ ] Confirm the ESP32-S3 board revision and HDMI breakout pinout before
  wiring. Check whether the board is passive or provides an interface.
  Test [CEC](../visus/CEC.md) independently of the USB remote. The current
  libCEC client cannot use an arbitrary USB serial protocol.
- [ ] Exercise [Home Assistant](../visus/HOMEASSISTANT.md) rooms, favorites,
  unavailable devices and reconnect against an authorized test instance.
- [ ] Run the [repository checks](../README.md#checks), browser navigation
  and phone tests, and an isolated Wayland session. Add automated scenarios
  for music → Home → saver → wake, casting interruption and AI dismissal.
- [ ] Compare the reusable app with the NUC copy before release. Establish
  a reviewed repository remote, version pin and rollback plan before
  switching the NixOS host to consume this repo. Preserve NUC-specific
  configuration. Build the target system separately; deployment requires
  explicit approval.
