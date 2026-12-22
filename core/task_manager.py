# -*- coding: utf-8 -*-
"""Background-task helper so heavy analyses do not freeze the QGIS interface."""
import traceback

from qgis.core import QgsTask


class AnalysisTask(QgsTask):
    """Run ``func(progress_cb, is_cancelled)`` off the main thread.

    ``func`` must not touch QGIS layers/GUI objects; pass it plain data only.
    Callbacks ``on_done(result)``, ``on_error(message)`` and ``on_cancel()`` are
    invoked on the main thread (QgsTask.finished).
    """

    def __init__(self, description, func, on_done, on_error, on_cancel=None):
        super().__init__(description, QgsTask.CanCancel)
        self._func = func
        self._on_done = on_done
        self._on_error = on_error
        self._on_cancel = on_cancel
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self._func(lambda p: self.setProgress(float(p)), self.isCanceled)
            return not self.isCanceled()
        except Exception as exc:  # noqa: BLE001 - reported to the user
            self.error = "{}\n\n{}".format(exc, traceback.format_exc())
            return False

    def finished(self, ok):
        try:
            if ok:
                self._on_done(self.result)
            elif self.isCanceled():
                if self._on_cancel:
                    self._on_cancel()
            else:
                self._on_error(self.error or "Unknown error in background task.")
        except RuntimeError:
            # The dialog was deleted before the task finished; nothing to update.
            pass
