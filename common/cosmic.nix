{ pkgs, lib, ... }:
{
  # COSMIC
  services = {
    desktopManager.cosmic = {
      enable = true;
      xwayland.enable = true;
    };
    displayManager.cosmic-greeter.enable = true;
    # common.nix already runs programs.ssh.startAgent; only one agent allowed
    gnome.gcr-ssh-agent.enable = lib.mkForce false;
  };
}
