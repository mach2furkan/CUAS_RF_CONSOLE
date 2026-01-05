
import sys
import math
import random
import json
import csv
import os
import psutil
import numpy as np
import pyqtgraph as pg
from datetime import datetime
from collections import deque

# Attempt 3D Import
try:
    import pyqtgraph.opengl as gl
    HAS_3D = True
except ImportError:
    HAS_3D = False
    print("WARNING: PyOpenGL not found. 3D features disabled.")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                               QHBoxLayout, QFrame, QLabel, QProgressBar, 
                               QGroupBox, QGridLayout, QMessageBox, QToolTip, 
                               QPushButton, QPlainTextEdit, QSplashScreen, QStackedWidget,
                               QGraphicsView, QGraphicsScene, QGraphicsEllipseItem, 
                               QGraphicsSimpleTextItem, QGraphicsPathItem, QGraphicsRectItem)
from PySide6.QtCore import (QTimer, Qt, Slot, Signal, QRectF, QPointF, 
                            QPropertyAnimation, QEasingCurve, QObject, QByteArray, QSize, QTime, QRect, QEvent)
from PySide6.QtGui import (QAction, QColor, QPalette, QBrush, QPen, QFont, 
                           QPainter, QPolygonF, QPainterPath, QKeySequence, QShortcut,
                           QMouseEvent, QLinearGradient, QIcon, QPixmap, QImage, QRadialGradient)

# =============================================================================
# 0. CONFIG & ASSETS
# =============================================================================
FONTS = ["Consolas", "Menlo", "Courier New", "Monospace"]
FONT_FAMILY = FONTS[0]

COLORS = {
    "BG": QColor("#020408"),
    "PANEL": QColor(10, 20, 30, 200),
    "GRID": QColor(0, 80, 100, 50),
    "CYAN": QColor("#00f0ff"),
    "AMBER": QColor("#ffaa00"),
    "RED": QColor("#ff0000"),
    "WARN": QColor("#ffaa00"),
}

FREQ_BANDS = [
    {"name": "VLF", "start": 9e3, "end": 30e3}, {"name": "LF", "start": 30e3, "end": 300e3},
    {"name": "MF", "start": 300e3, "end": 3e6}, {"name": "HF", "start": 3e6, "end": 30e6},
    {"name": "VHF", "start": 30e6, "end": 300e6}, {"name": "UHF", "start": 300e6, "end": 3e9},
    {"name": "S/C", "start": 3e9, "end": 8e9}, {"name": "X", "start": 8e9, "end": 12e9},
    {"name": "Ku", "start": 12e9, "end": 18e9}, {"name": "K", "start": 18e9, "end": 27e9},
    {"name": "Ka", "start": 27e9, "end": 40e9}, {"name": "Q", "start": 40e9, "end": 75e9},
    {"name": "W", "start": 75e9, "end": 110e9}, {"name": "mmW", "start": 110e9, "end": 153e9}
]

# =============================================================================
# 1. CUSTOM UI PRIMITIVES (CINEMATIC)
# =============================================================================
class CyberFrame(QFrame):
    """A custom painted frame with brackets and tech-grid."""
    def __init__(self, title="", parent=None):
        super().__init__(parent)
        self.title = title
        self.grid_alpha = 30
        self.border_col = COLORS["CYAN"]
        
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        
        # Bg
        p.fillRect(r, COLORS["PANEL"])
        
        # Grid
        p.setPen(QPen(QColor(0, 255, 255, self.grid_alpha), 1, Qt.DotLine))
        step = 40
        for x in range(0, r.width(), step):
            p.drawLine(x, 0, x, r.height())
        for y in range(0, r.height(), step):
            p.drawLine(0, y, r.width(), y)
            
        # Brackets
        p.setPen(QPen(self.border_col, 2))
        corner = 15
        # TL
        p.drawLine(0, 0, corner, 0)
        p.drawLine(0, 0, 0, corner)
        # TR
        p.drawLine(r.width(), 0, r.width()-corner, 0)
        p.drawLine(r.width(), 0, r.width(), corner)
        # BL
        p.drawLine(0, r.height(), corner, r.height())
        p.drawLine(0, r.height(), 0, r.height()-corner)
        # BR
        p.drawLine(r.width(), r.height(), r.width()-corner, r.height())
        p.drawLine(r.width(), r.height(), r.width(), r.height()-corner)
        
        # Title
        if self.title:
            p.setFont(QFont(FONT_FAMILY, 10, QFont.Bold))
            p.setPen(self.border_col)
            # Bg for text
            tr = p.fontMetrics().boundingRect(self.title)
            tr.adjust(-5, 0, 5, 0)
            tr.moveCenter(QPointF(r.width()/2, 0).toPoint())
            tr.moveTop(0)
            p.fillRect(tr, COLORS["BG"])
            p.drawText(tr, Qt.AlignCenter, self.title)

