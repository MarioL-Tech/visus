# Session and Core only. The host supplies the tv user, devices and network.
{
  imports = [
    ./visus/core.nix
    ./visus/session.nix
  ];
}
