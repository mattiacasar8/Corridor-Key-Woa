"""Test end-to-end della GUI reale (offscreen): aggiunge clip alla coda, preme Avvia,
attende la fine e stampa lo stato di ogni riga.

Uso (con il Python installato): python batch_gui_test.py <percorso clip o cartella> ...
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
inst = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "CorridorKeyWoa"
sys.path.insert(0, str(inst / "app"))

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from ckwoa import gui  # noqa: E402

# Nessun popup bloccante in modalita' test: stampa e prosegue.
QMessageBox.critical = staticmethod(lambda *a, **k: print("POPUP critical:", a[1:]))
QMessageBox.information = staticmethod(lambda *a, **k: print("POPUP info:", a[1:]))

app = QApplication([])
w = gui.MainWindow()
w.run_gpu_check()
print("GPU:", w.gpu_label.text(), "ok=", w.gpu_ok)
w.add_paths(sys.argv[1:])
print("in coda:", [str(i["path"].name) for i in w.items])
t0 = time.time()
w.start()
last = ""
while w.running():
    app.processEvents()
    time.sleep(0.05)
    line = " | ".join(f"{w.table.item(r,1).text()} {w._bar(r).value()/10:.0f}%"
                      for r in range(w.table.rowCount()))
    if line != last and int(time.time()) % 15 == 0:
        print(f"[{time.time()-t0:6.0f}s] {line}", flush=True)
        last = line
app.processEvents()
print("\nOVERALL:", w.overall.text())
for r, it in enumerate(w.items):
    print(f"  {it['path'].name}: {it['status']} — {w.table.item(r,1).toolTip()}")
