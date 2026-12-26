import sys
import os
import subprocess
import platform
import re
import json
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QGroupBox, 
                             QLabel, QRadioButton, QSlider, QLineEdit, 
                             QHBoxLayout, QSystemTrayIcon, QMenu, QButtonGroup, QStyle, QSizePolicy)
from PyQt6.QtCore import QTimer, Qt, QPointF, QRectF
from PyQt6.QtGui import QAction, QPainter, QPen, QColor, QBrush

def find_hwmon_dir(driver_name, fallback_index):
    try:
        for entry in os.listdir("/sys/class/hwmon"):
            name_path = os.path.join("/sys/class/hwmon", entry, "name")
            if os.path.isfile(name_path):
                with open(name_path, "r") as f:
                    if f.read().strip() == driver_name:
                        return os.path.join("/sys/class/hwmon", entry)
    except Exception:
        pass
    return f"/sys/class/hwmon/hwmon{fallback_index}"

HP_HWMON = find_hwmon_dir("hp", 8)
CPU_HWMON = find_hwmon_dir("k10temp", 5)

PWM_ENABLE_PATH = os.path.join(HP_HWMON, "pwm1_enable")
# Older hp-wmi drives both fans through pwm1. Newer drivers split
# their targets but still share the single pwm1_enable mode switch.
PWM_PATHS = [os.path.join(HP_HWMON, "pwm1")]
if os.path.isfile(os.path.join(HP_HWMON, "pwm2")):
    PWM_PATHS.append(os.path.join(HP_HWMON, "pwm2"))
TEMP_PATH = os.path.join(CPU_HWMON, "temp1_input")
FAN1_PATH = os.path.join(HP_HWMON, "fan1_input")
FAN2_PATH = os.path.join(HP_HWMON, "fan2_input")
POLL_RATE_MS = 1000  # 1 second update rate
CURVE_FILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fan_curve.json')

class FanCurveGraph(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        # Default points as (Temp °C, PWM 0-255)
        self.points = self._load_points()
        self.selected_point_idx = None

    def _load_points(self):
        try:
            if os.path.exists(CURVE_FILE_PATH):
                with open(CURVE_FILE_PATH, 'r') as f:
                    points = json.load(f)
                    # Convert lists back to tuples if desired, though lists map identically
                    return [tuple(pt) for pt in points]
        except Exception:
            pass
        return [(40, 75), (50, 125), (60, 175), (70, 215), (80, 255)]

    def _save_points(self):
        try:
            with open(CURVE_FILE_PATH, 'w') as f:
                json.dump(self.points, f)
        except Exception:
            pass

    def _get_area(self):
        offset_x = 45
        offset_y = 15
        width = self.width() - offset_x - 35
        height = self.height() - offset_y - 45
        return offset_x, offset_y, width, height

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        offset_x, offset_y, width, height = self._get_area()
        
        # Background
        painter.fillRect(self.rect(), QColor(20, 20, 20))
        
        # Draw Grid
        pen_grid = QPen(QColor(80, 80, 80))
        pen_grid.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen_grid)
        
        for i in range(11):
            x = offset_x + (width * i / 10)
            painter.drawLine(int(x), offset_y, int(x), offset_y + height)
            y = offset_y + (height * i / 10)
            painter.drawLine(offset_x, int(y), offset_x + width, int(y))
            
        # Draw Labels
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(offset_x, offset_y + height + 15, "0°C")
        painter.drawText(offset_x + width - 15, offset_y + height + 15, "100°C")
        
        # Y-axis labels for RPM
        for rpm in range(0, 6001, 500):
            # mapping 0-6200 to the height
            y_pos = offset_y + height - (rpm / 6200.0) * height
            painter.drawText(2, int(y_pos) + 5, str(rpm))
            
        # Temperature labels and lines for all checkpoints
        for pt in self.points:
            t = pt[0]
            x_pos = offset_x + (t / 100.0) * width
            # Draw a dotted line to highlight it
            painter.setPen(QPen(QColor(150, 150, 150), 1, Qt.PenStyle.DashLine))
            painter.drawLine(int(x_pos), offset_y, int(x_pos), offset_y + height)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(int(x_pos) - 15, offset_y + height + 28, f"{t:.0f}°C")
            
        # Draw Curve
        if not self.points: return
        
        pen_line = QPen(QColor(0, 255, 170))  # Aqua green
        pen_line.setWidth(2)
        painter.setPen(pen_line)
        
        screen_points = []
        for t, p in self.points:
            x = offset_x + (t / 100.0) * width
            y = offset_y + height - (p / 255.0) * height
            screen_points.append(QPointF(x, y))
            
        for i in range(len(screen_points) - 1):
            painter.drawLine(screen_points[i], screen_points[i+1])
            
        # Draw Nodes
        for i, pt in enumerate(screen_points):
            if i == self.selected_point_idx:
                painter.setBrush(QBrush(QColor(255, 50, 50)))
            else:
                painter.setBrush(QBrush(QColor(0, 255, 170)))  # Aqua green
            painter.setPen(QPen(QColor(0, 0, 0)))
            painter.drawRect(QRectF(pt.x() - 4, pt.y() - 4, 8, 8))

    def _get_point_at(self, pos):
        offset_x, offset_y, width, height = self._get_area()
        
        for i, (t, p) in enumerate(self.points):
            x = offset_x + (t / 100.0) * width
            y = offset_y + height - (p / 255.0) * height
            if abs(pos.x() - x) < 8 and abs(pos.y() - y) < 8:
                return i
        return None

    def mousePressEvent(self, event):
        idx = self._get_point_at(event.pos())
        if idx is not None:
            self.selected_point_idx = idx
            self.update()

    def mouseMoveEvent(self, event):
        if self.selected_point_idx is not None:
            offset_x, offset_y, width, height = self._get_area()
            
            x = max(offset_x, min(offset_x + width, event.pos().x()))
            y = max(offset_y, min(offset_y + height, event.pos().y()))
            
            t = (x - offset_x) / width * 100.0
            p = (offset_y + height - y) / height * 255.0
            
            # Constrain to neighbors
            t = max(0, min(100, t))
            p = max(0, min(255, p))
            
            if self.selected_point_idx > 0:
                t = max(t, self.points[self.selected_point_idx-1][0] + 1)
            if self.selected_point_idx < len(self.points) - 1:
                t = min(t, self.points[self.selected_point_idx+1][0] - 1)
                
            self.points[self.selected_point_idx] = (t, p)
            self.update()

    def mouseReleaseEvent(self, event):
        self.selected_point_idx = None
        self._save_points()
        self.update()

