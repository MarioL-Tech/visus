{
  security.rtkit.enable = true;
  services.pipewire = {
    enable = true;
    alsa.enable = true;
    pulse.enable = true;
    wireplumber.enable = true;
    wireplumber.extraConfig."51-visus-hdmi" = {
      "monitor.alsa.rules" = [
        {
          # The NUC exposes analog and HDMI through the same card. Prefer
          # HDMI before sinks are created, keeping the analog input active.
          matches = [ { "device.name" = "~alsa_card[.]pci-.*"; } ];
          actions.update-props."device.profile" = "output:hdmi-stereo+input:analog-stereo";
        }
        {
          # Rank HDMI among the resulting sinks.
          matches = [ { "node.name" = "~alsa_output.*hdmi.*"; } ];
          actions.update-props."priority.session" = 1200;
        }
      ];
    };
  };
}
