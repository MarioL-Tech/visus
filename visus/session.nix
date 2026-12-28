{ config, pkgs, ... }:
let
  # Only reviewed runtime files belong in the store, not local captures or test fixtures.
  dashboardSource = pkgs.lib.fileset.toSource {
    root = ./dashboard;
    fileset = pkgs.lib.fileset.unions [
      ./dashboard/AddressKeyboard.qml
      ./dashboard/AppIcon.qml
      ./dashboard/AppSettings.qml
      ./dashboard/Appearance.qml
      ./dashboard/AskAI.qml
      ./dashboard/AuroraSaver.qml
      ./dashboard/Cec.qml
      ./dashboard/Current.qml
      ./dashboard/DeviceAccess.qml
      ./dashboard/Glyph.qml
      ./dashboard/HomeDock.qml
      ./dashboard/HomeRow.qml
      ./dashboard/Horizon.qml
      ./dashboard/MenuTile.qml
      ./dashboard/NowPlaying.qml
      ./dashboard/Overlays.qml
      ./dashboard/Panel.qml
      ./dashboard/PhotoViewer.qml
      ./dashboard/Picks.qml
      ./dashboard/QuickSidebar.qml
      ./dashboard/Remote.qml
      ./dashboard/RemoteTest.qml
      ./dashboard/SecretKeyboard.qml
      ./dashboard/SettingsBackdrop.qml
      ./dashboard/SmartHome.qml
      ./dashboard/SpotifyWidget.qml
      ./dashboard/SystemSettings.qml
      ./dashboard/Wireless.qml
      ./dashboard/YouTubeChoice.qml
      ./dashboard/aurora.jpg
      ./dashboard/light/audio.jpg
      ./dashboard/light/bluetooth.jpg
      ./dashboard/light/cec.jpg
      ./dashboard/light/clients.jpg
      ./dashboard/light/display.jpg
      ./dashboard/light/network.jpg
      ./dashboard/light/power.jpg
      ./dashboard/light/remote.jpg
      ./dashboard/light/system.jpg
      ./dashboard/scenes/afterdark.jpg
      ./dashboard/scenes/daybreak.jpg
      ./dashboard/scenes/film-0.jpg
      ./dashboard/scenes/film-1.jpg
      ./dashboard/scenes/film-10.jpg
      ./dashboard/scenes/film-11.jpg
      ./dashboard/scenes/film-12.jpg
      ./dashboard/scenes/film-13.jpg
      ./dashboard/scenes/film-14.jpg
      ./dashboard/scenes/film-15.jpg
      ./dashboard/scenes/film-2.jpg
      ./dashboard/scenes/film-3.jpg
      ./dashboard/scenes/film-4.jpg
      ./dashboard/scenes/film-5.jpg
      ./dashboard/scenes/film-6.jpg
      ./dashboard/scenes/film-7.jpg
      ./dashboard/scenes/film-8.jpg
      ./dashboard/scenes/film-9.jpg
      ./dashboard/scenes/orbit.jpg
      ./dashboard/scenes/stillwater.jpg
      ./dashboard/shell.qml
    ];
  };

  hyprland = config.programs.hyprland.package;
  picksClock = pkgs.callPackage ./picks-clock.nix { };
  logos = pkgs.callPackage ./logos.nix { };
  pairingPython = pkgs.python3.withPackages (ps: [ ps.dbus-next ]);
  pairDevice = pkgs.writeShellScriptBin "visus-pair" ''
    exec ${pairingPython}/bin/python3 ${./pair.py} "$@"
  '';
  receiver = "${pkgs.python3}/bin/python3 -I -B ${./visus_g20s.py}";
  spotifyApproval = pkgs.writeShellScriptBin "visus-spotify-approval" ''
    exec ${receiver} --request
  '';
  phoneApproval = pkgs.writeShellScriptBin "visus-phone-approval" ''
    exec ${receiver} --request-phone
  '';
  shareApproval = pkgs.writeShellScriptBin "visus-share-approval" ''
    exec ${receiver} --request-share
  '';
  revokeApproval = pkgs.writeShellScriptBin "visus-revoke-approval" ''
    exec ${receiver} --request-revoke
  '';
  jellyfinApproval = pkgs.writeShellScriptBin "visus-jellyfin-approval" ''
    exec ${receiver} --request-jellyfin
  '';
  haSaveApproval = pkgs.writeShellScriptBin "visus-ha-save-approval" ''
    exec ${receiver} --request-ha-save
  '';
  approvalSocket = name: {
    wantedBy = [ "sockets.target" ];
    socketConfig = {
      ListenStream = "/run/visus-${name}-approval.sock";
      SocketGroup = "visus-approval";
      SocketMode = "0660";
      Accept = true;
      MaxConnections = 2;
      RemoveOnStop = true;
    };
  };
  approvalService = purpose: mode: {
    description = "Check a physical G20S hold for ${purpose}";
    serviceConfig = {
      ExecStart = "${receiver} ${mode}";
      StandardInput = "socket";
      StandardOutput = "null";
      RuntimeMaxSec = 18;
      DynamicUser = true;
      User = "visus-hold";
      SupplementaryGroups = [ "input" ];
      DevicePolicy = "closed";
      DeviceAllow = [ "/dev/visus-g20s-select r" ];
      NoNewPrivileges = true;
      CapabilityBoundingSet = "";
      ProtectSystem = "strict";
      ProtectHome = true;
      ProtectKernelTunables = true;
      ProtectControlGroups = true;
      PrivateNetwork = true;
      RestrictAddressFamilies = [ "AF_UNIX" ];
      RestrictSUIDSGID = true;
      LockPersonality = true;
      LimitCORE = 0;
    };
  };

  browserInput = pkgs.writeShellScriptBin "visus-browser-input" ''
    exec ${pkgs.python3}/bin/python3 -I -B ${./browser_input.py} "$@"
  '';
  wakeKey = pkgs.writeShellApplication {
    name = "visus-wake-key";
    runtimeInputs = [ pkgs.quickshell pkgs.coreutils ];
    runtimeEnv.VISUS_SHELL = "${dashboardSource}/shell.qml";
    text = builtins.readFile ./wake-key.sh;
  };
  dashboard = pkgs.writeShellApplication {
    name = "visus-dashboard";
    runtimeInputs = with pkgs; [
      hyprland
      quickshell
      wireplumber
      networkmanager
      pairDevice
      spotifyApproval
      phoneApproval
      shareApproval
      revokeApproval
      jellyfinApproval
      haSaveApproval
      browserInput
      wtype
      systemd
    ];
    text = ''
      systemctl --user import-environment WAYLAND_DISPLAY HYPRLAND_INSTANCE_SIGNATURE XDG_CURRENT_DESKTOP XDG_SESSION_TYPE || echo "No session bus" >&2
      systemctl --user restart visus-core.service || echo "Visus Core failed to start" >&2
      # Stop retrying when this particular compositor is gone.
      while hyprctl version >/dev/null 2>&1; do
        VISUS_APPS_YOUTUBE=${config.services.visus.appsYouTube} \
          VISUS_LOGOS=${logos} VISUS_PICKS_CLOCK=${picksClock} quickshell --path ${dashboardSource}/shell.qml || true
        sleep 2
      done
    '';
  };
