{
  description = "Visus TV modules for NixOS and standalone Linux tools";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-26.05";

  outputs =
    { nixpkgs, ... }:
    let
      # Standalone tools and test clock. Modules use the host's pkgs.
      pkgs = nixpkgs.legacyPackages.x86_64-linux;
      python = pkgs.python3.withPackages (ps: [
        ps.aiohttp
        ps.dbus-next
      ]);
      tools = {
        visusctl = pkgs.writeShellScriptBin "visusctl" ''
          exec ${pkgs.python3}/bin/python3 -IB ${./visus/core/client.py} "$@"
        '';
        visus-check-link =
          let
            src = pkgs.lib.fileset.toSource {
              root = ./visus/companion;
              fileset = pkgs.lib.fileset.unions [
                ./visus/companion/check_link.py
                ./visus/companion/actuarius.py
              ];
            };
          in
          pkgs.writeShellScriptBin "visus-check-link" ''
            exec ${python}/bin/python3 -EsB ${src}/check_link.py "$@"
          '';
      };
    in
    {
      packages.x86_64-linux = tools // {
        default = tools.visusctl;
        visus-picks-clock = pkgs.callPackage ./visus/picks-clock.nix { };
      };
      devShells.x86_64-linux.default = pkgs.mkShellNoCC {
        packages = [
          python
          pkgs.openssl
        ];
      };

      checks.x86_64-linux.tools = pkgs.runCommand "visus-tools-check" {
        nativeBuildInputs = [
          python
          pkgs.openssl
          tools.visusctl
          tools.visus-check-link
        ];
      } ''
        export HOME="$TMPDIR/home"
        mkdir -p "$HOME" visus/remote visus/companion tests
        ln -s ${pkgs.lib.fileset.toSource {
          root = ./visus/core;
          fileset = pkgs.lib.fileset.unions [
            ./visus/core/apps.py
            ./visus/core/cec.py
            ./visus/core/handset.py
            ./visus/core/homeassistant_visus.py
            ./visus/core/media.py
            ./visus/core/mpris.py
            ./visus/core/overlays.py
            ./visus/core/photos.py
            ./visus/core/server.py
            ./visus/core/systeminfo.py
            ./visus/core/transport.py
            ./visus/core/video.py
          ];
        }} visus/core
        cp ${./visus/companion/actuarius.py} visus/companion/actuarius.py
        cp ${./tests/test_visus_core.py} tests/test_visus_core.py
        export PYTHONPATH="$PWD/tests"
        export VISUS_TEST_PACKAGED_TOOLS=1
        unset XDG_RUNTIME_DIR
        visusctl --help
        visus-check-link --help
        if visusctl status 2> error; then exit 1; fi
        grep -q XDG_RUNTIME_DIR error
        python3 -B -m unittest -v \
          test_visus_core.CoreTest.test_private_film_pipe \
          test_visus_core.CoreTest.test_server_address_pipe
        touch "$out"
      '';

      nixosModules = {
        default = ./visus/tv.nix;
        session = ./default.nix;
        intelGraphics = ./visus/graphics.nix;
      };
      # Factory, not enabled by any module above.
      lib.phoneLAN = import ./visus/phone.nix;
    };
}
