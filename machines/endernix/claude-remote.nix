{ pkgs, ... }:
{
  # Claude Code Remote Control: exposes this machine as a session that can be
  # driven from claude.ai/code, the Claude apps, or other Claude sessions.
  # Uses the login stored in /home/laban/.claude (run `claude` + /login once).
  systemd.services.claude-remote-control = {
    description = "Claude Code Remote Control";
    wantedBy = [ "multi-user.target" ];
    wants = [ "network-online.target" ];
    after = [ "network-online.target" ];
    path = with pkgs; [ claude-code bash coreutils git gnugrep gnused findutils ripgrep nix ]
      ++ [ "/run/wrappers" "/run/current-system/sw" ];
    environment = {
      HOME = "/home/laban";
    };
    serviceConfig = {
      User = "laban";
      Group = "users";
      WorkingDirectory = "/home/laban/Projects";
      ExecStart = "${pkgs.claude-code}/bin/claude remote-control --name endernix";
      Restart = "always";
      RestartSec = 10;
    };
  };
}
