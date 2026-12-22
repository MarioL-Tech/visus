# Import this module from the host, or adjust the paths if copying it.
{ lib, ... }:
{
  imports = [
    ../visus/tv.nix
    # ../visus/graphics.nix  # Intel graphics only

    # Documentation-only subnet. Replace all three values with private LAN settings.
    # (import ../visus/phone.nix {
    #   address = "192.0.2.10";
    #   interface = "wlan0";
    #   subnet = "192.0.2.0/24";
    # })
  ];

  nixpkgs.config.allowUnfreePredicate = pkg: lib.getName pkg == "google-chrome";
}
