# Import this module from the host, or adjust the paths if copying it.
{ lib, ... }:
{
  imports = [
    ../visus/tv.nix
    # ../visus/graphics.nix  # Intel graphics only

    # Optional: reserve an address first and substitute your real LAN values.
    # (import ../visus/phone.nix {
    #   address = "192.168.1.50";
    #   interface = "wlan0";
    #   subnet = "192.168.1.0/24";
    # })
  ];

  nixpkgs.config.allowUnfreePredicate = pkg: lib.getName pkg == "google-chrome";
}
