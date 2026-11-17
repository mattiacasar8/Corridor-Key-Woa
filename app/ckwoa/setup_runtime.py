"""Installazione automatica di dipendenze e pesi al primo avvio.

Usa solo la libreria standard (tkinter compreso) perche' gira prima che
qualsiasi pacchetto pip sia installato. Ogni passo lascia un marker in
runtime/state: se l'installazione si interrompe riprende da dove era.
"""
from __future__ import annotations

import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import zipfile
from pathlib import Path

from . import config, gpucheck

log = logging.getLogger("ckwoa.setup")

WEIGHTS_EXPECTED_BYTES = 5_300_000_000  # circa, usato solo per la barra di avanzamento
MIN_FREE_GB = 16


class FriendlyError(Exception):
    def __init__(self, title: str, message: str):
        super().__init__(message)
        self.title = title
        self.message = message


NET_ERR = FriendlyError(
    "Download non riuscito",
    "Non è stato possibile scaricare i componenti necessari.\n\n"
    "Controlla che il computer sia connesso a internet e premi «Riprova».\n"
    "Il download riprenderà da dove si era fermato.")


# ---------------------------------------------------------------- utilita'

def _marker(name: str) -> Path:
    return config.STATE_DIR / f"{name}.done"


def _done(name: str) -> bool:
    return _marker(name).is_file()


def _mark(name: str) -> None:
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    _marker(name).write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")


STEPS = ["ffmpeg", "corridorkey", "torch", "packages", "weights", "verify"]


def is_complete() -> bool:
    return all(_done(s) for s in STEPS)


def _download(url: str, dst: Path, progress, attempts: int = 8) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CorridorKeyWoa-installer"})
            with urllib.request.urlopen(req, timeout=60) as r, open(dst, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    buf = r.read(1 << 20)
                    if not buf:
                        break
                    f.write(buf)
                    got += len(buf)
                    if total:
                        progress(got / total)
            if total and dst.stat().st_size != total:
                raise IOError("download incompleto")
            return
        except Exception as e:  # rete instabile: riprova
            last = e
            log.warning("download %s fallito (%s), tentativo %d", url, e, i + 1)
            time.sleep(min(60, 5 * 2 ** i))  # backoff: ~5 min in totale
    log.error("download definitivamente fallito: %s: %s", url, last)
    raise NET_ERR


def _run_logged(cmd: list[str], on_line=None, env=None) -> int:
    log.info("RUN %s", " ".join(cmd))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=config.NO_WINDOW,
                         env=env or config.runtime_env(), text=True, encoding="utf-8",
                         errors="replace", bufsize=1)
    assert p.stdout is not None
    for line in p.stdout:
        line = line.rstrip()
        if line:
            log.info("  %s", line)
            if on_line:
                on_line(line)
    return p.wait()


def _dir_size(*dirs: Path) -> int:
    total = 0
    for d in dirs:
        if d.exists():
            for root, _, files in os.walk(d):
                for fn in files:
                    try:
                        total += os.path.getsize(os.path.join(root, fn))
                    except OSError:
                        pass
    return total


# ---------------------------------------------------------------- passi

def step_ffmpeg(ui):
    ui.status("Scarico ffmpeg (codifica video)…")
    tmp = config.RUNTIME_DIR / "dl" / "ffmpeg.zip"
    _download(config.FFMPEG_ZIP_URL, tmp, ui.progress)
    ui.status("Estraggo ffmpeg…")
    config.FFMPEG_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp) as z:
        for member in z.namelist():
            base = member.rsplit("/", 1)[-1]
            if base in ("ffmpeg.exe", "ffprobe.exe"):
                with z.open(member) as src, open(config.FFMPEG_DIR / base, "wb") as out:
                    shutil.copyfileobj(src, out)
    if not (config.FFMPEG.is_file() and config.FFPROBE.is_file()):
        raise FriendlyError("Installazione non riuscita",
                            "Il pacchetto ffmpeg scaricato non è valido. Premi «Riprova».")
    tmp.unlink(missing_ok=True)


def step_corridorkey(ui):
    ui.status("Scarico CorridorKey 2.0…")
    tmp = config.RUNTIME_DIR / "dl" / "corridorkey.zip"
    _download(config.CK_ZIP_URL, tmp, ui.progress)
    ui.status("Estraggo CorridorKey 2.0…")
    staging = config.RUNTIME_DIR / "ck_staging"
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(tmp) as z:
        z.extractall(staging)
    inner = next(staging.iterdir())
    # Conserva eventuali pesi gia' scaricati (reinstallazione/aggiornamento).
    keep = {}
    for sub in ("weights", "vfms"):
        if (config.CK_DIR / sub).exists():
            keep[sub] = config.RUNTIME_DIR / f"keep_{sub}"
            shutil.rmtree(keep[sub], ignore_errors=True)
            shutil.move(str(config.CK_DIR / sub), keep[sub])
    shutil.rmtree(config.CK_DIR, ignore_errors=True)
    shutil.move(str(inner), config.CK_DIR)
    for sub, path in keep.items():
        shutil.rmtree(config.CK_DIR / sub, ignore_errors=True)
        shutil.move(str(path), config.CK_DIR / sub)
    shutil.rmtree(staging, ignore_errors=True)
    tmp.unlink(missing_ok=True)
    if not (config.CK_DIR / "infer.py").is_file():
        raise FriendlyError("Installazione non riuscita",
                            "Il pacchetto CorridorKey scaricato non è valido. Premi «Riprova».")


