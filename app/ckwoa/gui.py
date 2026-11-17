"""Finestra principale: coda di clip con drag & drop, Avvia/Ferma, apri output."""
from __future__ import annotations

import logging
import os
import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QStyle, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import config, gpucheck, runner

log = logging.getLogger("ckwoa.gui")

ST_WAIT, ST_RUN, ST_DONE, ST_WARN, ST_FAIL, ST_STOP = (
    "In attesa", "In corso", "Completato", "Completato (avviso)", "Non riuscito", "Fermato")


class Worker(QObject):
    progress = Signal(int, float, str)       # riga, frazione, testo
    finished_clip = Signal(int, str, str)    # riga, stato, messaggio
    all_done = Signal()

    def __init__(self, get_next):
        super().__init__()
        self.get_next = get_next
        self.stop = threading.Event()
        self.log_file = config.LOG_DIR / f"keying_{time.strftime('%Y%m%d')}.log"

    def run(self):
        while not self.stop.is_set():
            item = self.get_next()
            if item is None:
                break
            row, path = item
            try:
                res = runner.key_clip(
                    path, lambda f, t, r=row: self.progress.emit(r, f, t),
                    self.stop, self.log_file)
            except runner.Cancelled:
                self.finished_clip.emit(row, ST_STOP, "Interrotto dall'utente.")
                break
            except Exception:
                log.error("errore imprevisto su %s\n%s", path, traceback.format_exc())
                self.finished_clip.emit(row, ST_FAIL, "Errore imprevisto. Dettagli nel file di log.")
                continue  # la coda prosegue
            if res.ok and res.warning:
                self.finished_clip.emit(row, ST_WARN, res.warning)
            elif res.ok:
                self.finished_clip.emit(row, ST_DONE, str(res.output))
            else:
                self.finished_clip.emit(row, ST_FAIL, res.message)
        self.all_done.emit()


