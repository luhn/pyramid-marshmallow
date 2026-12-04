import os

from hupper.polling import PollingFileMonitor


class ReadyMonitor(PollingFileMonitor):
    """
    A hupper file monitor for tests.  Use it by setting the
    ``HUPPER_DEFAULT_MONITOR`` environment variable to
    ``tests.openapi.cli.helpers.ReadyMonitor``.

    hupper records a file's starting mtime the first time it scans it, and
    gives no signal when that happens, so a change made before then is never
    noticed.  This monitor appends each path to the file named by the
    ``HUPPER_READY_FILE`` environment variable once it has been scanned, so
    tests can wait for it.  It also polls every 0.1 seconds instead of every
    second.

    """

    def __init__(self, callback, interval=1, **kw):
        super().__init__(callback, interval=0.1, **kw)

    def check_reload(self, paths):
        new = [path for path in paths if path not in self.mtimes]
        super().check_reload(paths)
        if new:
            with open(os.environ["HUPPER_READY_FILE"], "a") as fh:
                fh.writelines(path + "\n" for path in new)