in
{
  imports = [ ./youtube.nix ];

  # Match the USB device and interface in separate rules because the
  # attributes belong to different ancestors. Keep the existing node ACL.
  services.udev.extraRules = ''
    SUBSYSTEM=="input", KERNEL=="event*", ATTRS{idVendor}=="4842", ATTRS{idProduct}=="0001", ATTRS{manufacturer}=="HAOBO Technology", ENV{.VISUS_G20S}="1"
    SUBSYSTEM=="input", KERNEL=="event*", ENV{.VISUS_G20S}=="1", ATTRS{bInterfaceNumber}=="02", SYMLINK+="visus-g20s-select"
  '';

  # Only the TV seat can request a check. It never joins the input group.
  users.groups.visus-approval.members = [ "tv" ];
  systemd.sockets.visus-spotify-approval = approvalSocket "spotify";
  systemd.services."visus-spotify-approval@" = approvalService "Chrome sign-in" "--serve";
  systemd.sockets.visus-phone-approval = approvalSocket "phone";
  systemd.services."visus-phone-approval@" = approvalService "phone pairing" "--serve-phone";
  systemd.sockets.visus-share-approval = approvalSocket "share";
  systemd.services."visus-share-approval@" = approvalService "photo or video offer" "--serve-share";
  systemd.sockets.visus-revoke-approval = approvalSocket "revoke";
  systemd.services."visus-revoke-approval@" = approvalService "remove one remote pairing" "--serve-revoke";
  systemd.sockets.visus-jellyfin-approval = approvalSocket "jellyfin";
  systemd.services."visus-jellyfin-approval@" = approvalService "Jellyfin server address" "--serve-jellyfin";
  systemd.sockets.visus-ha-save-approval = approvalSocket "ha-save";
  systemd.services."visus-ha-save-approval@" = approvalService "Home Assistant Save" "--serve-ha-save";

  programs.hyprland.enable = true;
  # Let greetd restart the TV session. start-hyprland would replace the TV
  # config with a generic safe-mode session after a compositor crash.
  services.greetd = {
    enable = true;
    restart = false; # Replace the module's on-success policy below.
    settings.default_session = {
      command = "${hyprland}/bin/Hyprland --config /etc/visus/hyprland.lua";
      user = "tv";
    };
  };
  systemd.services.greetd.serviceConfig = {
    Restart = "always";
    RestartSec = 3;
  };

  # Let logind distinguish a held USB key from a tap. Do not also bind
  # XF86PowerOff in Hyprland: a second handler could suspend on wake.
  services.logind.settings.Login = {
    IdleAction = "ignore";
    HandlePowerKey = "suspend";
    HandlePowerKeyLongPress = "poweroff";
    HandleSuspendKey = "suspend";
    HandleSuspendKeyLongPress = "poweroff";
  };
  systemd.sleep.settings.Sleep.AllowSuspend = true;
  systemd.tmpfiles.rules = [
    "d /home/tv/Videos 0750 tv users -"
    "d /home/tv/Music 0750 tv users -"
  ];

  environment.systemPackages = [
    dashboard
    wakeKey
    pkgs.evtest # Identify receiver-specific USB remote buttons.
    pkgs.wireplumber
  ];
  environment.etc."visus/hyprland.lua".source = ./hyprland.lua;
  environment.etc."visus/mpv-input.conf".text = ''
    ENTER cycle pause
    LEFT seek -10 relative+exact
    RIGHT seek 10 relative+exact
    UP add volume 5
    DOWN add volume -5
    HOME quit
    ESC quit
    BS quit
    GO_BACK quit
  '';
}
