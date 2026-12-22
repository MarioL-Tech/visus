# Visus dashboard

The Nix launcher sets `VISUS_LOGOS` to a local directory built by
[`logos.nix`](../logos.nix). It fetches hash-pinned images from the
providers' sites and Jellyfin's branding repository at build time. The
dashboard makes no network requests for logos. Direct Quickshell previews
without that environment variable use the built-in approximations.
If an upstream file changes, verify the new artwork and source before
updating the hash. Service marks belong to their respective owners.

The [TV session](../../README.md) runs `shell.qml` as `tv`. Use the arrows and
Enter, Back (Escape or Backspace) and Home. On Classic, press Up from the main
cards for the music widget (if present), then Up for the navigation bar.
Press Down for quick launch. Move right to the volume controls
or down again for power. Network status comes from NetworkManager, not an
Internet reachability test. Volume controls operate on the default audio sink.

**Settings → Display → Home layout** switches between Classic (default)
and Dock. The dock has the same six pinned shortcuts, then Apps,
Smart Home and Settings. Use Left/Right and OK. Apps includes local videos
and music. Audio and Power are under Settings. Back returns to the dock.

Home keeps Spotify running. Press Up to reach the music widget, Left/Right
to select the track, play/pause or close, and Down to return. Select the
track for fullscreen Now Playing. Left/Right moves between supported
controls and Open Spotify; Back returns to the widget. With no media
session, selecting Spotify goes straight back to the official web player.
Artwork and progress depend on Chrome's media session. Starting another player
closes Spotify. The screensaver can show the current track on a shared TV.

Menu opens the quick settings sidebar over the current app. Use Up/Down
to select, Enter to activate or Back to dismiss without leaving the app.
Home and Settings close the active app except Spotify. The playback section is shown only
while a player is open. The volume readout shows Visus audio, not TV volume.
Core identifies its own menu by overlay ID. Ordinary interactive overlays
retain their original grid or list navigation.

- **Watch / Listen** and **Apps → Videos / Music** list supported files directly in
  `/home/tv/Videos` or `/home/tv/Music`. Supply readable local files separately.
  No media is copied or downloaded. Arrows select a file and Enter opens mpv.
  Enter pauses, Left/Right seek ten seconds, Up/Down adjust player volume,
  and Back or Home quits playback and returns to the dashboard. Use
  Apps → Quick launch to change shortcuts.
- **Jellyfin** opens Jellyfin Desktop in fullscreen TV mode. Enter the address
  of your existing server in Settings → Applications or sign in on first launch.
  Use Home to exit, or Super+Escape if the client gets stuck.
  Everyone using the TV shares any login saved under the local `tv` account.
- **Settings → Network → Wi-Fi** scans on entry. Choose a visible network and confirm
  with OK. For a new WPA personal network, press Down in the password field
  to open the TV keyboard. Use Shift for capitals and #+= for punctuation.
  People watching can see the selected keys. Back clears the password from
  the TV keyboard. Done returns to the masked field. Check the network and
  press OK separately to join. A physical keyboard still works in the field.
  Leaving the panel before confirmation discards the password draft.
  Back from the prompt cancels and keeps the selected network. Back from
  the Wi-Fi list returns to the Wi-Fi row in Network; Back again returns
  to the Network tile. New profiles are private to `tv` in NetworkManager.
  Existing saved profiles are reused, not edited or deleted. Keep a working
  system-wide profile for SSH before login. Switching networks or disabling
  Wi-Fi can disconnect SSH. Hidden or enterprise networks need admin setup.
- **Settings → Bluetooth** discovers accessories while open. Choose a device,
  check its address and confirm pairing. Compare codes when prompted. Select
  a paired device to connect or disconnect. Right opens the removal prompt;
  Back cancels. If the device details change during review, select it again.
  Leaving the panel cancels a pending code comparison. Start pairing again
  and compare the new code. This cannot undo a completed pairing.
  No automatic trust, incoming
  pairing agent or global discoverability is enabled. Devices requiring PIN
  entry on the TV need separate setup. Use Change output for paired speakers.
- **Settings** previews display modes, toggles mute and cycles audio sinks.
  Display and power actions report failures; logind may deny power actions,
  for example when other sessions are open. Press Enter twice to confirm a
  restart or shutdown, or Back to cancel. With phone access configured,
  use local F12 instead of the second Enter. The same key protects revocation,
  profile resets and HA configuration. For the [Jellyfin server](../APPS.md),
  review the address, tap OK, wait for the prompt, then hold physical
  G20S OK for 2–6 seconds and release, or use local F12. For
  [phone pairing](../remote/README.md), use a fresh physical G20S hold
  after the connection check or local F12.
- The launcher uses [Core](../CORE.md). Keep
  compositor shortcuts in `../hyprland.lua`. Do not test power actions on
  a development computer with the real systemctl.

The session packages this directory together: `Panel.qml` draws focus and
surfaces, `Glyph.qml` provides vector icons and `aurora.jpg` is a cropped
mountain backdrop from the supplied design reference.
