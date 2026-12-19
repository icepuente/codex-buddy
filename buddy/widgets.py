"""Native desktop widgets for the companion, usage meters and floating mode."""

from datetime import datetime
from functools import lru_cache

from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QLabel, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QFrame

from .art import COLORS, LABELS, SIZE, frame
from .link import phase

MINT = "#65edc2"
SKY = "#86c2ff"
QUIET = "#91a0b7"
WHITE = "#eaf1fa"
AMBER = "#ffc26b"
CORAL = "#ff898d"


def font(px, bold=False, mono=False):
    f = QFont("Cascadia Mono" if mono else "Segoe UI")
    f.setPixelSize(px)
    if bold:
        f.setWeight(QFont.DemiBold)
    return f


def label(text="", size=14, color=WHITE, bold=False, mono=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setFont(font(size, bold, mono))
    widget.setStyleSheet(f"background: transparent; color: {color};")
    return widget


def button(text, slot, primary=False):
    w = QPushButton(text)
    w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(slot)
    if primary:
        w.setObjectName("primary")
    return w


def panel():
    w = QFrame()
    w.setObjectName("panel")
    return w


def stack(parent=None, gap=8, margins=(0, 0, 0, 0), horizontal=False):
    layout = QHBoxLayout(parent) if horizontal else QVBoxLayout(parent)
    layout.setSpacing(gap)
    layout.setContentsMargins(*margins)
    return layout


def row(*widgets, gap=10):
    layout = stack(gap=gap, horizontal=True)
    for w in widgets:
        if w is None:
            layout.addStretch()
        else:
            layout.addWidget(w)
    return layout


def relative(t, now):
    if not t:
        return "—"
    seconds = max(0, int(now - t))
    if seconds < 60:
        return "Just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return datetime.fromtimestamp(t).strftime("%d %b")


def countdown(reset, now):
    if not reset:
        return "Reset time unavailable"
    mins = max(0, int((reset - now + 59) // 60))
    if mins >= 1440:
        return f"Resets in {mins // 1440}d {mins // 60 % 24}h {mins % 60:02}m"
    if mins >= 60:
        return f"Resets in {mins // 60}h {mins % 60:02}m"
    return f"Resets in {mins}m"


@lru_cache(maxsize=384)
def sprite(state, step):
    raw = frame(state, step)
    img = QImage(raw, SIZE, SIZE, SIZE, QImage.Format_Indexed8)
    img.setColorTable([0] + [QColor("#" + v).rgba() for v in COLORS[1:]])
    return QPixmap.fromImage(img)


class Stage(QWidget):
    """Integer-scaled pixels keep the sprite sharp even in a resizable window."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(250, 242)
        self.large_meters = False
        self.state = "idle"
        self.preview = False

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        mid = w // 2
        scale = max(3, min(4 if self.large_meters else 6, (h - 55) // 45))
        floor = (h - 30 + 44 * scale) // 2 if self.large_meters else h - 60
        bg = QRadialGradient(mid, floor - 80, w * 0.6)
        for pos, color in ((0, "#153741"), (0.62, "#102133"), (1, "#0e1929")):
            bg.setColorAt(pos, QColor(color))
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(bg)
        p.setPen(QPen(QColor("#24374a"), 1))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 17, 17)
        p.setRenderHint(QPainter.Antialiasing, False)
        for i in range(56):
            x, y = 16 + (73 * i + 3 * i * i) % (w - 32), 18 + ((97 * i + 13 * i * i) % (floor - 20))
            if self.preview and x < 83 and y < 32:
                continue
            color = QColor("#36516b" if i % 4 else "#456884")
            p.fillRect(x, y, 2, 2, color)
            if i % 11 == 0:
                p.fillRect(x - 2, y, 6, 2, color)
                p.fillRect(x, y - 2, 2, 6, color)
        p.setPen(QPen(QColor("#1c3a49")))
        for x in range(-10, 11):
            p.drawLine(mid + x * 26, floor - 8, mid + x * 45, floor + 21)
        for j in (0, 5, 12, 22):
            p.drawLine(18, floor - 8 + j, w - 18, floor - 8 + j)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#112331"))
        p.drawEllipse(QRect(mid - 82, floor - 12, 164, 22))
        p.setBrush(QColor("#20615e"))
        p.drawEllipse(QRect(mid - 70, floor - 10, 140, 17))
        p.setBrush(QColor("#152e3b"))
        p.drawEllipse(QRect(mid - 64, floor - 10, 128, 15))
        side = scale * SIZE
        p.drawPixmap(
            QRect(mid - side // 2, floor - 44 * scale, side, side), sprite(self.state, phase())
        )
        p.setFont(font(18, True))
        p.setPen(QColor(WHITE))
        p.drawText(QRect(0, h - 39, w, 28), Qt.AlignCenter, LABELS[self.state])
        if self.preview:
            p.setFont(font(11, True, True))
            p.setPen(QColor(AMBER))
            p.drawText(16, 23, "PREVIEW")


class Floating(QWidget):
    dismissed = Signal()
    dockRequested = Signal()

    def __init__(self):
        super().__init__(
            None,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(SIZE * 2, SIZE * 2)
        self.setCursor(Qt.OpenHandCursor)
        self.state = "idle"
        self.anchor = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.drawPixmap(self.rect(), sprite(self.state, phase()))

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.dockRequested.emit()
        elif event.button() == Qt.LeftButton:
            self.anchor = event.position().toPoint()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            self.move(event.globalPosition().toPoint() - self.anchor)

    def mouseReleaseEvent(self, event):
        self.anchor = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.anchor = None
            self.setCursor(Qt.OpenHandCursor)
            self.dismissed.emit()


class Meter(QWidget):
    def __init__(self, caption, accent, duration):
        super().__init__()
        self.caption, self.accent = caption, accent
        self.duration = duration
        self.setMinimumHeight(99)
        self.large_meters = False
        self.data = None
        self.pace = None

    def update_value(self, data, now):
        self.data, self.now = data, now
        self.pace = data.pace(self.duration, now) if data else None
        self.setVisible(bool(data))
        if self.pace is not None:
            elapsed = 100 * (1 - (data.reset - now) / self.duration)
            self.setToolTip(
                f"{data.used:g}% used in {elapsed:.1f}% of this window.\n"
                "1× consumes the full allowance by reset. The scale runs from 0× to 2×.\n"
                + datetime.fromtimestamp(data.reset).strftime("Resets %A %d %B, %H:%M")
            )
        else:
            self.setToolTip("Pace needs a known reset time and some elapsed time.")
        self.update()

    def paint_pace(self, p, y):
        w = self.width()
        large = self.large_meters
        p.setFont(font(16 if large else 13, True))
        if self.pace is None:
            p.setPen(QColor(QUIET))
            p.drawText(0, y + 5, "Pace unavailable")
            return
        rate = self.pace
        name, accent = (
            ("Under pace", MINT)
            if rate < 100
            else ("Over pace", AMBER)
            if rate > 100
            else ("On pace", WHITE)
        )
        p.setPen(QColor(accent))
        p.drawText(0, y + 5, name)
        p.drawText(
            QRect(0, y - 11, w, 22),
            Qt.AlignRight | Qt.AlignVCenter,
            f"{rate / 100:.2f}×" if rate < 10000 else ">99×",
        )
        # 0× on the left, 1× at the central tick and 2× on the right.
        center = w // 2
        half = center - (105 if large else 91)
        tip = center + round(half * (min(rate, 200) - 100) / 100)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2a394e"))
        r = 4 if large else 2
        p.drawRoundedRect(QRect(center - half, y - r, 2 * half, 2*r+1), r, r)
        p.fillRect(min(tip, center), y - r, abs(tip - center), 2*r+1, QColor(accent))
        p.fillRect(center - 1, y - r - 4, 2, 2*r+9, QColor(QUIET))
        p.setBrush(QColor(accent))
        p.drawEllipse(QRect(tip - r - 2, y - r - 2, 2*r+5, 2*r+5))

    def paintEvent(self, event):
        if not self.data:
            return
        p = QPainter(self)
        v = self.data.used
        color = QColor(CORAL if v >= 100 else AMBER if v >= 90 else self.accent)
        w = self.width()
        large = self.large_meters
        y = (self.height() - (116 if large else 96)) // 2
        p.setFont(font(18 if large else 15, True))
        p.setPen(QColor(WHITE))
        p.drawText(0, y + (25 if large else 20), self.caption)
        p.setPen(color)
        p.setFont(font(31 if large else 23, True))
        p.drawText(QRect(0, y - 4, w, 40 if large else 32), Qt.AlignRight | Qt.AlignVCenter, f"{v:g}%")
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for i in range(40):
            start, end = int(w * i / 40), int(w * (i + 1) / 40) - 2
            rect = QRect(start, y + (38 if large else 32), end - start, 21 if large else 13)
            p.setBrush(QColor("#2a394e"))
            p.drawRoundedRect(rect, 2, 2)
            fill = max(0, min(1, v * 0.4 - i))
            if fill:
                p.setBrush(color)
                p.setClipRect(QRect(start, rect.y(), round(rect.width() * fill), rect.height()))
                p.drawRoundedRect(rect, 2, 2)
                p.setClipping(False)
        self.paint_pace(p, y + (79 if large else 61))
        p.setPen(QColor(QUIET))
        p.setFont(font(15 if large else 13))
        bottom = y + (108 if large else 88)
        p.drawText(0, bottom, countdown(self.data.reset, self.now))
        p.drawText(QRect(0, bottom - 17, w, 24), Qt.AlignRight | Qt.AlignVCenter, f"{100 - v:g}% left")
