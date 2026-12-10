#!/usr/bin/env python3
"""Standalone Windows-style snipping overlay launcher."""
import sys
from PySide6.QtWidgets import QApplication
from screen_tool import SnipOverlay

app = QApplication(sys.argv)
app.setQuitOnLastWindowClosed(False)

overlay = SnipOverlay()
overlay.showFullScreen()

sys.exit(app.exec())
