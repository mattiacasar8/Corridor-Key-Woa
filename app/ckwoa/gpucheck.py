"""Verifica GPU e driver con messaggi comprensibili per l'utente (italiano)."""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import config


@dataclass
class GpuReport:
    ok: bool
    title: str
    message: str
    gpu_name: str = ""
    driver: str = ""
    vram_gb: float = 0.0
    warnings: list[str] = field(default_factory=list)


def _find_nvidia_smi() -> str | None:
    p = shutil.which("nvidia-smi")
    if p:
        return p
    for cand in (Path(r"C:\Windows\System32\nvidia-smi.exe"),
                 Path(r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe")):
        if cand.is_file():
            return str(cand)
    return None


def _query_smi():
    smi = _find_nvidia_smi()
    if not smi:
        return None
    try:
        out = subprocess.run(
            [smi, "--query-gpu=name,driver_version,memory.total,compute_cap",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=20, creationflags=config.NO_WINDOW)
    except Exception:
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    gpus = []
    for line in out.stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        name, drv, mem, cc = parts[:4]
        try:
            mem_gb = float(mem) / 1024.0
        except ValueError:
            mem_gb = 0.0
        try:
            major, minor = (int(x) for x in cc.split("."))
        except ValueError:
            major, minor = 0, 0
        gpus.append((name, drv, mem_gb, (major, minor)))
    return gpus


_DRIVER_URL = "https://www.nvidia.com/it-it/drivers/"


def check_hardware() -> GpuReport:
    """Controllo senza PyTorch: usato dall'installer e all'avvio."""
    gpus = _query_smi()
    if gpus is None:
        return GpuReport(
            False, "Scheda video NVIDIA non trovata",
            "CorridorKey richiede una scheda video NVIDIA (serie RTX 30 o più recente) "
            "con i driver NVIDIA installati.\n\n"
            "Se il computer ha una scheda NVIDIA, installa o aggiorna il driver da:\n"
            f"{_DRIVER_URL}\npoi riavvia il computer e riapri il programma.")
    if not gpus:
        return GpuReport(False, "Nessuna GPU NVIDIA attiva",
                         "Il driver NVIDIA è installato ma non vede nessuna scheda video. "
                         "Riavvia il computer; se il problema resta reinstalla il driver da:\n"
                         f"{_DRIVER_URL}")
    # Scegli la GPU migliore (piu' VRAM).
    name, drv, mem_gb, cc = max(gpus, key=lambda g: g[2])
    rep = GpuReport(True, "GPU compatibile", "", name, drv, mem_gb)
    if cc < config.MIN_COMPUTE_CAPABILITY:
        rep.ok = False
        rep.title = "Scheda video troppo vecchia"
        rep.message = (f"La scheda video {name} non è supportata da CorridorKey.\n\n"
                       "Serve una NVIDIA GeForce RTX serie 30 o più recente "
                       "(oppure una scheda professionale equivalente).")
        return rep
    if mem_gb < config.MIN_VRAM_GB:
        rep.ok = False
        rep.title = "Memoria video insufficiente"
        rep.message = (f"La scheda video {name} ha {mem_gb:.0f} GB di memoria: "
                       f"ne servono almeno {config.MIN_VRAM_GB:.0f}.")
        return rep
    try:
        drv_num = float(".".join(drv.split(".")[:2]))
    except ValueError:
        drv_num = 0.0
    if drv_num < config.MIN_DRIVER:
        rep.ok = False
        rep.title = "Driver NVIDIA da aggiornare"
        rep.message = (f"Il driver della scheda video è la versione {drv}, troppo vecchia.\n\n"
                       f"Aggiorna il driver NVIDIA (versione {config.MIN_DRIVER:.0f} o successiva) da:\n"
                       f"{_DRIVER_URL}\npoi riavvia il computer e riapri il programma.")
        return rep
    if mem_gb < 8:
        rep.warnings.append("La scheda ha poca memoria video: i clip in 4K saranno lenti.")
    rep.message = f"{name} — {mem_gb:.0f} GB — driver {drv}"
    return rep


def check_torch() -> GpuReport | None:
    """Controllo con PyTorch (dopo l'installazione). None = tutto ok."""
    try:
        import torch
    except Exception:
        return GpuReport(False, "Installazione incompleta",
                         "Alcuni componenti non risultano installati correttamente.\n"
                         "Chiudi il programma e riaprilo: l'installazione verrà completata.")
    try:
        if not torch.cuda.is_available():
            return GpuReport(False, "La GPU non è utilizzabile",
                             "La scheda video NVIDIA non risponde ai programmi di calcolo.\n\n"
                             "Aggiorna il driver NVIDIA da:\n"
                             f"{_DRIVER_URL}\npoi riavvia il computer.")
        cc = torch.cuda.get_device_capability(0)
        arch = f"sm_{cc[0]}{cc[1]}"
        if arch not in torch.cuda.get_arch_list() and f"compute_{cc[0]}{cc[1]}" not in torch.cuda.get_arch_list():
            return GpuReport(False, "Scheda video non supportata",
                             f"La scheda {torch.cuda.get_device_name(0)} non è supportata "
                             "da questa versione del programma.")
        x = torch.ones(8, device="cuda")
        _ = float((x * 2).sum().item())
    except Exception:
        return GpuReport(False, "La GPU non è utilizzabile",
                         "La prova di calcolo sulla scheda video non è riuscita.\n\n"
                         "Chiudi altri programmi che usano la GPU, aggiorna il driver NVIDIA da:\n"
                         f"{_DRIVER_URL}\ne riavvia il computer.")
    return None
