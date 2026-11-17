"""Punto di ingresso (icona sul desktop). Nessuna console visibile."""
import logging
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ckwoa import config  # noqa: E402


def _setup_logging(name):
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(config.LOG_DIR / name), level=logging.INFO, encoding="utf-8",
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _fatal(title, msg):
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror(title, msg, parent=r)
        r.destroy()
    except Exception:
        pass


def main():
    args = sys.argv[1:]
    _setup_logging("app.log")
    from ckwoa import setup_runtime
    if "--setup-cli" in args:  # usato dai test automatici
        return setup_runtime.main_cli()
    if not setup_runtime.is_complete():
        logging.getLogger("ckwoa").info("runtime incompleto: avvio installazione")
        if not setup_runtime.run_setup_window():
            return 1
    from ckwoa.gui import run_gui
    return run_gui([a for a in args if not a.startswith("--")])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        logging.getLogger("ckwoa").error("errore fatale\n%s", traceback.format_exc())
        _fatal(config.APP_NAME,
               "Il programma ha incontrato un problema e deve chiudersi.\n\n"
               "Riaprilo dall'icona sul desktop. Se il problema si ripete, contatta il "
               f"supporto tecnico indicando questo file:\n{config.LOG_DIR / 'app.log'}")
        sys.exit(1)
