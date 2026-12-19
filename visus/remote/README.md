# Visus Remote

Open the TV's private HTTPS origin in a current mobile browser. Use a certificate the phone trusts, and dedicate this origin to the remote: all JavaScript on it can read the stored bearer token. Never expose the remote on public networks. Serve `index.html` at `/` and serve the JS, CSS, manifest and icon assets from that same origin. Do not serve tests. The TV remains responsible for authorization and power confirmation.

Scan the TV's QR code with the phone's camera. The page consumes the one-time pairing fragment, removes it from the address bar and remembers the returned token in browser local storage. Do not share links or pair on shared phones. Use the browser's Install or Add to Home Screen command. If the installed app uses separate storage, copy **a fresh QR link** from your camera without opening it and paste it into the installed app. Forget pairing clears only this browser; use the TV's revoke option for a lost device.

For the touchpad, first use **Home → Menu → Toggle pointer** on Visus.
Repeat to return to D-pad mode; typing and arrow keys work in either mode.

Tap **Touch & type** to move the pointer, tap to click, or send text to a focused TV field. The text field is visible; do not use it for secrets. Apps determine which input and playback controls they support. Only the public UI shell is cached. A network connection is required; the remote never replays requests after reconnecting.

## Connecting

The TV listener is disabled unless private HTTPS is configured. See
[Core setup](../CORE.md#optional-private-phone-access) for address, certificate,
DNS and firewall requirements. Use Settings → Phone remote → Pair phone,
then press F12 on the TV keyboard. Codes expire in 90 seconds; leaving the
screen cancels the link. Never accept a certificate warning.

The phone shows the active application and local audio level, not TV volume
or the title of a streaming video. It checks every five seconds when visible
and idle. Hold arrows or volume steps to repeat. Menu opens the TV sidebar;
Back dismisses it. Power requests require F12 at the TV. No microphone,
third-party scripts or remote relay are required.

## Send one photo (prototype)

1. On Visus, open **Apps → Receive photo**. This opens a 90-second window.
2. On the paired phone, open **Apps → Send photo → Choose photo**. Select
   one JPEG or PNG up to 20 MiB. Keep the screen awake and this page open.
3. Check the sender IP and image dimensions on the TV. Press **F12 on the
   TV keyboard** within 30 seconds to accept, or Back to decline. The
   phone's OK button cannot approve the offer.
4. Press Back on the TV or **Stop showing** on the phone to dismiss.
   The TV closes it automatically after five minutes.

The browser prepares an RGB image up to 1920 × 1080. It sends dimensions
first and pixels only after approval. The original file, filename and EXIF
data stay on the phone. Content visible in the photo is visible to anyone
watching the TV. If disconnected, a partial transfer expires within 60
seconds; a completed image stays visible until dismissed or timed out.
This does not mirror the screen or send videos. Android and iPhone testing
is still needed. If the phone only offers HEIC, export a JPEG first.

## Local smoke test

With Electron and Xvfb available, run:

```sh
xvfb-run -a -s '-screen 0 1280x1024x24' electron --ozone-platform=x11 --force-device-scale-factor=1 test.cjs
```

The test uses an isolated browser session with mock HTTPS responses. It checks
pairing, persistence, button hit targets on three screen sizes, held keys, status
feedback, gestures, power cancellation, invalid links and revocation. Test installation,
physical touch, trusted TLS, connectivity and playback on the actual devices separately.
