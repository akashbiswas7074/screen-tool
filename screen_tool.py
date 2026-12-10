#!/usr/bin/env python3
# ============================================================
# Screen Tool — Windows-style Snipping Tool for Linux
# Hotkeys: Win + Shift + S  →  Screenshot with snipping toolbar
#          Win + Shift + R  →  Toggle Screen Recording
# Auto-saves to ~/Pictures/Screenshots and ~/Videos/ScreenRecordings
# Auto-copies to clipboard
# ============================================================

import sys
import subprocess
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QSystemTrayIcon, QMenu, QMessageBox,
    QCheckBox, QGroupBox, QComboBox, QFrame, QButtonGroup
)
from PySide6.QtCore import Qt, QThread, Signal, QRect, QPoint, QSize, QTimer
from PySide6.QtGui import QIcon, QAction, QPainter, QColor, QPen, QBrush, QScreen, QCursor

from PIL import ImageGrab
import mss
import pyperclip

from pynput import keyboard


# ---------- paths ----------
HOME = Path.home()
SCREENSHOT_DIR = HOME / "Pictures" / "Screenshots"
RECORDING_DIR = HOME / "Videos" / "ScreenRecordings"
CONFIG_DIR = HOME / ".config" / "screen-tool"
LOG_FILE = CONFIG_DIR / "screen-tool.log"

for d in [SCREENSHOT_DIR, RECORDING_DIR, CONFIG_DIR]:
    d.mkdir(parents=True, exist_ok=True)


def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}\n"
    with open(LOG_FILE, "a") as f:
        f.write(line)
    print(line, end="")


# ---------- clipboard ----------
def copy_to_clipboard_text(text):
    try:
        pyperclip.copy(text)
        log(f"Copied to clipboard: {text}")
    except Exception as e:
        log(f"Clipboard copy failed: {e}")


def copy_image_to_clipboard(image_path):
    try:
        subprocess.run(
            ["xclip", "-selection", "clipboard", "-t", "image/png", "-i", str(image_path)],
            check=True, capture_output=True,
        )
        log(f"Image copied to clipboard: {image_path}")
        return True
    except Exception as e:
        log(f"xclip image copy failed: {e}")
        return False


def copy_file_to_clipboard(file_path):
    copy_to_clipboard_text(str(file_path))


# ---------- monitor detection ----------
def get_monitors():
    monitors = []
    with mss.mss() as sct:
        for i, mon in enumerate(sct.monitors):
            if i == 0:
                continue
            monitors.append({
                "index": i,
                "width": mon["width"],
                "height": mon["height"],
                "left": mon["left"],
                "top": mon["top"],
            })
    return monitors