class FanControlApp(QWidget):
    def __init__(self):
        super().__init__()
        self.mode = "auto"
        self.sudo_pass = self._load_sudo_pass()
        
        self.setWindowTitle("Fan Control GUI")
        self.resize(800, 550)
        
        self.set_system_manual_mode()
        self.setup_ui()
        self.setup_tray()
        
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_stats)
        self.timer.start(POLL_RATE_MS)
        
        self.update_stats()

    def _load_sudo_pass(self):
        try:
            env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
            with open(env_path, 'r') as f:
                for line in f:
                    if line.startswith('SUDO_PASS='):
                        return line.strip().split('=', 1)[1].strip('\"\'')
        except Exception:
            pass
        return ""

    def _run_sudo_cmd(self, command_str):
        try:
            subprocess.run(
                ["sudo", "-S", "sh", "-c", command_str],
                input=f"{self.sudo_pass}\n",
                text=True,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        except Exception as e:
            print(f"Sudo command failed: {e}")
            return False
        return True

    def set_system_manual_mode(self):
        self._run_sudo_cmd(f"echo 1 > {PWM_ENABLE_PATH}")

    def set_system_auto_mode(self):
        return self._run_sudo_cmd(f"echo 2 > {PWM_ENABLE_PATH}")

    def set_fan_speed(self, speed):
        speed = max(0, min(255, int(speed)))
        writes = " && ".join(f"echo {speed} > {path}" for path in PWM_PATHS)
        if not self._run_sudo_cmd(writes):
            self.timer.stop()
            restored = self.set_system_auto_mode()
            status = "Firmware auto mode restored" if restored else "Check fan control immediately"
            self.tray_icon.showMessage("Fan write failed", status, QSystemTrayIcon.MessageIcon.Critical)
            self.setEnabled(False)
            self.current_pwm_label.setText(status)
            return False
        self.current_pwm_label.setText(f"Target PWM: {speed}/255")
        return True

    def get_cpu_temp(self):
        try:
            with open(TEMP_PATH, 'r') as f:
                return int(f.read().strip()) / 1000.0
        except Exception:
            return 60.0

    def get_fan_speed(self, path):
        try:
            with open(path, 'r') as f:
                return int(f.read().strip())
        except Exception:
            return 0

    def calculate_fan_speed(self, temp):
        points = self.fan_curve.points
        
        if not points: return 255
        
        if temp <= points[0][0]: return points[0][1]
        if temp >= points[-1][0]: return points[-1][1]
            
        for i in range(len(points) - 1):
            t1, s1 = points[i]
            t2, s2 = points[i+1]
            if t1 <= temp <= t2:
                pct = (temp - t1) / (t2 - t1)
                return s1 + pct * (s2 - s1)
                
        return 255

    def setup_ui(self):
        main_layout = QHBoxLayout()
        left_layout = QVBoxLayout()

        # Stats Frame
        stats_group = QGroupBox("Live Stats")
        stats_layout = QVBoxLayout()
        self.temp_label = QLabel("CPU Temp: -- °C")
        self.fan1_label = QLabel("Fan 1 Speed: -- RPM")
        self.fan2_label = QLabel("Fan 2 Speed: -- RPM")
        self.current_pwm_label = QLabel("Current PWM: --/255")
        stats_layout.addWidget(self.temp_label)
        stats_layout.addWidget(self.fan1_label)
        stats_layout.addWidget(self.fan2_label)
        stats_layout.addWidget(self.current_pwm_label)
        stats_group.setLayout(stats_layout)
        left_layout.addWidget(stats_group)

        # Control Mode Frame
        control_group = QGroupBox("Control Mode")
        control_layout = QVBoxLayout()
        
        self.bg = QButtonGroup(self)
        self.auto_radio = QRadioButton("Custom Auto (Curve)")
        self.manual_radio = QRadioButton("Manual Overwrite")
        self.auto_radio.setChecked(True)
        self.bg.addButton(self.auto_radio)
        self.bg.addButton(self.manual_radio)
        self.auto_radio.toggled.connect(self.on_mode_change)
        
        control_layout.addWidget(self.auto_radio)
        control_layout.addWidget(self.manual_radio)

        # Manual Input Frame
        manual_frame = QHBoxLayout()
        manual_frame.addWidget(QLabel("Set PWM (0-255):"))
        
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 255)
        self.slider.setValue(150)
        self.slider.valueChanged.connect(self.on_slider_change)
        manual_frame.addWidget(self.slider)
        
        self.entry = QLineEdit("150")
        self.entry.setFixedWidth(50)
        self.entry.returnPressed.connect(self.on_entry_change)
        self.entry.editingFinished.connect(self.on_entry_change)
        manual_frame.addWidget(self.entry)
        
        control_layout.addLayout(manual_frame)
        control_group.setLayout(control_layout)
        left_layout.addWidget(control_group)
        
        left_layout.addStretch()
        main_layout.addLayout(left_layout)

        # Curve Editor Frame (Right Side)
        self.curve_frame = QGroupBox("Fan Curve Configuration")
        curve_layout = QVBoxLayout()
        self.fan_curve = FanCurveGraph()
        self.fan_curve.setMinimumSize(400, 300)
        curve_layout.addWidget(self.fan_curve)
        self.curve_frame.setLayout(curve_layout)
        main_layout.addWidget(self.curve_frame, stretch=1)

        self.setLayout(main_layout)
        self.on_mode_change() # Init state

    def setup_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip("FanControl Background Service")

        self.tray_menu = QMenu()
        show_action = QAction("Open Control Panel", self)
        show_action.triggered.connect(self.showNormal)
        
        quit_action = QAction("Exit App", self)
        quit_action.triggered.connect(self.quit_app)
        
        self.tray_menu.addAction(show_action)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(quit_action)
        
        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.show()
        
        self.tray_icon.activated.connect(self.tray_activated)

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger or \
           reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            if self.isVisible():
                self.hide()
            else:
                self.showNormal()
                self.activateWindow()

    def on_mode_change(self):
        if self.manual_radio.isChecked():
            self.mode = "manual"
            self.slider.setEnabled(True)
            self.entry.setEnabled(True)
            self.curve_frame.setEnabled(False)
            self.apply_manual_speed()
        else:
            self.mode = "auto"
            self.slider.setEnabled(False)
            self.entry.setEnabled(False)
            self.curve_frame.setEnabled(True)

    def on_slider_change(self, val):
        if self.mode == "manual":
            self.entry.setText(str(val))
            self.apply_manual_speed()

    def on_entry_change(self):
        if self.mode == "manual":
            try:
                val = int(self.entry.text())
                val = max(0, min(255, val))
                self.entry.setText(str(val))
                self.slider.setValue(val)
                self.apply_manual_speed()
            except ValueError:
                self.entry.setText(str(self.slider.value()))

    def apply_manual_speed(self):
        val = self.slider.value()
        self.set_fan_speed(val)

    def update_stats(self):
        temp = self.get_cpu_temp()
        fan1 = self.get_fan_speed(FAN1_PATH)
        fan2 = self.get_fan_speed(FAN2_PATH)

        self.temp_label.setText(f"CPU Temp: {temp:.1f} °C")
        self.fan1_label.setText(f"Fan 1 Speed: {fan1} RPM")
        self.fan2_label.setText(f"Fan 2 Speed: {fan2} RPM")
        
        self.tray_icon.setToolTip(f"FanControl\nCPU: {temp:.1f}°C\nF1: {fan1}RPM | F2: {fan2}RPM")

        if self.mode == "auto":
            speed = int(self.calculate_fan_speed(temp))
            self.set_fan_speed(speed)
            
    def closeEvent(self, event):
        event.ignore()
        self.hide()
        
    def quit_app(self):
        print("Closing application, returning fan to system auto mode...")
        self.set_system_auto_mode()
        QApplication.quit()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    
    release = platform.release()
    version_str = release[1:] if release.startswith("v") else release
    match = re.match(r'^(\d+)\.(\d+)(?:\.(\d+))?(?:-rc(\d+))?', version_str)
    
    is_compatible = False
    if match:
        major = int(match.group(1))
        minor = int(match.group(2))
        rc = int(match.group(4)) if match.group(4) else float('inf')
        
        if major > 7 or (major == 7 and minor > 0) or (major == 7 and minor == 0 and rc >= 3):
            is_compatible = True
    elif version_str >= "7.0":
        is_compatible = True

    ex = FanControlApp()
    sys.exit(app.exec())