_PIP_PROGRESS = re.compile(r"Progress (\d+) of (\d+)")


def _pip(ui, args: list[str], label: str):
    def on_line(line):
        m = _PIP_PROGRESS.search(line)
        if m:
            done, total = int(m.group(1)), int(m.group(2))
            if total > 20_000_000:  # mostra solo i file grandi
                ui.progress(done / total)
        elif line.startswith("Downloading") or line.startswith("Collecting"):
            name = line.split()[1].split("/")[-1][:60]
            ui.detail(f"{label}: {name}")
        elif line.startswith("Installing collected"):
            ui.detail(f"{label}: installazione in corso…")
            ui.progress(None)

    cmd = [str(config.PYTHON), "-m", "pip", "install", "--disable-pip-version-check",
           "--no-warn-script-location", "--progress-bar", "raw", *args]
    for attempt in range(6):
        rc = _run_logged(cmd, on_line)
        if rc == 0:
            return
        log.warning("pip fallito (rc=%s), tentativo %d", rc, attempt + 1)
        time.sleep(min(60, 5 * 2 ** attempt))
    raise NET_ERR


def step_torch(ui):
    ui.status("Installo PyTorch con supporto GPU (circa 3 GB)…")
    _pip(ui, [*config.TORCH_PKGS, "--index-url", config.TORCH_INDEX], "PyTorch")


def step_packages(ui):
    ui.status("Installo le librerie necessarie…")
    _pip(ui, config.PIP_PKGS, "Librerie")


