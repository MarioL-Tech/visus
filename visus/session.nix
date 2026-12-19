{ config, pkgs, ... }:
let
  hyprland = config.programs.hyprland.package;
  logos = pkgs.callPackage ./logos.nix { };
  pairingPython = pkgs.python3.withPackages (ps: [ ps.dbus-next ]);
  pairDevice = pkgs.writeShellScriptBin "visus-pair" ''
    exec ${pairingPython}/bin/python3 ${./pair.py} "$@"
  '';
  dashboard = pkgs.writeShellApplication {
    name = "visus-dashboard";
    runtimeInputs = with pkgs; [
      hyprland
      quickshell
      wireplumber
      networkmanager
      pairDevice
      systemd
    ];
    text = ''
      systemctl --user import-environment WAYLAND_DISPLAY HYPRLAND_INSTANCE_SIGNATURE XDG_CURRENT_DESKTOP XDG_SESSION_TYPE || echo "No session bus" >&2
      systemctl --user restart visus-core.service || echo "Visus Core failed to start" >&2
      # Stop retrying when this particular compositor is gone.
      while hyprctl version >/dev/null 2>&1; do
        VISUS_LOGOS=${logos} quickshell --path ${./dashboard}/shell.qml || true
        sleep 2
      done
    '';
  };
in
{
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
    pkgs.evtest # Identify receiver-specific USB remote buttons.
    pkgs.wireplumber
  ];
  environment.etc."visus/hyprland.lua".source = ./hyprland.lua;
  environment.etc."visus/mpv-input.conf".text = ''
    ENTER cycle pause
    LEFT seek -10
    RIGHT seek 10
    UP add volume 5
    DOWN add volume -5
    HOME quit
    ESC quit
    BS quit
    GO_BACK quit
  '';
}
