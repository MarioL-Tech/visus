# Visus roadmap

This roadmap describes the reusable TV software. Use the linked fixtures
to reproduce checks with fictional data. Hardware, account and service
checks belong in private deployment records, not here. Never publish
screenshots, live traces, pairing codes or local configuration.

Priorities: remote-only navigation, clear local approvals, media handoff
and offline usability without an assistant. Keep the standalone modules
and reusable host modules synchronized. Verify changes without activating
a system or making decisions on behalf of a viewer.

## Reported regressions

**Interrupted controls.** In isolated dashboard tests a lost Core watch
dismisses a pending power prompt. Reconnecting does not send its stale
cancellation; a new request can still be cancelled. Phone input tests
hold one reply, queue a second key and interrupt with blur, offline or
a backwards clock. Only the uninterrupted pair should arrive in order.
These checks use stub actions, never real power or browser pairings.

- [ ] **Spotify search keyboard — TV check pending.** In the normal
  player choose Search, press OK on the field, type, choose Done, then
  move Down and select a result. Back closes the keyboard without clearing
  the query. Verify this with the physical G20S and live Spotify results.
  - The offline Electron test reproduced the missing keyboard before the
    change. Both copies now pass opening, viewport bounds, typing through a
    simulated search URL update, Done, result activation, reopening, Back
    and focus loss. All 15 app tests passed in each repository. Search uses
    the existing in-page keyboard only on the Spotify player's search field.

