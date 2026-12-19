# Dedicated TV seat. The host chooses boot, storage, graphics and LAN access.
{
  imports = [
    ./session.nix
    ./core.nix
    ./audio.nix
  ];

  networking.networkmanager.enable = true;
  hardware.bluetooth.enable = true;
  users.users.tv = {
    isNormalUser = true;
    description = "Visus television";
    hashedPassword = "!";
  };
}
