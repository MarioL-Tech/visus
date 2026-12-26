{ config, pkgs, ... }:
let
  # Only reviewed runtime files belong in the store, not local captures or test fixtures.
  coreSource = pkgs.lib.fileset.toSource {
    root = ./core;
    fileset = pkgs.lib.fileset.unions [
      ./core/apps.py
      ./core/browser.html
      ./core/cec.py
      ./core/chrome.py
      ./core/client.py
      ./core/consent.js
      ./core/handset.py
      ./core/homeassistant_visus.py
      ./core/jellyfin-focus.js
      ./core/login.js
      ./core/media.py
      ./core/mpris.py
      ./core/navigation.js
      ./core/overlays.py
      ./core/photos.py
      ./core/server.py
      ./core/spotify.js
      ./core/systeminfo.py
      ./core/transport.py
      ./core/video.py
    ];
  };
  remoteSource = pkgs.lib.fileset.toSource {
    root = ./remote;
    fileset = pkgs.lib.fileset.unions [
      ./remote/app.js
      ./remote/icon-192.png
      ./remote/icon-512.png
      ./remote/icon.svg
      ./remote/index.html
      ./remote/manifest.webmanifest
      ./remote/photo.js
      ./remote/screen.js
      ./remote/style.css
      ./remote/sw.js
    ];
  };

  python = pkgs.python3.withPackages (ps: [
    ps.aiohttp
    ps.dbus-next
  ]);
  # --tv sets the native default, but Jellyfin Web reads its own saved layout
  # before it creates library cards. TV cards are buttons with native D-pad
  # handling. Only the bundled server picker needs our generic arrow handler.
  navigation = builtins.toJSON ''
    if (location.protocol === "qrc:") {
      ${builtins.readFile ./core/navigation.js}
    } else {
      ${builtins.readFile ./core/jellyfin-focus.js}
    }
  '';
  jellyfinTV = pkgs.jellyfin-desktop.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [ ./jellyfin-tv.patch ];
    # The embedded webview has the same qrc URL and timestamp across Nix
    # builds. An existing profile can otherwise keep running the old QML.
    qtWrapperArgs = (old.qtWrapperArgs or [ ]) ++ [ "--set QML_DISABLE_DISK_CACHE 1" ];
    postPatch = (old.postPatch or "") + ''
      substituteInPlace src/ui/webview.qml \
        --replace-fail 'web.userScripts.collection = [ nativeshell ];' \
        'web.userScripts.collection = [ nativeshell, { sourceCode: '${pkgs.lib.escapeShellArg navigation}', injectionPoint: WebEngineScript.DocumentCreation, worldId: WebEngineScript.ApplicationWorld } ];'
    '';
  });
  display = pkgs.writeShellScriptBin "visus-display" ''
    exec ${pkgs.python3}/bin/python3 ${./display.py} "$@"
  '';
  client = pkgs.writeShellScriptBin "visusctl" ''
    exec ${pkgs.python3}/bin/python3 ${./core/client.py} "$@"
  '';
in
{
  environment.systemPackages = [
    client
    display
  ];

  # Run outside the system-sleep hooks: user.slice (including Core) is
  # frozen inside them. Only wake a TV we asked to enter standby.
  systemd.services.visus-tv-sleep = {
    description = "Follow Visus sleep and resume over HDMI-CEC";
    wantedBy = [ "sleep.target" ];
    before = [ "sleep.target" ];
    unitConfig.StopWhenUnneeded = true;
    serviceConfig = {
      Type = "oneshot";
      User = "tv";
      RuntimeDirectory = "visus-tv-sleep";
      RemainAfterExit = true;
      TimeoutStartSec = 9;
      TimeoutStopSec = 25;
      NoNewPrivileges = true;
    };
    script = ''
      export XDG_RUNTIME_DIR="/run/user/$UID"
      if ${client}/bin/visusctl cec.standby | ${pkgs.jq}/bin/jq -e '.requested == "standby"'; then
        : > "$RUNTIME_DIRECTORY/wake"
      fi
    '';
    preStop = ''
      test -f "$RUNTIME_DIRECTORY/wake" || exit 0
      export XDG_RUNTIME_DIR="/run/user/$UID"
      # On resume a USB adapter may need one Core rediscovery cycle.
      for attempt in 1 2 3 4 5; do
        if ${client}/bin/visusctl cec.on | ${pkgs.jq}/bin/jq -e '.requested == "on"'; then
          exit 0
        fi
        if [ "$attempt" != 5 ]; then ${pkgs.coreutils}/bin/sleep 4; fi
      done
    '';
  };

  # Started by the graphical session after importing its Wayland environment.
  # Not a root daemon, and never started for an administrator's SSH session.
  systemd.user.services.visus-core = {
    description = "Visus TV session API";
    unitConfig.ConditionUser = "tv";
    path = with pkgs; [
      config.programs.hyprland.package
      display
      networkmanager
      wireplumber
      mpv
      bubblewrap
      util-linux
      jellyfinTV
      google-chrome
      wtype
      wlrctl
      libcec
      qrencode
      systemd
    ];
    environment = {
      VISUS_STREAM_PLAYER = "${pkgs.mpv-unwrapped}/bin/mpv";
      VISUS_REMOTE_ASSETS = "${remoteSource}";
      PYTHONDONTWRITEBYTECODE = "1";
    };
    serviceConfig = {
      ExecStart = "${python}/bin/python3 ${coreSource}/server.py";
      Restart = "on-failure";
      RestartSec = 2;
      TimeoutStopSec = 12;
      RuntimeDirectory = "visus";
      RuntimeDirectoryMode = "0700";
      UMask = "0077";
    };
  };
}
