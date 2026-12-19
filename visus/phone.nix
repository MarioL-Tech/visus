# Import explicitly only on a trusted LAN with the NixOS iptables firewall.
{
  address,
  interface,
  subnet,
}:
{ lib, pkgs, ... }:
let
  # Only accept a single private IPv4 address and a private LAN prefix.
  private =
    ip:
    lib.hasPrefix "10." ip
    || lib.hasPrefix "192.168." ip
    || builtins.match "172\\.(1[6-9]|2[0-9]|3[01])\\..*" ip != null;
  ipv4 =
    ip:
    let
      octets = lib.splitString "." ip;
    in
    builtins.length octets == 4
    && lib.all (
      part: builtins.match "(0|[1-9][0-9]{0,2})" part != null && lib.toInt part <= 255
    ) octets;
  parts = lib.splitString "/" subnet;
  network = builtins.head parts;
  prefix = lib.last parts;
  tls = "/var/lib/visus-phone/tls";
  prepare = pkgs.writeShellApplication {
    name = "visus-phone-tls";
    runtimeInputs = [
      pkgs.openssl
      pkgs.coreutils
    ];
    text = builtins.readFile ./phone-tls.sh;
  };
in
{
  assertions = [
    {
      assertion = ipv4 address && private address;
      message = "Visus requires a private IPv4 address.";
    }
    {
      assertion =
        builtins.length parts == 2
        && ipv4 network
        && private network
        && builtins.match "(1[6-9]|2[0-9]|3[0-2])" prefix != null;
      message = "Use a private IPv4 phone subnet with a /16 to /32 prefix.";
    }
    {
      assertion = builtins.match "[a-zA-Z0-9_.-]{1,15}" interface != null;
      message = "Specify the phone LAN network interface.";
    }
  ];

  environment.etc."visus/remote.json".text = builtins.toJSON {
    inherit address;
    hostname = address;
    cert = "${tls}/server.pem";
    key = "${tls}/server.key";
  };

  # Only the TV session needs the server key. No CA signing key is retained.
  users.groups.visus-phone = { };
  users.users.tv.extraGroups = [ "visus-phone" ];
  systemd.services.visus-phone-tls = {
    description = "Prepare local Visus phone certificate";
    wantedBy = [ "multi-user.target" ];
    before = [ "greetd.service" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "${prepare}/bin/visus-phone-tls ${lib.escapeShellArg address}";
      Group = "visus-phone";
      StateDirectory = "visus-phone";
      StateDirectoryMode = "0755";
      RuntimeDirectory = "visus-phone-signing";
      RuntimeDirectoryMode = "0700";
      UMask = "0077";
      ProtectSystem = "strict";
      ProtectHome = true;
      PrivateNetwork = true;
      NoNewPrivileges = true;
    };
  };

  # Only the home Wi-Fi subnet, only this address, IPv4 only.
  networking.firewall.extraCommands = ''
    iptables -A nixos-fw -i ${lib.escapeShellArg interface} -s ${lib.escapeShellArg subnet} -d ${lib.escapeShellArg address} -p tcp --dport 8789 -j nixos-fw-accept
  '';
}
