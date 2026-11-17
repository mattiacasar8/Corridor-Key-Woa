"""Percorsi e costanti condivise. Tutto vive sotto la cartella di installazione."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "CorridorKey Woa"
APP_VERSION = "1.0.0"

# Upstream CorridorKey 2.0, fissato a un commit preciso per riproducibilita'.
CK_COMMIT = "485f5e9ab759ead6138cc990776184b59d6ea971"
CK_ZIP_URL = f"https://github.com/nikopueringer/CorridorKey2.0/archive/{CK_COMMIT}.zip"

FFMPEG_ZIP_URL = ("https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/"
                  "ffmpeg-9.0.2-essentials_build.zip")

TORCH_INDEX = "https://download.pytorch.org/whl/cu128"
TORCH_PKGS = ["torch==2.9.1", "torchvision==0.24.1"]
# requirements.txt di upstream, con utils3d preso come archivio zip (niente git richiesto).
PIP_PKGS = [
    "numpy>=1.26,<2", "opencv-python>=4.11", "transformers>=4.57,<5", "timm>=1.0",
    "safetensors>=0.6", "huggingface-hub>=0.36", "einops>=0.8", "scipy>=1.16",
    "pillow>=11", "tqdm>=4.67",
    "utils3d @ https://github.com/EasternJournalist/utils3d/archive/"
    "83bfa5bda008803f6521ce9547f94023b8afeddd.zip",
    "PySide6-Essentials>=6.8",
]

OUTPUT_SUBDIR = "CK_alpha"
VIDEO_EXTS = {".mov", ".mp4", ".mxf", ".avi", ".mkv", ".m4v", ".webm", ".mts", ".m2ts"}

# Requisiti minimi GPU (README upstream: RTX 30 o superiore, >= 4 GB VRAM).
MIN_COMPUTE_CAPABILITY = (8, 0)
MIN_VRAM_GB = 4.0
MIN_DRIVER = 570.0  # CUDA 12.8 (wheel cu128 di PyTorch)


def install_root() -> Path:
    """Cartella di installazione: quella che contiene python/ e app/."""
    env = os.environ.get("CKWOA_ROOT")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2]


ROOT = install_root()
PYTHON_DIR = ROOT / "python"
PYTHONW = PYTHON_DIR / "pythonw.exe"
PYTHON = PYTHON_DIR / "python.exe"
RUNTIME_DIR = ROOT / "runtime"
CK_DIR = RUNTIME_DIR / "CorridorKey2.0"
FFMPEG_DIR = RUNTIME_DIR / "ffmpeg"
FFMPEG = FFMPEG_DIR / "ffmpeg.exe"
FFPROBE = FFMPEG_DIR / "ffprobe.exe"
STATE_DIR = RUNTIME_DIR / "state"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(ROOT))) / "CorridorKeyWoa"
LOG_DIR = DATA_DIR / "logs"
TEMP_DIR = DATA_DIR / "temp"

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


def runtime_env() -> dict:
    env = dict(os.environ)
    env["PATH"] = str(FFMPEG_DIR) + os.pathsep + str(PYTHON_DIR) + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    env["HF_HUB_DISABLE_TELEMETRY"] = "1"
    return env
