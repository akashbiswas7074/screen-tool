#!/usr/bin/env python3
# ============================================================
# snip.py - Windows-style Snipping Tool overlay
# Writes selected region to /tmp/screen-tool-region.json
# Auto-quits after 60 seconds if no selection made
# ============================================================

import sys
import json
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from screen_tool import SnipOverlay

REGION_FILE = Path("/tmp/screen-tool-region.json")

app = QApplication(sys.argv)
app.setQuitOnLastWindowClosed(False)

overlay = SnipOverlay()


def on_completed(rect, mode):
    data = {
        "mode": mode,
        "x": rect.x(),
        "y": rect.y(),
        "w": rect.width(),
        "h": rect.height(),
    }
    REGION_FILE.write_text(json.dumps(data))
    app.quit()


def on_cancelled():
    REGION_FILE.unlink(missing_ok=True)
    app.quit()


def on_timeout():
    REGION_FILE.unlink(missing_ok=True)
    app.quit()


overlay.snip_completed.connect(on_completed)
overlay.cancelled.connect(on_cancelled)
overlay.showFullScreen()

# Auto-quit after 60 seconds if user doesn't select anything
QTimer.singleShot(60000, on_timeout)

sys.exit(app.exec())