# ---------- Snipping Overlay (Windows-style) ----------
class SnipOverlay(QWidget):
    """Fullscreen overlay with Windows-style snipping toolbar."""
    snip_completed = Signal(QRect, str)  # rect, mode
    cancelled = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.CrossCursor)

        screen = QApplication.primaryScreen()
        geom = screen.geometry()
        self.setGeometry(geom)

        self._start = QPoint()
        self._current = QPoint()
        self._selecting = False
        self._rect = QRect()
        self._mode = "rect"  # rect, window, fullscreen

        # Build the floating toolbar
        self._build_toolbar()

        # Timer to position toolbar at top center after show
        QTimer.singleShot(100, self._position_toolbar)

    def _build_toolbar(self):
        self.toolbar = QFrame(self)
        self.toolbar.setStyleSheet("""
            QFrame {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #2d2d2d, stop:1 #1a1a1a);
                border: 1px solid #404040;
                border-radius: 6px;
            }
            QPushButton {
                background: #3d3d3d;
                color: #ffffff;
                border: 1px solid #505050;
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 13px;
                font-weight: bold;
                min-width: 70px;
            }
            QPushButton:hover {
                background: #4d4d4d;
                border: 1px solid #606060;
            }
            QPushButton:pressed {
                background: #0078d7;
            }
            QPushButton#btnClose {
                background: #c42b1c;
            }
            QPushButton#btnClose:hover {
                background: #e8453f;
            }
        """)
        self.toolbar.setFixedSize(560, 50)

        layout = QHBoxLayout(self.toolbar)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(8)

        # Mode label
        self.mode_label = QLabel("Snipping Tool")
        self.mode_label.setStyleSheet("color: #ffffff; font-size: 13px; font-weight: bold; background: transparent; border: none;")
        self.mode_label.setFixedWidth(130)
        layout.addWidget(self.mode_label)

        layout.addStretch()

        # Rectangular snip button
        self.btn_rect = QPushButton("📐 Rectangular")
        self.btn_rect.setObjectName("btnRect")
        self.btn_rect.clicked.connect(lambda: self._set_mode("rect"))
        layout.addWidget(self.btn_rect)

        # Window snip button
        self.btn_window = QPushButton("🪟 Window")
        self.btn_window.setObjectName("btnWindow")
        self.btn_window.clicked.connect(lambda: self._set_mode("window"))
        layout.addWidget(self.btn_window)

        # Fullscreen snip button
        self.btn_full = QPushButton("🖥️ Fullscreen")
        self.btn_full.setObjectName("btnFull")
        self.btn_full.clicked.connect(lambda: self._set_mode("fullscreen"))
        layout.addWidget(self.btn_full)

        # Close button
        self.btn_close = QPushButton("✕ Close")
        self.btn_close.setObjectName("btnClose")
        self.btn_close.clicked.connect(self._cancel)
        layout.addWidget(self.btn_close)

        self.toolbar.hide()

    def _position_toolbar(self):
        # Center the toolbar at the top of the screen
        screen_geom = QApplication.primaryScreen().geometry()
        x = screen_geom.center().x() - self.toolbar.width() // 2
        y = screen_geom.top() + 40
        self.toolbar.move(x, y)
        self.toolbar.show()
        self.toolbar.raise_()
        self.toolbar.activateWindow()

    def _set_mode(self, mode):
        self._mode = mode
        self.mode_label.setText(f"Snipping Tool — {mode.title()}")
        # Update button styles
        for btn, m in [(self.btn_rect, "rect"), (self.btn_window, "window"), (self.btn_full, "fullscreen")]:
            if m == mode:
                btn.setStyleSheet("QPushButton { background: #0078d7; color: white; border: 1px solid #0078d7; font-weight: bold; }")
            else:
                btn.setStyleSheet("QPushButton { background: #3d3d3d; color: #ffffff; border: 1px solid #505050; }")

        if mode == "fullscreen":
            self._capture_fullscreen()
        elif mode == "window":
            self._capture_window()
        # For "rect", wait for user to drag

    def _capture_fullscreen(self):
        self.hide()
        QTimer.singleShot(100, lambda: self._do_capture_fullscreen())

    def _do_capture_fullscreen(self):
        screen = QApplication.primaryScreen().geometry()
        rect = QRect(screen.left(), screen.top(), screen.width(), screen.height())
        self.snip_completed.emit(rect, "fullscreen")

    def _capture_window(self):
        self.hide()
        QTimer.singleShot(100, self._do_capture_window)

    def _do_capture_window(self):
        # Get the window under cursor
        try:
            result = subprocess.run(
                ["xdotool", "getmouselocation", "--shell"],
                capture_output=True, text=True, timeout=3
            )
            env = {}
            for line in result.stdout.strip().splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    env[k] = v
            x = int(env.get("X", 0))
            y = int(env.get("Y", 0))
        except Exception:
            x, y = 0, 0

        # Get active window geometry
        try:
            result = subprocess.run(
                ["xdotool", "getactivewindow", "getwindowgeometry", "--shell"],
                capture_output=True, text=True, timeout=3
            )
            env = {}
            for line in result.stdout.strip().splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    env[k] = v
            rect = QRect(
                int(env.get("X", 0)), int(env.get("Y", 0)),
                int(env.get("WIDTH", 800)), int(env.get("HEIGHT", 600))
            )
        except Exception:
            rect = QRect(x - 200, y - 150, 400, 300)

        self.snip_completed.emit(rect, "window")

    def _cancel(self):
        self.hide()
        self.cancelled.emit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # Dark overlay
        painter.fillRect(self.rect(), QColor(0, 0, 0, 90))

        if self._mode == "rect" and (self._selecting or not self._rect.isNull()):
            # Clear the selection area
            painter.setCompositionMode(QPainter.CompositionMode_Clear)
            painter.fillRect(self._rect, QColor(0, 0, 0, 0))
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)

            # Border
            pen = QPen(QColor(0, 120, 215), 2)
            painter.setPen(pen)
            painter.setBrush(QBrush(QColor(0, 120, 215, 30)))
            painter.drawRect(self._rect)

            # Size label
            if not self._rect.isNull():
                label = f"{self._rect.width()} × {self._rect.height()}"
                painter.setPen(QColor(255, 255, 255))
                painter.setBrush(QBrush(QColor(0, 120, 215, 200)))
                tw = len(label) * 7 + 12
                painter.drawRoundedRect(
                    self._rect.x() + 5, self._rect.y() - 28, tw, 22, 4, 4
                )
                painter.drawText(
                    self._rect.x() + 10, self._rect.y() - 12, label
                )

    def mousePressEvent(self, event):
        if self._mode != "rect":
            return
        if event.button() == Qt.LeftButton:
            self._start = event.pos()
            self._current = event.pos()
            self._selecting = True
            self._rect = QRect()
            self.update()

    def mouseMoveEvent(self, event):
        if self._mode != "rect" or not self._selecting:
            return
        self._current = event.pos()
        self._rect = QRect(self._start, self._current).normalized()
        self.update()

    def mouseReleaseEvent(self, event):
        if self._mode != "rect" or not self._selecting:
            return
        if event.button() == Qt.LeftButton:
            self._selecting = False
            self._rect = QRect(self._start, self._current).normalized()
            if self._rect.width() > 5 and self._rect.height() > 5:
                self.hide()
                QTimer.singleShot(100, lambda: self.snip_completed.emit(self._rect, "rect"))
            else:
                self._rect = QRect()
                self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._cancel()

    def showEvent(self, event):
        super().showEvent(event)
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.ActiveWindowFocusReason)


