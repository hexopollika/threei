"""Window-modal operation UI; background jobs never touch Qt or live layers."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from time import monotonic
from typing import Any, Callable

from qtpy.QtCore import QTimer, Qt
from qtpy.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from threei.operation import (
    operation_control_t,
    operation_cancelled_t,
)


class operation_dialog_t(QDialog):
    def __init__(self, parent, title: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(380)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.control = operation_control_t()
        self.stage = QLabel("Preparing…", self)
        self.stage.setWordWrap(True)
        self.stage.setTextFormat(Qt.TextFormat.PlainText)
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 0)
        self.details = QLabel("", self)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.elapsed = QLabel("Elapsed 00:00", self)
        self.button = QPushButton("Cancel", self)
        layout = QVBoxLayout(self)
        for widget in (self.stage, self.bar, self.details, self.elapsed, self.button):
            layout.addWidget(widget)
        self.button.clicked.connect(self.reject)
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._poll)
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="archive-io"
        )
        self._future: Future | None = None
        self._prepare: Callable | None = None
        self._finish: Callable | None = None
        self._started = monotonic()
        self._running = False
        self._finishing = False
        self._cancelling = False
        self._disposed = False
        self.succeeded = False
        self.result_value: Any = None

    def execute(
        self, prepare: Callable[[], Callable], finish: Callable | None = None
    ) -> bool:
        self._prepare = prepare
        self._finish = finish
        self._running = True
        self._started = monotonic()
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            frame = self.frameGeometry()
            frame.moveCenter(parent.frameGeometry().center())
            self.move(frame.topLeft())
        self._timer.start()
        QTimer.singleShot(0, self._begin)
        try:
            self.exec()
            return self.succeeded
        finally:
            self.dispose()

    def watch(self, *, modal: bool, started: float) -> None:
        """Present an externally scheduled group without owning its workers."""
        self._running = True
        self.finished.connect(self.dispose)
        self._started = started
        self.setWindowModality(Qt.WindowModality.WindowModal if modal else Qt.WindowModality.NonModal)
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            frame = self.frameGeometry()
            frame.moveCenter(parent.frameGeometry().center())
            self.move(frame.topLeft())
        self._timer.start()
        self.show()

    def finish_watch(self, error: Exception | None = None) -> None:
        if error is not None:
            self._failed(error)
        else:
            self.dispose()

    def _begin(self):
        if self._disposed:
            return
        try:
            self.control.check()
            assert self._prepare is not None
            job = self._prepare()
            self.control.check()
            self._future = self._executor.submit(job)
        except Exception as exc:
            self._failed(exc)

    def checkpoint(self, stage: str) -> None:
        """Yield between GUI-only restore steps while the parent remains modal."""
        self.control.report(stage)
        self._refresh()
        QApplication.processEvents()
        self.control.check()

    def recovery_checkpoint(self, stage: str) -> None:
        self._cancelling = False
        self.control.begin_recovery(stage)
        self._refresh()
        QApplication.processEvents()

    def _poll(self):
        if self._disposed:
            return
        self._refresh()
        if self._future is None or not self._future.done() or self._finishing:
            return
        self._finishing = True
        try:
            value = self._future.result()
            if self._finish is not None:
                self.control.check()
                value = self._finish(value)
            self.result_value = value
            self.succeeded = True
            self._running = False
            super().accept()
        except Exception as exc:
            self._failed(exc)

    def _refresh(self):
        progress = self.control.progress
        self.stage.setText("Cancelling… waiting for a safe stopping point" if self._cancelling else progress.stage)
        self.button.setEnabled(progress.cancellable and not self._cancelling)
        if progress.total > 0:
            self.bar.setRange(0, 1000)
            self.bar.setValue(
                min(1000, int(1000 * progress.completed / progress.total))
            )
            if progress.unit == "bytes":
                detail = f"Processed {progress.completed / 2**20:,.1f} of {progress.total / 2**20:,.1f} MiB"
            else:
                detail = f"{progress.completed:,} of {progress.total:,} {progress.unit}"
            self.details.setText(detail)
        else:
            self.bar.setRange(0, 0)
            self.details.clear()
        seconds = int(monotonic() - self._started)
        self.elapsed.setText(f"Elapsed {seconds // 60:02d}:{seconds % 60:02d}")

    def _failed(self, exc: Exception):
        self._running = False
        self._timer.stop()
        if isinstance(exc, operation_cancelled_t):
            super().reject()
            return
        self.stage.setText("Operation failed")
        self.details.setWordWrap(True)
        self.details.setText(str(exc))
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.button.setText("Close")
        self.button.setEnabled(True)

    def reject(self):
        if self._running:
            if self.control.cancel():
                self._cancelling = True
                self._refresh()
            return
        super().reject()

    def closeEvent(self, event):
        if self._running:
            event.ignore()
            self.reject()
        else:
            super().closeEvent(event)

    def dispose(self):
        if self._disposed:
            return
        self._disposed = True
        self.control.cancel()
        self._timer.stop()
        self._executor.shutdown(wait=True, cancel_futures=True)
        self._future = None
        self._prepare = None
        self._finish = None
        self._running = False
        super().reject()