class GlitchOverlay(QWidget):
    """Simulates EMP/Screen glitch."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.active = False
        self.opacity = 0.0
        
    def trigger(self):
        self.active = True
        self.opacity = 1.0
        QTimer.singleShot(50, self.decay)
        
    def decay(self):
        if not self.active: return
        self.opacity -= 0.1
        if self.opacity <= 0:
            self.active = False
            self.opacity = 0
            self.update()
        else:
            self.update()
            QTimer.singleShot(50, self.decay)
            
    def paintEvent(self, e):
        if not self.active: return
        p = QPainter(self)
        # Random white bars
        if random.random() < 0.5:
            p.fillRect(self.rect(), QColor(255, 255, 255, int(self.opacity*200)))
        
        # Scanline errors
        for i in range(10):
            y = random.randint(0, self.height())
            h = random.randint(5, 50)
            p.fillRect(0, y, self.width(), h, QColor(255, 255, 255, int(self.opacity*150)))

# =============================================================================
# 2. FEATURE WIDGETS
# =============================================================================
class TacticalMap(QGraphicsView):
    """Live drone tracker."""
    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene()
        self.setScene(self.scene)
        self.setBackgroundBrush(Qt.transparent)
        self.setRenderHint(QPainter.Antialiasing)
        self.drones = []
        for i in range(5):
            it = self.scene.addEllipse(-4, -4, 8, 8, QPen(Qt.NoPen), QBrush(COLORS["RED"]))
            lbl = QGraphicsSimpleTextItem(f"UAV-{i}")
            lbl.setBrush(COLORS["RED"])
            lbl.setFont(QFont(FONT_FAMILY, 8))
            self.drones.append({"item": it, "lbl": lbl, "x": random.randint(-100,100), "y": random.randint(-100,100), "vx": random.uniform(-1,1), "vy": random.uniform(-1,1)})
        
        # Grid
        self.scene.addRect(-150, -100, 300, 200, QPen(QColor(0,255,255,100)))
        
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_pos)
        self.timer.start(50)
        
    def update_pos(self):
        for d in self.drones:
            d["x"] += d["vx"]
            d["y"] += d["vy"]
            if abs(d["x"]) > 150: d["vx"] *= -1
            if abs(d["y"]) > 100: d["vy"] *= -1
            d["item"].setPos(d["x"], d["y"])
            d["lbl"].setPos(d["x"]+5, d["y"]-10)

class ThreatRose(pg.PlotWidget):
    """Polar plot for direction."""
    def __init__(self):
        super().__init__()
        self.setBackground('transparent')
        # Polar logic handled by raw setData often, but pg has no unified polar item easily accessible in 1 line.
        # Fallback: simple scatter in circle
        self.hideAxis('bottom')
        self.hideAxis('left')
        self.scatter = pg.ScatterPlotItem()
        self.addItem(self.scatter)
        # Rings
        c = pg.PlotCurveItem(x=np.cos(np.linspace(0,6.28,100)), y=np.sin(np.linspace(0,6.28,100)), pen=pg.mkPen(COLORS["CYAN"], width=1, style=Qt.DotLine))
        self.addItem(c)
        
    def update_threats(self, t_list):
        pts = []
        for t in t_list:
            angle = t['angle']
            mag = t['pwr'] + 120 # normalize
            x = math.cos(angle) * mag/100
            y = math.sin(angle) * mag/100
            pts.append({'pos': (x,y), 'brush': pg.mkBrush('r'), 'size': 10})
        self.scatter.setData(pts)

class CryptoStream(QWidget):
    """Scrolling hex dump."""
    def __init__(self):
        super().__init__()
        self.lines = deque(maxlen=20)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.add_line)
        self.timer.start(80)
        self.font = QFont(FONT_FAMILY, 9)
        
    def add_line(self):
        h = "".join([f"{random.randint(0,255):02X} " for _ in range(8)])
        self.lines.append(h)
        self.update()
        
    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(COLORS["CYAN"])
        p.setFont(self.font)
        y = 15
        for l in self.lines:
            p.drawText(5, y, l)
            y += 15

class SatTracker(QGraphicsView):
    """Sine wave orbit."""
    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene()
        self.setScene(self.scene)
        self.setBackgroundBrush(Qt.transparent)
        self.setRenderHint(QPainter.Antialiasing)
        
        # World map placeholder (rect)
        self.scene.addRect(-100, -50, 200, 100, QPen(COLORS["GRID"]))
        
        # Orbit path
        path = QPainterPath()
        path.moveTo(-100, 0)
        for x in range(-100, 101, 5):
            path.lineTo(x, math.sin(x*0.05)*40)
        self.scene.addPath(path, QPen(COLORS["AMBER"]))
        
        self.sat = self.scene.addRect(-3,-3,6,6, QPen(Qt.NoPen), QBrush(Qt.white))
        self.phase = -100
        
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.anim)
        self.timer.start(50)
        
    def anim(self):
        self.phase += 2
        if self.phase > 100: self.phase = -100
        y = math.sin(self.phase*0.05)*40
        self.sat.setPos(self.phase, y)

class SignalScope(pg.PlotWidget):
    """Lissajous X-Y."""
    def __init__(self):
        super().__init__()
        self.setBackground('transparent')
        self.hideAxis('bottom')
        self.hideAxis('left')
        self.curve = self.plot(pen=pg.mkPen(COLORS["CYAN"], width=2))
        self.t = 0
        
    def update_sig(self):
        self.t += 0.1
        t_arr = np.linspace(0, 10, 200)
        x = np.sin(t_arr + self.t)
        y = np.cos(3*t_arr + self.t)
        self.curve.setData(x, y)

# =============================================================================
# 3. MAIN WINDOW CONSOLE
# =============================================================================
class WarConsole(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RF CYBER-WARFARE CONSOLE v7.0")
        self.resize(1920, 1080)
        self.setup_style()
        
        self.sim_phase = 0.0
        self.stealth_active = False
        self.hack_progress = 0
        self.active_band = 5
        
        # Boot Splash
        self.boot_screen()
        
        # Main UI
        self.init_ui()
        self.setup_timers()
        
    def setup_style(self):
        p = QPalette()
        p.setColor(QPalette.Window, COLORS["BG"])
        p.setColor(QPalette.WindowText, COLORS["CYAN"])
        p.setColor(QPalette.Base, QColor(0,0,0,0))
        p.setColor(QPalette.Text, COLORS["CYAN"])
        p.setColor(QPalette.Button, COLORS["PANEL"])
        p.setColor(QPalette.ButtonText, COLORS["CYAN"])
        self.setPalette(p)
        self.setStyleSheet(f"""
            QWidget {{ font-family: '{FONT_FAMILY}'; }}
            QToolTip {{ color: #000; background: {COLORS["CYAN"].name()}; }}
            QPushButton {{ background: rgba(0, 240, 255, 20); border: 1px solid {COLORS["CYAN"].name()}; color: {COLORS["CYAN"].name()}; padding: 6px; }}
            QPushButton:hover {{ background: rgba(0, 240, 255, 60); }}
            QPushButton:pressed {{ background: {COLORS["CYAN"].name()}; color: #000; }}
            QProgressBar {{ border: 1px solid {COLORS["CYAN"].name()}; background: #000; height: 12px; }}
            QProgressBar::chunk {{ background: {COLORS["CYAN"].name()}; }}
        """)

    def boot_screen(self):
        # Fake boot logic would go here, simplistic for now
        pass

    def init_ui(self):
        cw = QWidget()
        self.setCentralWidget(cw)
        main = QGridLayout(cw)
        main.setContentsMargins(5,5,5,5)
        main.setSpacing(5)
        
        # --- TOP ROW (Status) ---
        f_top = CyberFrame("MISSION STATUS")
        l_top = QHBoxLayout(f_top)
        
        self.btn_stealth = QPushButton("STEALTH MODE")
        self.btn_stealth.setCheckable(True)
        self.btn_stealth.toggled.connect(self.toggle_stealth)
        l_top.addWidget(self.btn_stealth)
        
        self.btn_emp = QPushButton("EMP TRIGGER")
        self.btn_emp.clicked.connect(self.trigger_emp)
        l_top.addWidget(self.btn_emp)
        
        self.btn_hack = QPushButton("OVERRIDE DRONE")
        self.btn_hack.clicked.connect(self.start_hack)
        l_top.addWidget(self.btn_hack)
        self.prog_hack = QProgressBar()
        self.prog_hack.setFixedWidth(150)
        l_top.addWidget(self.prog_hack)
        
        main.addWidget(f_top, 0, 0, 1, 3)
        
        # --- LEFT COL (Intel) ---
        f_left = CyberFrame("INTELLIGENCE")
        l_left = QVBoxLayout(f_left)
        
        l_left.addWidget(QLabel("TACTICAL MAP"))
        self.map = TacticalMap()
        self.map.setFixedHeight(200)
        l_left.addWidget(self.map)
        
        l_left.addWidget(QLabel("THREAT ROSE"))
        self.rose = ThreatRose()
        self.rose.setFixedHeight(150)
        l_left.addWidget(self.rose)
        
        l_left.addWidget(QLabel("SAT-TRACK BLK-4"))
        self.sat = SatTracker()
        self.sat.setFixedHeight(100)
        l_left.addWidget(self.sat)
        
        main.addWidget(f_left, 1, 0)
        
        # --- CENTER COL (Spectrum) ---
        f_center = CyberFrame("SPECTRUM WARFARE")
        l_center = QVBoxLayout(f_center)
        
        self.plot_spec = pg.PlotWidget()
        self.plot_spec.setBackground('transparent')
        self.curve = self.plot_spec.plot(pen=pg.mkPen(COLORS["CYAN"], width=2))
        l_center.addWidget(self.plot_spec, stretch=1)
        
        # 3D Waterfall
        if HAS_3D:
            self.wf3d = gl.GLViewWidget()
            self.wf3d.opts['distance'] = 40
            
            # Mesh
            x = np.linspace(-10, 10, 100)
            y = np.linspace(-10, 10, 100)
            z = np.zeros((100, 100))
            self.surf = gl.GLSurfacePlotItem(z=z, shader='heightColor', computeNormals=False, smooth=False)
            self.surf.shader()['colorMap'] = np.array([0,0,0, 0,0,1, 0,1,1, 1,1,0, 1,0,0]) # Black-Blue-Cyan-Yellow-Red
            self.wf3d.addItem(self.surf)
            
            l_center.addWidget(self.wf3d, stretch=2)
        else:
            lbl = QLabel("3D HARDWARE MISSING")
            lbl.setAlignment(Qt.AlignCenter)
            l_center.addWidget(lbl, stretch=2)
            
        main.addWidget(f_center, 1, 1)
        
        # --- RIGHT COL (Tools) ---
        f_right = CyberFrame("DECRYPTION & ANALYSIS")
        l_right = QVBoxLayout(f_right)
        
        l_right.addWidget(QLabel("CRYPTO STREAM"))
        self.crypto = CryptoStream()
        self.crypto.setFixedHeight(150)
        l_right.addWidget(self.crypto)
        
        l_right.addWidget(QLabel("SIGNAL FINGERPRINT"))
        self.scope = SignalScope()
        self.scope.setFixedHeight(150)
        l_right.addWidget(self.scope)
        
        l_right.addWidget(QLabel("AUDIO INTERCEPT"))
        self.audio_plot = pg.PlotWidget()
        self.audio_plot.setBackground('transparent')
        self.audio_plot.hideAxis('bottom')
        self.audio_plot.hideAxis('left')
        self.audio_curve = self.audio_plot.plot(pen=pg.mkPen(COLORS["AMBER"], width=1))
        self.audio_plot.setFixedHeight(100)
        l_right.addWidget(self.audio_plot)
        
        main.addWidget(f_right, 1, 2)
        
        # Glitch Overlay
        self.glitch = GlitchOverlay(self)
        self.glitch.setGeometry(self.rect())
        self.glitch.mousePressEvent = lambda e: None # Pass through? No, intercept.
        
    def setup_timers(self):
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(50)
        
    def resizeEvent(self, e):
        self.glitch.setGeometry(self.rect())
        super().resizeEvent(e)
        
    # --- ACTIONS ---
    def toggle_stealth(self, active):
        self.stealth_active = active
        if active:
            # Red Theme
            c = COLORS["RED"]
            self.setStyleSheet(f"QPushButton {{ border: 1px solid #f00; color: #f00; background: #200; }} QLabel {{ color: #f00; }}")
            self.curve.setPen(pg.mkPen("#f00"))
        else:
            # Cyan Theme
            self.setup_style()
            self.curve.setPen(pg.mkPen(COLORS["CYAN"]))

    def trigger_emp(self):
        self.glitch.trigger()
        
    def start_hack(self):
        self.hack_progress = 0
        self.timer_hack = QTimer(self)
        self.timer_hack.timeout.connect(self.adv_hack)
        self.timer_hack.start(50)
        
    def adv_hack(self):
        self.hack_progress += 1
        self.prog_hack.setValue(self.hack_progress)
        if self.hack_progress >= 100:
            self.timer_hack.stop()
            self.prog_hack.setValue(0)
            QMessageBox.information(self, "HACK SUCCESS", "DRONE CONTROL OVERRIDDEN.\nPROTOCOL: ZERO-DAY EXPLOIT\nACCESS: GRANTED")
            
    # --- LOOP ---
    def tick(self):
        self.sim_phase += 0.1
        
        # Spec
        noise = np.random.normal(0, 5, 512)
        # Signal
        c = int(256 + 100*math.sin(self.sim_phase*0.2))
        noise[c:c+20] += 50
        
        self.curve.setData(noise)
        
        # 3D
        if HAS_3D:
            if not hasattr(self, 'z_arr'): self.z_arr = np.zeros((100, 100))
            self.z_arr = np.roll(self.z_arr, -1, axis=0) # Shift back
            # New line
            # Downsample noise to 100
            line = np.interp(np.linspace(0, 512, 100), np.arange(512), noise)
            self.z_arr[-1] = line / 10.0 # Height scale
            self.surf.setData(z=self.z_arr)
            
        # Scope
        self.scope.update_sig()
        
        # Audio
        wave = np.sin(np.linspace(0, 20, 100) + self.sim_phase*5) * random.uniform(0.5, 1.5)
        self.audio_curve.setData(wave)
        
        # Rose
        if random.random() < 0.1:
            self.rose.update_threats([{'angle': random.uniform(0, 6.28), 'pwr': random.uniform(20, 50)}])

if __name__ == "__main__":
    app_instance = QApplication(sys.argv)
    WarConsole.app_handle = app_instance
    window = WarConsole()
    window.show()
    sys.exit(app_instance.exec())
