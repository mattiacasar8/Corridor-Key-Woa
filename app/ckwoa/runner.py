"""Esegue infer.py di CorridorKey 2.0 su un singolo clip e controlla il risultato."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import config

log = logging.getLogger("ckwoa.runner")


@dataclass
class ClipResult:
    ok: bool
    output: Path | None = None
    message: str = ""
    warning: str = ""


class Cancelled(Exception):
    pass


def collect_inputs(paths: list[str | Path]) -> list[Path]:
    """File video da file e cartelle trascinati (ricorsivo, salta CK_alpha)."""
    found: list[Path] = []
    for p in map(Path, paths):
        if p.is_file() and p.suffix.lower() in config.VIDEO_EXTS:
            found.append(p)
        elif p.is_dir():
            for root, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if d != config.OUTPUT_SUBDIR and not d.startswith("."))
                for fn in sorted(files):
                    fp = Path(root) / fn
                    if fp.suffix.lower() in config.VIDEO_EXTS and not fn.startswith("._"):
                        found.append(fp)
    seen, out = set(), []
    for f in found:
        k = str(f.resolve()).lower()
        if k not in seen:
            seen.add(k)
            out.append(f.resolve())
    return out


def output_path_for(src: Path) -> Path:
    return src.parent / config.OUTPUT_SUBDIR / f"{src.stem}_alpha.mov"


def probe(path: Path) -> dict:
    """Larghezza, altezza, pix_fmt e numero di frame del primo stream video."""
    cmd = [str(config.FFPROBE), "-v", "error", "-select_streams", "v:0", "-count_packets",
           "-show_entries", "stream=width,height,pix_fmt,codec_name,nb_read_packets,nb_frames,"
           "r_frame_rate,avg_frame_rate,profile", "-of", "json", str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600,
                       creationflags=config.NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "ffprobe failed")
    s = json.loads(r.stdout)["streams"][0]
    s["frames"] = int(s.get("nb_read_packets") or s.get("nb_frames") or 0)
    return s


_RE_PROBED = re.compile(r"probed (\d+) frames")
_RE_WINDOW = re.compile(r"window (\d+)/(\d+)")
_RE_RVM = re.compile(r"RVM continuous prepass")


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True, creationflags=config.NO_WINDOW, timeout=30)
    except Exception:
        proc.kill()


def _friendly(tail: str) -> str:
    t = tail.lower()
    if "out of memory" in t or "outofmemory" in t:
        return ("Memoria della scheda video esaurita. Chiudi gli altri programmi che usano "
                "la GPU (browser, editor video, giochi) e riprova.")
    if "could not open video" in t or "no frames" in t or "moov atom" in t:
        return "Il file video non è leggibile o è danneggiato."
    if "no space left" in t or "errno 28" in t:
        return "Spazio su disco esaurito. Libera spazio e riprova."
    if "permission" in t and "denied" in t:
        return "Impossibile scrivere nella cartella del clip (permessi o disco protetto)."
    if "cuda" in t and ("driver" in t or "unavailable" in t or "requires a cuda gpu" in t):
        return "La scheda video non è disponibile. Riavvia il computer e riprova."
    return "Elaborazione non riuscita. I dettagli tecnici sono nel file di log."


def key_clip(src: Path, on_progress, stop: threading.Event, log_file: Path) -> ClipResult:
    """Keying di un clip. on_progress(frazione 0..1, testo)."""
    src = Path(src)
    if not src.is_file():
        return ClipResult(False, message="Il file non esiste più.")
    out_dir = src.parent / config.OUTPUT_SUBDIR
    final = output_path_for(src)
    try:
        out_dir.mkdir(exist_ok=True)
        src_info = probe(src)
    except PermissionError:
        return ClipResult(False, message="Impossibile creare la cartella CK_alpha accanto al clip.")
    except Exception as e:
        log.error("probe %s: %s", src, e)
        return ClipResult(False, message="Il file video non è leggibile o è danneggiato.")

    config.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    attempts = [[], ["--low_vram", "--hann_chunk", "8", "--hann_stride", "4"]]
    last_tail = ""
    for i, extra in enumerate(attempts):
        tmp_out = out_dir / f".ck_tmp_{src.stem}_{os.getpid()}"
        shutil.rmtree(tmp_out, ignore_errors=True)
        cmd = [str(config.PYTHON), "-u", str(config.CK_DIR / "infer.py"),
               "--input", str(src), "--output_dir", str(tmp_out),
               "--outputs", "cutout", "--temp_dir", str(config.TEMP_DIR),
               "--ffmpeg_bin", str(config.FFMPEG), *extra]
        rc, tail = _run_infer(cmd, on_progress, stop, log_file)
        last_tail = tail
        if stop.is_set():
            shutil.rmtree(tmp_out, ignore_errors=True)
            raise Cancelled()
        if rc == 0:
            produced = list(tmp_out.glob("*_cutout.mov"))
            if not produced:
                shutil.rmtree(tmp_out, ignore_errors=True)
                return ClipResult(False, message="Il programma non ha prodotto il video di uscita.")
            try:
                if final.exists():
                    final.unlink()
                shutil.move(str(produced[0]), final)
            except PermissionError:
                shutil.rmtree(tmp_out, ignore_errors=True)
                return ClipResult(False, message=f"Il file {final.name} è aperto in un altro "
                                                 "programma: chiudilo e riprova.")
            shutil.rmtree(tmp_out, ignore_errors=True)
            return _verify(src_info, final)
        shutil.rmtree(tmp_out, ignore_errors=True)
        oom = "out of memory" in tail.lower()
        if oom and i == 0:
            log.warning("OOM su %s: riprovo in modalita' low VRAM", src.name)
            on_progress(0.0, "Memoria GPU piena: riprovo in modalità risparmio…")
            continue
        break
    return ClipResult(False, message=_friendly(last_tail))


def _run_infer(cmd, on_progress, stop, log_file: Path):
    with open(log_file, "a", encoding="utf-8") as lf:
        lf.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} RUN {' '.join(cmd)}\n")
        lf.flush()
        proc = subprocess.Popen(cmd, cwd=str(config.CK_DIR), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                creationflags=config.NO_WINDOW, env=config.runtime_env(),
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        killer_done = threading.Event()

        def watch():
            while not killer_done.wait(0.3):
                if stop.is_set() and proc.poll() is None:
                    _kill_tree(proc)
                    return

        threading.Thread(target=watch, daemon=True).start()
        tail: list[str] = []
        assert proc.stdout is not None
        on_progress(0.0, "Carico il modello…")
        for line in proc.stdout:
            lf.write(line)
            lf.flush()
            line = line.strip()
            if not line:
                continue
            tail.append(line)
            del tail[:-40]
            if _RE_PROBED.search(line):
                on_progress(0.02, "Analisi del clip…")
            elif _RE_RVM.search(line):
                on_progress(0.05, "Analisi del movimento…")
            else:
                m = _RE_WINDOW.search(line)
                if m:
                    k, n = int(m.group(1)), int(m.group(2))
                    on_progress(0.1 + 0.88 * (k / max(n, 1)), f"Keying {k}/{n}")
                elif line.startswith("wrote") or "wrote " in line:
                    on_progress(0.99, "Finalizzazione…")
        rc = proc.wait()
        killer_done.set()
        lf.write(f"=== exit code {rc}\n")
    return rc, "\n".join(tail)


def _verify(src_info: dict, out: Path) -> ClipResult:
    """Controllo qualita': alpha presente, stessa risoluzione e stesso numero di frame."""
    try:
        o = probe(out)
    except Exception as e:
        log.error("probe output %s: %s", out, e)
        return ClipResult(False, out, "Il video prodotto non è leggibile.")
    problems = []
    if not o.get("pix_fmt", "").startswith(("yuva", "rgba", "bgra", "argb", "gbrap")):
        problems.append("canale alpha assente")
    if (o["width"], o["height"]) != (src_info["width"], src_info["height"]):
        problems.append(f"risoluzione {o['width']}x{o['height']} diversa dal sorgente "
                        f"{src_info['width']}x{src_info['height']}")
    if src_info["frames"] and o["frames"] != src_info["frames"]:
        problems.append(f"{o['frames']} frame invece di {src_info['frames']}")
    if "canale alpha assente" in problems or any("risoluzione" in p for p in problems):
        return ClipResult(False, out, "Il video prodotto non è corretto: " + "; ".join(problems) + ".")
    if problems:
        return ClipResult(True, out, warning="Attenzione: " + "; ".join(problems) + ".")
    return ClipResult(True, out)
