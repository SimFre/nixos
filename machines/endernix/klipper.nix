# Review option names against your nixpkgs with: nixos-option services.klipper
{
  config,
  pkgs,
  lib,
  ...
}:
let
  hostname = "klipper.xx.lan2k.org";
in
{

  services.moonraker = {
    enable = true;
    address = "::1";
    allowSystemControl = true;
    settings = {
      secrets.secrets_path = "/var/lib/moonraker/moonraker.secrets";
      authorization = {
        force_logins = false;
        cors_domains = [
          "http://klipper.local"
          "http://*.local"
          "http://localhost"
          "http://klipper.xx.lan2k.org"
          "https://klipper.xx.lan2k.org"
        ];
        trusted_clients = [
          "127.0.0.0/8"
          "192.168.0.0/16"
          "10.0.0.0/8"
          "100.64.0.0/10"	
          "::1/128"
          "fe80::/10"
          "fd00:fefe:baba::/64"
          "fd7a:115c:a1e0::/48"
          "2001:9b1:46ec::/48" 
       ];
      };
      octoprint_compat = { };
      history = { };
      "power printer" = {
        type = "homeassistant";
        address = "hass.lan2k.org";   # your HA host
        port = 443;
        protocol = "https";
        device = "switch.shellyplusplugs_80646fd6881c";    # the plug's entity id
        token = "{secrets.home_assistant.token}";
        locked_while_printing = true;
        on_when_job_queued = true;
        restart_klipper_when_powered = true;
        restart_delay = 5;
      };

      "power lamp" = {
        type = "homeassistant";
        address = "hass.lan2k.org";
        port = 443;
        protocol = "https";
        device = "switch.shellyoffice";   # or switch.<entity>
        token = "{secrets.home_assistant.token}";
      };

      "webcam logitech" = {
        location = "klipper";
        enabled = true;
        service = "mjpegstreamer";
        stream_url = "http://${hostname}/webcam1/?action=stream";
        snapshot_url = "http://${hostname}/webcam1/?action=snapshot";
        target_fps = 30;
      };

      "webcam sonix" = {
        location = "klipper";
        enabled = true;
        service = "mjpegstreamer";
        stream_url = "http://${hostname}/webcam2/?action=stream";
        snapshot_url = "http://${hostname}/webcam2/?action=snapshot";
        target_fps = 30;
      };
    };
  };

  # Moonraker must reach Klipper's socket and config folder
  users.users.moonraker.extraGroups = [ "dialout" ];

  services.nginx.upstreams.mainsail-apiserver.servers = lib.mkForce {
    "[::1]:7125" = { };
  };

  services.mainsail = {
    enable = true;
    hostName = hostname;
  };

  services.nginx.clientMaxBodySize = "1g";
  services.nginx.virtualHosts.${hostname} = {
    locations."/webcam1/" = {
      proxyPass = "http://[::1]:8080/";
      extraConfig = "proxy_buffering off;";
    };
    locations."/webcam2/" = {
      proxyPass = "http://[::1]:8081/";
      extraConfig = "proxy_buffering off;";
    };
  };

  services.klipper = {
    enable = true;
    user = "moonraker";
    group = "moonraker";
    # Initial config, copied once; after that Mainsail's editor owns it.
    configFile = ./printer.cfg;
    mutableConfig = true;
    configDir = "/var/lib/moonraker/config";
  };

  environment.systemPackages = [ pkgs.ustreamer ];
  systemd.services.ustreamer-logitech = {
    description = "Logitech C920 Webcam Streamer";
    wantedBy = [ "multi-user.target" ];
    after = [ "network.target" ];
    serviceConfig = {
      ExecStart = "${pkgs.ustreamer}/bin/ustreamer --device=/dev/v4l/by-id/usb-046d_HD_Pro_Webcam_C920_879771BF-video-index0 --resolution=1280x720 --port=8080 -s ::1 --format=mjpeg --allow-truncated-frames";
      Restart = "always";
      RestartSec = "5s";
    };
  };

  systemd.services.ustreamer-sonix = {
    description = "Sonix USB Camera Streamer";
    wantedBy = [ "multi-user.target" ];
    after = [ "network.target" ];
    serviceConfig = {
      ExecStart = "${pkgs.ustreamer}/bin/ustreamer --device=/dev/v4l/by-id/usb-Sonix_Technology_Co.__Ltd._USB_2.0_Camera_SN0001-video-index0 --resolution=1280x720 -f 30 --port=8081 -s ::1 --format=mjpeg";
      Restart = "always";
      RestartSec = "5s";
    };
  };

  networking.firewall.allowedTCPPorts = [
    80
    7125
    8080
    8081
    8554
    8555
  ];

  # Avoid ModemManager grabbing the CH340 serial port, if enabled
  systemd.services.ModemManager.enable = false;
}