class DropTable(QTableWidget):
    dropped = Signal(list)

    def __init__(self):
        super().__init__(0, 3)
        self.setAcceptDrops(True)
        self.setHorizontalHeaderLabels(["Clip", "Stato", "Avanzamento"])
        h = self.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Fixed)
        self.setColumnWidth(2, 220)
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setWordWrap(False)
        self._hint = QLabel("Trascina qui file video o cartelle", self.viewport())
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setStyleSheet("color:#888; font-size:16px;")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._hint.setGeometry(self.viewport().rect())

    def update_hint(self):
        self._hint.setVisible(self.rowCount() == 0)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)
            e.acceptProposedAction()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(config.APP_NAME)
        self.resize(900, 520)
        self.items: list[dict] = []   # {path, status, output}
        self.lock = threading.Lock()
        self.thread: QThread | None = None
        self.worker: Worker | None = None
        self.gpu_ok = False

        central = QWidget()
        lay = QVBoxLayout(central)
        self.gpu_label = QLabel("Controllo la scheda video…")
        self.gpu_label.setStyleSheet("color:#666;")
        lay.addWidget(self.gpu_label)

        self.table = DropTable()
        self.table.dropped.connect(self.add_paths)
        self.table.itemSelectionChanged.connect(self.refresh_buttons)
        lay.addWidget(self.table, 1)

        row = QHBoxLayout()
        st = self.style()
        self.btn_add = QPushButton(st.standardIcon(QStyle.SP_FileIcon), "Aggiungi file…")
        self.btn_add_dir = QPushButton(st.standardIcon(QStyle.SP_DirIcon), "Aggiungi cartella…")
        self.btn_remove = QPushButton("Rimuovi")
        self.btn_clear = QPushButton("Svuota completati")
        self.btn_start = QPushButton(st.standardIcon(QStyle.SP_MediaPlay), "Avvia")
        self.btn_stop = QPushButton(st.standardIcon(QStyle.SP_MediaStop), "Ferma")
        self.btn_open = QPushButton(st.standardIcon(QStyle.SP_DirOpenIcon), "Apri cartella output")
        for b in (self.btn_add, self.btn_add_dir, self.btn_remove, self.btn_clear):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.btn_open, self.btn_start, self.btn_stop):
            row.addWidget(b)
        self.btn_start.setStyleSheet("font-weight:bold; padding:6px 18px;")
        lay.addLayout(row)

        self.overall = QLabel("")
        lay.addWidget(self.overall)
        self.setCentralWidget(central)

        self.btn_add.clicked.connect(self.pick_files)
        self.btn_add_dir.clicked.connect(self.pick_dir)
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_clear.clicked.connect(self.clear_done)
        self.btn_start.clicked.connect(self.start)
        self.btn_stop.clicked.connect(self.stop)
        self.btn_open.clicked.connect(self.open_output)
        self.table.doubleClicked.connect(lambda _: self.open_output())
        self.refresh_buttons()
        QTimer.singleShot(100, self.run_gpu_check)

    # ------------------------------------------------------------ GPU
    def run_gpu_check(self):
        rep = gpucheck.check_hardware()
        if rep.ok:
            err = gpucheck.check_torch()
            if err is not None:
                rep = err
        if not rep.ok:
            self.gpu_label.setText(f"⚠ {rep.title}")
            self.gpu_label.setStyleSheet("color:#b00020; font-weight:bold;")
            QMessageBox.critical(self, rep.title, rep.message)
            self.gpu_ok = False
        else:
            txt = f"Scheda video: {rep.message}"
            if rep.warnings:
                txt += "   ·   " + " ".join(rep.warnings)
            self.gpu_label.setText(txt)
            self.gpu_ok = True
        self.refresh_buttons()

    # ------------------------------------------------------------ coda
    def add_paths(self, paths):
        files = runner.collect_inputs(paths)
        if not files:
            QMessageBox.information(self, "Nessun video",
                                    "Non ho trovato file video (.mov, .mp4, .mxf, …) "
                                    "negli elementi trascinati.")
            return
        existing = {str(i["path"]).lower() for i in self.items
                    if i["status"] in (ST_WAIT, ST_RUN)}
        with self.lock:
            for f in files:
                if str(f).lower() in existing:
                    continue
                self.items.append({"path": f, "status": ST_WAIT, "output": None})
                r = self.table.rowCount()
                self.table.insertRow(r)
                it = QTableWidgetItem(f.name)
                it.setToolTip(str(f))
                self.table.setItem(r, 0, it)
                self.table.setItem(r, 1, QTableWidgetItem(ST_WAIT))
                bar = QProgressBar()
                bar.setRange(0, 1000)
                bar.setValue(0)
                bar.setTextVisible(True)
                bar.setFormat("")
                self.table.setCellWidget(r, 2, bar)
        self.table.update_hint()
        self.refresh_buttons()

    def pick_files(self):
        exts = " ".join(f"*{e}" for e in sorted(config.VIDEO_EXTS))
        files, _ = QFileDialog.getOpenFileNames(self, "Scegli i clip", "", f"Video ({exts})")
        if files:
            self.add_paths(files)

    def pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Scegli una cartella di clip")
        if d:
            self.add_paths([d])

    def remove_selected(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        with self.lock:
            for r in rows:
                if self.items[r]["status"] == ST_RUN:
                    continue
                self.items.pop(r)
                self.table.removeRow(r)
        self.table.update_hint()
        self.refresh_buttons()

    def clear_done(self):
        with self.lock:
            for r in range(len(self.items) - 1, -1, -1):
                if self.items[r]["status"] in (ST_DONE, ST_WARN):
                    self.items.pop(r)
                    self.table.removeRow(r)
        self.table.update_hint()
        self.refresh_buttons()

    def _next(self):
        with self.lock:
            for r, it in enumerate(self.items):
                if it["status"] == ST_WAIT:
                    it["status"] = ST_RUN
                    return r, it["path"]
        return None

    # ------------------------------------------------------------ esecuzione
    def running(self):
        return self.thread is not None

    def start(self):
        if self.running():
            return
        if not self.gpu_ok:
            self.run_gpu_check()
            if not self.gpu_ok:
                return
        with self.lock:
            for it in self.items:
                if it["status"] in (ST_FAIL, ST_STOP):
                    it["status"] = ST_WAIT
            for r, it in enumerate(self.items):
                self.table.item(r, 1).setText(it["status"])
                if it["status"] == ST_WAIT:
                    self._bar(r).setValue(0)
                    self._bar(r).setFormat("")
        if not any(i["status"] == ST_WAIT for i in self.items):
            return
        self.t0 = time.time()
        self.thread = QThread()
        self.worker = Worker(self._next)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished_clip.connect(self.on_clip_done)
        self.worker.all_done.connect(self.on_all_done)
        self.thread.start()
        self.refresh_buttons()

    def stop(self):
        if self.worker:
            self.worker.stop.set()
            self.overall.setText("Interruzione in corso…")
            self.btn_stop.setEnabled(False)

    def _bar(self, r) -> QProgressBar:
        return self.table.cellWidget(r, 2)

    def on_progress(self, r, frac, text):
        if r < self.table.rowCount():
            self.table.item(r, 1).setText(ST_RUN)
            self._bar(r).setValue(int(frac * 1000))
            self._bar(r).setFormat(f"{text}  %p%")
            self.table.item(r, 1).setToolTip(text)
        self.update_overall()

    def on_clip_done(self, r, status, msg):
        with self.lock:
            it = self.items[r]
            it["status"] = status
            if status in (ST_DONE, ST_WARN):
                it["output"] = runner.output_path_for(it["path"])
        item = self.table.item(r, 1)
        item.setText(status)
        item.setToolTip(msg)
        bar = self._bar(r)
        if status in (ST_DONE, ST_WARN):
            bar.setValue(1000)
            bar.setFormat("100%")
        else:
            bar.setFormat(msg if status == ST_FAIL else "")
            bar.setToolTip(msg)
        color = {ST_DONE: "#1b7f3b", ST_WARN: "#b26a00", ST_FAIL: "#b00020"}.get(status)
        if color:
            item.setForeground(QColor(color))
        self.update_overall()

    def on_all_done(self):
        self.thread.quit()
        self.thread.wait()
        self.thread = None
        self.worker = None
        for r, it in enumerate(self.items):
            if it["status"] == ST_RUN:
                it["status"] = ST_STOP
                self.table.item(r, 1).setText(ST_STOP)
        self.refresh_buttons()
        n_ok = sum(i["status"] in (ST_DONE, ST_WARN) for i in self.items)
        n_ko = sum(i["status"] == ST_FAIL for i in self.items)
        n_st = sum(i["status"] == ST_STOP for i in self.items)
        mins = (time.time() - self.t0) / 60
        msg = f"Fine coda: {n_ok} completati"
        if n_ko:
            msg += f", {n_ko} non riusciti (passa il mouse sullo stato per il motivo)"
        if n_st:
            msg += f", {n_st} fermati"
        msg += f" — {mins:.1f} min"
        self.overall.setText(msg)
        QApplication.alert(self)

    def update_overall(self):
        n = len(self.items)
        done = sum(i["status"] in (ST_DONE, ST_WARN, ST_FAIL) for i in self.items)
        if self.running():
            self.overall.setText(f"Elaborazione: {done} di {n} clip terminati")

    def open_output(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        target = None
        cands = [self.items[r] for r in rows] or self.items[::-1]
        for it in cands:
            d = it["path"].parent / config.OUTPUT_SUBDIR
            if d.is_dir():
                target = d
                break
        if target is None:
            QMessageBox.information(self, "Nessuna cartella",
                                    "La cartella CK_alpha verrà creata accanto ai clip "
                                    "dopo la prima elaborazione.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def refresh_buttons(self):
        running = self.running()
        has_wait = any(i["status"] in (ST_WAIT, ST_FAIL, ST_STOP) for i in self.items)
        self.btn_start.setEnabled(not running and has_wait and self.gpu_ok)
        self.btn_stop.setEnabled(running)
        # Durante l'elaborazione le righe non devono spostarsi (il worker usa l'indice).
        self.btn_remove.setEnabled(not running and bool(self.table.selectedIndexes()))
        self.btn_clear.setEnabled(not running and any(i["status"] in (ST_DONE, ST_WARN) for i in self.items))
        self.btn_open.setEnabled(bool(self.items))

    def closeEvent(self, e):
        if self.running():
            ans = QMessageBox.question(self, "Chiudere?",
                                       "C'è un'elaborazione in corso. Vuoi interromperla e chiudere?")
            if ans != QMessageBox.Yes:
                e.ignore()
                return
            self.worker.stop.set()
            self.thread.quit()
            self.thread.wait(15000)
        e.accept()


def run_gui(initial_paths: list[str] | None = None) -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName(config.APP_NAME)
    ico = config.ROOT / "app" / "assets" / "icon.ico"
    if ico.is_file():
        app.setWindowIcon(QIcon(str(ico)))
    w = MainWindow()
    w.show()
    if initial_paths:
        w.add_paths(initial_paths)
    return app.exec()