def step_weights(ui):
    ui.status("Scarico il modello CorridorKey (circa 5 GB)…")
    targets = (config.CK_DIR / "weights", config.CK_DIR / "vfms")
    stop = threading.Event()

    def poll():
        while not stop.wait(1.0):
            ui.progress(min(0.99, _dir_size(*targets) / WEIGHTS_EXPECTED_BYTES))

    t = threading.Thread(target=poll, daemon=True)
    t.start()
    env = config.runtime_env()
    env["HF_HOME"] = str(config.RUNTIME_DIR / "hf_home")
    env["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    env.pop("HF_HUB_OFFLINE", None)
    try:
        for attempt in range(6):
            rc = _run_logged([str(config.PYTHON), "-I",
                              str(config.CK_DIR / "scripts" / "download_weights.py"),
                              "--package_root", str(config.CK_DIR)],
                             lambda l: ui.detail(l[:80]) if l.startswith("[") else None,
                             env=env)
            if rc == 0:
                break
            log.warning("download pesi fallito (rc=%s), tentativo %d", rc, attempt + 1)
            time.sleep(min(60, 5 * 2 ** attempt))
        else:
            raise NET_ERR
    finally:
        stop.set()
    if not (config.CK_DIR / "weights" / "corridorkey_v2.safetensors").is_file():
        raise NET_ERR


def step_verify(ui):
    ui.status("Verifico l'installazione e la scheda video…")
    ui.progress(None)
    code = ("import torch, cv2, PySide6, transformers, timm, utils3d;"
            "assert torch.cuda.is_available();"
            "x=torch.ones(4,device='cuda');print('OK', torch.__version__, float(x.sum()))")
    lines = []
    rc = _run_logged([str(config.PYTHON), "-c", code], lines.append)
    if rc != 0 or not any(l.startswith("OK") for l in lines):
        raise FriendlyError(
            "La scheda video non risponde",
            "I componenti sono installati ma la prova sulla scheda video non è riuscita.\n\n"
            "Aggiorna il driver NVIDIA da https://www.nvidia.com/it-it/drivers/ , "
            "riavvia il computer e riapri il programma.")


STEP_FUNCS = {
    "ffmpeg": step_ffmpeg, "corridorkey": step_corridorkey, "torch": step_torch,
    "packages": step_packages, "weights": step_weights, "verify": step_verify,
}


def run_all(ui) -> None:
    rep = gpucheck.check_hardware()
    if not rep.ok:
        raise FriendlyError(rep.title, rep.message)
    config.RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(config.RUNTIME_DIR).free / 1e9
    pending = [s for s in STEPS if not _done(s)]
    if free_gb < MIN_FREE_GB and {"torch", "weights"} & set(pending):
        raise FriendlyError(
            "Spazio su disco insufficiente",
            f"Servono almeno {MIN_FREE_GB} GB liberi sul disco C:, "
            f"ora ce ne sono {free_gb:.0f}.\nLibera spazio e riapri il programma.")
    for i, name in enumerate(STEPS):
        if _done(name):
            continue
        ui.step(i, len(STEPS))
        ui.progress(0.0)
        ui.detail("")
        STEP_FUNCS[name](ui)
        _mark(name)
    shutil.rmtree(config.RUNTIME_DIR / "dl", ignore_errors=True)


# ---------------------------------------------------------------- interfaccia

def run_setup_window() -> bool:
    """Mostra la finestra di installazione. True se completata."""
    import tkinter as tk
    from tkinter import ttk

    events: queue.Queue = queue.Queue()

    class UI:
        def status(self, s): events.put(("status", s))
        def detail(self, s): events.put(("detail", s))
        def progress(self, v): events.put(("progress", v))
        def step(self, i, n): events.put(("step", (i, n)))

    root = tk.Tk()
    root.title(f"{config.APP_NAME} — Installazione")
    root.geometry("560x260")
    root.resizable(False, False)
    ico = config.ROOT / "app" / "assets" / "icon.ico"
    if ico.is_file():
        try:
            root.iconbitmap(str(ico))
        except Exception:
            pass
    frm = ttk.Frame(root, padding=20)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text="Preparazione di CorridorKey Woa",
              font=("Segoe UI", 13, "bold")).pack(anchor="w")
    ttk.Label(frm, text="Al primo avvio vengono scaricati i componenti necessari (circa 9 GB).\n"
                        "Può richiedere diversi minuti. Puoi lasciare il computer acceso.",
              foreground="#555").pack(anchor="w", pady=(4, 12))
    step_var = tk.StringVar(value="")
    status_var = tk.StringVar(value="Controllo la scheda video…")
    detail_var = tk.StringVar(value="")
    ttk.Label(frm, textvariable=step_var, foreground="#555").pack(anchor="w")
    ttk.Label(frm, textvariable=status_var, font=("Segoe UI", 10)).pack(anchor="w")
    bar = ttk.Progressbar(frm, length=520, mode="determinate", maximum=1000)
    bar.pack(fill="x", pady=8)
    ttk.Label(frm, textvariable=detail_var, foreground="#777").pack(anchor="w")
    btns = ttk.Frame(frm)
    btns.pack(anchor="e", side="bottom")
    result = {"ok": False}
    worker = {"t": None}

    def start():
        for w in btns.winfo_children():
            w.destroy()
        def target():
            try:
                run_all(UI())
                events.put(("done", None))
            except FriendlyError as e:
                log.error("setup: %s", e.message)
                events.put(("error", (e.title, e.message)))
            except Exception:
                log.error("setup: errore imprevisto\n%s", traceback.format_exc())
                events.put(("error", ("Installazione non riuscita",
                                      "Si è verificato un problema durante l'installazione.\n"
                                      "Premi «Riprova». Se il problema persiste, contatta "
                                      "il supporto tecnico indicando il file di log:\n"
                                      f"{config.LOG_DIR / 'setup.log'}")))
        worker["t"] = threading.Thread(target=target, daemon=True)
        worker["t"].start()

    indet = {"on": False}

    def pump():
        try:
            while True:
                kind, val = events.get_nowait()
                if kind == "status":
                    status_var.set(val)
                elif kind == "detail":
                    detail_var.set(val)
                elif kind == "step":
                    step_var.set(f"Passo {val[0] + 1} di {val[1]}")
                elif kind == "progress":
                    if val is None:
                        if not indet["on"]:
                            bar.configure(mode="indeterminate")
                            bar.start(15)
                            indet["on"] = True
                    else:
                        if indet["on"]:
                            bar.stop()
                            bar.configure(mode="determinate")
                            indet["on"] = False
                        bar["value"] = int(val * 1000)
                elif kind == "done":
                    result["ok"] = True
                    root.destroy()
                    return
                elif kind == "error":
                    title, msg = val
                    if indet["on"]:
                        bar.stop()
                        indet["on"] = False
                    status_var.set(title)
                    detail_var.set("")
                    from tkinter import messagebox
                    messagebox.showerror(title, msg, parent=root)
                    ttk.Button(btns, text="Riprova", command=start).pack(side="right", padx=4)
                    ttk.Button(btns, text="Chiudi", command=root.destroy).pack(side="right")
        except queue.Empty:
            pass
        root.after(100, pump)

    def on_close():
        t = worker["t"]
        if t is not None and t.is_alive():
            from tkinter import messagebox
            if not messagebox.askyesno(
                    "Interrompere?",
                    "L'installazione è in corso. Se chiudi ora riprenderà al prossimo avvio.\n\n"
                    "Vuoi chiudere?", parent=root):
                return
            root.destroy()
            os._exit(0)  # termina anche eventuali processi pip in corso
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.after(200, start)
    root.after(100, pump)
    root.mainloop()
    return result["ok"]


def main_cli() -> int:
    """Esecuzione senza finestra (per test automatici)."""
    class UI:
        last = -1.0
        def status(self, s): print(s, flush=True)
        def detail(self, s): pass
        def progress(self, v):
            if v is not None and v - self.last >= 0.1:
                print(f"  {v*100:.0f}%", flush=True); self.last = v
            if v == 0.0:
                self.last = 0.0
        def step(self, i, n): print(f"[{i+1}/{n}]", flush=True)
    try:
        run_all(UI())
    except FriendlyError as e:
        print(f"ERRORE: {e.title}: {e.message}", file=sys.stderr)
        return 1
    return 0
