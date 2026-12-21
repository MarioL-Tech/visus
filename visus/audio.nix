{
  security.rtkit.enable = true;
  services.pipewire = {
    enable = true;
    alsa.enable = true;
    pulse.enable = true;
    wireplumber.enable = true;
    # Prefer an available HDMI sink, without hard-coding the NUC's card ID.
    wireplumber.extraConfig."51-visus-hdmi" = {
      "monitor.alsa.rules" = [
        {
          matches = [ { "node.name" = "~alsa_output.*hdmi.*"; } ];
          actions.update-props."priority.session" = 1200;
        }
      ];
    };
  };
}
