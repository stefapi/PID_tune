"""Cancellable modal analyses for the guided workspace."""

from PySide6.QtCore import QThread
from PySide6.QtWidgets import QDialog

from pid_tune import i18n

from .before_after import ERRORS


class Worker(QThread):
    def __init__(self, parent, compute, *args):
        super().__init__(parent)
        self.compute = compute
        self.args = args
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self.compute(
                *self.args, cancelled=self.isInterruptionRequested
            )
        except InterruptedError:
            pass
        except ERRORS as exc:
            self.error = str(exc)


class AnalysisDialog(QDialog):
    def run_analysis(self):
        self.worker.start()
        try:
            if self.exec() == QDialog.DialogCode.Accepted:
                return self.advice.selection()
        finally:
            self.worker.requestInterruption()
            self.worker.wait()
            self.deleteLater()

    def done(self, result):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            self.close_button.setEnabled(False)
            self.message.setText(i18n.text("Cancellation in progress..."))
            return
        super().done(result)

    def finished_analysis(self):
        if not self.close_button.isEnabled():
            self.reject()
            return
        self.close_button.setText(i18n.text("Close"))
        if not self.worker.result:
            self.message.setText(
                self.worker.error or i18n.text("Analysis interrupted.")
            )
            return
        self.mode.setEnabled(True)
        self.draw()
