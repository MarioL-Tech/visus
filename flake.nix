{
  description = "Visus dedicated TV modules for NixOS";

  outputs = { self }: {
    nixosModules = {
      default = ./visus/tv.nix;
      session = ./default.nix;
      intelGraphics = ./visus/graphics.nix;
    };
    # Factory, not enabled by any module above.
    lib.phoneLAN = import ./visus/phone.nix;
  };
}
