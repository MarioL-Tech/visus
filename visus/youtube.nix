{ lib, ... }:
{
  options.services.visus.appsYouTube = lib.mkOption {
    type = lib.types.enum [
      "flowtube"
      "official"
      "ask"
    ];
    default = "flowtube";
    description = ''
      Destination for the YouTube tile in the Visus Apps grid at session start.
      Home shortcuts and explicit YouTube launches always use official YouTube.
      If FlowTube is unavailable, the viewer can choose official YouTube once.
    '';
  };
}
