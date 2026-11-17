"""Verifica con ffprobe che ogni output in CK_alpha corrisponda al sorgente.

Controlla: canale alpha presente (e non costante), stessa risoluzione,
stesso numero di frame (contati decodificando, -count_frames).

Uso: python verify_outputs.py <ffprobe.exe> <ffmpeg.exe> clip1 [clip2 ...]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def probe(ffprobe, path):
    r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
                        "-show_entries", "stream=codec_name,profile,width,height,pix_fmt,"
                        "nb_read_frames,r_frame_rate", "-of", "json", str(path)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)["streams"][0]


def alpha_range(ffmpeg, path):
    """min/max del canale alpha su tutto il clip (signalstats sul piano alpha)."""
    r = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-vf",
                        "alphaextract,format=gray,signalstats,metadata=print:file=-",
                        "-f", "null", "-"], capture_output=True, text=True, check=True)
    mins, maxs = [], []
    for line in r.stdout.splitlines():
        if "lavfi.signalstats.YMIN=" in line:
            mins.append(float(line.split("=")[1]))
        elif "lavfi.signalstats.YMAX=" in line:
            maxs.append(float(line.split("=")[1]))
    return (min(mins), max(maxs)) if mins else (None, None)


def main():
    ffprobe, ffmpeg, *clips = sys.argv[1:]
    ok_all = True
    for c in map(Path, clips):
        out = c.parent / "CK_alpha" / f"{c.stem}_alpha.mov"
        print(f"\n== {c.name}")
        if not out.is_file():
            print(f"  FAIL output mancante: {out}")
            ok_all = False
            continue
        s, o = probe(ffprobe, c), probe(ffprobe, out)
        amin, amax = alpha_range(ffmpeg, out)
        checks = {
            "codec ProRes 4444": o["codec_name"] == "prores" and "4444" in o.get("profile", ""),
            "pix_fmt con alpha": o["pix_fmt"].startswith("yuva"),
            "alpha non costante": amin is not None and amax > amin,
            "risoluzione uguale": (o["width"], o["height"]) == (s["width"], s["height"]),
            "numero frame uguale": int(o["nb_read_frames"]) == int(s["nb_read_frames"]),
        }
        print(f"  sorgente: {s['codec_name']} {s['width']}x{s['height']} {s['pix_fmt']} "
              f"{s['nb_read_frames']} frame @ {s['r_frame_rate']}")
        print(f"  output  : {o['codec_name']} ({o.get('profile')}) {o['width']}x{o['height']} "
              f"{o['pix_fmt']} {o['nb_read_frames']} frame @ {o['r_frame_rate']}  "
              f"alpha min/max {amin}/{amax}")
        for k, v in checks.items():
            print(f"  {'OK  ' if v else 'FAIL'} {k}")
            ok_all &= v
    print("\nRISULTATO:", "TUTTO OK" if ok_all else "CI SONO ERRORI")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