- [ ] Verify the Spotify sign-in keyboard at normal viewing distance.
  On the official sign-in page OK activates the focused control; Right
  opens the local keyboard. Keep the form visible above the compact
  keyboard. Done inserts without submitting. Do not inject a keyboard
  into external account or consent pages. Check address and focus before
  entering anything. Use only a disposable form for automation.

  - **Local startup reproduction.** In private Sway with packaged Chrome
    150.0.7871.100, a disposable Spotify profile and an offline page,
    Settings → Sign in with Chrome exited with signal 11 at first focus.
    A simulated receiver stayed attached while short-lived virtual keyboards
    delivered the Settings keys. Chrome received Wayland keyboard focus and
    modifiers without an initial keymap. The old test attached the receiver
    only after launch. This matches [Sway issue 8169](https://github.com/swaywm/sway/issues/8169).
    The cause of the reported Hyprland exit has not been established.
  - **Initial Spotify sign-in change.** A temporary wtype keyboard
    sets and clears the Shift modifier before starting Chrome. The local
    trace showed a keymap before focus and no key or text from the helper.
    The launcher allows 150 ms for setup, watches for an early Chrome exit
    for two seconds instead of 250 ms, then releases the helper. These are
    timing bounds, not a compositor readiness signal. No retry, profile
    changes, debugging or change to Chrome's sandbox or Google checks.
  - **Local validation.** Both repositories passed
    all 47 tests in `test_visus_apps`, `test_visus_core` and
    `test_visus_overlays`, including simulated late startup exit and helper
    cleanup on spawn failure. Both passed `tests/visus-browser.py` with
    the simulated seat attached across launch, Home and Settings reopen.
    The fixture uses simulated F12 approval and waits for the compositor
    bindings and dummy insertion instead of assuming a fixed delay. It
    verified that Chrome remained active, Down moved focus, consumer OK
    painted the selected key, Back dismissed it and Home closed Chrome
    with the dummy profile marker intact. The offline TV host build passed.
    Packaged `apps.py` matched both copies and the Core unit selected
    the same Chrome store path as the test. No real account actions.
  - **Startup timing.** A browser closing after the first navigation
    key is not necessarily a crash. Reproduce in a disposable session;
    distinguish a clean stop from a compositor exit and a helper timeout.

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
  - **Local validation.** Both copies passed 50 tests across
    `test_visus_apps`, `test_visus_core` and `test_visus_overlays`. Cases
    covered transient compositor failure, delayed or unavailable focus,
    a process exiting during handoff, a live process losing focus and
    distinguishing requested stops from unrequested exits and signals.
    The TV host build passed with the configured Nix caches and again offline.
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
  - **Review boundary.** Check navigation with generated inputs and
    a temporary profile. Do not publish process IDs, keystroke traces,
    profile paths or sign-in observations.

  - **Input routes.** Hyprland maps XF86Select to OK. XF86Back, mouse
    button 275 and, in D-pad mode, button 273 go through the wake guard
    and `handset.press`. Browser Escape uses `handset.browser`. Local
    `input.key` can also deliver Back, including via CEC. Back or Escape
    on a page requests Home. A focused Visus keyboard or menu gets the
    dismissal first. The supported receiver uses KEY_SELECT for OK;
    verify Back separately.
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
    passed before a deliberate Escape. The offline TV host build passed.
    Packaged Lua and handset code matched the sources and the Core unit
    selected the same Hyprland, Chrome and wtype builds used in the test.
  - **Current Spotify Chrome controls.** OK activates the focused control
    and can submit a form. Right opens the masked keyboard. While the
    keyboard or menu has focus, OK stays inside that panel. Done inserts
    text without submitting. The 50 app, Core and overlay tests and offline
    TV host build passed. Packaged Core and Settings files matched the sources.
    Nested Hyprland in both repositories and the NixOS Sway browser
    test passed with disposable Chrome profiles. OK on a dummy Next button
    opened the next page. Right opened the keyboard, Back dismissed it
    and Done inserted dummy text without submitting. No real sign-in.
  - **External login.** Keep the TV keyboard outside the provider
    page. Leave challenge resolution, consent and account selection
    to the viewer. Pair physical approval with the intended app only.

  - **Offline evidence.** Before the change simulated XF86Select submitted
    the empty second form in `tests/visus-browser.py`. With Chrome 150,
    private Sway, the wake helper and Quickshell, the two-step dummy
    fixture now passes in both copies. Verified explicit button activation,
    a rendered selected key, discard, reopening, stale OK rejection and
    dummy insertion without submission. No provider page or account used.
    Both copies passed 45 Python tests in the apps, Core and overlays
    suites, including denied phone input and a changed window. Offline
    TV host build passed. Packaged Core and dashboard changes matched source.
  - **Display check.** Test the mask, focus ring, field visibility,
    Tab order and Back in the local fixture. No real sign-in is required.

  - **Local evidence.** Both copies passed `tests/visus-navigation.cjs`
    under Electron 42.5.1 and Xvfb, including two opens, visible bounds,
    hit testing, selected-key pixels and Escape. Both provider scope tests
    passed in each copy. In a separate private 1920×1080 Sway probe using
    the managed script, Core, the wake helper and offline Spotify pages,
    simulated OK → Back → OK yielded 0 / 0 / 0 selected-key pixels before
    and 8,714 / 0 / 8,714 after the fix on that layout. The offline TV host
    build passed and the packaged script matched both copies.
- [ ] Check saver wake from the sofa. The first burst should only
  wake the display, never select an app. Test the next intentional key
  separately and check return to the same tile.

  **Local reproduction and fix.** In private Sway, a
  stationary virtual pointer triggered a Qt visibility binding loop in
  AuroraSaver. Back left the clock visible. OK reached the Jellyfin launch
  stub underneath. This matches the report, though the TV host cause is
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
  check. Both passed on rerun. The local TV host build and Hyprland config
  check passed. These tests ran locally before the live follow-up.

  **Receiver validation.** Test the actual receiver privately.
  A short pulse is not a continuous hold; check press, repeats, release
  and cancellation independently. Avoid capturing unrelated keyboard
  input. Keep diagnostic counters local to the session.

  **Local dispatch checks.** The TV host build's German XKB map resolves
  evdev 353 to XKB 361 / XF86Select. With stubbed Hyprland functions,
  the Lua config registered that symbol for `visus-wake-key ok`.
  In private headless Sway the previously packaged helper and dashboard
  dismissed a visible clock, suppressed the repeat and forwarded only
  a fresh action to a stub. This exercised IPC directly, without sending
  keys or running a real Hyprland input event.

  - **Diagnostics.** Use the [receiver checks](../visus/SYSTEM.md)
    with a dedicated test device and a private session. A dashboard
    counter is not proof of physical input.

- [ ] Verify navigation and exit after approving a Spotify sign-in window.
  Make the sign-in session usable with remote D-pad/OK/Back and Home plus
  the on-screen keyboard, while preserving Google's security checks and keeping the
  persistent Spotify profile intact. Verify locally with fixtures; real
  Google sign-in and receiver behavior remain TV tests.
- [x] Provide a general-purpose browser in Apps with remote address and
  search entry, Back/Home and pointer fallback. Keep its profile separate
  from streaming apps and preserve Chrome sandbox and login protections.

**General browser review.** Apps → Chrome Browser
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
  at 115% text size. The offline TV host build passed and the four packaged
  runtime files matched the reviewed sources.
- [ ] **TV verification pending.** With G20S connected, launch from Apps,
  exit and reopen. Check address review, Back, Home, scrolling and air
  mouse under Hyprland. The Sway adapter simulates Hyprland bindings.
  Separate local startup probes reproduced the signal 11 issue described
  below with a preattached virtual keyboard, including a German keymap
  with and without a virtual pointer. The cause and relevance to physical
  hardware remain unknown. The passing suite attaches the persistent
  virtual keyboard after Chrome starts.

**Chrome controls, pending TV verification.** Chrome uses native focus order
(Down/Up), OK, Left for history and Right for a masked local keyboard.
Back cancels the Visus keyboard or menu first. Back on the page or Home
returns to Visus. Menu also offers scrolling, next tab and the pointer.
Spotify keeps its existing profile and physical approval. No debugging
or page scripts are added. **Apps → Chrome Browser** has a separate
persistent profile and local start page. Menu → Address or search is
exclusive to this launcher. Done fills the address bar. OK is separate.
The paired phone cannot operate either full Chrome session.

- **Exit and navigation follow-up.** Before the
  change, simulated XF86Back on the initial page left sign-in running
  because it only requested browser history. The old Home test called
  Core directly. Simulating a failed compositor command also reproduced
  loss of D-pad focus movement. The dashboard had cached the requested
  state before it knew the outcome. Neither finding identifies the actual
  cause on the TV host. No physical Home failure was reproduced locally.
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
    The host wake IPC test and offline TV host build passed. Packaged QML,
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
  and refusal to type after a process or window change. The offline TV host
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

- [ ] Check cookie dialog navigation in streaming apps
  with isolated fixtures and public pages. Make consent choices focusable
  and operable with D-pad and OK, preserving genuine user choice: never
  auto-accept, dismiss, alter consent or bypass provider controls. Test
  both acceptance and rejection without real account credentials, and
  confirm on Visus with the viewer.
  - **Local implementation.** Recognized top-level
    banners take priority over catalog keys on managed player pages and
    Spotify Accounts. Arrows focus visible choices. OK from outside moves
    focus into the prompt. A separate OK activates the focused choice.
    Menu → Next field / Previous field moves native browser focus once,
    including on YouTube. Toggle pointer is available in the browser menu.
    HDMI actions are grouped under TV controls. Jellyfin is unchanged.
  - **Consent during a transition.** A catalog poster or Preferences
    button can open a form that takes focus before its choices appear.
    In four fictional catalogs, both held and fresh OK used to submit
    that form while transparent or offscreen. With no exposed choices,
    OK on a recognized consent control now does nothing. Once visible,
    the focused choice needs a fresh OK. Guarded Chromium checks covered
    both transitions, ordinary arrows and an unrelated native form.
    This does not establish coverage of unrecognized provider prompts.
  - **Local evidence.** The offline Electron suite exercised Reject,
    Accept and Preferences on dummy Netflix, Prime Video, Disney+, Joyn,
    Spotify player and Spotify Accounts origins. These are sample banners.
    In private Sway the dashboard and Core moved focus both ways inside
    a sandboxed dummy frame and a separate OK activated Reject. 62 Python
    tests passed. The local TV host build included the new consent script.
  - **Public guest checks.** With disposable Electron profiles, D-pad keys
    reached both Accept and Reject on the Netflix and Spotify OneTrust
    banners. No public choice was activated. Prime Video, Joyn and YouTube
    yielded no matching visible banner during the check. Disney+ navigation
    aborted. Embedded frames and other origins retain native controls.
  - **Late consent during login.** A dummy Spotify
    Accounts banner appeared behind the open keyboard and stayed covered
    before the fix. The managed Spotify and Netflix keyboard now yields
    to recognized visible consent controls. Offline Electron tests covered
    the delayed banner, a hidden banner revealed by CSS, keyboard reopening,
    initial focus without activation and explicit Reject and Accept on
    dummy buttons. Both copies passed (standalone rerun on a separate
    virtual display after a concurrent Electron run stalled). All 77 Python
    checks passed in each repo and the final local TV host build passed.
    No live choices were made. Embedded and external prompts still use
    provider controls. This does not establish the cause of the original
    Spotify keyboard report or Google's rejection.
  - **Preferences and remote focus.** Reproduced a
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
    Visus TV host build passed. Packaged `core/consent.js` matched source.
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

**Sign-in:** Keep authentication security, credentials and existing
profiles intact. Test with fictional forms only. The viewer controls
all consent, account selection and real-device validation.

- [ ] Check opening the login keyboard after focus returns to the page.
  Use dummy input only; never log field values.
  - **Menu keyboard UTF-8 test (historical).** Menu → Search
    keyboard showed `qü` while the browser received only `q`. Under the C
    locale, wtype silently truncated text at the first umlaut. Core now
    uses UTF-8 for text entry. In both repos, `tests/visus-keyboard.py`
    drove Quickshell and Core in private Sway with simulated remote keys.
    Back cancelled, Type inserted `qüq` without Enter and reopening appended
    `ß` in an offline Electron field. All 61 Python tests and the local
    TV host build passed. This tested encoding, not field identity.
    The generic Menu keyboard has since been removed.
  - **Login opening.** On an offline Spotify login form, OK failed after focus fell back to the page
    body. OK now focuses the first visible login field and opens the
    keyboard in this case. Pointer clicks and text inputs marked for email
    are supported too. The UTF-8 fix above is separate.
    `tests/visus-navigation.cjs` passed in both repos with simulated
    Chromium keys and clicks, dummy email, password and code fields,
    dialog checks and native Enter handling on mock Google pages.
    The local TV host build passed. No device or account test was performed.
  - **Losing focus while typing.** On a dummy Spotify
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
    `test_netflix_login_keyboard_scope_and_order`. The offline TV host build
    passed and its packaged `login.js` matched both copies. This reproduces
    a missed OK locally. The original TV symptom and Spotify/Google
    sign-in remain unverified. No real accounts or provider requests.
  - **Verify with the viewer.** In the normal Spotify player, before Continue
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
- [x] **Public sign-in audit.** In disposable Electron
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
- [ ] **Verify Prime Video, Disney+ and Joyn on TV.**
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
    replying. Both copies passed on rerun. The local TV host build passed.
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
  - **Settings review.** Dashboard text entry includes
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
    control enabled, repeated OK could not save. A dedicated G20S hold
    can now confirm the reviewed address, with local F12 as a fallback.
    The private prompt fixture checked address edits, focus and watch
    loss, wrong replies and fresh approval. With phone control disabled,
    a separate OK was required. Only a command stub received the dummy URL.
    A disposable layout check fitted a 512-character address at 1080p.
    `test_request_purpose_matrix` checks six approval clients with
    disposable socket pairs: six matching replies, 30 wrong purposes,
    18 missing or truncated handshakes and a duplicate Save result.
    Each client must select its own
    socket and report readiness only after the handshake. No physical input.
    Real-device layout, server connection and physical approval are pending.
  - **Home Assistant.** OK on either setup field opens an address keyboard
    or a separate masked token editor. `tests/visus-settings.py` passed
    in private Sway in both copies. Back cleared the dummy token, Shift
    worked and Done returned to review. Repeated OK never authorized
    a protected save. Simulated F12 sent the dummy data over stdin to a
    stub, with no credentials in arguments. No Home Assistant connection,
    token creation or real configuration change was attempted.
    [Save only](../visus/SYSTEM.md#physical-home-assistant-save-confirmation)
    also accepts a fresh physical G20S hold after the prompt. Guarded
    `tests/visus-ha-save.py` checked the client and a simulated receiver,
    including a premature reply with delayed exit, a delayed wrong purpose,
    cancellation and separate F12. The fake command received exactly one
    intended Save per success. Receiver tests use synthetic evdev and
    clocks. Hardware, suspend on a real TV and service access remain untested.
  - **Wi-Fi.** Down in a new protected network's password field opens
    the masked keyboard. `tests/visus-wifi.py` passed in both repositories
    using a fake adapter and a stub in place of nmcli. Back cleared the
    dummy password. Spaces and punctuation worked. Done did not join.
    Only separate confirmation sent the dummy password over stdin.
    No network was contacted or changed. Test hardware later with a
    disposable network when connectivity loss is safe.
  - **Setup during reconnect.** Applications and Smart Home used the
    phone-access policy from when their panels opened. A replacement
    snapshot enabling phone access left OK able to save a dummy server.
    The open forms now require local approval on loss of Core status or
    stricter snapshots. A later standalone snapshot cannot relax the
    open form. Fresh standalone entry still allows explicit OK. The
    prompt test waits for the highlighted server row: with an 800 ms
    status delay, sending keys blindly reached the wrong command stub.
  - **Confirmation after focus loss.** Revoke all browsers and Forget
    Home Assistant both kept the first F12 armed while another app
    covered Settings. Both dialogs now clear that confirmation on focus
    loss. In private Sway with stub commands and a persistent keyboard,
    a single F12 after return did nothing destructive. Two fresh presses
    reached the expected stub once. Single-device pairing removal and
    physical-approval simulations also passed. No real accounts, devices
    or pairings were changed.
  - **Wi-Fi rescan during review.** Updating the same simulated network
    object from WPA2 to open still started the dummy join. Both copies
    now discard the draft on a changed name, security mode, saved state,
    adapter name or an in-progress connection at confirmation. Each
    negative check left the dummy consumer untouched. Fresh selection,
    editing and explicit confirmation still sent one dummy value on
    stdin. This validates the dialog, not the identity of an access point.
  - **Interruption checks.** Private Wayland fixtures in both trees cover
    reconnecting during Chrome and pairing holds, single and bulk browser
    removal, profile reset, server removal and masked token entry. Changing
    the selected Smart Home device details closes its old menu. A reordered
    list still targets the same entity. Wi-Fi Back returns through Network;
    Home leaves the keyboard directly. Mock Bluetooth checks cover a changed
    device, an interrupted code comparison and fresh approval. The in-memory
    agent tests also reject a queued reply after cancellation or release.
    No real pairing or server is needed.
  - **Keyboard still needed.** With phone access enabled, local F12 protects
    profile resets, Home Assistant **Forget server**
    and power actions. Removing all paired browsers needs F12 twice.
    Individual browser removal already supports a dedicated physical hold.
    Do not substitute ordinary remote OK for a local approval.
  - **Earlier validation.** All 69 Python tests passed in both repositories.
    The offline TV host worktree build passed. Its five changed dashboard
    components and the login script matched the source files byte for byte.
    Local previews at the largest text setting exposed a clipped URL key.
    The label now fits and pressing the scheme key twice keeps one prefix.
    Password and token keyboards show a character count. Individual key
    selections remain visible, so enter sensitive data privately. Local
    hardware approval remains a separate unresolved requirement.
  - **Phone pairing approval implemented locally.**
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
    - The offline TV host build passed. Packaged QML and receiver code matched
      the sources. Both socket units use mode 0660 and the TV approval
      group. The services have distinct entry points and read-only access
      to the selected device. No TV access or real pairing was attempted.

## 1. Finish Spotify Free and background playback

- [x] Use the [official web player adapter](../visus/core/spotify.js).
  Preserve Free-tier restrictions, ads and provider controls. Hide skip
  buttons for the generic advertisement marker without artist or album.
  Never infer that a particular track is entitled or skippable.
- [x] Keep the parked player and queue when entering Home or browsing
  folders. Use a fullscreen layer rather than tiling the browser.
  Keep [Now Playing](../visus/dashboard/NowPlaying.qml) narrow, with
  direct access to provider controls and fewer horizontal focus stops.
- [x] Search opens the on-screen keyboard. Back exits the field without
  discarding results. Tab and Shift+Tab release the old D-pad target
  so OK operates the focused provider widget, not a stale track.
- [x] [Chrome sign-in](../visus/APPS.md) requires local confirmation
  when remote access is enabled. Return to the app through a controlled
  browser close. Retain profiles without copying account data or cookies.
- [ ] Check continuity by ear, not just player state. With synthetic media
  check pause, queue order, transitions, volume and interrupted playback.
  Validate compact rows, large text, ad labels and unavailable controls
  with authorized users separately. Never record titles or private queues.

- [ ] Check the physical air mouse and keyboard on the G20S setup.
  Stop at any security warning. Do not reset the profile.

**Local Chrome approval implementation.** Phone-enabled TVs now have a
[physical confirmation path](../visus/SYSTEM.md#physical-spotify-chrome-confirmation)
in the worktree. Selecting Sign in with Chrome starts a private, single-use
check. The helper filters interface 02 for a new KEY_SELECT press and
release lasting 2–6 seconds within 15 seconds. The TV account has no raw
input grant. The socket accepts no client assertion of physical presence.
F12 remains a fallback. No change to pairing or other protected actions.

**Local evidence.** Synthetic hold sockets checked repeated OK,
wrong-purpose replies, cancellation and fresh approval. They do not
demonstrate physical presence.

- [ ] Verify the udev link, socket
  and TV group permissions. Run the negative checks above including phone
  OK and focus loss. Then tap OK, release, wait for the G20S prompt and
  hold physical OK for two seconds before releasing. Verify one Chrome
  window opens with no stray keypress. Test Google separately with the viewer.
  Keep profiles intact. Never bypass provider checks.

**Local sign-in checks.** Settings opens a separate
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

**Widget focus.** In a private 1080p Sway session,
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

**Phone playback across a switch.** The remote could show parked music
but close its replacement. A delayed Stop could also close music after
a film review ended. The six phone transport controls now require the
revision of the displayed player and Stop context. Older remotes must
reload. Guarded fictional tests cover matching labels, a queued tap,
interrupted pointer and keyboard presses, partial replies, re-entry and
old clients. Core checks both receipt and a wait on the media lock.
This alone did not bind the actual MPRIS recipient.

**Verified playback recipients.** With a current phone view but no Joyn
session, generic playerctl sent PlayPause to an unrelated fake player.
Excluding hidden Spotify did not prevent that. Core now requires the
launched process and a matching unique bus connection, including for
parked controls and held music correction. No fallback media key.
The [private bus check](../tests/visus-recipients.py) exercises exact
methods, unsupported operations, changed owners, disconnection, missing
replies, Stop and held music. These are synthetic processes. Verify actual
Chrome and Jellyfin packaging separately; child-owned sessions are refused.

- [x] Implemented pause-and-retain [audio handoff](../visus/APPS.md).
  In nested Hyprland a real Chrome playing a silent fixture paused before
  a second Chrome opened. Home restored the original process and position.
  An external Play request was re-paused. Local mpv exited naturally and
  Spotify stayed paused. No provider account or real film was used.
- [ ] Verify the same player survives a switch to another app and
  returns paused. A real playback check requires separate permission.

- **Local file return.** The offline `tests/visus-library.py --continuity`
  fixture exercises Classic and Dock with a temporary Core and fake players.
  Browsing leaves Spotify alone. Repeated OK during startup used to replace
  the player, and player exit sent the viewer Home. Keep the file selected
  after a normal or failed exit and retain the same paused Spotify session.
  A missing local player should not suggest closing Spotify.
  Holding the launch client before submission reproduced a file starting
  after Home. Both layouts now withdraw it, allow a fresh selection, and
  stop the foreground player rather than Spotify on Home.
  Home could also interrupt an external Play correction. Core now waits
  for the targeted pause without waiting on the guard's media lock.
  Synthetic tests cover delayed and queued Play, missing confirmation
  and watch disconnect. Only a confirmed paused session returns. This
  is process and control evidence, not proof of silence or gaplessness.
  A local file ending under Quick settings left a Stop button that closed
  the restored Spotify browser. Core now checks the menu's original player
  and role under the media lock. Synthetic tests distinguish foreground
  Stop from Close Spotify and replace one movie with another while menu,
  remote and handset commands wait. No command should cross that switch.
  Earlier checks before a fallback key could not establish compositor
  focus or rule out an earlier effect. Verified playback supersedes them.
  The former generic search draft could also survive a field change in
  the same player. See the Menu removal below.
  Queued Next/Previous field could reach Home after Spotify was parked.
  Synthetic tests now cover both directions, a replacement browser and a
  new focused panel. Keep native field movement on an unchanged page.
  Repeated Home and watch replacement did not replay OK, but a new file
  during reconnect reset the selection to the first row in both layouts.
  Track deliberate selections by file URL in the open folder. After a
  removal, require a fresh selection if other files remain. This is not
  file identity verification. In private Classic and Dock sessions the
  library fixture cycles three files through an empty folder, then moves
  19 pages into 102 items. It compares the full highlighted title against
  the isolated file rendering, checks the counter changes with a rescan
  and verifies the exact OK request before and after the change. A one-page
  short negative control failed the title comparison as expected.
  Separate disposable probes distinguished spaces and literal percent
  encodings, a hash sign and case variants. In `--continuity`, the file
  disappears (Classic) or changes extension case (Dock) while the simulated
  player covers Home. Check the removal notice, no selected row and no
  launch request on OK. Down selects a visibly different title; a fresh
  OK starts only that file. A file delayed before submission could also
  start after Quick settings, Smart Home or another app took over. The
  private fixture covers all three interruptions, Back, watch loss and
  a passive notice. Check the original title and exact fresh OK request.
  After submission a queued file could still replace a new player or
  start after Home. Core now rechecks both player identity and completed
  handoffs under its media lock. Synthetic tests include simultaneous
  file starts, natural exit, switching folders, Stop, Home, another
  app launch and ordinary lock contention without a handoff.
  Quick settings could also appear and disappear during that wait. Core
  now rejects a new file while a dialog holds focus or if a dialog took
  focus during the wait. Passive notices and fresh starts after expiry
  remain usable. A matching PID alone also let a waiting widget action
  cross into Music. Recheck the original handoff and dialog state for
  widget commands; verify fresh controls on the same paused session.
  Delayed dashboard clients also duplicated OK or sent a command after
  navigation. Track one pending media client and let Stop replace a
  pending toggle. Exercise folder changes, incoming offers, replacement,
  reconnect, Back and loss of skip controls using private fake MPRIS.
  The screensaver, Home and opening Spotify now withdraw the pending
  client too. Test the rendered saver, repeated wake OK and a fresh press.
  Core could still start a late file or close an active offer after
  sharing took focus. Exercise all three receivers, including an open
  and close between media lock release and the next waiting task.
  Verify widget Stop cannot dismiss photo approval and dashboard media
  waits for phone power confirmation to clear. These are synthetic
  requests with no real sender, player, approval or power action.
  When another controller pauses first, a delayed toggle can become a
  Play command. Withdraw a pending toggle on a player state change.
  The private MPRIS fixture covers both directions, a same-state title
  change, explicit Stop and fresh input on Home and Now Playing. This
  only covers commands that have not yet reached Core.
  Once in Core, a queued toggle could still invert the requested state.
  Send the direction shown by the widget rather than a toggle. A private
  two-player MPRIS test with playerctl received Pause and Play on the
  intended instance only, including when already paused or playing.
  This tests command delivery, not actual Spotify playback.
  The phone could repeat a held arrow behind a power dialog. End active
  gestures on entry to power, sharing or Forget pairing. Keep ordinary
  ordered presses, including Pause before Home, distinct from repeats.
  A desktop MP4 check that completes after a dialog opened and closed
  must not reopen file review. Exercise a fresh drop afterward.
  Check stale touchpad release and late file errors too, then a fresh
  tap. A stale file input could deliver a delayed selection into the
  next dialog. Use a new input per click, discard interrupted requests,
  and bind picker results and desktop Send to the same pairing. Synthetic
  browser events cover cancellation, replacement, blur, a different
  pairing and successful fresh photo/video sends. No native OS picker
  was opened. Suspend old controls while a new pairing link resolves;
  test rejection, malformed response and successful replacement with
  disposable browser storage.
- [ ] Verify natural file completion, external Play requests and absence of
  audio overlap. Neither player nor audio graph state proves silence.
  Incoming phone video still requires stopping Spotify.

## 2. Simplify Home and finish the screensaver

**Home and Settings.** Dock and Classic use the local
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

**Current.** A near-black dashboard with mint focus,
a violet and teal wave that follows the selection, and a quieter background
behind Settings. Classic remains the default. Settings → Display offers
Dock, solid black wallpaper and an option to turn interface animations off.
The existing layout, wallpaper and shortcut values still work.

Use generated artwork and fictional playback metadata for layout
checks. Keep recordings and deployment screenshots outside the project.

Changing the timeout on a running Quickshell 0.3 idle monitor could lose
idle notifications in QML. Each supported saver delay now has a fixed
monitor and only the selected one is enabled on eligible screens. The
original 300 ms guard was superseded by the wake fix above.
In the local one-minute test, two rapid OK events woke Home without
opening Watch. A separate OK then opened Videos.

- [x] In private Sway, `tests/visus-saver.py` selects the second shortcut
  before sleep. After repeated OK or Back, only a new OK launched that
  shortcut in Classic and Dock with motion on and off. The test passed
  at 1920×1080 and on a temporary 3840×2160 virtual output. A temporary
  change resetting Dock focus to the first icon failed this test.
- [ ] Confirm the highlighted tile visually after a physical G20S hold
  on the TV host. Compare Classic and Dock with motion on and off and measure
  GPU load on real 4K hardware.
- [ ] Repeat the focus routes on the TV host. Check the last quick-menu action
  for overscan, read the Settings descriptions from the sofa and try held
  arrows with animations on and off.
- [ ] Compare both layouts from the sofa on the TV host and choose the default.
- [x] Dock → Down opens the existing Apps grid at Videos. Music, Receive
  photo and Receive video follow on the same row. Quick launch is below.
  In private Sway, `tests/visus-dock.py` opened both fixture files, checked
  receiver requests and restrictions, and returned to the original custom
  pin. Core was stubbed; no actual transfer or device playback was tested.
- [x] Home Quick settings now has Smart Home alongside Settings. In
  private Sway, a synthetic configured home started on All rooms and
  waited for a separate OK before issuing a stub command. Settings
  restored Audio after Back but not Power. The TV controls submenu
  returned to Quick settings without sending an HDMI command.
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
- [ ] On the TV host, run an extended idle test with music. Check the moving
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
  Verify real signed-in pages with the viewer rather than treating fixtures as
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
the original poster. Check actual carousel controls and held Back on the TV host.

In a short scrolling panel, centering a poster hid its top 24 pixels
under a sticky header even though the center was clickable. Visus now
allows room for a pinned header at the top of the panel when the link
fits below it. The four offline catalogs check Right to a clipped end
poster, Down to a shorter row, one OK, Back and Up to the original
column. They check the outline, poster edges and click count, not just
which link has focus.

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

- [ ] Repeat that sequence with the G20S on each signed-in TV host catalog.
  Check whether the provider exposes a usable left menu, whether Back
  reloads the document and whether the same poster remains highlighted.
  Verify account flows, playback controls and DRM separately on the TV host.

| Open task | Provider-specific work |
| --- | --- |
| [ ] Netflix | Check profile selection, language dropdowns, carousels, episode selection, next episode and playback menus. |
| [ ] Prime Video | Separate included titles from rentals and purchases. Test detail pages, season selectors and X-Ray. Never automate a purchase. |
| [ ] Joyn Austria | Make live channels, guide, catch-up and on-demand rows navigable. Check regional availability and return from ads. |
| [ ] Disney+ | Test profile/PIN screens, brand hubs, consent dialogs, continuous rows and audio/subtitle selection. |
| [ ] YouTube | Guest playback, relaunch and seek hints checked on the TV host. Account pairing and queue remain untested. |
| [ ] Jellyfin | [Saved Desktop preference regression](../tests/visus-jellyfin.py) passed. Subtitles verified on the TV host. A historical profile upgrade remains untested. |
| [ ] Spotify Free | Complete the background, search and Now Playing checks in section 1. |
| [ ] Local video and music | Library and mpv checks passed offline. Confirm actual files, audible output and local playback handoff on the TV host. |

[Local library tests](../tests/visus-library.py) use 102 files each in
Videos and Music with a stub Core. Up/Down moves one row, Left/Right moves
five. The first file arriving in an open empty folder gets focus without
starting playback. Rapid movement previously left the viewport showing
rows 11–15 while OK targeted 32. The packaged dashboard now keeps the
highlight visible at virtual 1080p and 4K. These checks do not decode
media or modify the TV host's libraries.

[Local playback tests](../tests/visus-playback.py) use real mpv 0.41.0
with software decoding, a virtual display and silent output. A 60-second
H.264 fixture with keyframes 20 seconds apart reproduced a 20-second
jump instead of ten. Both the installed input bindings and Core IPC now
request exact seeks. The test checks the rendered blue frame, pause,
both directions, session-only video resume after Home, Back and Stop,
reset after completion or changed modification time, WAV decoding and
restart, and recovery after an unreadable movie. In a separate isolated
Chrome test, natural mpv exit restored the parked player still paused.

**Jellyfin acceptance checks.** Keep the native TV navigation.
Verify poster focus after returning from details, playback, Back and
relaunch. Check seek, pause/resume, distinct subtitle cues and clearing
between cues using generated media. Verify sound by ear rather than
assuming that active links mean audible output. Do not retain account,
library or playback details.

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
Do not infer a TV host decoder fault from these headless results.

Chrome 150.0.7871.100 in a disposable Sway session opened the YouTube
TV guest interface. Its native keyboard found results for "cad".
Right, Down to Shorts and Up restored the second result. Back restored
the query, then returned to YouTube Home. After Home and relaunch the
guest session remained, but the picture shifted right on Sway. A local
color test reproduced a 487-pixel left gap at 1920×1080 despite a
fullscreen window. It did not reproduce under nested Hyprland at
1280×720. The offline `tests/visus-browser.py --youtube` check covers
both picture edges and simulated receiver keys under Hyprland.

**YouTube acceptance checks.** Use the native timeline. Generic
ten-second seek controls can pause instead of seeking even when the
player advertises seek support. Check Pause → Up → Left/Right → OK and
Back to the same result. Pairing and queues require separate checks.

**Clipped links.** The offline Electron fixture reproduced OK activating a
hidden selection after a horizontal scroll. For Netflix, Prime, Disney+
and Joyn it now checks that the ring disappears, OK reveals without opening,
held OK stays inert, the next press opens once, and a new modal blocks
background activation. The first arrow enters the modal without ranking
buttons against the background link. Hiding it restores the opener even
when Chromium keeps focus on its hidden child for one layout pass.
Both copies passed with synthetic provider pages.

**Details over a moving shelf.** Closing an in-page panel after it reset
the carousel left focus on an invisible link. Back now reveals and
hit-tests the same D-pad poster before restoring focus. The offline
fixtures check one fresh OK to reopen, and no scrolling back to a
reused link, a different page or over the site's own focus choice.

**Changing catalog rows.** The offline Electron fixture reproduced a
stationary outline after a shelf insertion, lost focus on a rebuilt row
and OK following a recycled poster link to a different film. On all four
synthetic catalogs, the outline now follows the focused poster, including
an insertion inside a nested scroll area. A synchronous redraw can recover
a unique matching URL within the replacement. For a one-for-one section
replacement without that URL, Visus tries the previous column instead.
An unfamiliar destination needs a fresh OK. Held OK stayed inert, the
next press opened once and Back restored the new title. Site-directed
focus and a new history entry took precedence. This does not establish
identity for duplicate URLs, delayed replacements or changes in a site's
click handler behind an unchanged URL.

**Slow refresh while holding OK.** After a poster disappeared, Chromium
clicked a newly focused Retry button during the loading screen. Links
in the next row received repeats too, without native clicks. The existing
keydown handler now consumes catalog repeats from that poster press even
after its outline is gone. It doesn't wait for the row or pick a duplicate.
The synthetic browser test separates removal and insertion by rendered
frames. It checks no focus, focus on Retry, and focus on a new link with
either the same URL or another URL. Release, Right and a fresh OK must
activate exactly the highlighted occurrence once. This covers Chromium
autorepeat, not hardware that sends separate presses.

**Details autofocus.** A synthetic native details dialog opened by
poster OK put focus on its Summary button. Two repeats of the original
press clicked it twice. Visus now blocks those repeats on a focused
dialog button outside a form. A new press in the dialog retains native
activation, including its own repeat behavior. The fixture checks the
click sequence and Escape returning focus to the poster. This is separate
from the case where a dialog leaves focus in the background.

**Back to a rebuilt shelf.** On all four synthetic catalogs, another
shelf returned first with the same film. Back selected that copy and
Right went to its neighbor. Visus now matches the URL within the original
section ID instead of counting copies in page order. A missing shelf can
still load during the existing wait. A repeated section ID or multiple
matching posters in that section stop restoration. Without a section ID,
the URL must be unique among recognized posters both before and after Back.
The fixture checks the outline, Right, and one deliberate OK, as well as
site focus and an arrow during the rebuild. No automatic activation.
This assumes stable section IDs; it cannot detect a provider reusing an
ID and URL for a different occurrence or see shelves not yet mounted.

**Search field replacement.** A synthetic live search replaced the input
while inserting a letter and focused its submit button. A repeat of the
typing press submitted the form. The search keyboard now consumes that
repeat without retaining a draft or taking focus back. The four offline
catalog fixtures check replacing and erasing selected text, Back and
replacement with focus on the page, a same-ID input or Search. Only a
fresh press submits, and reopening the keyboard starts a new edit.
This tests the in-page catalog keyboard, not the separate Menu overlay.

**Results arriving after Back.** When the whole result row appeared
below a scroll panel, Down stayed in the Joyn query or landed on the
middle Disney+ poster. Both now prefer a visible result and otherwise
try to reveal the first card on Down. Loading results alone never moves
focus. The four offline catalogs check the query, outline, Right and
Up to edit again without opening a title or submitting. The two wide
search fixtures also leave Down to the site's expanded suggestions.

**Menu → Search keyboard removed.** In an isolated browser with two
fictional search fields, the Menu keyboard still attempted to type after
the original field lost focus, was replaced with a copy or yielded focus
to the other field. The test intercepted the attempt before sending text.
The menu entry, draft, Type writer and `handset.type` action are gone.
Use **OK** on a recognized search box to open the in-page keyboard.
The private Menu check covers dismissal without edits and movement
between embedded fields. Server editors now use an address-only board.
The phone's separate focused-window text input is unchanged.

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

**Screen deadline and processing cost.** A synthetic delayed file flush
could republish a completed frame after the five-second stall deadline
or the 15-minute limit. Core now checks the clock again at publication,
removes both files and returns 410 without announcing a new image.

On the development PC, direct receiver calls with 960 × 540 RGB and
96 KiB chunks used native zlib. Five warmups and 50 samples per case,
with precompressed data, no network or renderer and the rate gate reset:

| Frame | Median CPU ms before → after | Wall p95 ms before → after |
|---|---:|---:|
| Solid | 5.65 → 5.42 | 7.19 → 6.11 |
| Seeded noise | 1.05 → 1.06 | 1.21 → 1.30 |
| Repeat | 0.002 → 0.002 | 0.001 → 0.001 |

Both PPM outputs matched the input pixels. Peak process RSS including
the fixture was 52,408 → 52,480 KiB. These are spot checks, not a
speedup claim or TV host measurements. No evidence here justifies a Rust
replacement or additional process for a four-frame-per-second preview.

**Screen revocation · local check.** The [loopback test](../tests/visus-screen.py)
removed two disposable pairings during a synthetic canvas presentation.
Removing the other browser preserved the picture and the next frame
acknowledgment. Removing the sender cleared the TV image and temporary
file, ended the browser track and cleared its local pairing. An online
event did not restart capture. Both copies passed. This exercises Core
directly, not the physical confirmation or a real desktop picker.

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
virtual 4K. Real browser permission UI, portals, PC-to-TV host Wi-Fi,
latency, display quality and resource use still need hardware testing.

**Desktop file sending · local check.** The paired browser now has a
wide-screen drop zone and picker with a local review step. Electron
tests covered cancellation, wrong index placement, multiple files,
waiting for approval, ordered MP4 slices and Stop. A separate generated
H.264 clip (635,449 bytes) arrived byte-for-byte at the intercepted
endpoint; the same clip with a trailing index was refused locally.

**Sender verification.** Test phone and desktop independently with
a generated still image and silent fast-start MP4. Pairing and selected
file transfer do not establish that the screen chooser or mirroring works.
Leave screen selection to the owner; never record a private surface.

**Keyboard-free approval · tested offline.** For a photo or video offer,
tap OK, wait for the TV prompt, then hold physical G20S OK for 2–6 seconds
and release. F12 remains available. Phone OK can start the check but cannot
complete it. The [private dashboard test](../tests/visus-share-approval.py)
covered both media types, repeated OK, wrong-purpose replies, replacement
offers, cancellation, retry and F12. The packaged dashboard passed at
virtual 4K. These checks used a simulated receiver socket, not a paired
phone or the TV host's USB receiver.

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

**Selected video · local prototype.** [Send video](../visus/remote/README.md#send-video-experimental)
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
exercise a physical sender, speaker, Wi-Fi or TV host playback.

**Protocol choices.** Browser [file slices](https://developer.mozilla.org/en-US/docs/Web/API/Blob/slice)
fit the existing paired transport. For live sharing, [display capture](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getDisplayMedia)
requires a fresh user choice. Check audio separately. Compare
[Android capture](https://developer.android.com/media/platform/av-capture),
[AirPlay](https://support.apple.com/en-us/102661) and
[Windows Miracast](https://support.microsoft.com/en-us/windows/hardware/display-graphics/screen-mirroring-and-projecting-to-your-pc-or-wireless-display)
on the viewer's specific devices. [Google Cast](https://developers.google.com/cast/docs/overview)
requires a compatible receiver. No discovery, mirroring or Cast endpoint
is enabled for third-party protocols. Do not accept arbitrary DLNA playback URLs.

- [ ] Inventory senders: Android phone, iPhone, tablet, Linux laptop and
  Windows PC. Record desired media, OS versions and which devices can be
  tested. Start with a local photo or video from a paired phone.
- [ ] Test photos over real Wi-Fi from Android and iPhone. Check portrait
  orientation, HEIC export, cancellation, phone sleep and reconnecting.
  Verify that short taps alone never approve and Back cancels on the TV host.
- [ ] Verify a short selected video from each requested PC and smartphone
  after resolving pairing. Test codec failures, audio sync, long clips,
  real Wi-Fi throughput, interruption, sleep, revocation and decoder limits.
  Confirm the player exits, originals remain intact and music never overlaps.
- [ ] Compare browser WebRTC sharing, AirPlay receivers, Miracast and
  DLNA against actual sender support, audio, latency and Wi-Fi hardware.
  Check Wi-Fi Direct coexistence with the TV host's LAN connection. Publish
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
No live model or TV host test of the external invitation. Never pass the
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
does not automatically send requests to Actuarius. Test on the TV host for frame
pacing, power use and sofa readability before treating it as finished.
The private 1080p and packaged virtual 4K checks covered all four rows,
details and Back during the staggered entrance. The orbit moved at
100% text size with animations on and stayed still at 80% with them off.
The packaged one-time HTTPS suggestion flow still passed separately.

**Queued Picks.** With a stalled subscriber, an expired row used to
leave Core with its original 30 seconds and all titles intact. Both
copies now recheck before writing. Local and paired loopback WebSockets
received no stale title, a reduced time for a current row, and only the
selection IDs for a superseded revision followed by its replacement.
This does not recall bytes already written to a socket.

**Picks across sleep.** With 125 ms awake and 31 seconds asleep, Core
previously reported 29,875 ms left and accepted a selection. Paired clock
tests now reject it, retain 19,875 ms after a shorter ten-second sleep,
and reject the exact cutoff. The guarded dashboard checks the same
absolute deadline across Details, reconnect and keyboard or pointer input,
including local More. See [the fixture](../tests/visus-picks-expiry.py)
and [clock setup](../visus/SYSTEM.md#offline-keyboard-checks). The tests
do not establish physical suspend behavior or what the TV displays first.

**External Picks text.** The 120-character test title was clipped even
in details. The external detail panel now grows to fit wrapped plain
text. [The isolated rendering test](../tests/visus-picks-text.py)
checks 120/100/200-character title, metadata and reason fields, including
literal markup, at 100%, 90% and 80%. Spaced wide words could still
force six title lines or nine reason lines. The external labels now
reduce their own font only when needed to fit. All six combinations
passed in both copies. The offline illustrated layout remains separate.
These checks cover the fixture font, not every script.

- [ ] Connect opaque artwork IDs to a trusted poster source, never model-supplied
  paths or URLs. Test the illustrated fallback, long text and empty results.
  Verify focus return over real players on the TV host.

**[Actuarius companion trial](../visus/OVERLAYS.md#actuarius-companion-trial).**
A disposable Relay, Pi with simulated provider responses, private review
fixture and real loopback TLS receiver passed in a network namespace.
Separate packaged dashboard run: four cards, second card details, Back
twice, no launch. Changing the paired audience invalidates a pending grant.
No live provider, personal room, real approval or TV host delivery. The library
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
No permanent service, LAN broker, live model, or TV host request test.

**One-use private WSS link.** The TV can now issue a scoped broker ticket
via its Unix socket. The optional computer-side check consumes the ticket
from a private pipe without contacting a model or sharing a row. Packaged
Core and a separate checker process passed on an isolated private IPv4
address using both the generated LAN root and trusted server certificate.
Packaged Ask AI → WSS → disposable Relay/Pi with simulated replies →
review fixture → HTTPS → details and Back passed. Separate Xvfb checks
covered the two owner dialogs.

**Connection-only acceptance check.** Use the independently trusted
TV identity and one-use private handoff. The checker should receive one
mood, decline it, clear the offer and return to offline browsing without
a provider request or delivery. This is not enrollment.

**Relay boundary · offline draft.** [Synthetic messages](../visus/companion/films.md)
separate mood, readiness, audience binding, approved release and receipt.
Only the cards object passes the TV API. Core caps a late review grant at
the original selection deadline. This does not enroll a TV in Relay.

**Visus adapter · synthetic Relay only.** An injected channel now drives
one request through the real WSS broker and HTTPS receiver. Packaged
Dock → Unwind → synthetic release → second card → Back passed in an
isolated compositor. Fixtures cover refusal, lost receipt, stale audience,
logout, TV withdrawal and expiry. Do not substitute demo credentials.

**Private review layout.** The first prompt extended beyond a 480 × 320
virtual display even though the second prompt could not fit. Both now
decline below 664 × 516 before asking for a turn. In both trees, the
[Tk fixture](../tests/visus-review.py) fit the controls at that minimum
and exposed all 32 fictional browser labels and four full-length cards
in a scrollable review. Scrolling back up cleared confirmation. These
isolated Xvfb checks do not authenticate the reviewer or involve Relay.

**Offer expiry and offline recovery.** A synthetic key arriving after
the 90-second deadline but ahead of the timer callback used to start a
new 210-second review. Core now refuses it, clears the offer and closes
the socket without sending a mood. Loopback tests also checked a revoked
browser, a fresh audience and expiry during a card upload. Both trees
passed 106 Python tests. Private Wayland checks at 100% and 80% kept the
same mood and opened offline details after broker loss, without retrying
or carrying Ask focus over to a replacement broker. At 80%, closing
the simulated Core watch mid-request also caused one withdrawal.
Offline films opened before a fresh snapshot and remained usable
after it, with no replay. See the [standalone checks](../README.md#offline-dashboard-checks-without-relay).

**FC1 · joint offline fixture.** [The joint test](../tests/visus-films.py)
uses Relay's disposable socketpair enrollment and private test session
with Core's loopback WSS and HTTPS endpoints. Logout, revocation or TV
Back at either approval sent no cards. Back also invalidated late owner
decisions. Both approvals delivered the exact fictional row once and
Relay received the matching receipt. Per Visus copy, these seven disposable
checks are separate from the three offline Relay binary checks with fake TV
delivery. Relay's `tests/film_fixture.py::adapter_orders` exercises the
Python channel and adapter with a synthetic peer and fake POST: two stages
× three callback orders × twelve outcomes = 72 cases, zero POSTs. The
earlier 66-case count predates timeout coverage.
This tests neither a production enrollment nor a live provider.

- [x] [Disposable owner walkthrough](../visus/companion/films.md#walk-through-both-interfaces):
  real Quickshell, Core and the Relay film fixture with authenticated browser
  enrollment and separate Ask and Show decisions. Automated clicks, fictional
  answers. Eleven scenarios include Stop, losing TV focus or the reviewed audience.
- [ ] Bind both decisions to a production Actuarius owner session.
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
**[TV prompt priority](../visus/OVERLAYS.md#tv-prompt-priority).**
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

- [ ] Repeat on the TV host with the physical remote. Check wireless prompts,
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
and the default development shell passed with the pinned nixpkgs.
The packaged client and checker completed a disposable local ticket
handoff and refused file output. The same Python source test passed
without a Nix invocation; no separate non-Nix distribution was tested.
This is not a full TV host system build.

- [ ] Verify [phone pairing](../visus/CORE.md) over home Wi-Fi on Android
  and iPhone, including certificate trust, installed PWA storage, expiry,
  revocation and reconnection. Keep host-specific TLS and firewall rules
  in the deployment configuration, outside this project.
- [ ] Check cancellation, short taps and repeated phone OK on the TV host.
  Never bypass TLS warnings or let network input authorize a pairing.
- [ ] Verify [single browser removal](../visus/remote/README.md#remove-one-paired-browser)
  on the TV host with a disposable pairing only. Local tests used two test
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
  G20S receiver on the TV host. Verify that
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
  `python3 -I -B tests/visus_display.py tests/visus-music.py` for music → Home → manual saver → wake.
  Add `--idle` for the one-minute Wayland idle test. Both require Python
  with dbus-next, dbus-daemon, Sway, Quickshell (qs), grim and wtype.
  Run `python3 -I -B tests/visus_display.py tests/visus-prompts.py --picks-clock "$clock"` for prompt priority and demo Picks
  dismissal. Physical inputs still need testing.
- [x] Interrupt an approved photo in the private Wayland dashboard:
  `python3 -I -B tests/visus_display.py tests/visus-screen.py --photo` uses the music test dependencies
  plus aiohttp and OpenSSL, not a browser or a real player. Use the isolated
  loopback environment in the [test instructions](../README.md#checks).
  Home and removal of the sending browser both removed the partial file
  before the last request resumed. Late chunks failed with 410 and 401
  respectively. An incoming approval blocked Picks. The same Dock pin
  regained focus, arrows worked and the mock player's progress advanced
  without any playback command. Replaying a dismissed image event with
  the Core queue check disabled trapped focus; the guarded version passed.
  This tests synthetic pixels and playback state, not audible continuity.
- [x] Cancel and reopen a receiver while reading the initial offer. The
  old request could previously put a new session into approval. The
  loopback photo, video and screen cases now reject the old request with
  409, keep the receiver waiting and accept a fresh offer.
- [ ] Compare the reusable app with the TV host copy before release. Establish
  a reviewed repository remote, version pin and rollback plan before
  switching the NixOS host to consume this repo. Preserve TV host-specific
  configuration. Build the target system separately; deployment requires
  explicit approval.
