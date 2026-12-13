#!/usr/bin/env python3
"""Timelapse recorder for Klipper/Moonraker.

Watches print_stats over Moonraker's HTTP API. While a print is running it saves
a JPEG snapshot from every configured camera at a fixed interval. When the print
ends (complete, cancelled, error, or Klipper going away) it renders one MP4 per
camera with ffmpeg and deletes the frames. If rendering fails, the frames are
moved to the "failed" directory instead of being deleted.

If the service restarts mid-print it resumes the unfinished session, and any
other leftover sessions (for example after a power cut) are rendered at startup.

Usage: timelapse.py config.json
"""
import html
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

cfg = json.loads(Path(sys.argv[1]).read_text())
MOONRAKER = cfg["moonraker"]
INTERVAL = cfg["interval"]
FPS = cfg["fps"]
CAMERAS = cfg["cameras"]  # {name: snapshot_url}
FRAMES = Path(cfg["framesDir"])
VIDEOS = Path(cfg["videosDir"])
FAILED = Path(cfg["failedDir"])
FFMPEG = cfg["ffmpeg"]

ACTIVE = ("printing", "paused")


def log(msg):
    print(msg, flush=True)


def get_state():
    """Return (state, filename), or (None, None) if Moonraker/Klipper is unreachable."""
    try:
        url = MOONRAKER + "/printer/objects/query?print_stats"
        with urllib.request.urlopen(url, timeout=5) as r:
            ps = json.load(r)["result"]["status"]["print_stats"]
        return ps["state"], ps.get("filename") or "print"
    except Exception:
        return None, None


def new_session(filename):
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).stem)[:60]
    name = datetime.now().strftime("%Y%m%d-%H%M%S") + "_" + stem
    session = FRAMES / name
    for cam in CAMERAS:
        (session / cam).mkdir(parents=True, exist_ok=True)
    return session


def capture(session):
    for cam, url in CAMERAS.items():
        d = session / cam
        d.mkdir(exist_ok=True)
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                data = r.read()
            if not data.startswith(b"\xff\xd8"):
                raise ValueError("response is not a JPEG")
            # Contiguous numbering, so a failed snapshot never leaves a gap.
            n = sum(1 for _ in d.glob("*.jpg"))
            tmp = d / "tmp.part"
            tmp.write_bytes(data)
            tmp.rename(d / f"{n:06d}.jpg")
        except Exception as e:
            log(f"{cam}: snapshot failed: {e}")


def render(session):
    ok = True
    for cam in CAMERAS:
        d = session / cam
        count = sum(1 for _ in d.glob("*.jpg")) if d.is_dir() else 0
        if count < 2:
            log(f"{session.name}/{cam}: {count} frames, skipping")
            continue
        out = VIDEOS / f"{session.name}_{cam}.mp4"
        part = VIDEOS / f".{session.name}_{cam}.part"
        cmd = [
            FFMPEG, "-y", "-loglevel", "error",
            "-framerate", str(FPS), "-i", str(d / "%06d.jpg"),
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-f", "mp4", str(part),
        ]
        log(f"rendering {out.name} from {count} frames")
        if subprocess.run(cmd).returncode == 0:
            part.rename(out)
        else:
            part.unlink(missing_ok=True)
            ok = False
            log(f"ffmpeg failed for {session.name}/{cam}")
    if ok:
        shutil.rmtree(session)
        log(f"{session.name}: done, frames removed")
    else:
        FAILED.mkdir(parents=True, exist_ok=True)
        shutil.move(str(session), str(FAILED / session.name))
        log(f"{session.name}: frames kept in {FAILED}")


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Timelapses</title>
<style>
:root { --bg:#f6f7f9; --card:#fff; --fg:#1b1f24; --mut:#667085; --line:#e1e4e8; --acc:#2f6fed; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#121417; --card:#1b1f24; --fg:#e8eaed; --mut:#9aa3af; --line:#2a2f36; --acc:#6ea0ff; }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg);
  font:16px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width:1100px; margin:0 auto; padding:24px 16px 48px; }
