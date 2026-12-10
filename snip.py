#!/usr/bin/env python3
# ============================================================
# snip.py - Windows-style Snipping Tool overlay
# Runs as standalone process. Saves selected region to temp file.
# ============================================================

import sys
import json
from pathlib import Path
from PySide6.QtWidgets import QApplication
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


overlay.snip_completed.connect(on_completed)
overlay.cancelled.connect(on_cancelled)
overlay.showFullScreen()

sys.exit(app.exec())
