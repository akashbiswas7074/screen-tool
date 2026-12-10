#!/usr/bin/env python3
# ============================================================
# snip.py - Windows-style Snipping Overlay
# Shows fullscreen dimmed overlay with floating toolbar
# User drags to select region, or clicks a mode button
# Writes result to /tmp/screen-tool-region.json
# ============================================================

import sys
import json
import os
from pathlib import Path

# Ensure display is set
if not os.environ.get("DISPLAY"):
    os.environ["DISPLAY"] = ":0"

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt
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

# Show the overlay fullscreen
overlay.showFullScreen()
overlay.raise_()
overlay.activateWindow()
overlay.setFocus(Qt.ActiveWindowFocusReason)
app.processEvents()

# Auto-quit after 60 seconds if no selection
QTimer.singleShot(60000, on_timeout)

sys.exit(app.exec())
