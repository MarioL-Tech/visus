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

## Reported regressions

- [ ] **Spotify search keyboard — TV check pending.** In the normal
  player choose Search, press OK on the field, type, choose Done, then
  move Down and select a result. Back closes the keyboard without clearing
  the query. Verify this with the physical G20S and live Spotify results.
  - The offline Electron test reproduced the missing keyboard before the
    change. Both copies now pass opening, viewport bounds, typing through a
    simulated search URL update, Done, result activation, reopening, Back
    and focus loss. All 15 app tests passed in each repository. Search uses
    the existing in-page keyboard only on the Spotify player's search field.

- [ ] **Spotify sign-in keyboard — TV check pending.** Mario
  confirmed Chrome no longer closes on the first press after the Hyprland
  fix. OK opened the keyboard even on Continue with Google. Mario chose
  OK for activation (Enter), Right for the keyboard, Up/Down for focus
  and Back for dismissal. Done must not submit. Do not inject page scripts
  into Google or change provider checks. The player search field is separate.
  - **Chrome field keyboard sizing.** Mario reported the keyboard covered
    too much of the page on 1a7cd4f. The masked Chrome keyboard now uses
    a 1060 × 400 bottom panel instead of 1260 × 650 at 1080p. A private
    Sway screenshot with a dummy page showed the highlighted Q and an
    unobstructed upper 60% of the screen. The offline NUC build passed.
    Actual Google layout, TV readability and login remain unverified.
  - **20 December 2026 · Live functional check on the running build.**
    The maintainer ran `visusctl app.spotifySignIn "{}"` as the TV user
    with `HOME=/home/tv`, `XDG_RUNTIME_DIR=/run/user/1001` and
    `WAYLAND_DISPLAY=wayland-1`. Core reported `active: spotify` and
    Hyprland showed a `google-chrome` window with PID 2780.
    `visusctl handset.browser '{"key":"Right"}'` returned OK and
    `overlay.status` showed a focused `Chrome keyboard`. Back via
    `handset.press` removed the overlay and `app.status` still reported
    Spotify active. No page content or credentials were accessed. This
    verifies direct launch and overlay state on the Spotify homepage.
    It did not exercise the physical Settings sequence, rendered pixels,
    the Google step or the local startup change below.
  - **Local startup reproduction.** In private Sway with packaged Chrome
    150.0.7871.100, a disposable Spotify profile and an offline page,
    Settings → Sign in with Chrome exited with signal 11 at first focus.
    A simulated receiver stayed attached while short-lived virtual keyboards
    delivered the Settings keys. Chrome received Wayland keyboard focus and
    modifiers without an initial keymap. The old test attached the receiver
    only after launch. This matches [Sway issue 8169](https://github.com/swaywm/sway/issues/8169).
    The cause of the reported Hyprland exit has not been established.
  - **Initial change in 95e253f, Spotify sign-in only.** A temporary wtype keyboard
    sets and clears the Shift modifier before starting Chrome. The local
    trace showed a keymap before focus and no key or text from the helper.
    The launcher allows 150 ms for setup, watches for an early Chrome exit
    for two seconds instead of 250 ms, then releases the helper. These are
    timing bounds, not a compositor readiness signal. No retry, profile
    changes, debugging or change to Chrome's sandbox or Google checks.
  - **21 December 2026 · Local validation.** Both repositories passed
    all 47 tests in `test_visus_apps`, `test_visus_core` and
    `test_visus_overlays`, including simulated late startup exit and helper
    cleanup on spawn failure. Both passed `tests/visus-browser.py` with
    the simulated seat attached across launch, Home and Settings reopen.
    The fixture uses simulated F12 approval and waits for the compositor
    bindings and dummy insertion instead of assuming a fixed delay. It
    verified that Chrome remained active, Down moved focus, consumer OK
    painted the selected key, Back dismissed it and Home closed Chrome
    with the dummy profile marker intact. The offline NUC build passed.
    Packaged `apps.py` matched both copies and the Core unit selected
    the same Chrome store path as the test. No real account actions.
  - **21 December · TV on 95e253f.** The maintainer verified the running
    Core source and its 00:10:00 start. The earlier PID 2780 had stayed
    open for minutes before signal 5 during the switch at 00:09:59.
    For the new first-button report, the 00:14:55 check found no active
    app, no Chrome process and no new systemd dump. Focus loss alone
    cannot explain an absent process. The button, exit status and cause
    remain unknown. An absent dump does not rule out a crash.
  - **Reproduced locally on 95e253f.** In the offline Settings fixture,
    delaying Chrome exec by 2.5 seconds let the helper disappear before
    Chrome received its first keymap. The dummy window received Wayland
    focus and modifiers and died with signal 11 **before input**. Ordinary
    launches survived delayed OK and each direction. Back and Home with
    no focused panel requested an exit. The local timing failure may differ
    from Mario's report. This startup test used private Sway. The later
    input regression test below runs the packaged Hyprland inside KWin.
  - **Local correction.** After the two-second startup check, Core tells
    the fullscreen dashboard to yield the screen. It keeps the temporary
    keyboard until the focused window has Chrome's PID and a window
    address, waiting at most five more seconds. Unconfirmed focus still
    releases the helper. No retry of Chrome or input replay. The local
    Core journal uses `spotify-signin` to correlate PID, elapsed milliseconds,
    focus, helper release, first control reaching Core, Back/Home requests,
    Core stop requests and numeric exit status or signal. It omits input
    values, window metadata, browser output, URLs and credentials. A
    signal can also follow a requested stop. Exit detection outside startup
    and stop uses the existing half-second poll.
  - **Local validation, 21 December.** Both copies passed 50 tests across
    `test_visus_apps`, `test_visus_core` and `test_visus_overlays`. Cases
    covered transient compositor failure, delayed or unavailable focus,
    a process exiting during handoff, a live process losing focus and
    distinguishing requested stops from unrequested exits and signals.
    The NUC build passed with the configured Nix caches and again offline.
    Packaged `apps.py`, `server.py` and `handset.py` matched both copies.
    The service selected the same Chrome 150.0.7871.100 as the fixture.
    No TV access, account actions or activation.
  - **First-button fixture.** Both copies passed all seven Settings launches
    in `tests/visus-browser.py --first-input` with private Sway, Quickshell,
    packaged Chrome, a disposable offline form and one continuously attached
    virtual keyboard using `xkbcli`. After two pre-launch fixture timeouts,
    the test waits for the app list and navigates from the same receiver.
    F12 simulates local approval. Each first control reached Core at least
    5.2 seconds after helper release. In the delayed OK case the helper
    released at 4.567 s (NixOS) and 3.891 s (standalone). OK and Right
    painted the keyboard, Back dismissed it and Chrome regained focus.
    Up, Down and Left kept Chrome open, and Down focused the second field.
    First Back and Home each requested a stop and Chrome exited with code 0.
    No implicit submit or change to the dummy profile marker.
  - **21 December · TV on 71b93f1.** The maintainer verified the running
    `apps.py` hash. PID 1359 matched focus and released the helper at
    2,021 ms, saw its first control at 9,714 ms, logged `back-request`
    and `stop-requested` at 9,971 ms and exited with code 0 at 10,012 ms.
    Core requested this clean exit. The trace identifies neither the
    first button nor the source of the Back action. It does not show
    that Mario pressed Back or that the G20S sent duplicate events.
  - **Input routes.** Hyprland maps XF86Select to OK. XF86Back, mouse
    button 275 and, in D-pad mode, button 273 go through the wake guard
    and `handset.press`. Browser Escape uses `handset.browser`. Local
    `input.key` can also deliver Back, including via CEC. Back or Escape
    on a page requests Home. A focused Visus keyboard or menu gets the
    dismissal first. Prior G20S measurements confirmed KEY_SELECT 353
    for OK. They did not measure Back.
  - **Reproduced on the packaged compositor.** With the old Lua and
    disposable Chrome on a private Hyprland 0.55.4 session inside virtual
    KWin 6.6.6, a single simulated Down requested Tab. wtype 0.4 assigned
    it virtual keycode 1, which Hyprland resolved as Escape on the German
    layout. Core received Down at 3,595 ms and Escape 206 ms later,
    requested a stop at 3,801 ms and observed exit 0 at 3,832 ms. No
    physical Back or second tap was needed. This reproduces the failure
    pattern without identifying the TV's first control. Sway's symbol
    bindings had missed this collision.
  - **Local fix.** The Visus seat now uses `resolve_binds_by_sym` so
    each keyboard's own map determines shortcuts, including the temporary
    keyboards used for Tab and text. This setting applies across the TV
    session. The shared navigation shortcuts explicitly release Shift,
    Alt and Ctrl before disconnecting. Without release, the next Back,
    Escape or Home could be missed after reverse Tab, history or Next tab.
    Exit bindings remain in place. No input suppression timer, new key
    logging, profile change, provider instrumentation or change to approval.
  - **Validation.** Both copies passed the new `--hyprland-signin` case
    in `tests/visus-browser.py` with production Lua, Core, Quickshell, wtype and
    Chrome 150.0.7871.100 on a local dummy form. The fixture uses a
    virtual receiver and a private bus, stubs session startup hooks and
    launches the sign-in action directly. Down and Up moved field focus.
    Both Back and Escape dismissed the keyboard and menu without a
    duplicate exit. Done inserted a dummy q without submitting. Escape
    after history, Back after Next tab and Home over the keyboard each
    exited with code 0. The profile marker survived. Both copies passed
    all seven Sway Settings cases with `--first-input` and all 50 app,
    Core and overlay tests. In a separate local Hyprland Settings run
    with simulated F12 approval, the first Down reached Core 8,075 ms
    after helper release. Focus movement, dismissal and dummy insertion
    passed before a deliberate Escape. The offline NUC build passed.
    Packaged Lua and handset code matched the sources and the Core unit
    selected the same Hyprland, Chrome and wtype builds used in the test.
  - **TV check on f4f52ac.** After reboot the running compositor reported
    resolve_binds_by_sym enabled. Mario confirmed Chrome stayed open.
  - **Current Spotify Chrome controls.** OK activates the focused control
    and can submit a form. Right opens the masked keyboard. While the
    keyboard or menu has focus, OK stays inside that panel. Done inserts
    text without submitting. The 50 app, Core and overlay tests and offline
    NUC build passed. Packaged Core and Settings files matched the sources.
    Nested Hyprland in both repositories and the NixOS Sway browser
    test passed with disposable Chrome profiles. OK on a dummy Next button
    opened the next page. Right opened the keyboard, Back dismissed it
    and Done inserted dummy text without submitting. No real sign-in.
  - **20 December 2026 · Google step, local keyboard fix.** Mario
    confirmed Spotify's own keyboard appears. Its page adapter stops
    at the Google boundary. For Google, stop Spotify and use **Settings →
    Applications → Spotify → Sign in with Chrome**. This dedicated session
    uses the existing profile and the masked TV overlay. No page scripts,
    debugging, cookies copied, identity changes or security exceptions.
    The managed player still has no Google keyboard.
  - **Previous controls (superseded).** In this session G20S OK in D-pad mode or Right opened
    the keyboard. OK selects a key, Back discards and Done inserts without
    Enter. Overlay OK is a private event tied to the current panel ID.
    For Continue with Google or Next, check focus and explicitly choose
    **Menu → Send Enter**. Visus checks the Chrome process and window when
    opening the menu and again before sending Enter. It cannot verify
    origin, field or tab within that window. Physical Enter stays native.
  - **Offline evidence.** Before the change simulated XF86Select submitted
    the empty second form in `tests/visus-browser.py`. With Chrome 150,
    private Sway, the wake helper and Quickshell, the two-step dummy
    fixture now passes in both copies. Verified explicit button activation,
    a rendered selected key, discard, reopening, stale OK rejection and
    dummy insertion without submission. No provider page or account used.
    Both copies passed 45 Python tests in the apps, Core and overlays
    suites, including denied phone input and a changed window. Offline
    NUC build passed. Packaged Core and dashboard changes matched source.
  - **Pending TV check after authorized activation.** Verify the Spotify
    address, focus Continue with Google and press OK.
    At `https://accounts.google.com` focus the empty field and check
    Right → Back → Right without entering credentials. Stop on any warning.
    Physical G20S, Hyprland focus, real Google acceptance and account
    challenges remain unverified. See [the TV instructions](../visus/APPS.md#spotify-with-google).
  - **20 December 2026 · Display check, unresolved.** Traced Menu →
    Search keyboard through `wake-key.sh`, Core's `Handset.keyboard()`,
    `Overlays.qml` and `SearchKeyboard.qml`. Both copies passed
    `tests/visus-keyboard.py` with private 1920×1080 Sway, Quickshell,
    Core and a fullscreen offline Electron fixture. The test now invokes
    the Menu and OK helper and samples the highlighted Q key with grim
    on each opening. Back, insertion and reopening passed. In a separate
    temporary copy, deliberately hiding the board failed the pixel check
    despite Core reporting it open. The offline NUC build passed.
    This search overlay is separate from the reported Spotify login keyboard.
  - **20 December 2026 · Spotify login keyboard display.** The normal
    Spotify player loads `core/login.js` on Spotify Accounts. On a dummy
    login page with a transformed body 220% of the viewport height, OK
    created the keyboard below the screen. The previous existence check
    passed. The new bounds and hit test failed before the fix. Spotify
    now mounts the keyboard outside the body so it stays anchored to the
    viewport. No change to Netflix, Google, standalone Chrome or input
    handling.
  - **Local evidence.** Both copies passed `tests/visus-navigation.cjs`
    under Electron 42.5.1 and Xvfb, including two opens, visible bounds,
    hit testing, selected-key pixels and Escape. Both provider scope tests
    passed in each copy. In a separate private 1920×1080 Sway probe using
    the managed script, Core, the wake helper and offline Spotify pages,
    simulated OK → Back → OK yielded 0 / 0 / 0 selected-key pixels before
    and 8,714 / 0 / 8,714 after the fix on that layout. The offline NUC
    build passed and the packaged script matched both copies.
  - **TV report still open.** A disposable Electron check of Spotify's
    empty public Accounts page showed no body transform and already
    displayed the keyboard before this fix. The field click also worked
    afterward. No credentials entered or submitted. The fixture establishes
    a display bug, not its occurrence on Mario's TV. After authorized
    activation, check normal Spotify → Log in → empty email field with
    G20S OK, Back and OK again. Verify a visible selected key each time
    it opens. Mario subsequently confirmed the Spotify keyboard appears.

- [x] **20 December 2026 · Physical G20S OK wake confirmed on Visus.**
  Mario saw the screensaver disappear when he tapped OK during the
  live diagnostic. The same tap produced a KEY_SELECT press and release
  (EV_KEY 353, about 146 ms). This confirms one successful physical wake
  on the running wake-key build. The local status getter was not deployed.
  The broader [wake checks](#2-simplify-home-and-finish-the-screensaver)
  remain open.

  **20 December 2026 · Local reproduction and fix.** Mario confirmed
  the clock still advances. On the pushed dashboard in private Sway, a
  stationary virtual pointer triggered a Qt visibility binding loop in
  AuroraSaver. Back left the clock visible. OK reached the Jellyfin launch
  stub underneath. This matches the report, though the NUC cause is
  unconfirmed. Stop sending input if the old clock stays up.

  Pointer tracking now lives on the permanent canvas. The saver never
  dismisses itself synchronously while becoming visible. Home, Back, OK
  and Menu compositor shortcuts ask the dashboard to consume wake locally
  before normal input dispatch. The guard extends until 450 ms of quiet
  and shields the underlying surface from clicks. No new approval path.

  The old code also let repeated Return activate a tile after 300 ms.
  The revised dashboard passed 12 consecutive stationary-pointer wake
  cycles. `tests/visus-saver.py` passed in both repositories with synthetic
  Home, Back, arrows, held and repeated OK, direct local IPC, stationary
  pointer, motion, clicks and a fresh activation after wake. The packaged
  dashboard and wake helper passed the same test. The music widget test
  passed manually and after a real one-minute idle delay with two quick
  Return events. Initial runs timed out at the widget's pre-saver focus
  check. Both passed on rerun. The local NUC build and Hyprland config
  check passed. These tests ran locally before the live follow-up.

  **20 December 2026 · Live read-only follow-up, 21:46–21:47 CET.**
  The NUC is now running the wake-key build. Hyprland's config and the
  running dashboard's shell.qml and AuroraSaver.qml matched the reviewed
  local files by SHA-256. Core was active. HDMI-A-1 was on and Quickshell
  had the focused fullscreen window. Core reported a null overlay twice.
  The clock is an item inside that window. Quickshell IPC discovery
  responded and exposed only `screensaver.wake()`, which changes state
  and was not called. Those queries alone could not show the clock state.

  HAOBO 4842:0001 on USB 1-2 was authorized and active with runtime power
  control set to on. On this boot `/dev/visus-g20s-select` resolved to
  event0, keyboard interface 02, advertising KEY_SELECT (353), Enter,
  Home, Homepage and Back. Event1 was pointer interface 03 with left and
  right buttons. Hyprland listed the devices and the XF86Select binding.
  The local udev rules tag the device, create a symlink and enable USB
  wake. Only PID 1, logind and Hyprland were observed holding event0/1
  open. An open descriptor does not establish an exclusive grab. No grab
  was attempted and exclusive ownership has not been ruled out.

  **Corrected live evidence.** The first 25-second sudo evtest saw no
  key event. A subsequent unprivileged evtest as Mario (input group)
  captured a complete G20S KEY_SELECT press and release, EV_KEY 353,
  lasting about 146 ms. This confirms delivery through the receiver and
  kernel to that reader for the tap. The earlier empty window is
  inconclusive. Mario confirmed the visible result above. The capture
  cannot distinguish idle resume from helper or native key handling.

  **Local dispatch checks.** The NUC build's German XKB map resolves
  evdev 353 to XKB 361 / XF86Select. With stubbed Hyprland functions,
  the Lua config registered that symbol for `visus-wake-key ok`.
  In private headless Sway the previously packaged helper and dashboard
  dismissed a visible clock, suppressed the repeat and forwarded only
  a fresh action to a stub. This exercised IPC directly, without sending
  keys or running a real Hyprland input event.

  **Local diagnostic addition, pending activation.** The dashboard now
  exposes a [read-only saver status](../visus/SYSTEM.md#screensaver-wake)
  over local Quickshell IPC. `tests/visus-wake-ipc.py` passed in both
  repositories. The host copy also passed with a real one-minute idle
  delay. The offline NUC build and packaged manual test passed. Status
  reads did not wake the saver. The test checked rendered pixels, guard
  expiry, exit and consumed-request counts, and stub forwarding.
  No live keys, SSH, wake, restart or deployment were used in this step.
  No further wake diagnostics are needed for the confirmed tap. If the
  symptom recurs, avoid blind OK presses. The local getter could help
  distinguish dispatch from rendering after separately approved activation.

- [ ] Mario can launch Chrome for Spotify sign-in with the physical G20S
  confirmation, but cannot navigate in or exit the opened Chrome window.
  Make the sign-in session usable with remote D-pad/OK/Back and Home plus
  the on-screen keyboard, while preserving Google's security checks and keeping the
  persistent Spotify profile intact. Verify locally with fixtures; real
  Google sign-in and receiver behavior remain TV tests.
- [x] Provide a general-purpose browser in Apps with remote address and
  search entry, Back/Home and pointer fallback. Keep its profile separate
  from streaming apps and preserve Chrome sandbox and login protections.

**20 December 2026 · General browser review.** Apps → Chrome Browser
already launched a separate profile. Updated the start page and browser
menu so Menu → OK opens address/search and Menu → Down → OK toggles
the pointer. Scrolling follows those entries. The visible address
keyboard has direct slash and colon keys and shortcuts for `https://`
(empty draft), `www.`, `.com` and `.at`. Done fills Chrome for review.
OK navigates separately. The sign-in menu order and masked keys remain
unchanged.

- **Local evidence.** Both copies passed 16 focused Python tests and
  `tests/visus-browser.py` in private Sway with Chrome 150 and disposable
  profiles. Simulated input launched the browser from Apps, switched
  tabs, scrolled both ways and confirmed a click was blocked in D-pad
  mode and reached a dummy control in pointer mode. Checked exact URL
  shortcuts, repeated scheme and search spacing against a test helper.
  Real Chrome opened `about:blank` after separate OK and exited on Home.
  No external searches or real credentials. Reviewed the address keyboard
  at 115% text size. The offline NUC build passed and the four packaged
  runtime files matched the reviewed sources.
- [ ] **TV verification pending.** With G20S connected, launch from Apps,
  exit and reopen. Check address review, Back, Home, scrolling and air
  mouse under Hyprland. The Sway adapter simulates Hyprland bindings.
  Separate local startup probes reproduced the signal 11 issue described
  below with a preattached virtual keyboard, including a German keymap
  with and without a virtual pointer. The cause and relevance to physical
  hardware remain unknown. The passing suite attaches the persistent
  virtual keyboard after Chrome starts.

**20 December 2026 · Chrome controls, pending TV verification.** Mario
confirmed that the G20S hold opens Spotify sign-in and later reported
that navigation and exit failed. Full Chrome uses native focus order
(Down/Up), OK, Left for history and Right for a masked local keyboard.
Back cancels the Visus keyboard or menu first. Back on the page or Home
returns to Visus. Menu also offers scrolling, next tab and the pointer.
Spotify keeps its existing profile and physical approval. No debugging
or page scripts are added. **Apps → Chrome Browser** has a separate
persistent profile and local start page. Menu → Address or search is
exclusive to this launcher. Done fills the address bar. OK is separate.
The paired phone cannot operate either full Chrome session.

- **20 December 2026 · Exit and navigation follow-up.** Before the
  change, simulated XF86Back on the initial page left sign-in running
  because it only requested browser history. The old Home test called
  Core directly. Simulating a failed compositor command also reproduced
  loss of D-pad focus movement. The dashboard had cached the requested
  state before it knew the outcome. Neither finding identifies the actual
  cause on the NUC. No physical Home failure was reproduced locally.
  - Full Chrome now exits through Core on Back from a page. Left keeps
    history navigation. Home still closes the session even with a Visus
    keyboard visible. The Chrome profile is preserved. The dashboard
    checks for a successful exit and an explicit `ok` from Hyprland
    before caching key state. It retries failures with bounded delays.
    A private socket test showed that this hyprctl can exit zero on an
    error reply. Menu provides native field controls and an exit option.
  - **Local validation.** Both copies passed 16 focused Python tests and
    `tests/visus-browser.py` with Chrome 150, private Sway, simulated
    consumer keys and the real wake script. Dummy pages covered failed
    enable and disable recovery, focus, OK, masked entry, Left history,
    Back exit, reopening Spotify through Settings with simulated F12,
    Home and a preserved dummy profile marker. Prime Video used Home
    with the keyboard open. The separate Apps launcher used Menu,
    address review, explicit OK and XF86HomePage. No real account access.
    The host wake IPC test and offline NUC build passed. Packaged QML,
    Core files, wake helper path and Lua config matched the sources.
    Hyprland config parsing and stubbed Lua dispatch passed. The nested
    Hyprland backend could not start locally, so actual Hyprland key
    delivery and the physical receiver remain unverified for this fix.
  - **Remaining TV checks after authorized activation.** Start Spotify
    sign-in from Settings with the G20S. Without entering credentials,
    check focus in both directions, Right, Back to discard, then Back
    from the first page. Reopen, try Home with the keyboard open, and
    repeat with Apps → Chrome Browser. If stuck, try Menu → Close sign-in
    or Close browser. Record only whether the menu opens and which
    actions respond. Do not collect URLs, page content or typed values.
- **Earlier local checks.** In both copies, `tests/visus-browser.py` ran Chrome
  150 in private Sway with temporary profiles and simulated keys. A
  dummy form replaced Spotify before launch. Verified focus in both
  directions, discard, masked insertion, separate OK, history Back,
  Home, Apps grid launch, address review and navigation to `about:blank`.
  No real sign-in, external search or account access. Reviewed previews
  of Apps, the start page, Menu and keyboard. All 76 Python tests passed
  per repository, including denied phone operations, profile separation
  and refusal to type after a process or window change. The offline NUC
  build and Hyprland config parsing passed. Packaged Core, dashboard,
  keyboard helper and Lua bindings matched the reviewed sources.
  The host copy also passed private Sway tests for protected prompts,
  Wi-Fi, Home Assistant, search entry and embedded consent controls.
- **Limits.** The fixture translates Hyprland commands to Sway. Chrome
  exited with signal 11 during general-browser startup in trials with a
  long-lived synthetic wtype keyboard already attached. The passing test
  attaches one after each launch. The cause and relevance to the G20S
  are unknown. Verify both launches with the receiver connected, repeated
  Home/reopen, real focus, scrolling, address/search, Back and air mouse.
  Check the origin and field yourself before using the keyboard. Window
  checks cannot detect a changed field or tab within the same window.
  Google authentication remains unresolved. Stop at any provider warning.

- [ ] Mario cannot accept cookie dialogs with the remote in the streaming
  apps, except Jellyfin, preventing app use. Reproduce
  with isolated fixtures and public pages. Make consent choices focusable
  and operable with D-pad and OK, preserving genuine user choice: never
  auto-accept, dismiss, alter consent or bypass provider controls. Test
  both acceptance and rejection without real account credentials, and
  confirm on Visus with Mario.
  - **19 December 2026 · Local implementation.** Recognized top-level
    banners take priority over catalog keys on managed player pages and
    Spotify Accounts. Arrows focus visible choices. OK from outside moves
    focus into the prompt. A separate OK activates the focused choice.
    Menu → Next field / Previous field moves native browser focus once,
    including on YouTube. Toggle pointer is available in the browser menu.
    HDMI actions are grouped under TV controls. Jellyfin is unchanged.
  - **Local evidence.** The offline Electron suite exercised Reject,
    Accept and Preferences on dummy Netflix, Prime Video, Disney+, Joyn,
    Spotify player and Spotify Accounts origins. These are sample banners.
    In private Sway the dashboard and Core moved focus both ways inside
    a sandboxed dummy frame and a separate OK activated Reject. 62 Python
    tests passed. The local NUC build included the new consent script.
  - **Public guest checks.** With disposable Electron profiles, D-pad keys
    reached both Accept and Reject on the Netflix and Spotify OneTrust
    banners. No public choice was activated. Prime Video, Joyn and YouTube
    yielded no matching visible banner during the check. Disney+ navigation
    aborted. Embedded frames and other origins retain native controls.
  - **20 December 2026 · Late consent during login.** A dummy Spotify
    Accounts banner appeared behind the open keyboard and stayed covered
    before the fix. The managed Spotify and Netflix keyboard now yields
    to recognized visible consent controls. Offline Electron tests covered
    the delayed banner, a hidden banner revealed by CSS, keyboard reopening,
    initial focus without activation and explicit Reject and Accept on
    dummy buttons. Both copies passed (standalone rerun on a separate
    virtual display after a concurrent Electron run stalled). All 77 Python
    checks passed in each repo and the final local NUC build passed.
    No live choices were made. Embedded and external prompts still use
    provider controls. This does not establish the cause of the original
    Spotify keyboard report or Google's rejection.
  - **20 December 2026 · Preferences and remote focus.** Reproduced a
    focus trap in a dummy page. OK stayed on the original banner's
    Preferences button after a separate cookie dialog appeared. The
    previous test stopped before opening the panel. Recognized modal
    prompts now take priority. Up/Down reveals clipped choices within
    a scrollable panel and checks visibility again before focusing.
    Recognized hosts with an open shadow root can show the focus ring
    on the actual control. YouTube retains native input. Jellyfin and
    the origin restrictions are unchanged.
  - **Offline evidence in both copies.** Electron 42.5.1 under Xvfb
    passed `tests/visus-navigation.cjs`. In-memory Netflix, Prime Video,
    Disney+, Joyn, Spotify player and Spotify Accounts fixtures covered
    explicit Reject, Accept and Preferences, a panel with all controls
    initially below view, scrolling both ways, checkbox and Save. Entry,
    repeated OK and untrusted Enter left the checkbox untouched. An
    open shadow fixture covered focus and all three choices. Private
    Sway with Core and Quickshell passed `tests/visus-keyboard.py` with
    Menu forward/back and separate OK on each dummy choice in a sandboxed
    iframe. Python tests `test_web_menu_native_focus_never_submits` and
    `test_navigation_only_attaches_to_the_provider_tab` passed. Offline
    Visus NUC build passed. Packaged `core/consent.js` matched source.
  - **Public guest checks.** In disposable Electron sessions arrows
    reached Preferences, Reject and Accept on Netflix and Spotify. No
    live OK, click, account or consent change. The final check saw no
    matching visible banner on Prime Video, Joyn or YouTube TV. Disney+
    returned `ERR_ABORTED`. Real provider preference panels, closed
    shadow roots, embedded prompts and G20S key delivery remain unverified.
    The local reproduction does not establish a common TV cause.
  - **Pending on Visus.** Test each app when its prompt occurs naturally.
    Check focus on both choices without resetting cookies, then use OK
    only for the desired choice. For inaccessible controls try the native
    menu steps above. Record the app, prompt and last accessible control.
    No authenticated playback, Google sign-in or G20S hardware test yet.

**Current priority — app sign-in:** After finishing the current task, focus
on making sign-in usable with the TV remote across streaming apps. Start
with Spotify/Google's reported failure and the broken on-screen keyboard,
then audit other providers' sign-in flows. Preserve authentication security,
credentials and existing profiles; never bypass provider checks. Record
what can be tested locally and what needs Mario's real-device validation.

- [ ] Mario reports the on-screen keyboard does not open at all on the
  Spotify login screen. Reproduce the opening failure.
  Reproduce safely with dummy inputs, fix and test the remote flow without
  logging credentials. Verify on Visus with Mario.
  - **19 December 2026 · Local search keyboard fix.** Menu → Search
    keyboard showed `qü` while the browser received only `q`. Under the C
    locale, wtype silently truncated text at the first umlaut. Core now
    uses UTF-8 for text entry. In both repos, `tests/visus-keyboard.py`
    drove Quickshell and Core in private Sway with simulated remote keys.
    Back cancelled, Type inserted `qüq` without Enter and reopening appended
    `ß` in an offline Electron field. All 61 Python tests and the local
    NUC build passed. Check this in a non-sensitive TV search field.
  - **19 December 2026 · Spotify login opening.** Mario identified the
    Spotify login flow. The exact page is still unknown. On an offline
    Spotify Accounts form, OK failed after focus fell back to the page
    body. OK now focuses the first visible login field and opens the
    keyboard in this case. Pointer clicks and text inputs marked for email
    are supported too. The UTF-8 fix above is separate.
    `tests/visus-navigation.cjs` passed in both repos with simulated
    Chromium keys and clicks, dummy email, password and code fields,
    dialog checks and native Enter handling on mock Google pages.
    The local NUC build passed. No device or account test was performed.
  - **20 December 2026 · Losing focus while typing.** On a dummy Spotify
    Accounts page, blurring the input back to the page body left the
    keyboard visible. The next OK closed it and focus stayed on the body.
    The shared managed login keyboard now clears the keyboard and ring
    when the input loses focus. One fresh OK on the body reopens it at
    the first visible login field without inserting or submitting text.
    A focusout event with the same input still active keeps the keyboard.
    Both copies passed offline Electron 42.5.1 under Xvfb
    (`tests/visus-navigation.cjs`), including both focus cases, unchanged
    dummy text, Back and Google exclusion. Both passed
    `test_navigation_only_attaches_to_the_provider_tab` and
    `test_netflix_login_keyboard_scope_and_order`. The offline NUC build
    passed and its packaged `login.js` matched both copies. This reproduces
    a missed OK locally. The original TV symptom and Spotify/Google
    sign-in remain unverified. No real accounts or provider requests.
  - **Verify with Mario.** In the normal Spotify player, before Continue
    with Google, highlight the empty email field, press OK and close with
    Back. Try an air-mouse click separately. Record whether the failure is
    before or after selecting Google. No personal details needed. The
    managed keyboard is intentionally absent on Google pages. The separate
    full Chrome session uses the TV-side keyboard above. Keep the physical
    approval gate.
- [ ] Verify Netflix sign-in on the TV. A disposable public browser
  reached `www.netflix.com/at-en/login` and showed the `userLoginId` and
  `password` field names. No credentials were entered. The managed player
  now offers the in-page keyboard on these fields at the exact Netflix
  login path or its localized equivalent. Offline Chromium tests covered
  cookie priority, dummy input, password masking, Back, leaving and
  returning to login, and no submission. Verify the real layout and
  challenge handling later. Keep challenges under provider control.
- [x] **20 December 2026 · Public sign-in audit.** In disposable Electron
  sessions Prime Video `/auth-redirect` reached `www.amazon.de/ap/signin`
  with an email field. Joyn Austria `/mein-account` reached `signin.7pass.de`
  with an email field. Disney+ localized `/identity/login` to English
  and embedded a `login.disney.com` form. No visible input was detected
  there during sampling. No clicks, credentials or form submissions.
  The [Prime Video](https://www.primevideo.com/help?nodeId=GQDJBTL3CFLLKPBV),
  [Disney+](https://help.disneyplus.com/article/disneyplus-es-mx-log-in)
  and [Joyn Austria](https://community.joyn.at/bedienung-funktionen-37/anleitung-einloggen-am-tv-525)
  instructions describe QR or code options in supported TV apps. No device
  code was observed in these web sessions. Keep provider redirects, frames
  and challenges outside the managed keyboard. Preserve native YouTube
  and Jellyfin flows.
- [ ] **20 December 2026 · Verify Prime Video, Disney+ and Joyn on TV.**
  Settings → Applications → service → Sign in with Chrome opens the
  official homepage in that service's existing profile. Choose Sign in,
  check the address and field, use Up/Down, OK, Right for masked entry,
  Menu for pointer, then Home and reopen. Stop at unexpected prompts.
  No scripts, debugging, cookie transfers or custom URLs in these sessions.
  - Both copies passed 77 Python tests, including all three launch commands,
    profile paths, blocked phone calls and invalid requests. In private
    Sway, Chrome used offline Spotify and Prime Video dummy forms for focus,
    masked entry and exit. The Settings fixture checked cancellation,
    repeated OK and simulated physical approval. After timing failures the
    fixture keeps a keyboard attached and waits for repeated OK before
    replying. Both copies passed on rerun. The local NUC build passed.
  - Actual G20S use in these new flows, provider challenges, sign-in,
    session persistence and playback remain unverified. Spotify/Google
    remains unresolved.
- [ ] Audit every Visus setting and setup flow requiring a physical keyboard.
  Make each usable with the TV remote directly or an on-screen keyboard,
  including text entry and local confirmation for pairing, networking and
  other settings. Test with remote-equivalent input and dummy credentials.
  Preserve local-only authorization, password privacy, TLS and sensitive
  confirmations; network-generated events must not approve themselves.
  Document any external application or challenge that cannot be adapted.
  - **20 December 2026 · Settings review.** Dashboard text entry includes
    Jellyfin's server, the Wi-Fi password and Home Assistant's URL and
    token. Keep masked secrets out of the web search keyboard. Local
    confirmations remain for phone pairing/revocation, sharing, Chrome,
    server and account changes and power prompts. Bluetooth's DisplayYesNo
    agent can display a code for entry on the accessory. External sign-in
    challenges and accessory input still belong to their respective devices.
  - **Jellyfin server.** Down opens the TV address keyboard. Back discards
    the draft and Done returns it to the editor for review. In both repos,
    private Sway/Quickshell tests entered dummy URLs, rejected an overlay
    during editing and checked discard and explicit save. With phone
    control enabled, repeated OK could not save. With it disabled, a
    separate OK was required. Only a command stub received the dummy URL.
    Search keyboard regression tests and the local NUC build passed.
    Real-device layout, server connection and physical approval are pending.
  - **Home Assistant.** OK on either setup field opens an address keyboard
    or a separate masked token editor. `tests/visus-settings.py` passed
    in private Sway in both copies. Back cleared the dummy token, Shift
    worked and Done returned to review. Repeated OK never authorized
    a protected save. Simulated F12 sent the dummy data over stdin to a
    stub, with no credentials in arguments. No Home Assistant connection,
    token creation or real configuration change was attempted.
  - **Wi-Fi.** Down in a new protected network's password field opens
    the masked keyboard. `tests/visus-wifi.py` passed in both repositories
    using a fake adapter and a stub in place of nmcli. Back cleared the
    dummy password. Spaces and punctuation worked. Done did not join.
    Only separate confirmation sent the dummy password over stdin.
    No network was contacted or changed. Test hardware later with a
    disposable network when connectivity loss is safe.
  - **Validation.** All 69 Python tests passed in both repositories.
    The offline NUC worktree build passed. Its five changed dashboard
    components and the login script matched the source files byte for byte.
    Local previews at the largest text setting exposed a clipped URL key.
    The label now fits and pressing the scheme key twice keeps one prefix.
    Password and token keyboards show a character count. Individual key
    selections remain visible, so enter sensitive data privately. Local
    hardware approval remains a separate unresolved requirement.
  - **20 December 2026 · Phone pairing approval implemented locally.**
    Settings → Phone remote → Pair phone still opens a connection-only
    HTTPS QR. Stop at any certificate warning. After checking HTTPS, tap
    OK again, release and wait for the TV prompt. Hold physical G20S OK
    for 2–6 seconds and release within 15 seconds. Scan the new QR within
    90 seconds. F12 remains available. Revocation and other protected
    settings are separate work.
    - The [pairing helper](../visus/SYSTEM.md#physical-phone-pairing-confirmation)
      uses a separate local socket and reply. It checks a new physical
      KEY_SELECT sequence from the receiver. An advisory lock prevents
      simultaneous Chrome and pairing checks from sharing one hold.
      Network callers cannot issue a pairing QR or provide approval.
    - In both copies, 15 focused receiver and Core tests passed, including
      simulated evdev, competing locks on a temporary file, loopback TLS,
      rejected network F12 and forged approval requests (401 unpaired,
      403 paired). The offline Electron phone suite also passed.
      In private Sway, `tests/visus-phone-approval.py` used simulated keys
      and a fixture socket. Repeated OK and a Chrome reply issued no code.
      Moving selection, Back and Home cancelled the check. A simulated
      pairing reply and local F12 each reached the command stub.
    - The offline NUC build passed. Packaged QML and receiver code matched
      the sources. Both socket units use mode 0660 and the TV approval
      group. The services have distinct entry points and read-only access
      to the selected device. No TV access or real pairing was attempted.

## 1. Finish Spotify Free and background playback

Visus adds a TV sidebar and shelf navigation to the official web player,
keeps Chrome alive on Home and reads playback metadata through MPRIS.
Test with the TV web player selected as Spotify's playback device.

- [x] Tested the Home widget without a local media session on the signed-in
  NUC. Home parked Spotify, Up selected the widget, Right skipped disabled
  play/pause, and OK on the title reopened the same Chrome process and page.
  Spotify Connect playback elsewhere does not verify TV audio.
- [x] Tested local playback on the signed-in NUC. Playback time advanced
  after Home, held steady during widget Pause, and advanced again after
  Resume. Now Playing displayed artwork and progress. Chrome's audio
  stream was running in Settings.
- [x] Observed a natural track change on Home. The widget updated and
  Now Playing showed the new artwork. Open Spotify restored the same
  Chrome process and page with playback advancing on the new track.
- [x] Verified on the NUC that Home and parked Chrome both stayed at
  1920×1080 instead of shrinking Chrome to 960×1080. The widget and
  dock each returned to the same signed-in process without a split.
  Spotify accepted D-pad navigation after returning.
- [x] Repeated with local playback on the NUC. Both the dock and
  widget → Now Playing → Open Spotify returned to the same full-size
  Chrome process. Home and Chrome each measured 1920×1080 while
  parked. Playback position advanced and PipeWire reported a running
  Chrome stream in Now Playing and after returning.
- [x] Observed automatic progression in Now Playing on the NUC. At a
  song boundary Chrome briefly reported Stopped with previous, next and
  pause unavailable. On the next one-second sample the new song was
  playing with controls restored. Artwork changed and focus moved to
  Open Spotify. A second natural track change updated the artwork and
  progress again. Neither transition showed an ad. A short Stopped
  state is not evidence of an ad.
- [x] In the offline [music test](../tests/visus-music.py), withdrawing
  all transport controls while Next was selected left only Open Spotify.
  The fallback headphones rendered without artwork, and restoring
  controls did not redirect OK to a skip.
- [x] Checked Spotify's own queue on the NUC before going Home. The
  first upcoming item played next in Now Playing. On returning, the
  same queue panel showed the remaining four visible covers in order.
  No skip or queue edit was used. This was a music-to-music transition.
- [x] Verified Menu → Next field → Queue → OK on the updated NUC.
  The focus outline moved from Lyrics to Queue and OK opened the
  queue panel. Playback advanced from 87 to 93 seconds on the same
  track. The offline fixture separately checks that moving from Skip
  to Queue does not replay the old Skip selection.
- [x] Observed a natural three-ad break on the NUC. Now Playing showed
  ad artwork and progress, then automatically returned to the next song
  shown in Spotify's queue before the break. Same Chrome process; no
  skips or queue edits. Chrome still advertised both skip directions
  during the break even though Spotify's own buttons looked disabled.
- [ ] Confirm audible continuity by listening; MPRIS cannot establish it.
- [x] On the signed-in NUC, Right from a playlist track reached Now Playing
  directly, Left restored the same row, and Back restored the original mix
  card. The music panel used about a quarter of the screen.
- [x] Verified the narrower docked Your Library column on the NUC. With
  the 22% cap, the playlist showed an album column and Right/Left still
  returned to the same track. Offline checks cover collapsed, docked and
  expanded widths.
- [ ] Confirm library title readability from the sofa; the low-resolution
  camera check verified layout and focus only.
- [x] Verified Library on the signed-in NUC with the Visus remote controls.
  Right entered the list, Down scrolled past the first screen, Up moved
  back through rows, OK opened a playlist and Back restored the same row.
  Skipping disabled items was checked offline.
- [x] On the signed-in NUC, opened Search, typed with the TV keyboard,
  dismissed it with Back, selected a suggestion and opened a result playlist.
- [x] Verified [Search](../visus/core/spotify.js) on the signed-in NUC:
  Back from a playlist restored the same second card, not the sidebar.
  Up twice returned to the search field with the query intact and
  suggestions visible. Offline tests distinguish filters from popups.
  The [offline Electron fixture](../tests/visus-navigation.cjs)
  also exercises the compact layout without a desktop root: consent
  first, then an arrow opens Browse and OK enters the first of multiple
  carousels. The public compact guest page exposed Browse after the fix;
  no consent choice was made. Verify the first arrow on the NUC.
  The desktop fixture
  covers Browse, Search, Library and Player, Back to the sidebar, OK to
  restore focus, hidden controls, one stop per track, skipping secondary
  actions, Right/OK entry, search results, login, player controls,
  dialogs, keeping a column across shorter rows, grid focus redirection
  and asynchronous Back restoration. An isolated guest run with the
  consent banner excluded from the test verified opening an artist and
  returning to the same highlighted card.
- [ ] Check home mixes, saved albums, playlists and search results from
  the sofa. The player now scales artwork and titles together and marks
  the selected tile with a mint outline. Offline Electron checks cover
  artwork and title dimensions at 720p, 1080p and 4K, a replaced search
  field, Back to the same playlist among duplicate links, and Up to edit
  the query. Verify live layout, clipping and readability on the NUC.
- [x] Verified [Now Playing](../visus/dashboard/NowPlaying.qml) on the
  updated NUC during a live “Advertisement”. Only Pause and Open Spotify
  appeared even though Chrome advertised both skips. No playback command
  was sent. Other ad labels are not inferred.
- [x] Verified [Sign in with Chrome](../visus/APPS.md#spotify-with-google)
  on the NUC. After Mario signed in, Return to Spotify closed Chrome
  normally and the managed player stayed signed in across reboots.
  In a disposable Chrome test, SIGTERM lost a fresh persistent cookie
  despite exit 0. Normal window close preserved it. The nested Hyprland
  test covers sidebar Login → local approval → ordinary Chrome → Menu →
  Return to Spotify with a new loopback cookie and phone input blocked.
- [ ] Check the physical air mouse and keyboard on the G20S setup.
  Stop at any security warning. Do not reset the profile.

**20 December 2026 · G20S evidence on Visus.** Mario used Remote test
during an authorized read-only [receiver check](../visus/SYSTEM.md#g20s-receiver-check-for-maintainers).
The first window had no complete press. The retry measured KEY_SELECT
(353) on HAOBO 4842:0001 interface 02 for both a 168 ms tap and a
4,454 ms hold with 124 repeats. Independent button-state sampling measured
169 and 4,455 ms. Interface 03 did not report a candidate press. Both
device nodes were root:input 0660 with no extra ACL. The TV user could
not write to either path. No approval or authentication took place.

**Local Chrome approval implementation.** Phone-enabled TVs now have a
[physical confirmation path](../visus/SYSTEM.md#physical-spotify-chrome-confirmation)
in the worktree. Selecting Sign in with Chrome starts a private, single-use
check. The helper filters interface 02 for a new KEY_SELECT press and
release lasting 2–6 seconds within 15 seconds. The TV account has no raw
input grant. The socket accepts no client assertion of physical presence.
F12 remains a fallback. No change to pairing or other protected actions.

**Local evidence.** 73 Python tests passed in each repository, including
10 synthetic receiver tests. These cover the measured sequence, stale
events, repeats, timeout, lost input, ACLs, wrong devices and replacement.
Private Sway used simulated keys, the socket client, a fixture socket and
a launch stub. Repeated Return, Back, changing actions and a rejected
response did not launch Chrome. The simulated approval and F12 each
reached the stub. Core rejects network F12 and direct network sign-in.
The offline NUC build, systemd unit checks and udev rule verification
passed. Mario subsequently confirmed the G20S launch on the NUC.

- [ ] Verify the udev link, socket
  and TV group permissions. Run the negative checks above including phone
  OK and focus loss. Then tap OK, release, wait for the G20S prompt and
  hold physical OK for two seconds before releasing. Verify one Chrome
  window opens with no stray keypress. Test Google separately with Mario.
  Keep profiles intact. Never bypass provider checks.

**19 December 2026 · Local sign-in checks.** Settings opens a separate
regular Chrome session using Spotify's existing profile path. No Visus
scripts or debugging pipe run in that session. The managed player's
keyboard is now restricted to Spotify login. In isolated headless Sway,
Chrome 150 opened an empty local form in place of the Spotify URL. Verified
the F12 prompt, Next field, Previous field, explicit OK on a dummy button,
Home closing Chrome and preservation of a temporary profile marker.
Browser fixtures confirmed the keyboard stays off Google pages. No real
authentication, account transfer or signed-in playback was tested.

- [ ] Validate [the widget](../visus/dashboard/SpotifyWidget.qml) with
  the G20S and phone: reopen, pause/resume and close. Check unavailable
  controls, missing or long metadata, no audio session, multiple MPRIS
  players, browser exit and Core reconnect. Never control another app.

**19 December 2026 · Widget focus.** In a private 1080p Sway session,
two simulated Chromium MPRIS players reproduced focus staying on a
disabled pause button and Stop carrying over to a replacement player.
Both transitions now focus the track. Changing players closes Now Playing.
The [keyboard regression](../tests/visus-music.py) checked rendered focus
and commands for both player IDs, a missing match, a simulated Core
reconnect, browser exit and return to the previous Classic or Dock selection.
Manual start and a real one-minute idle timeout both passed. Two OK presses
65 ms apart woke Home without sending a command. A separate press after
the 300 ms guard targeted the selected player. No Spotify audio, ads,
phone or physical remote were involved. Repeat with signed-in playback,
including controls that disappear during an ad.

The phone distinguishes background Spotify from an idle dashboard. Quick
settings offer pause and close, and app settings explain Stop before reset.
Tested Now Playing with generated Chrome media in headless Sway at 1080p
and 4K: local cover, progress, pause/resume, previous/next when supported,
long metadata, Back, reopening and Stop. Not an authenticated Spotify test.

- [x] Implemented pause-and-retain [audio handoff](../visus/APPS.md).
  In nested Hyprland a real Chrome playing a silent fixture paused before
  a second Chrome opened. Home restored the original process and position.
  An external Play request was re-paused. Local mpv exited naturally and
  Spotify stayed paused. No provider account or real film was used.
- [x] On the NUC with signed-in Spotify, Home and browsing Videos kept
  playback running. Opening YouTube TV paused Spotify at 138.438750 s.
  Home and reopening Spotify preserved the browser PID, visible queue
  order and exact position. Both clients had separate 1920×1080 views.
  Explicit Play advanced the track. A second YouTube launch paused it
  at 144.447730 s; Stop closed YouTube and restored the paused widget
  without advancing the track.
- [ ] Test a local file ending naturally on the NUC and listen for overlap
  during real video playback. The YouTube launch test did not start a film.
  Chrome's audio stream remained running briefly after MPRIS reported
  Paused, then went idle. Neither status proves audible silence. Check
  external Play requests too. Incoming video still requires stopping Spotify.

## 2. Simplify Home and finish the screensaver

**22 December 2026 · Home and Settings.** Dock and Classic use the local
mountain panorama without a second wave over the sky. The ridge sits above
the Dock and moves slightly with focus unless animations are off.
Pins show names on focus rather than
repeating every label. Apps and Settings no longer repeat generic subtitles
or permanent key guides. Nine original light illustrations distinguish
Settings categories. Display shows a layout preview, Audio has one volume
meter. Keep warnings, physical approval instructions and rollback prompts.
Solid wallpaper and reduced motion are still independent preferences.

Private dashboard tests exercised the media shortcuts, rapid file paging,
display settings, sharing, paired-browser removal and protected dialogs.
Packaged virtual 4K checks covered all nine illustrations, Audio, Back,
static scenery and solid black. The fixture now waits for the Dock focus
rail before navigating from the initial Classic frame.

On the updated NUC, verified the running dashboard and provider logo
directory against the build. TV snapshots showed the unobstructed aurora
above the Dock, official marks, nine illustrated Settings categories,
Display preview and Audio meter. Down from Settings reached Videos in Apps;
Back restored the Settings shortcut. No settings or volume changes.
Snapshots do not establish frame pacing or sofa readability.

**19 December 2026 · Current.** A near-black dashboard with mint focus,
a violet and teal wave that follows the selection, and a quieter background
behind Settings. Classic remains the default. Settings → Display offers
Dock, solid black wallpaper and an option to turn interface animations off.
The existing layout, wallpaper and shortcut values still work.

Local previews in `previews/current/` include an eight-second screen
recording, an overview and screenshots from headless Sway at 1080p and 4K.
The preview used synthetic Core events, volume, connection and display
values. Keyboard input exercised both layouts, Apps, a short final row,
Back to Videos and Quick launch, Settings, Display and the quick menu.
Also checked the search keyboard, recommendations, pointer wake and solid
wallpaper. With animations off, successive Home captures matched.

Changing the timeout on a running Quickshell 0.3 idle monitor could lose
idle notifications in QML. Each supported saver delay now has a fixed
monitor and only the selected one is enabled on eligible screens. The
original 300 ms guard was superseded by the wake fix above.
In the local one-minute test, two rapid OK events woke Home without
opening Watch. A separate OK then opened Videos.

- [x] On the NUC, pointer motion dismissed the idle saver. Started it
  separately from Quick settings for Back, Home and three rapid OK calls
  through the installed wake helper. The dashboard recorded one dismissal
  per start and consumed all five helper calls. No app launched and the
  paused Spotify position did not change. These were remote inputs, not
  a physical G20S hold. With the saved five-minute delay, the dashboard
  reported the clock hidden just before five minutes of inactivity and
  visible just after, without another dismissal.
- [x] In private Sway, `tests/visus-saver.py` selects the second shortcut
  before sleep. After repeated OK or Back, only a new OK launched that
  shortcut in Classic and Dock with motion on and off. The test passed
  at 1920×1080 and on a temporary 3840×2160 virtual output. A temporary
  change resetting Dock focus to the first icon failed this test.
- [ ] Confirm the highlighted tile visually after a physical G20S hold
  on the NUC. Compare Classic and Dock with motion on and off and measure
  GPU load on real 4K hardware.
- [ ] Repeat the focus routes on the NUC. Check the last quick-menu action
  for overscan, read the Settings descriptions from the sofa and try held
  arrows with animations on and off.
- [ ] Compare both layouts from the sofa on the NUC and choose the default.
- [x] Dock → Down opens the existing Apps grid at Videos. Music, Receive
  photo and Receive video follow on the same row. Quick launch is below.
  In private Sway, `tests/visus-dock.py` opened both fixture files, checked
  receiver requests and restrictions, and returned to the original custom
  pin. Core was stubbed; no actual transfer or device playback was tested.
- [x] On the NUC the Dock hint was visible. Down from Disney+ opened
  Apps at Videos. Both empty libraries opened and Back restored each
  tile. Music → Down → Quick launch → Up restored Music. Back from Apps
  restored the original Dock selection from both Disney+ and Settings.
  Both receiver tiles were reachable but not activated.
- [x] Home Quick settings now has Smart Home alongside Settings. In
  private Sway, a synthetic configured home started on All rooms and
  waited for a separate OK before issuing a stub command. Settings
  restored Audio after Back but not Power. The TV controls submenu
  returned to Quick settings without sending an HDMI command.
- [x] On the NUC, Quick settings → Smart Home opened the unconfigured
  view. All rooms → Favorites → Back restored the original Dock tile.
  Settings remembered Audio and returned to Display after leaving from
  Power. Both menus' last rows were visible. Back from the highlighted
  standby row returned to Quick settings without activating standby.
- [ ] Test local playback, sharing and a configured Smart Home without
  a mouse. Do not send live device commands as part of a navigation check.
- [x] Home shows progress for a parked Spotify session with a known
  duration and position, not an extra seek control. A sharing offer
  stays full-screen and takes input priority. Private Sway tests checked
  progress, pause, missing duration, Back from an offer and focus return.
- [x] Display → Screensaver music offers Clock only. A simulated track
  change did not expose a new title in that mode. With details on, the
  active track and artist have separate lines; pause hides both. At
  virtual 4K a long German title fit by truncation, and consecutive
  captures with animations off matched within the same minute.
- [x] On the updated NUC, OK dismissed the idle clock without launching
  Jellyfin. The last Display row was reachable and showed Show playing
  track. Back dismissed the Quick settings screensaver and restored the
  Settings tile. No media was running and no preferences were changed.
- [ ] Check the new progress bar, paused label and saver track visibility
  on the TV when local Spotify playback is convenient.
- [ ] Consider an optional pinned household note when Spotify is absent.
  Define who can edit and dismiss it and what may appear on a shared TV.
  Leave the slot empty when unused. Only show weather with a configured source.
- [x] In private Sway at 1080p, paused long German metadata left the
  progress bar visible at 80%, 90% and 100% in Classic and Dock. Focus
  stayed on the second tile on arrival and returned there when the
  focused player disappeared.
- [ ] Check physical overscan, contrast and sofa readability over the
  moving wave at each text size on the TV.
- [x] In private Sway the dashboard without a supplied saver delay was
  awake at 176 seconds and showing the clock at 182 seconds. With Off,
  it stayed awake past that default delay (checked at 65 and 185
  seconds). Manual start, wake and repeat suppression still worked.
- [x] With animations off, private Sway captures across a minute change
  showed a repositioned clock and an unchanged outer wave. Two frames
  two seconds apart after the change matched.
- [ ] Check physical display timeout and wake on the TV.
- [ ] On the NUC, run an extended idle test with music. Check the moving
  clock, wave movement, track changes, GPU load and display wake.
  Never cover video, an incoming stream, pairing or a confirmation prompt.
  Update [display settings](../visus/SYSTEM.md) with the actual behavior.

## 3. Optimize every media client

Use [the launcher](../visus/core/apps.py) and [input handler](../visus/core/navigation.js).
Prefer a service's own TV controls. Scope web adaptations to the provider;
do not change DRM, credentials or other apps' profiles.

- [ ] Update navigation in the other streaming apps too, not just Spotify.
  Aim for their actual remote-first TV behavior: one selection per card,
  horizontal shelves, vertical column retention, sidebar entry, clear
  playback controls and Back restoring the previous selection. Adapt each
  provider separately; preserve native YouTube and Jellyfin TV controls.
  Verify real signed-in pages with Mario rather than treating fixtures as
  proof of provider compatibility.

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
All four offline catalogs also kept Right on the last poster beside an
unrelated Search button. A repeated Back during a delayed redraw preserved
the original poster. Check actual carousel controls and held Back on the NUC.

The Netflix fixture adds profile links interleaved with edit controls and
two independently translated title rows. It checks explicit OK to page in
both directions, focus after the transition, held OK, visible-column
navigation and respecting a new focus chosen by the provider. These are
simulated layouts, not evidence that the signed-in site still uses these
selectors or exposes keyboard-focusable carousel controls.

An offline Netflix search fixture checks opening the keyboard with OK,
typing through a browse → search route update, Back without submission
and Down to a result. Verify the signed-in search field and results on
the TV; the selector is not confirmed against a live account.

Prime Video's public guest markup exposed standard and super-carousel
cards, scrolling lists, left/right buttons and optional card entitlement
attributes. Offline tests simulate an overlapping preview button, native
detail links, a rental control, disabled arrows, horizontal scrolling,
visible column selection and explicit OK to page. Amber flags an explicit
Unentitled value, not a price. Never assume blue means included. Check the
actual offers, focus and row updates while signed in; the public check did
not interact with consent, account controls or playback.

The public Prime header contained a GET form for `/search` with
`input#pv-search-nav[name=phrase]` and a reset button. Offline tests
use that structure to check OK, typing, Back without submission and a
separate Search key. Check signed-in header focus and results on the TV.

Disney+ public markup showed collection sliders, brand hub links and
localized browse paths. The Austrian guest browser check stopped at a
prompt. Offline tests cover mixed localized and unprefixed links, snapping
rows, visible columns, skipping non-tile links, explicit OK and native
PIN arrows. Verify the signed-in layout and profile controls on the TV;
marketing buttons are not assumed to be playable titles.

Disney+ guest requests for `/search` and `/en-at/search` returned a
not-found page. The search keyboard and result navigation are based on
fixtures, not observed signed-in markup. In the simulated grid, Down
from a wide search box reached the first poster rather than the middle
one, and Up returned to the query. Verify the signed-in route, field,
suggestions and results before relying on this shortcut.

Joyn Austria's guest homepage exposed live channel links with channel_id
and direct series/film links. A guest Electron check used simulated arrows
to move from the first live channel to the next, down to a title and back
to the original channel without activation. Offline fixtures cover visible
columns, explicit paging and separate channel selection. The programme
guide, catch-up, regional playback and return from ads still need checks.

On Joyn Austria's public `/suche` page, Electron guest checks used the
TV keyboard for a four-character query. Back kept the text. Down,
Right, Up, Down reached the first two posters, the search box and the
first poster again without opening a title. Joyn's zero-width series
links need the surrounding card for the outline and scroll position.
Offline tests also cover one result, partial overlap by the sticky
header and yielding focus to the consent dialog. Check the G20S on
the TV separately. No real consent choice or playback was tested.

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
| [ ] YouTube | Guest playback, relaunch and seek hints checked on the NUC. Account pairing and queue remain untested. |
| [ ] Jellyfin | [Saved Desktop preference regression](../tests/visus-jellyfin.py) passed. Subtitles verified on the NUC. A historical profile upgrade remains untested. |
| [ ] Spotify Free | Complete the background, search and Now Playing checks in section 1. |
| [ ] Local video and music | Library and mpv checks passed offline. Confirm actual files, audible output and local playback handoff on the NUC. |

[Local library tests](../tests/visus-library.py) use 102 files each in
Videos and Music with a stub Core. Up/Down moves one row, Left/Right moves
five. The first file arriving in an open empty folder gets focus without
starting playback. Rapid movement previously left the viewport showing
rows 11–15 while OK targeted 32. The packaged dashboard now keeps the
highlight visible at virtual 1080p and 4K. These checks do not decode
media or modify the NUC's libraries.

[Local playback tests](../tests/visus-playback.py) use real mpv 0.41.0
with software decoding, a virtual display and silent output. A 60-second
H.264 fixture with keyframes 20 seconds apart reproduced a 20-second
jump instead of ten. Both the installed input bindings and Core IPC now
request exact seeks. The test checks the rendered blue frame, pause,
both directions, session-only video resume after Home, Back and Stop,
reset after completion or changed modification time, WAV decoding and
restart, and recovery after an unreadable movie. In a separate isolated
Chrome test, natural mpv exit restored the parked player still paused.

On the updated NUC, the running Core and dashboard paths and the mpv
input file matched the tested build. Videos and Music had no supported
files. Both showed the empty state; arrows and OK did not start a player.
Back from Music restored its tile, then the original Dock selection.
This verifies navigation, not local decoding or resume on the NUC.

On the signed-in NUC, Visus remote inputs moved between Jellyfin libraries
and down and up a column in Movies. OK opened the second poster's details.
Back restored that poster, including after Home and relaunch without a
new sign-in. During a short movie test the camera showed changing frames.
MPRIS held at 10.344 s across two paused samples and advanced to 12.346 s
after resume. Back stopped playback and returned to details. A second
Back restored the poster. Home left no active or background player.
This did not verify sound or physical receiver key delivery.

On the NUC, a later playback check showed two distinct English subtitle
cues over moving video after a ten-second seek, with a clear interval
between them. Back returned to details, then to the same highlighted
second poster. Home closed the player. The existing subtitle selection
and volume were left unchanged.

In a second NUC check, paused forward and rewind moved MPRIS from
5.713 s to 15.713 s and back to 5.712 s. Resume advanced playback.
The subtitle menu opened and Back dismissed it without changing tracks.
PipeWire showed Jellyfin and the analog stereo sink running. HDMI stereo
was available as a card profile but had no active sink. Preferring that
profile produced two active Jellyfin audio links to HDMI but no audible
sound. Rolling back restored the previous analog stereo default. The
viewer confirmed audible sound when replaying the same clip. Keep
the [sink priority](../visus/SYSTEM.md) separate from card profile selection.

A separate disposable Jellyfin 10.11.11 server and Desktop 2.0.0 profile
passed sign-in, recovery from a seeded Desktop layout, library navigation,
poster restoration and relaunch. This reproduces the saved preference,
not an upgrade of an old client database. The optional `--video` test checks a forced SubRip
cue appearing and clearing over a generated blue 1080p movie, then checks
navigation again after Home and relaunch. Headless rendering
was sensitive to the test environment: the Qt Quick software backend
lacked an mpv render context, and some scaled 360p samples showed
artifacts with both hardware and software decoding. Some 1080p software
runs showed the expected blue picture and others showed subtitles over
black instead. The rendering check rejects black frames. Both final
headless video runs failed that check. Some earlier runs also lost poster
focus after playback. The navigation-only runs passed in both trees.
Do not infer a NUC decoder fault from these headless results.

Chrome 150.0.7871.100 in a disposable Sway session opened the YouTube
TV guest interface. Its native keyboard found results for "cad".
Right, Down to Shorts and Up restored the second result. Back restored
the query, then returned to YouTube Home. After Home and relaunch the
guest session remained, but the picture shifted right on Sway. A local
color test reproduced a 487-pixel left gap at 1920×1080 despite a
fullscreen window. It did not reproduce under nested Hyprland at
1280×720. The offline `tests/visus-browser.py --youtube` check covers
both picture edges and simulated receiver keys under Hyprland.

On the NUC, two separate Chrome launches filled 1920×1080 at (0, 0)
without the left gap. Guest keyboard search for "cad" found videos.
The second result played after a preroll. Pause held at 37.478 s;
resume advanced playback. Back restored the second result. Volume was
zero, so this was not an audio check.

Chrome reported CanSeek, but the ten-second commands did not move the
paused clock and Forward paused a playing video twice. From Play, Up
focused YouTube's timeline, Right opened previews and OK resumed at the
new position. Use [the native timeline](../visus/APPS.md) rather than
trying to automate an OK press.

After updating the NUC, Quick settings no longer listed the two jumps.
Forward and rewind displayed the timeline hint without interrupting
playback or moving a paused position of 27.291 s. Up → Right opened
previews; OK resumed at the new position (38.014 s, then 39.023 s).
The phone's media.control request returned the hint when invoked through
the local API. This did not test a paired phone or physical receiver.

**Clipped links.** The offline Electron fixture reproduced OK activating a
hidden selection after a horizontal scroll. For Netflix, Prime, Disney+
and Joyn it now checks that the ring disappears, OK reveals without opening,
held OK stays inert, the next press opens once, and a new modal blocks
background activation. The first arrow enters the modal without ranking
buttons against the background link. Hiding it restores the opener even
when Chromium keeps focus on its hidden child for one layout pass.
Both copies passed with synthetic provider pages.

- [ ] Fix shared edge cases: clipped and off-screen cards, focus trapped in
  dialogs, dynamically loaded rows, text editing, held arrows and restoring
  focus after the on-screen keyboard. Add offline fixtures for regressions.
- [ ] Measure startup, dropped frames, audio sync and actual decoded
  resolution on the target Intel GPU. Document provider and HDCP limits;
  a 4K desktop is not evidence of 4K streaming.

## 4. Stream from personal devices to Visus

**Phone MP4 check · local tests.** Apps → Send video now checks the
same 96 KiB prefix as desktop drop and Core before requesting TV approval.
The narrow browser fixture rejected a trailing index and an unreadable
file, then cancelled a delayed read without sending an offer. The sender
and receiver agreed on two generated H.264 exports with the index at
opposite ends. This checks file layout, not decoder support or a real
phone's file provider.

**Photo dismissal feedback · local check.** The sender now checks the
displayed photo session every three seconds while the dialog is open.
A private loopback HTTPS test showed a generated red image on Quickshell,
then verified TV Back and simulated expiry each cleared the picture,
removed the file and notified the sender. Mock browser checks covered a
failed status request, recovery without resending pixels and an old
reply arriving after a different dialog opened. Not tested on a phone
after backgrounding the browser.

**Still slides · loopback TLS.** A sender and receiver that both support
repeat frames now keep the same displayed picture when all RGB pixels
match. During 5.5 seconds after the initial red frame, the packaged
fixture sent 21 additional payload bytes instead of 30,600 with the
previous receiver. These counts exclude HTTP/TLS overhead and are not
Wi-Fi measurements. Changing only an 8 × 8 corner updated the receiver;
the following blue frame displayed correctly. The previous receiver
also passed the full-picture fallback and interruption checks.

**Screen interruption · local check.** The sender releases capture on
the browser's offline event or after five seconds without a complete
frame acknowledgment. The private TLS test blocked frame uploads and
cancel requests, with and without the offline event. Capture stopped,
the TV cleared the stale picture and file, and reconnecting did not
resume capture. Retry stop handled an already expired session. This
simulates a broken connection, not real Wi-Fi loss or browser suspension.

**PC screen preview · local check.** The paired desktop remote can
request a separate [silent presentation session](../visus/remote/README.md#share-a-computer-screen-experimental).
TV approval precedes the browser picker. No discovery, new listener or
relay. This is 960 × 540 at up to four frames per second, not a substitute
for video streaming. The loopback TLS test used synthetic canvas pixels
and observed red then blue on a private Quickshell output. It covered
decline, cancellation during the picker, Back, temporary file removal and
capture release. The picture and live badge were checked at 1080p and
virtual 4K. Real browser permission UI, portals, PC-to-NUC Wi-Fi,
latency, display quality and resource use still need hardware testing.

**Desktop file sending · local check.** The paired browser now has a
wide-screen drop zone and picker with a local review step. Electron
tests covered cancellation, wrong index placement, multiple files,
waiting for approval, ordered MP4 slices and Stop. A separate generated
H.264 clip (635,449 bytes) arrived byte-for-byte at the intercepted
endpoint; the same clip with a trailing index was refused locally.

**Desktop video → NUC · live check.** The owner paired Helium on a
Linux PC over private HTTPS. Core reported two paired devices. The
owner confirmed playback of a generated 25-second 1280 × 720 H.264
fast-start MP4 sent from the PC with G20S approval. The test clip was
silent. This verifies selected video, not live screen capture.

**Phone → NUC · live check.** The owner confirmed the HTTPS connection
check and G20S pairing on the home network. Core reported one paired
device. The owner then confirmed that a selected photo displayed and
a short MP4 played using physical G20S approval. Audio and sync were
not separately confirmed. This tests selected files, not mirroring,
iPhone compatibility or a PC sender.

**Keyboard-free approval · tested offline.** For a photo or video offer,
tap OK, wait for the TV prompt, then hold physical G20S OK for 2–6 seconds
and release. F12 remains available. Phone OK can start the check but cannot
complete it. The [private dashboard test](../tests/visus-share-approval.py)
covered both media types, repeated OK, wrong-purpose replies, replacement
offers, cancellation, retry and F12. The packaged dashboard passed at
virtual 4K. These checks used a simulated receiver socket, not a paired
phone or the NUC's USB receiver.

The [phone remote](../visus/remote/README.md#send-one-photo-prototype)
can send one JPEG or PNG as scaled pixels to the [photo receiver](../visus/core/photos.py).
Tested locally over loopback HTTPS with Electron, Quickshell and headless
Sway: a generated 2400 × 1350 image was displayed at 1920 × 1080 after
F12 approval. Back removed the temporary file. Live screen mirroring and
commercial app handoff remain separate projects.

Offline Electron tests scaled a generated 1200 × 2400 PNG to 540 × 1080,
cancelled before approval with Escape and exercised a failed stop followed
by a retry after TV dismissal at 320 px. The phone warns when dismissal
is unconfirmed. Loopback API checks rejected a different sender and stale
requests against a new session. In headless Sway at 1080p with large text
and motion off, a mock IPv6 offer fit, Return did not approve, F12 requested
approval and Escape requested cancellation during progress.

**Selected video · local prototype, 19 December 2026.** [Send video](../visus/remote/README.md#send-video-experimental)
uses the existing paired HTTPS service. The browser sends the size, waits
for local approval, then streams one fast-start MP4 including metadata to a
network-isolated player. No library copy, public listener or cloud relay.
The first 96 KiB must contain the start of the MP4 index. Limits are
2 GiB, two hours and a 45-second upload stall. No reliable seek or resume.

In headless Sway at 720p, a temporary trusted loopback TLS client paired
with Core and streamed a generated six-second 640 × 360 clip. Return did
not approve. F12 allowed playback before the final chunk. OK paused and
Back returned to Receive video. A second run stopped from the sender.
The test used a temporary input config and a dummy Pulse sink. Separate
Electron tests used synthetic file bytes and intercepted HTTPS to check
the actual sender, ordered slices and Stop. These offline tests did not
exercise a physical sender, speaker, Wi-Fi or NUC playback.

**Protocol choices.** Browser [file slices](https://developer.mozilla.org/en-US/docs/Web/API/Blob/slice)
fit the existing paired transport. For live sharing, [display capture](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getDisplayMedia)
requires a fresh user choice. Check audio separately. Compare
[Android capture](https://developer.android.com/media/platform/av-capture),
[AirPlay](https://support.apple.com/en-us/102661) and
[Windows Miracast](https://support.microsoft.com/en-us/windows/hardware/display-graphics/screen-mirroring-and-projecting-to-your-pc-or-wireless-display)
on Mario's specific devices. [Google Cast](https://developers.google.com/cast/docs/overview)
requires a compatible receiver. No discovery, mirroring or Cast endpoint
is enabled for third-party protocols. Do not accept arbitrary DLNA playback URLs.

- [ ] Inventory senders: Android phone, iPhone, tablet, Linux laptop and
  Windows PC. Record desired media, OS versions and which devices can be
  tested. Start with a local photo or video from a paired phone.
- [ ] Test photos over real Wi-Fi from Android and iPhone. Check portrait
  orientation, HEIC export, cancellation, phone sleep and reconnecting.
  Verify that short taps alone never approve and Back cancels on the NUC.
- [ ] Verify a short selected video from each requested PC and smartphone
  after resolving pairing. Test codec failures, audio sync, long clips,
  real Wi-Fi throughput, interruption, sleep, revocation and decoder limits.
  Confirm the player exits, originals remain intact and music never overlaps.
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

**One-time external suggestions · private fixture.** A trusted local
integration can [invite one row](../visus/OVERLAYS.md#one-time-assistant-invitation)
for 90 seconds and cancel before submission. The adapter sends only titles
and reasons, not UI, provider claims or launch targets. Packaged Core and
Quickshell with a temporary HTTPS origin accepted four fictional titles.
Right → OK selected the second card; Back twice closed details and the row
without playback. TLS tests cover competing sends, cancellation during a
read, expiry, prompt priority and separation from phone credentials.
No live model or NUC test of the external invitation. Never pass the
invitation to the model.

**Apps → Ask AI · offline fallback.** The TV now offers four moods and
16 curated films with details. No AI, browsing history, catalog query,
provider claim or playback request is involved. The local view uses
four illustrated panoramas that change with focus, an orbiting light,
staggered posters and a detail transition from the selected card. The
sunset, lake, city and planet scenes and 16 film illustrations are
original offline artwork, not official posters. No external card fields
select these assets. The ordinary
external Picks overlay keeps its existing timing. The mood picker
does not automatically send requests to Actuarius. Test on the NUC for frame
pacing, power use and sofa readability before treating it as finished.
The private 1080p and packaged virtual 4K checks covered all four rows,
details and Back during the staggered entrance. The orbit moved at
100% text size with animations on and stayed still at 80% with them off.
The packaged one-time HTTPS suggestion flow still passed separately.

**22 December 2026 · Offline picker on the NUC.** Remote navigation and
TV snapshots confirmed all four landscapes and 16 illustrated cards.
Opening Jurassic Park under Take me away showed its details. Back restored
the third card, then the fourth mood. Exiting restored Ask AI in Apps
and Settings on the Dock. No playback or external assistant was involved.
Frame pacing, power use and sofa readability remain unmeasured.

**External Picks text.** The 120-character test title was clipped even
in details. The external detail panel now grows to fit wrapped plain
text. [The isolated rendering test](../tests/visus-picks-text.py)
checks 120/100/200-character title, metadata and reason fields, including
literal markup, at 100%, 90% and 80%. The offline illustrated layout
remains separate. These checks cover the fixture font, not every script.

- [ ] Connect opaque artwork IDs to a trusted poster source, never model-supplied
  paths or URLs. Test the illustrated fallback, long text and empty results.
  Verify focus return over real players on the NUC.

**22 December 2026 · [Actuarius companion trial](../visus/OVERLAYS.md#actuarius-companion-trial).**
A disposable Relay, Pi with simulated provider responses, private review
fixture and real loopback TLS receiver passed in a network namespace.
Separate packaged dashboard run: four cards, second card details, Back
twice, no launch. Changing the paired audience invalidates a pending grant.
No live provider, personal room, real approval or NUC delivery. The library
does not install a listener or give the TV Relay credentials.

**Private desktop review trial.** The computer-side Tk dialog shows the
destination, audience and exact cards. In disposable Xvfb with isolated
Relay, simulated provider and TLS receiver, Show once delivered the row
and Escape declined. Separate small and large display tests covered long
text, timeout, cancellation and audience changes. This is a local review
callback, not authentication or a deployed owner session.

**One-shot TV request · isolated trial.** A local Unix broker temporarily
adds Down → Ask Actuarius to the mood picker. Only the mood index leaves
the picker. The private computer asks before a turn and again before
sharing. Packaged Dock → Unwind → broker → disposable Relay with simulated
provider → TLS → second card details → Back passed using simulated owner
decisions. A separate Xvfb run exercised both private dialogs and refusal.
No permanent service, LAN broker, live model, or NUC request test.

**One-use private WSS link.** The TV can now issue a scoped broker ticket
via its Unix socket. The optional computer-side check consumes the ticket
from a private pipe without contacting a model or sharing a row. Packaged
Core and a separate checker process passed on an isolated private IPv4
address using both the generated LAN root and trusted server certificate.
Packaged Ask AI → WSS → disposable Relay/Pi with simulated replies →
review fixture → HTTPS → details and Back passed. Separate Xvfb checks
covered the two owner dialogs.

**NUC → Omnis connection verified.** With the updated Core and the
independently trusted TV certificate, an encrypted one-time ticket passed
through an existing authenticated SSH session to the private checker.
The TV advertised the offer. Unwind → Down → OK reached Omnis over WSS;
the checker declined, the offer cleared and Back twice returned Home.
No provider, Relay account, cards or playback. This was a manual handoff,
not an unattended pairing or a test of live recommendations.

**Relay boundary · offline draft.** [Synthetic messages](../visus/companion/films.md)
separate mood, readiness, audience binding, approved release and receipt.
Only the cards object passes the TV API. Core caps a late review grant at
the original selection deadline. This does not enroll a TV in Relay.

**Visus adapter · synthetic Relay only.** An injected channel now drives
one request through the real WSS broker and HTTPS receiver. Packaged
Dock → Unwind → synthetic release → second card → Back passed in an
isolated compositor. Fixtures cover refusal, lost receipt, stale audience,
logout, TV withdrawal and expiry. Do not substitute demo credentials.

**FC1 · joint offline fixture.** [The joint test](../tests/visus-films.py)
uses Relay's disposable socketpair enrollment and private test session
with Core's loopback WSS and HTTPS endpoints. Logout, revocation or TV
Back at either approval sent no cards. Back also invalidated late owner
decisions. Both approvals delivered the exact fictional row once and
Relay received the matching receipt. A separate 66-case socketpair
check exercised both stages and all three completion orders: clean EOF,
truncation, invalid lengths, duplicate replies, cancel, bad JSON, wrong
target, valid reply followed by EOF and transport failure. Zero POSTs.
This tests neither a production enrollment nor a live provider.

- [ ] Bind both decisions to an authenticated Actuarius owner session.
  Do not forward the general Core socket, share Relay credentials
  with the TV or give the AI a phone token. Separate
  recommendation requests, presentation, user selection and launch permission.
- [ ] Start catalog lookup with the external Jellyfin server, read-only and
  opt-in. Respect the current profile and parental limits. Ask before
  sharing history, preferences or library metadata. Mark unverified
  availability as unknown; never invent subscription access.
- [ ] Resolve a user-selected ID to a trusted app or details page. Offer
  search when deep links are unsupported. No automatic purchases, account
  changes, power commands or arbitrary QML, JavaScript or shell execution.
**19 December 2026 · [TV prompt priority](../visus/OVERLAYS.md#tv-prompt-priority).**
A second focused panel can no longer replace the first. Notification requests
stay passive. Core blocks new panels during pairing, phone power approval
and media sharing. The dashboard discards panels that arrive during local
confirmations. Local API tests covered cancellation, expired prompts,
duplicate decisions, stale IDs, invalid payloads and Quick settings.

The [Wayland test](../tests/visus-prompts.py) used simulated events and
wtype in private 1080p Sway. It checked local and phone power prompts,
phone revocation, an empty server editor, CEC standby and video approval.
Fresh Picks opened after cancellation. Back, timeout and a simulated Core
disconnect released focus. No live assistant or hardware was involved.

- [ ] Repeat on the NUC with the physical remote. Check wireless prompts,
  display preview, Home Assistant setup and actual playback focus. When an
  assistant transport exists, test its disconnection and duplicate delivery
  independently of Core reconnect. Keep normal TV controls offline.
- [ ] Evaluate push-to-talk only after verifying microphone hardware and
  consent. Provide a visible listening state and cancel action. No
  always-on capture by default.

## 6. Hardware, integration and release checks

**Standalone Linux tools.** The [existing flake](../flake.nix) keeps
the three NixOS module outputs and opt-in LAN factory. From a clean
allowlisted source copy, offline x86_64-linux package builds, flake check
and the default development shell passed with cached nixpkgs 8f0500b.
The packaged client and checker completed a disposable local ticket
handoff and refused file output. The same Python source test passed
without a Nix invocation; no separate non-Nix distribution was tested.
This is not a full NUC system build.

- [ ] Verify [phone pairing](../visus/CORE.md) over home Wi-Fi on Android
  and iPhone, including certificate trust, installed PWA storage, expiry,
  revocation and reconnection. Keep host-specific TLS and firewall rules
  in the NixOS repository.
- [x] Mario confirmed the phone reached the HTTPS connection check
  and paired via the physical G20S hold and second QR without a keyboard.
  Desktop Helium paired separately. See [live checks](#4-stream-from-personal-devices-to-visus).
- [ ] Check cancellation, short taps and repeated phone OK on the NUC.
  Never bypass TLS warnings or let network input authorize a pairing.
- [ ] Verify [single browser removal](../visus/remote/README.md#remove-one-paired-browser)
  on the NUC with a disposable pairing only. Local tests used two test
  pairings and a simulated hold socket. They checked that only the
  selected pairing loses access, its event stream disconnects and
  other transfers survive. Access is still full remote control while
  paired, not a configurable set of per-device permissions.
- [x] [Browser regression](../visus/remote/test.cjs): an interrupted
  touchpad tap used to click on release. In both copies, isolated Chromium
  discarded releases after offline and blur events and taps begun offline,
  then sent one fresh click. HTTPS and connectivity were simulated. This
  cannot retract input already sent to Core.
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
  and phone tests, and an isolated Wayland session. Run
  `python3 tests/visus-music.py` for music → Home → manual saver → wake.
  Add `--idle` for the one-minute Wayland idle test. Both require Python
  with dbus-next, dbus-daemon, Sway, Quickshell (qs), grim and wtype.
  Run `python3 tests/visus-prompts.py` for prompt priority and demo Picks
  dismissal. Both repositories passed the manual music and prompt tests
  and all 60 Python tests. The NixOS copy also passed the real one-minute
  idle test and local NUC build. Extend coverage to an interrupted live
  transfer. Core tests currently cover Home during a photo transfer and
  rejection of late Picks selections. Physical inputs still need testing.
- [ ] Compare the reusable app with the NUC copy before release. Establish
  a reviewed repository remote, version pin and rollback plan before
  switching the NixOS host to consume this repo. Preserve NUC-specific
  configuration. Build the target system separately; deployment requires
  explicit approval.