h1 { font-size:1.4rem; margin:0 0 4px; }
.sub { color:var(--mut); margin:0 0 20px; }
.sub a { color:var(--acc); }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px;
  padding:14px 16px 16px; margin-bottom:16px; }
.card h2 { font-size:1.05rem; margin:0; }
.when { color:var(--mut); font-size:.9rem; margin:2px 0 12px; }
.vids { display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:12px; }
figure { margin:0; }
video { width:100%; border-radius:8px; background:#000; display:block; }
figcaption { display:flex; justify-content:space-between; font-size:.9rem;
  color:var(--mut); margin-top:6px; }
figcaption a { color:var(--acc); text-decoration:none; }
.empty { color:var(--mut); }
</style></head><body><main>
<h1>Timelapses</h1>
<p class="sub">Newest first. <a href="/">Back to Mainsail</a></p>
@@BODY@@
</main></body></html>
"""


def write_index():
    """Regenerate VIDEOS/index.html: one card per print, one player per camera."""
    sessions = {}
    for v in VIDEOS.glob("*.mp4"):
        cam = next((c for c in CAMERAS if v.stem.endswith("_" + c)), None)
        if cam:
            sessions.setdefault(v.stem[: -(len(cam) + 1)], []).append((cam, v))
    cards = []
    for name in sorted(sessions, reverse=True):
        m = re.match(r"(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)\d\d_(.*)$", name)
        title = m.group(6).replace("_", " ") if m else name
        when = f"{m.group(1)}-{m.group(2)}-{m.group(3)} {m.group(4)}:{m.group(5)}" if m else ""
        figs = []
        for cam, v in sorted(sessions[name]):
            url = urllib.parse.quote(v.name)
            mb = v.stat().st_size / 1e6
            figs.append(
                f'<figure><video controls preload="metadata" src="{url}#t=0.1"></video>'
                f'<figcaption><span>{html.escape(cam)}</span>'
                f'<a href="{url}" download>{mb:.1f} MB &middot; download</a></figcaption></figure>'
            )
        cards.append(
            f'<section class="card"><h2>{html.escape(title)}</h2>'
            f'<div class="when">{html.escape(when)}</div>'
            f'<div class="vids">{"".join(figs)}</div></section>'
        )
    body = "\n".join(cards) or '<p class="empty">No timelapses yet. They appear here when a print finishes.</p>'
    tmp = VIDEOS / ".index.html.part"  # nginx autoindex ignores dotfiles
    tmp.write_text(PAGE.replace("@@BODY@@", body))
    tmp.rename(VIDEOS / "index.html")


def startup(state):
    """Resume the newest unfinished session if a print is running; render the rest."""
    leftovers = sorted(p for p in FRAMES.iterdir() if p.is_dir())
    session = None
    if state in ACTIVE and leftovers:
        session = leftovers.pop()
        log(f"resuming {session.name}")
    for p in leftovers:
        log(f"rendering leftover session {p.name}")
        render(p)
    return session


def main():
    for d in (FRAMES, VIDEOS):
        d.mkdir(parents=True, exist_ok=True)

    state, _ = get_state()
    session = startup(state)
    write_index()
    next_shot = 0.0
    idle = 0
    log("timelapse recorder running")

    while True:
        state, filename = get_state()

        if session is None:
            if state == "printing":
                session = new_session(filename)
                next_shot = 0.0
                idle = 0
                log(f"print started, session {session.name}")
        else:
            if state in ACTIVE:
                idle = 0
            else:
                idle += 1

            # Any non-active state ends the session after a few polls; an
            # unreachable Klipper (printer power cut) gets a longer grace period.
            limit = 60 if state is None else 3
            if state not in ACTIVE and idle >= limit:
                log(f"print ended (state: {state})")
                capture(session)  # one final frame
                render(session)
                write_index()
                session = None
                idle = 0
            elif state == "printing" and time.monotonic() >= next_shot:
                capture(session)
                next_shot = time.monotonic() + INTERVAL

        time.sleep(1)


if __name__ == "__main__":
    main()