# ---------- workers ----------
class ScreenshotWorker(QThread):
    finished = Signal(str, str)

    def __init__(self, mode="monitor", monitor_index=0, region=None):
        super().__init__()
        self.mode = mode
        self.monitor_index = monitor_index
        self.region = region

    def run(self):
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"screenshot_{timestamp}.png"
            filepath = SCREENSHOT_DIR / filename

            if self.mode == "region" and self.region is not None:
                r = self.region
                img = ImageGrab.grab(bbox=(r.x(), r.y(), r.x() + r.width(), r.y() + r.height()))
            elif self.mode == "full":
                img = ImageGrab.grab()
            else:
                monitors = get_monitors()
                if monitors and self.monitor_index < len(monitors):
                    m = monitors[self.monitor_index]
                    img = ImageGrab.grab(bbox=(m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"]))
                else:
                    img = ImageGrab.grab()

            img.save(filepath, "PNG")
            log(f"Screenshot saved: {filepath} ({img.size})")

            copy_image_to_clipboard(filepath)
            copy_file_to_clipboard(filepath)

            self.finished.emit(str(filepath), "Screenshot saved & copied to clipboard")
        except Exception as e:
            log(f"Screenshot error: {e}")
            self.finished.emit("", f"Screenshot failed: {e}")


class RecordingWorker(QThread):
    status_changed = Signal(str)
    finished = Signal(str, str)

    def __init__(self):
        super().__init__()
        self._recording = False
        self._process = None
        self.mode = "monitor"
        self.monitor_index = 0
        self.region = None

    def run(self):
        while True:
            if self._recording:
                self._start_recording()
            time.sleep(0.5)

    def _start_recording(self):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"recording_{timestamp}.mp4"
        filepath = RECORDING_DIR / filename

        try:
            subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        except Exception:
            self.finished.emit("", "ffmpeg not installed. Install: sudo apt install ffmpeg")
            self._recording = False
            self.status_changed.emit("stopped")
            return

        geom = self._get_geometry()
        if geom is None:
            self.finished.emit("", "Full-screen recording not supported yet. Use Monitor or Region mode.")
            self._recording = False
            self.status_changed.emit("stopped")
            return

        left, top, width, height = geom

        cmd = [
            "ffmpeg", "-y",
            "-f", "x11grab",
            "-framerate", "30",
            "-video_size", f"{width}x{height}",
            "-i", f":{left},{top}",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "23",
            str(filepath),
        ]

        log(f"Starting recording: {filepath} ({width}x{height}@{left},{top})")
        self._process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.status_changed.emit("recording")

        while self._recording and self._process:
            time.sleep(0.5)

        if self._process:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
            self._process = None

        self.status_changed.emit("stopped")
        log(f"Recording saved: {filepath}")
        copy_file_to_clipboard(filepath)
        self.finished.emit(str(filepath), f"Recording saved: {filepath.name}")

    def _get_geometry(self):
        monitors = get_monitors()
        if self.mode == "region" and self.region is not None:
            r = self.region
            return (r.x(), r.y(), r.width(), r.height())
        elif self.mode == "monitor":
            if monitors and self.monitor_index < len(monitors):
                m = monitors[self.monitor_index]
                return (m["left"], m["top"], m["width"], m["height"])
        screen = QApplication.primaryScreen().geometry()
        return (screen.x(), screen.y(), screen.width(), screen.height())

    def start_recording(self, mode="monitor", monitor_index=0, region=None):
        self.mode = mode
        self.monitor_index = monitor_index
        self.region = region
        self._recording = True

    def stop(self):
        self._recording = False


# ---------- main window ----------
class ScreenToolWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Screen Tool — Snipping Tool")
        self.setMinimumSize(620, 520)

        self.recording_worker = RecordingWorker()
        self.recording_worker.status_changed.connect(self._on_recording_status)
        self.recording_worker.finished.connect(self._on_recording_finished)
        self.recording_worker.start()

        self.hotkey_listener = HotkeyListener()
        self.hotkey_listener.screenshot_requested.connect(self.open_snip_overlay)
        self.hotkey_listener.recording_toggled.connect(self.toggle_recording)
        self.hotkey_listener.start()

        self.snip_overlay = None

        self._build_ui()
        self._setup_tray()

        self.statusBar().showMessage("Hotkeys: Win+Shift+S = Snip  |  Win+Shift+R = Record")

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        title = QLabel("🖼️ Screen Tool — Snipping Tool")
        title.setStyleSheet("font-size: 20px; font-weight: bold;")
        layout.addWidget(title)

        subtitle = QLabel("Win + Shift + S  →  Open Snipping Tool (Windows-style)\n"
                          "Win + Shift + R  →  Toggle Screen Recording\n"
                          "Everything auto-saves and auto-copies to clipboard")
        subtitle.setStyleSheet("color: #666; font-size: 13px;")
        layout.addWidget(subtitle)

        layout.addSpacing(15)

        # Capture mode group
        mode_group = QGroupBox("Screenshot Mode")
        mode_layout = QVBoxLayout(mode_group)

        self.mode_group_btns = QButtonGroup(self)
        self.mode_group_btns.setExclusive(True)

        modes = [
            ("full",   "Full Screen (all monitors combined)"),
            ("monitor","Single Monitor"),
            ("region", "Select Region (drag to choose)"),
        ]
        for mode_id, label in modes:
            rb = QRadioButton(label)
            self.mode_group_btns.addButton(rb, id=hash(mode_id))
            rb.setProperty("mode_id", mode_id)
            mode_layout.addWidget(rb)
            if mode_id == "monitor":
                rb.setChecked(True)

        self.mode_group_btns.buttonClicked.connect(self._on_mode_changed)
        layout.addWidget(mode_group)

        # Monitor selection
        mon_layout = QHBoxLayout()
        mon_lbl = QLabel("Monitor:")
        self.cmb_monitor = QComboBox()
        self._populate_monitor_combo()
        mon_layout.addWidget(mon_lbl)
        mon_layout.addWidget(self.cmb_monitor)
        mon_layout.addStretch()

        btn_refresh = QPushButton("🔄 Refresh")
        btn_refresh.setFixedWidth(90)
        btn_refresh.clicked.connect(self._populate_monitor_combo)
        mon_layout.addWidget(btn_refresh)

        layout.addLayout(mon_layout)

        layout.addSpacing(10)

        # Action buttons
        btn_layout = QHBoxLayout()

        self.btn_ss = QPushButton("📷 Take Screenshot")
        self.btn_ss.setMinimumHeight(42)
        self.btn_ss.setStyleSheet(
            "QPushButton { background: #2196F3; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
            "QPushButton:hover { background: #1976D2; }"
        )
        self.btn_ss.clicked.connect(lambda: self.capture_screenshot())
        btn_layout.addWidget(self.btn_ss)

        self.btn_snip = QPushButton("🎯 Open Snipping Tool (Win+Shift+S)")
        self.btn_snip.setMinimumHeight(42)
        self.btn_snip.setStyleSheet(
            "QPushButton { background: #9C27B0; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
            "QPushButton:hover { background: #7B1FA2; }"
        )
        self.btn_snip.clicked.connect(self.open_snip_overlay)
        btn_layout.addWidget(self.btn_snip)

        layout.addLayout(btn_layout)

        rec_layout = QHBoxLayout()
        self.btn_record = QPushButton("⏺ Start Recording")
        self.btn_record.setMinimumHeight(42)
        self.btn_record.setStyleSheet(
            "QPushButton { background: #f44336; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
            "QPushButton:hover { background: #d32f2f; }"
        )
        self.btn_record.clicked.connect(self.toggle_recording)
        rec_layout.addWidget(self.btn_record)

        self.btn_region_rec = QPushButton("🎯 Record Region")
        self.btn_region_rec.setMinimumHeight(42)
        self.btn_region_rec.setStyleSheet(
            "QPushButton { background: #FF5722; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
            "QPushButton:hover { background: #E64A19; }"
        )
        self.btn_region_rec.clicked.connect(lambda: self.toggle_recording(region_mode=True))
        rec_layout.addWidget(self.btn_region_rec)

        layout.addLayout(rec_layout)

        self.lbl_rec_status = QLabel("Status: Not recording")
        self.lbl_rec_status.setStyleSheet("color: #666; font-size: 12px;")
        layout.addWidget(self.lbl_rec_status)

        # Clipboard info
        clip_group = QGroupBox("Clipboard — Auto-Copy")
        clip_layout = QVBoxLayout(clip_group)
        clip_info = QLabel(
            "Every screenshot / recording is automatically:\n"
            "1. Saved to ~/Pictures/Screenshots  or  ~/Videos/ScreenRecordings\n"
            "2. Copied to clipboard  (image for screenshots, file path for recordings)\n"
            "3. Ready to paste anywhere — press Ctrl+V"
        )
        clip_info.setStyleSheet("color: #444; font-size: 12px;")
        clip_info.setWordWrap(True)
        clip_layout.addWidget(clip_info)
        layout.addWidget(clip_group)

        layout.addStretch()

        footer = QLabel("Auto-starts on boot  •  System tray icon  •  Logs: ~/.config/screen-tool/screen-tool.log")
        footer.setStyleSheet("color: #888; font-size: 11px;")
        layout.addWidget(footer)

    def _populate_monitor_combo(self):
        self.cmb_monitor.clear()
        monitors = get_monitors()
        if not monitors:
            self.cmb_monitor.addItem("Primary Monitor", 0)
        else:
            for i, m in enumerate(monitors):
                self.cmb_monitor.addItem(
                    f"Monitor {i+1} ({m['width']}x{m['height']})", i
                )

    def _on_mode_changed(self, btn):
        mode_id = btn.property("mode_id")
        self.cmb_monitor.setEnabled(mode_id == "monitor")

    def _get_selected_mode(self):
        for btn in self.mode_group_btns.buttons():
            if btn.isChecked():
                return btn.property("mode_id")
        return "monitor"

    def _get_selected_monitor_index(self):
        return self.cmb_monitor.currentData()

    # ---------- actions ----------
    def open_snip_overlay(self):
        """Open the Windows-style snipping overlay."""
        if self.snip_overlay is not None:
            self.snip_overlay.close()
        self.snip_overlay = SnipOverlay()
        self.snip_overlay.snip_completed.connect(self._on_snip_completed)
        self.snip_overlay.cancelled.connect(self._on_snip_cancelled)
        self.snip_overlay.showFullScreen()
        self.statusBar().showMessage("Snipping Tool active — drag to select area, or press Esc to cancel")

    def _on_snip_completed(self, rect: QRect, mode: str):
        worker = ScreenshotWorker(mode="region", monitor_index=0, region=rect)
        worker.finished.connect(self._on_screenshot_finished)
        worker.start()
        self.statusBar().showMessage("Capturing selected region...")

    def _on_snip_cancelled(self):
        self.statusBar().showMessage("Snipping cancelled", 3000)

    def capture_screenshot(self):
        mode = self._get_selected_mode()
        mon_idx = self._get_selected_monitor_index()
        worker = ScreenshotWorker(mode=mode, monitor_index=mon_idx)
        worker.finished.connect(self._on_screenshot_finished)
        worker.start()
        self.statusBar().showMessage("Capturing screenshot...")

    def _on_screenshot_finished(self, path, message):
        self.statusBar().showMessage(message, 5000)
        if path:
            self.tray.showMessage("Screenshot Saved", message, QSystemTrayIcon.Information, 3000)

    def toggle_recording(self, region_mode=False):
        if self.recording_worker._recording:
            self.recording_worker.stop()
            self.btn_record.setText("⏺ Start Recording")
            self.btn_record.setStyleSheet(
                "QPushButton { background: #f44336; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
                "QPushButton:hover { background: #d32f2f; }"
            )
            self.lbl_rec_status.setText("Status: Stopping...")
        else:
            if region_mode:
                self.open_snip_overlay_for_recording()
                return
            mode = self._get_selected_mode()
            mon_idx = self._get_selected_monitor_index()
            self.recording_worker.start_recording(mode=mode, monitor_index=mon_idx)
            self.btn_record.setText("⏹ Stop Recording")
            self.btn_record.setStyleSheet(
                "QPushButton { background: #4CAF50; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
                "QPushButton:hover { background: #43a047; }"
            )
            self.lbl_rec_status.setText("Status: Recording...")

    def open_snip_overlay_for_recording(self):
        if self.snip_overlay is not None:
            self.snip_overlay.close()
        self.snip_overlay = SnipOverlay()
        self.snip_overlay.snip_completed.connect(self._on_region_for_recording)
        self.snip_overlay.cancelled.connect(self._on_snip_cancelled)
        self.snip_overlay.showFullScreen()

    def _on_region_for_recording(self, rect: QRect, mode: str):
        if self.recording_worker._recording:
            self.recording_worker.stop()
            self.btn_record.setText("⏺ Start Recording")
            self.btn_record.setStyleSheet(
                "QPushButton { background: #f44336; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
                "QPushButton:hover { background: #d32f2f; }"
            )
            self.lbl_rec_status.setText("Status: Stopping...")
        else:
            self.recording_worker.start_recording(mode="region", monitor_index=0, region=rect)
            self.btn_record.setText("⏹ Stop Recording")
            self.btn_record.setStyleSheet(
                "QPushButton { background: #4CAF50; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
                "QPushButton:hover { background: #43a047; }"
            )
            self.lbl_rec_status.setText("Status: Recording (region)...")

    # ---------- callbacks ----------
    def _on_recording_status(self, status):
        self.lbl_rec_status.setText(f"Status: {status}")
        self.statusBar().showMessage(f"Recording {status}", 3000)

    def _on_recording_finished(self, path, message):
        self.statusBar().showMessage(message, 5000)
        self.btn_record.setText("⏺ Start Recording")
        self.btn_record.setStyleSheet(
            "QPushButton { background: #f44336; color: white; font-weight: bold; border-radius: 6px; padding: 10px; font-size: 14px; }"
            "QPushButton:hover { background: #d32f2f; }"
        )
        if path:
            self.tray.showMessage("Recording Saved", message, QSystemTrayIcon.Information, 3000)

    # ---------- tray ----------
    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(QIcon.fromTheme("camera"))

        menu = QMenu()
        show_action = QAction("Show", self)
        show_action.triggered.connect(self.show)
        menu.addAction(show_action)

        snip_action = QAction("Snipping Tool (Win+Shift+S)", self)
        snip_action.triggered.connect(self.open_snip_overlay)
        menu.addAction(snip_action)

        rec_action = QAction("Toggle Recording (Win+Shift+R)", self)
        rec_action.triggered.connect(self.toggle_recording)
        menu.addAction(rec_action)

        menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(QApplication.instance().quit)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)
        self.tray.show()
        self.tray.activated.connect(self._on_tray_activated)

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self.show()

    def closeEvent(self, event):
        event.ignore()
        self.hide()
        self.tray.showMessage(
            "Screen Tool",
            "Still running in tray. Win+Shift+S = Snip  |  Win+Shift+R = Record",
            QSystemTrayIcon.Information, 3000
        )


# ---------- global hotkeys ----------
class HotkeyListener(QThread):
    screenshot_requested = Signal()
    recording_toggled = Signal()

    def __init__(self):
        super().__init__()

    def run(self):
        state = {"meta": False, "shift": False}

        def press(key):
            if key in (keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r):
                state["meta"] = True
            elif key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
                state["shift"] = True
            elif hasattr(key, "char") and state["meta"] and state["shift"]:
                if key.char == "s":
                    self.screenshot_requested.emit()
                elif key.char == "r":
                    self.recording_toggled.emit()

        def release(key):
            if key in (keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r):
                state["meta"] = False
            elif key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
                state["shift"] = False

        with keyboard.Listener(on_press=press, on_release=release) as listener:
            listener.join()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")

    missing = []
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
    except Exception:
        missing.append("ffmpeg (for screen recording)")

    win = ScreenToolWindow()
    win.show()

    if missing:
        QMessageBox.warning(
            win, "Missing Dependencies",
            "Missing:\n" + "\n".join(missing) +
            "\nInstall:  sudo apt install ffmpeg\n\nScreenshots still work without ffmpeg."
        )

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
