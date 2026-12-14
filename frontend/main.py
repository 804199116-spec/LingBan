import sys
import math
import time
import html
import json
import logging

from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, QThread, QSignalBlocker, Signal
from PySide6.QtGui import (
    QPainter,
    QColor,
    QPen,
    QLinearGradient,
    QRadialGradient,
    QPainterPath,
    QFont,
)
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QDialog,
    QMessageBox,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QComboBox,
    QFormLayout,
    QMenu,
    QFrame,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
)
try:
    from .task_panel import TaskPanel
    from .agent_client import AgentClient, AgentClientError, AgentProgress, AgentReply, split_stream_mood_fragment
except ImportError:  # 支持直接运行 python frontend/main.py
    from task_panel import TaskPanel
    from agent_client import AgentClient, AgentClientError, AgentProgress, AgentReply, split_stream_mood_fragment


logger = logging.getLogger(__name__)


class AgentReplyThread(QThread):
    """Run the blocking AgentClient request away from the Qt GUI thread."""

    partial = Signal(str)
    progress = Signal(str, str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, client, message, parent=None):
        super().__init__(parent)
        self.client = client
        self.message = message

    def run(self):
        try:
            for event in self.client.iter_reply(self.message):
                if isinstance(event, str):
                    self.partial.emit(event)
                elif isinstance(event, AgentProgress):
                    self.progress.emit(event.event, event.content)
                elif isinstance(event, AgentReply):
                    self.succeeded.emit(event)
                    return
                else:
                    raise AgentClientError("AgentArts 返回了无法识别的响应事件")
            raise AgentClientError("AgentArts 响应结束，缺少最终回复")
        except AgentClientError as exc:
            logger.warning("AgentArts request failed: %s", exc)
            self.failed.emit(str(exc))
        except Exception:
            logger.exception("Unexpected AgentArts request failure")
            self.failed.emit("AgentArts 请求出现未预期错误，请查看日志")

# ==========================================
# 小工具：消息气泡
# ==========================================


class MessageBubble(QWidget):
    """灵伴聊天消息气泡：支持左右分区、头像和时间"""

    def __init__(self, sender: str, text: str, timestamp: str):
        super().__init__()

        self.sender = sender
        self.text = text
        self.timestamp = timestamp

        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 4, 0, 4)
        outer.setSpacing(6)

        # 消息时间
        time_label = QLabel(timestamp)
        time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        time_label.setStyleSheet("""
            color: #A49AB8;
            font-size: 11px;
            font-family: "Microsoft YaHei UI";
        """)
        outer.addWidget(time_label)

        # 消息横向布局
        row = QHBoxLayout()
        row.setContentsMargins(4, 0, 4, 0)
        row.setSpacing(9)

        is_user = sender == "user"

        # 头像
        avatar = QLabel("我" if is_user else "灵")
        avatar.setFixedSize(34, 34)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)

        if is_user:
            avatar.setStyleSheet("""
                background: #8D71E8;
                color: white;
                border-radius: 17px;
                font-size: 13px;
                font-weight: 700;
            """)
        else:
            avatar.setStyleSheet("""
                background: #EDE5FF;
                color: #7258B5;
                border-radius: 17px;
                font-size: 13px;
                font-weight: 700;
            """)

        # 消息气泡
        bubble = QFrame()
        bubble.setObjectName(
            "UserMessageBubble"
            if is_user else "AssistantMessageBubble"
        )

        bubble_layout = QVBoxLayout(bubble)
        bubble_layout.setContentsMargins(15, 11, 15, 11)
        bubble_layout.setSpacing(6)

        # 发送者名称
        role_label = QLabel("你" if is_user else "灵伴")
        role_label.setStyleSheet("""
            font-size: 12px;
            font-weight: 700;
            font-family: "Microsoft YaHei UI";
        """)

        # 消息正文
        text_label = QLabel(text)
        self.text_label = text_label
        text_label.setTextFormat(Qt.TextFormat.PlainText)
        text_label.setWordWrap(True)
        text_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        text_label.setStyleSheet("""
            font-size: 14px;
            font-family: "Microsoft YaHei UI";
            line-height: 1.5;
        """)

        if is_user:
            role_label.setStyleSheet("""
                color: #F4EEFF;
                font-size: 12px;
                font-weight: 700;
            """)
            text_label.setStyleSheet("""
                color: white;
                font-size: 14px;
                line-height: 1.5;
            """)

            bubble.setStyleSheet("""
                QFrame#UserMessageBubble {
                    background: #8D71E8;
                    border: none;
                    border-radius: 16px;
                    border-top-right-radius: 5px;
                }
            """)
        else:
            role_label.setStyleSheet("""
                color: #806CB0;
                font-size: 12px;
                font-weight: 700;
            """)
            text_label.setStyleSheet("""
                color: #493C67;
                font-size: 14px;
                line-height: 1.5;
            """)

            bubble.setStyleSheet("""
                QFrame#AssistantMessageBubble {
                    background: white;
                    border: 1px solid #E8E0F7;
                    border-radius: 16px;
                    border-top-left-radius: 5px;
                }
            """)

        bubble_layout.addWidget(role_label)
        bubble_layout.addWidget(text_label)

        bubble.setMaximumWidth(560)
        bubble.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Preferred
        )

        # 用户靠右，灵伴靠左
        if is_user:
            row.addStretch(1)
            row.addWidget(bubble, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)
        else:
            row.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(bubble, 0, Qt.AlignmentFlag.AlignTop)
            row.addStretch(1)

        outer.addLayout(row)



class PlanCardMessage(QWidget):
    """Read-only preview for a structured Agent plan; never pretends it is saved."""

    def __init__(self, plan: dict, timestamp: str):
        super().__init__()
        self.plan = plan
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 4, 0, 4)
        outer.setSpacing(6)

        time_label = QLabel(timestamp)
        time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        time_label.setStyleSheet("color: #A49AB8; font-size: 11px;")
        outer.addWidget(time_label)

        row = QHBoxLayout()
        row.setContentsMargins(4, 0, 4, 0)
        row.setSpacing(9)

        avatar = QLabel("灵")
        avatar.setFixedSize(34, 34)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setStyleSheet("""
            background: #EDE5FF;
            color: #7258B5;
            border-radius: 17px;
            font-size: 13px;
            font-weight: 700;
        """)

        card = QFrame()
        card.setObjectName("PlanMessageCard")
        card.setMaximumWidth(640)
        card.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        card.setStyleSheet("""
            QFrame#PlanMessageCard {
                background: white;
                border: 1px solid #E8E0F7;
                border-radius: 16px;
                border-top-left-radius: 5px;
            }
            QFrame#PlanSection {
                background: #FAF8FF;
                border: 1px solid #EEE7FA;
                border-radius: 11px;
            }
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(15, 13, 15, 13)
        card_layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel(self._display(plan.get("title"), "计划预览"))
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 17px; font-weight: 700; color: #493C67;")
        state = QLabel("计划预览 · 待确认" if plan.get("confirmation_required", True) else "计划预览")
        state.setTextFormat(Qt.TextFormat.PlainText)
        state.setStyleSheet("""
            background: #F2EBFF;
            color: #765DB8;
            border-radius: 9px;
            padding: 4px 8px;
            font-size: 11px;
        """)
        header.addWidget(title, 1)
        header.addWidget(state, 0, Qt.AlignmentFlag.AlignTop)
        card_layout.addLayout(header)

        overview = plan.get("overview", {})
        overview_lines = [
            "目标：" + self._display(overview.get("goal")),
            "日期：" + self._display(overview.get("start_date")) + " 至 " + self._display(overview.get("end_date")),
            "每日投入：" + self._display(overview.get("daily_minutes")) + " 分钟",
            "预计总时长：" + self._display(overview.get("total_minutes")) + " 分钟",
        ]
        assumptions = overview.get("assumptions")
        if isinstance(assumptions, list) and assumptions:
            overview_lines.append("待确认：" + self._display(assumptions))
        self._add_section(card_layout, "一、总体规划", "\n".join(overview_lines))

        phase_blocks = []
        for index, phase in enumerate(plan.get("phases", []), 1):
            phase_lines = [
                f"{index}. {self._display(phase.get('name'), '阶段 ' + str(index))}",
                "时间：" + self._display(phase.get("start_date")) + " 至 " + self._display(phase.get("end_date")),
                "阶段目标：" + self._display(phase.get("goal")),
            ]
            topics = phase.get("topics")
            if isinstance(topics, list) and topics:
                phase_lines.append("主题：" + self._display(topics))
            phase_blocks.append("\n".join(phase_lines))
        self._add_section(
            card_layout,
            "二、阶段安排",
            "\n\n".join(phase_blocks) if phase_blocks else "暂无阶段安排。",
        )

        task_lines = []
        for index, task in enumerate(plan.get("tasks", []), 1):
            task_lines.append(
                f"{index}. {self._display(task.get('title'), '未命名任务')} · "
                f"{self._display(task.get('priority'), '未设置优先级')}\n"
                f"   截止时间：{self._display(task.get('deadline'), '未设置')} · "
                f"预计时长：{self._display(task.get('estimated_minutes'), '未设置')} 分钟"
            )
            description = task.get("description")
            if isinstance(description, str) and description.strip():
                task_lines.append("   " + description.strip())
        self._add_section(
            card_layout,
            "三、执行任务",
            "\n".join(task_lines) if task_lines else "暂无执行任务。",
        )

        footer = QLabel("计划预览 · 尚未保存到任务管理（计划保存接口待后端接入）")
        footer.setTextFormat(Qt.TextFormat.PlainText)
        footer.setWordWrap(True)
        footer.setStyleSheet("color: #8A7AA8; font-size: 11px;")
        card_layout.addWidget(footer)

        row.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(card, 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        outer.addLayout(row)

    @staticmethod
    def _display(value, fallback="待补充"):
        if value is None or value == "":
            return fallback
        if isinstance(value, list):
            return "、".join(str(item) for item in value) if value else fallback
        return str(value)

    @staticmethod
    def _add_section(layout, heading_text, body_text):
        section = QFrame()
        section.setObjectName("PlanSection")
        section_layout = QVBoxLayout(section)
        section_layout.setContentsMargins(10, 8, 10, 8)
        section_layout.setSpacing(5)

        heading = QLabel(heading_text)
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setStyleSheet("font-size: 13px; font-weight: 700; color: #66528F;")

        body = QLabel(body_text)
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet("font-size: 12px; color: #51456C; line-height: 1.45;")

        section_layout.addWidget(heading)
        section_layout.addWidget(body)
        layout.addWidget(section)


# ==========================================
# 小纸团桌宠基础绘制控件
# ==========================================

class MascotWidget(QWidget):
    def __init__(self, mini=False):
        super().__init__()

        self.mini = mini

        self.emotion = "normal"      # calm / normal / happy / excited
        self.action = "idle"         # idle / happy_bounce / excited_shake / talking
        self.action_end_time = 0.0

        self.start_time = time.monotonic()
        self.next_blink_time = self.start_time + 2.8
        self.blink_start_time = None

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)

        if self.mini:
            self.setMinimumHeight(135)
            self.setMaximumHeight(155)

            self.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed
            )

    def set_emotion(self, emotion: str):
        self.emotion = emotion
        self.update()

    def play_happy(self, duration_ms=1200):
        self.action = "happy_bounce"
        self.action_end_time = time.monotonic() + duration_ms / 1000.0
        self.set_emotion("happy")
        self.update()

    def play_excited(self, duration_ms=1200):
        self.action = "excited_shake"
        self.action_end_time = time.monotonic() + duration_ms / 1000.0
        self.set_emotion("excited")
        self.update()

    def start_talking(self, duration_ms=1400):
        self.action = "talking"
        self.action_end_time = time.monotonic() + duration_ms / 1000.0
        self.update()

    def _tick(self):
        now = time.monotonic()

        if self.action != "idle" and now >= self.action_end_time:
            self.action = "idle"

        if self.blink_start_time is None and now >= self.next_blink_time:
            self.blink_start_time = now
            self.next_blink_time = now + 3.2

        if self.blink_start_time is not None and now - self.blink_start_time > 0.18:
            self.blink_start_time = None

        self.update()

    def get_eye_open_ratio(self):
        if self.blink_start_time is None:
            return 1.0
        phase = (time.monotonic() - self.blink_start_time) / 0.18
        if phase < 0.5:
            return max(0.08, 1.0 - phase * 2.0)
        return max(0.08, (phase - 0.5) * 2.0)

    def get_anim_metrics(self):
        t = time.monotonic() - self.start_time

        float_y = math.sin(t * 1.8) * 3.0
        sway_deg = math.sin(t * 1.4) * 2.2
        shake_x = 0.0
        scale_x = 1.0
        scale_y = 1.0
        mouth_open = 0.15

        if self.action == "talking":
            breath = math.sin(t * 7.5)
            scale_x = 1.0 - breath * 0.018
            scale_y = 1.0 + breath * 0.025
            mouth_open = 0.30 + (math.sin(t * 12) + 1) * 0.18

        elif self.action == "happy_bounce":
            remain = max(0.0, self.action_end_time - time.monotonic())
            progress = 1.0 - remain / 1.2 if self.action_end_time > 0 else 1.0
            jump = abs(math.sin(progress * math.pi * 3.0)) * (1.0 - min(progress, 1.0))
            float_y -= jump * 20
            scale_x = 1.0 + jump * 0.08
            scale_y = 1.0 - jump * 0.06
            mouth_open = 0.35

        elif self.action == "excited_shake":
            shake_x = math.sin(t * 28.0) * 5.5
            sway_deg += math.sin(t * 18.0) * 5.0
            scale_x = 1.02
            scale_y = 0.98
            mouth_open = 0.45

        elif self.emotion == "happy":
            mouth_open = 0.28
        elif self.emotion == "excited":
            mouth_open = 0.36
        elif self.emotion == "calm":
            mouth_open = 0.12

        return {
            "float_y": float_y,
            "sway_deg": sway_deg,
            "shake_x": shake_x,
            "scale_x": scale_x,
            "scale_y": scale_y,
            "mouth_open": mouth_open,
            "eye_open_ratio": self.get_eye_open_ratio(),
        }

    @staticmethod
    def fit_mascot_rect(bounds: QRectF, scale: float = 0.94) -> QRectF:
        """Fit the mascot into a centered square viewport without stretching it."""
        width = max(0.0, bounds.width())
        height = max(0.0, bounds.height())
        factor = max(0.0, min(1.0, float(scale)))
        side = min(width, height) * factor
        center = bounds.center()
        return QRectF(center.x() - side / 2, center.y() - side / 2, side, side)

    def get_paper_points(self, rect: QRectF):
        """Return one shared, softly irregular paper-ball silhouette for every mood."""
        x = rect.x()
        y = rect.y()
        w = rect.width()
        h = rect.height()

        # Restore the original hand-shaped paper-ball silhouette from the
        # pre-rounding design. A single fixed outline keeps the mascot recognizable
        # across moods; expression and animation remain independent of its shape.
        # A more hand-crumpled outline based on the original paper-ball sketch:
        # uneven top folds, a soft right-side bulge, and overlapping lower edges.
        points = [
            (0.16, 0.23), (0.28, 0.18), (0.34, 0.08), (0.44, 0.15),
            (0.59, 0.14), (0.73, 0.06), (0.84, 0.18), (0.81, 0.35),
            (0.95, 0.51), (0.84, 0.66), (0.90, 0.80), (0.74, 0.84),
            (0.61, 0.94), (0.48, 0.82), (0.39, 0.92), (0.25, 0.86),
            (0.14, 0.91), (0.07, 0.76), (0.15, 0.60), (0.06, 0.47),
            (0.13, 0.35),
        ]
        return [QPointF(x + px * w, y + py * h) for px, py in points]

    def get_paper_path(self, rect: QRectF):
        """Keep the paper folds visible while gently rounding each corner."""
        points = self.get_paper_points(rect)
        path = QPainterPath()
        count = len(points)
        if count < 3:
            return path

        # Round only the very tip of each landmark. Straight spans between
        # corners preserve the crumpled-paper silhouette instead of smoothing
        # the whole body into an oval.
        radius = min(rect.width(), rect.height()) * 0.035
        entries = []
        exits = []
        for index, point in enumerate(points):
            previous = points[(index - 1) % count]
            following = points[(index + 1) % count]

            previous_length = math.hypot(
                previous.x() - point.x(), previous.y() - point.y()
            )
            following_length = math.hypot(
                following.x() - point.x(), following.y() - point.y()
            )
            previous_step = min(radius, previous_length * 0.22)
            following_step = min(radius, following_length * 0.22)

            previous_ratio = previous_step / previous_length if previous_length else 0.0
            following_ratio = following_step / following_length if following_length else 0.0
            entries.append(QPointF(
                point.x() + (previous.x() - point.x()) * previous_ratio,
                point.y() + (previous.y() - point.y()) * previous_ratio,
            ))
            exits.append(QPointF(
                point.x() + (following.x() - point.x()) * following_ratio,
                point.y() + (following.y() - point.y()) * following_ratio,
            ))

        path.moveTo(entries[0])
        for index, point in enumerate(points):
            path.quadTo(point, exits[index])
            path.lineTo(entries[(index + 1) % count])

        path.closeSubpath()
        return path

    def draw_face(self, painter: QPainter, rect: QRectF, metrics: dict):
        eye_open = metrics["eye_open_ratio"]
        mouth_open = metrics["mouth_open"]

        cx = rect.center().x()
        cy = rect.center().y()
        unit = min(rect.width(), rect.height())

        eye_y = cy - unit * 0.045
        eye_offset = unit * 0.14
        left_eye = QPointF(cx - eye_offset, eye_y)
        right_eye = QPointF(cx + eye_offset, eye_y)

        # Soft blush, kept clear of the eyes and mouth.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 173, 188, 118))
        blush_w = unit * 0.105
        blush_h = unit * 0.045
        painter.drawEllipse(QRectF(cx - unit * 0.275, cy + unit * 0.025, blush_w, blush_h))
        painter.drawEllipse(QRectF(cx + unit * 0.170, cy + unit * 0.025, blush_w, blush_h))

        line_width = max(1.6, unit * 0.019)
        face_pen = QPen(
            QColor("#403453"),
            line_width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(face_pen)

        # Raised, gently curved brows make the excited expression look delighted,
        # rather than angry or startled.
        if self.emotion == "excited":
            for eye in (left_eye, right_eye):
                brow = QPainterPath()
                brow.moveTo(eye.x() - unit * 0.065, eye.y() - unit * 0.105)
                brow.quadTo(
                    eye.x(),
                    eye.y() - unit * 0.155,
                    eye.x() + unit * 0.065,
                    eye.y() - unit * 0.105,
                )
                painter.drawPath(brow)
        elif self.emotion == "calm":
            painter.drawLine(
                QPointF(left_eye.x() - unit * 0.065, left_eye.y() - unit * 0.085),
                QPointF(left_eye.x() + unit * 0.025, left_eye.y() - unit * 0.070),
            )
            painter.drawLine(
                QPointF(right_eye.x() - unit * 0.025, right_eye.y() - unit * 0.070),
                QPointF(right_eye.x() + unit * 0.065, right_eye.y() - unit * 0.085),
            )

        # Eyes: relaxed closed arcs for happy, bright open eyes for excited,
        # and small vertical ovals for the other moods.
        if self.emotion == "happy":
            for eye in (left_eye, right_eye):
                closed_eye = QPainterPath()
                closed_eye.moveTo(eye.x() - unit * 0.075, eye.y())
                closed_eye.quadTo(eye.x(), eye.y() + unit * 0.070, eye.x() + unit * 0.075, eye.y())
                painter.drawPath(closed_eye)
        elif eye_open < 0.25:
            painter.drawLine(
                QPointF(left_eye.x() - unit * 0.060, left_eye.y()),
                QPointF(left_eye.x() + unit * 0.060, left_eye.y()),
            )
            painter.drawLine(
                QPointF(right_eye.x() - unit * 0.060, right_eye.y()),
                QPointF(right_eye.x() + unit * 0.060, right_eye.y()),
            )
        else:
            eye_w = unit * (0.105 if self.emotion == "excited" else 0.095)
            eye_h = max(3.5, unit * (0.125 if self.emotion == "excited" else 0.105) * eye_open)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#403453"))
            painter.drawEllipse(QRectF(left_eye.x() - eye_w / 2, left_eye.y() - eye_h / 2, eye_w, eye_h))
            painter.drawEllipse(QRectF(right_eye.x() - eye_w / 2, right_eye.y() - eye_h / 2, eye_w, eye_h))

            highlight = max(2.0, unit * 0.025)
            painter.setBrush(QColor(255, 255, 255, 220))
            painter.drawEllipse(QRectF(left_eye.x() - eye_w * 0.20, left_eye.y() - eye_h * 0.31, highlight, highlight))
            painter.drawEllipse(QRectF(right_eye.x() - eye_w * 0.20, right_eye.y() - eye_h * 0.31, highlight, highlight))

        # A small, low-set mouth keeps the face balanced and friendly.
        mouth_y = cy + unit * 0.135
        painter.setPen(QPen(QColor("#4E3C6B"), max(1.8, unit * 0.020), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if self.action == "talking":
            mouth_w = unit * 0.14
            mouth_h = unit * (0.075 + mouth_open * 0.055)
            painter.drawEllipse(QRectF(cx - mouth_w / 2, mouth_y - mouth_h / 2, mouth_w, mouth_h))
        elif self.emotion == "happy":
            smile = QPainterPath()
            smile.moveTo(cx - unit * 0.105, mouth_y)
            smile.quadTo(cx, mouth_y + unit * 0.105, cx + unit * 0.105, mouth_y)
            painter.drawPath(smile)
        elif self.emotion == "excited":
            open_smile = QPainterPath()
            open_smile.moveTo(cx - unit * 0.075, mouth_y - unit * 0.008)
            open_smile.quadTo(cx, mouth_y + unit * 0.115, cx + unit * 0.075, mouth_y - unit * 0.008)
            open_smile.quadTo(cx, mouth_y + unit * 0.045, cx - unit * 0.075, mouth_y - unit * 0.008)
            open_smile.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#60456F"))
            painter.drawPath(open_smile)
            tongue = QPainterPath()
            tongue.moveTo(cx - unit * 0.030, mouth_y + unit * 0.070)
            tongue.quadTo(cx, mouth_y + unit * 0.095, cx + unit * 0.030, mouth_y + unit * 0.070)
            painter.setPen(QPen(QColor("#F0A0B4"), max(1.0, unit * 0.012), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tongue)
        elif self.emotion == "calm":
            smile = QPainterPath()
            smile.moveTo(cx - unit * 0.085, mouth_y)
            smile.quadTo(cx, mouth_y + unit * 0.055, cx + unit * 0.085, mouth_y)
            painter.drawPath(smile)
        else:
            smile = QPainterPath()
            smile.moveTo(cx - unit * 0.075, mouth_y)
            smile.quadTo(cx, mouth_y + unit * 0.040, cx + unit * 0.075, mouth_y)
            painter.drawPath(smile)

    def draw_mascot(self, painter: QPainter, rect: QRectF):
        metrics = self.get_anim_metrics()

        # 阴影
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(80, 62, 118, 35))
        painter.drawEllipse(
            QRectF(rect.x() + rect.width() * 0.18,
                   rect.y() + rect.height() * 0.90,
                   rect.width() * 0.64,
                   rect.height() * 0.08)
        )

        cx = rect.center().x()
        cy = rect.center().y()

        painter.save()
        painter.translate(cx + metrics["shake_x"], cy + metrics["float_y"])
        painter.rotate(metrics["sway_deg"])
        uniform_scale = (metrics["scale_x"] + metrics["scale_y"]) * 0.5
        painter.scale(uniform_scale, uniform_scale)
        painter.translate(-cx, -cy)

        path = self.get_paper_path(rect)

        # 主体渐变
        body_gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        body_gradient.setColorAt(0.00, QColor("#FFFDF7"))
        body_gradient.setColorAt(0.42, QColor("#FBF8FF"))
        body_gradient.setColorAt(0.78, QColor("#E8DEFF"))
        body_gradient.setColorAt(1.00, QColor("#D8C8FF"))

        painter.setBrush(body_gradient)
        painter.setPen(QPen(QColor("#5B4D72"), 2.3))
        painter.drawPath(path)

        # 下缘叠压纸层：裁剪在主体内部，补出原稿中纸团卷起的厚度。
        painter.save()
        painter.setClipPath(path)
        fold_gradient = QLinearGradient(
            QPointF(rect.x(), rect.y() + rect.height() * 0.66),
            QPointF(rect.x(), rect.bottom()),
        )
        fold_gradient.setColorAt(0.0, QColor(229, 221, 246, 35))
        fold_gradient.setColorAt(0.42, QColor(204, 190, 231, 115))
        fold_gradient.setColorAt(1.0, QColor(178, 160, 213, 150))

        lower_fold = QPainterPath()
        lower_fold.moveTo(rect.x() + rect.width() * 0.07, rect.y() + rect.height() * 0.69)
        lower_fold.cubicTo(
            rect.x() + rect.width() * 0.20, rect.y() + rect.height() * 0.73,
            rect.x() + rect.width() * 0.27, rect.y() + rect.height() * 0.91,
            rect.x() + rect.width() * 0.42, rect.y() + rect.height() * 0.86,
        )
        lower_fold.quadTo(
            rect.x() + rect.width() * 0.49, rect.y() + rect.height() * 0.79,
            rect.x() + rect.width() * 0.57, rect.y() + rect.height() * 0.85,
        )
        lower_fold.cubicTo(
            rect.x() + rect.width() * 0.70, rect.y() + rect.height() * 0.94,
            rect.x() + rect.width() * 0.82, rect.y() + rect.height() * 0.76,
            rect.x() + rect.width() * 0.94, rect.y() + rect.height() * 0.66,
        )
        lower_fold.lineTo(rect.x() + rect.width() * 0.98, rect.bottom() + rect.height() * 0.03)
        lower_fold.lineTo(rect.x() + rect.width() * 0.02, rect.bottom() + rect.height() * 0.03)
        lower_fold.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fold_gradient)
        painter.drawPath(lower_fold)

        # 两道叠纸折痕：明暗错开，避免看起来像一张平面贴纸。
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 175), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        left_fold_highlight = QPainterPath()
        left_fold_highlight.moveTo(rect.x() + rect.width() * 0.12, rect.y() + rect.height() * 0.72)
        left_fold_highlight.quadTo(
            rect.x() + rect.width() * 0.27, rect.y() + rect.height() * 0.79,
            rect.x() + rect.width() * 0.41, rect.y() + rect.height() * 0.87,
        )
        painter.drawPath(left_fold_highlight)

        right_fold_highlight = QPainterPath()
        right_fold_highlight.moveTo(rect.x() + rect.width() * 0.58, rect.y() + rect.height() * 0.86)
        right_fold_highlight.quadTo(
            rect.x() + rect.width() * 0.75, rect.y() + rect.height() * 0.91,
            rect.x() + rect.width() * 0.89, rect.y() + rect.height() * 0.71,
        )
        painter.drawPath(right_fold_highlight)
        painter.restore()

        # 翻折边：左上，使用曲线而不是尖锐三角形。
        flap1 = QPainterPath()
        flap1.moveTo(rect.x() + rect.width() * 0.17, rect.y() + rect.height() * 0.18)
        flap1.quadTo(rect.x() + rect.width() * 0.24, rect.y() + rect.height() * 0.12,
                      rect.x() + rect.width() * 0.34, rect.y() + rect.height() * 0.16)
        flap1.quadTo(rect.x() + rect.width() * 0.29, rect.y() + rect.height() * 0.23,
                      rect.x() + rect.width() * 0.27, rect.y() + rect.height() * 0.31)
        flap1.quadTo(rect.x() + rect.width() * 0.22, rect.y() + rect.height() * 0.25,
                      rect.x() + rect.width() * 0.17, rect.y() + rect.height() * 0.18)
        flap1.closeSubpath()
        painter.setBrush(QColor("#EEE4FF"))
        painter.setPen(QPen(QColor("#B7A7DF"), 1.2))
        painter.drawPath(flap1)

        # 翻折边：右下。
        flap2 = QPainterPath()
        flap2.moveTo(rect.x() + rect.width() * 0.70, rect.y() + rect.height() * 0.72)
        flap2.quadTo(rect.x() + rect.width() * 0.78, rect.y() + rect.height() * 0.65,
                      rect.x() + rect.width() * 0.86, rect.y() + rect.height() * 0.67)
        flap2.quadTo(rect.x() + rect.width() * 0.82, rect.y() + rect.height() * 0.76,
                      rect.x() + rect.width() * 0.78, rect.y() + rect.height() * 0.84)
        flap2.quadTo(rect.x() + rect.width() * 0.73, rect.y() + rect.height() * 0.79,
                      rect.x() + rect.width() * 0.70, rect.y() + rect.height() * 0.72)
        flap2.closeSubpath()
        painter.setBrush(QColor("#E7DAFF"))
        painter.setPen(QPen(QColor("#B7A7DF"), 1.2))
        painter.drawPath(flap2)

        # 高光
        highlight = QRadialGradient(
            QPointF(rect.x() + rect.width() * 0.36, rect.y() + rect.height() * 0.26),
            rect.width() * 0.30
        )
        highlight.setColorAt(0.0, QColor(255, 255, 255, 220))
        highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(highlight)
        painter.drawEllipse(
            QRectF(rect.x() + rect.width() * 0.16,
                   rect.y() + rect.height() * 0.10,
                   rect.width() * 0.34,
                   rect.height() * 0.20)
        )

        # 纸张折痕线
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#AB9CCF"), 1.3))
        crease1 = QPainterPath()
        crease1.moveTo(rect.x() + rect.width() * 0.24, rect.y() + rect.height() * 0.30)
        crease1.quadTo(rect.x() + rect.width() * 0.34, rect.y() + rect.height() * 0.40,
                       rect.x() + rect.width() * 0.28, rect.y() + rect.height() * 0.54)
        painter.drawPath(crease1)

        crease2 = QPainterPath()
        crease2.moveTo(rect.x() + rect.width() * 0.66, rect.y() + rect.height() * 0.26)
        crease2.quadTo(rect.x() + rect.width() * 0.58, rect.y() + rect.height() * 0.40,
                       rect.x() + rect.width() * 0.70, rect.y() + rect.height() * 0.56)
        painter.drawPath(crease2)

        crease3 = QPainterPath()
        crease3.moveTo(rect.x() + rect.width() * 0.38, rect.y() + rect.height() * 0.68)
        crease3.quadTo(rect.x() + rect.width() * 0.48, rect.y() + rect.height() * 0.76,
                       rect.x() + rect.width() * 0.60, rect.y() + rect.height() * 0.70)
        painter.drawPath(crease3)

        self.draw_face(painter, rect, metrics)

        painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self.mini:
            bounds = QRectF(8, 3, max(0, self.width() - 16), max(0, self.height() - 6))
            rect = self.fit_mascot_rect(bounds, scale=0.94)
            self.draw_mascot(painter, rect)

        painter.end()


class UserProfileDialog(QDialog):
    """Collect an explicit profile and a stable user ID for AgentArts/MCP."""

    def __init__(self, user_id="", parent=None, profile=None, local_preview=False):
        super().__init__(parent)
        self.local_preview = bool(local_preview)
        profile = profile if isinstance(profile, dict) else {}
        self.setWindowTitle(
            "用户画像与用户切换（本地预览）"
            if self.local_preview else "用户画像与用户切换"
        )
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        intro_text = (
            "不同用户请使用不同的稳定 ID。只填写需要新增或修改的画像字段；"
            "留空字段不会覆盖已有资料。"
        )
        if self.local_preview:
            intro_text += (
                " 当前为本地预览：画像仅保存在本次程序运行的内存中，"
                "关闭程序后清除，不会调用 AgentArts 或 MCP。"
            )
        intro = QLabel(intro_text)
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.user_id_edit = QLineEdit(user_id)
        self.user_id_edit.setMaxLength(128)
        self.user_id_edit.setPlaceholderText("例如 student_001 / worker_001")
        form.addRow("稳定用户 ID", self.user_id_edit)

        self.segment_edit = QComboBox()
        self.segment_edit.setEditable(True)
        self.segment_edit.addItems(["学生", "教师", "职场人士", "研究人员", "普通用户", "其他"])
        self.segment_edit.setCurrentIndex(-1)
        self.segment_edit.setCurrentText("")
        form.addRow("用户群体", self.segment_edit)

        self.role_edit = QLineEdit()
        self.role_edit.setMaxLength(120)
        self.role_edit.setPlaceholderText("例如：计算机专业学生 / 产品经理")
        form.addRow("具体身份 / 岗位", self.role_edit)

        self.knowledge_edit = QLineEdit()
        self.knowledge_edit.setMaxLength(160)
        self.knowledge_edit.setPlaceholderText("例如：C++ 初学者 / 熟悉项目管理")
        form.addRow("知识水平", self.knowledge_edit)

        self.learning_work_edit = QLineEdit()
        self.learning_work_edit.setMaxLength(500)
        self.learning_work_edit.setPlaceholderText("当前学习方向或工作项目")
        form.addRow("学习 / 工作内容", self.learning_work_edit)

        self.interests_edit = QLineEdit()
        self.interests_edit.setPlaceholderText("多个兴趣用中文逗号分隔")
        form.addRow("兴趣", self.interests_edit)

        self.preferences_edit = QLineEdit()
        self.preferences_edit.setMaxLength(500)
        self.preferences_edit.setPlaceholderText("例如：先讲思路，再给代码框架")
        form.addRow("回答偏好", self.preferences_edit)

        self.goals_edit = QLineEdit()
        self.goals_edit.setMaxLength(500)
        self.goals_edit.setPlaceholderText("当前目标")
        form.addRow("当前目标", self.goals_edit)

        self.segment_edit.setCurrentText(str(profile.get("user_segment", "")))
        self.role_edit.setText(str(profile.get("role", "")))
        self.knowledge_edit.setText(str(profile.get("knowledge_level", "")))
        self.learning_work_edit.setText(str(profile.get("learning_work", "")))
        self.preferences_edit.setText(str(profile.get("interaction_preferences", "")))
        self.goals_edit.setText(str(profile.get("goals", "")))
        interests_value = profile.get("interests", [])
        if isinstance(interests_value, (list, tuple)):
            interests_text = "，".join(str(item) for item in interests_value)
        elif isinstance(interests_value, str):
            interests_text = interests_value
        else:
            interests_text = ""
        self.interests_edit.setText(interests_text)
        layout.addLayout(form)

        note_text = (
            "保存画像需要 AgentArts 调用 update_user_profile；切换用户会开启新会话，"
            "并清除当前窗口的聊天记录和旧用户任务快照。用户 ID 是数据分区标识，"
            "不是登录认证；正式多人使用仍需可信登录 / 网关身份校验。"
        )
        if self.local_preview:
            note_text = (
                "本地预览模式：可以体验画像填写和用户切换，但不会写入云端或 SQLite；"
                "画像只在当前程序运行期间保留，关闭程序后清除。正式多用户隔离仍由 "
                "AgentArts / MCP 的可信 user_id 和后端权限校验负责。"
            )
        note = QLabel(note_text)
        note.setWordWrap(True)
        note.setStyleSheet("color: #81749D; font-size: 12px;")
        layout.addWidget(note)

        self.action = "save"
        buttons = QHBoxLayout()
        self.read_button = QPushButton(
            "查看本地画像" if self.local_preview else "读取当前画像"
        )
        self.read_button.setObjectName("SoftButton")
        cancel = QPushButton("取消")
        cancel.setObjectName("SoftButton")
        save = QPushButton(
            "保存并应用（本地预览）" if self.local_preview else "保存并应用"
        )
        self.read_button.setAutoDefault(False)
        self.read_button.setDefault(False)
        cancel.setAutoDefault(False)
        cancel.setDefault(False)
        self.read_button.clicked.connect(self.request_read)
        save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(self.read_button)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def request_read(self):
        self.action = "read"
        self.accept()

    def values(self):
        interests_text = (
            self.interests_edit.text()
            .replace("，", ",")
            .replace("、", ",")
            .replace("；", ",")
            .replace(";", ",")
        )
        profile = {}
        fields = {
            "user_segment": self.segment_edit.currentText().strip(),
            "role": self.role_edit.text().strip(),
            "knowledge_level": self.knowledge_edit.text().strip(),
            "learning_work": self.learning_work_edit.text().strip(),
            "interaction_preferences": self.preferences_edit.text().strip(),
            "goals": self.goals_edit.text().strip(),
        }
        profile.update({key: value for key, value in fields.items() if value})
        interests = [item.strip() for item in interests_text.split(",") if item.strip()]
        if interests:
            profile["interests"] = list(dict.fromkeys(interests))[:20]
        return {"user_id": self.user_id_edit.text().strip(), "profile": profile}


# ==========================================
# 更大的聊天窗口
# ==========================================

class ChatWindow(QDialog):
    def __init__(self, pet_window):
        super().__init__()
        self.pet_window = pet_window
        self._request_in_flight = False
        self._agent_thread = None
        self._agent_command_display_text = None
        self._agent_config_error = ""
        try:
            self.agent_client = AgentClient.from_env()
        except AgentClientError as exc:
            self.agent_client = AgentClient(None)
            self._agent_config_error = str(exc)
        self.task_panel = TaskPanel(self, remote=bool(self.agent_client.configured or self._agent_config_error))
        self.task_panel.chat_requested.connect(self.prepare_task_message)
        self._task_overview_signature = None
        self._quit_after_reply = False
        self._stream_bubble = None
        self._stream_buffer = ""
        self._stream_pending_mood = ""
        # Demo-only profiles live in memory and are never presented as cloud-persisted data.
        self._local_profile_preview = {}
        self.setWindowTitle("LingBan 灵伴")

        # 根据电脑屏幕自动计算窗口尺寸
        screen = QApplication.primaryScreen()

        if screen:
            available = screen.availableGeometry()

            window_width = min(1120, int(available.width() * 0.90))
            window_height = min(760, int(available.height() * 0.88))

            self.setMinimumSize(
                min(820, window_width),
                min(540, window_height)
            )

            self.resize(window_width, window_height)

        else:
            self.resize(1000, 680)
            self.setMinimumSize(760, 520)

        self.setSizeGripEnabled(True)

        self.setStyleSheet("""
            QDialog {
                background: #F7F3FF;
            }

            QLabel {
                font-family: "Microsoft YaHei UI";
                color: #43365E;
            }

            QFrame#Card {
                background: white;
                border: 1px solid #E8E0FA;
                border-radius: 20px;
            }

            QFrame#Sidebar {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #FFFFFF,
                    stop:1 #F3EDFF
                );
                border: 1px solid #E8DFFA;
                border-radius: 22px;
            }

            QLineEdit {
                background: white;
                border: 1px solid #D7CAF5;
                border-radius: 14px;
                padding: 14px;
                font-size: 14px;
                font-family: "Microsoft YaHei UI";
            }

            QPushButton {
                background: #8D71E8;
                color: white;
                border: none;
                border-radius: 14px;
                padding: 12px 18px;
                font-size: 14px;
                font-family: "Microsoft YaHei UI";
            }

            QPushButton:hover {
                background: #785AD8;
            }

            QPushButton#SoftButton {
                background: #F1EBFF;
                color: #5D479A;
                border: 1px solid #DED2FC;
            }

            QPushButton#SoftButton:hover {
                background: #E9DFFF;
            }

            QListWidget {
                background: transparent;
                border: none;
                font-size: 13px;
                outline: none;
            }

            QListWidget::item {
                background: white;
                color: #493C67;
                border: 1px solid #ECE3FF;
                border-radius: 12px;
                margin-bottom: 8px;
                padding: 10px;
            }
            QListWidget::item:hover { background: #FAF8FF; }
            QListWidget::item:selected {
                background: #F0E9FF;
                color: #493C67;
                border: 1px solid #CDBAF3;
            }

            QScrollArea {
                border: none;
                background: transparent;
            }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(14)

        # 顶部
        header = QFrame()
        header.setObjectName("Card")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 18, 24, 18)

        title_box = QVBoxLayout()
        title = QLabel("灵伴 LingBan")
        title.setStyleSheet("font-size: 28px; font-weight: 800; color: #4A3D72;")
        subtitle = QLabel(
            "会记事的小纸团伙伴 · "
            + ("使用 AgentArts 配置" if self.task_panel.remote
               else "当前为界面演示版（未接入真实 AgentArts）")
        )
        subtitle.setStyleSheet("font-size: 14px; color: #7E6FA3;")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        self.status_label = QLabel(self.agent_client.mode_label)
        if self._agent_config_error:
            self.status_label.setText("AgentArts 配置错误")
            self.status_label.setToolTip(self._agent_config_error)
        self.status_label.setStyleSheet("""
            background: #F2EBFF;
            color: #6B56A8;
            border: 1px solid #E1D6FF;
            border-radius: 14px;
            padding: 10px 16px;
            font-size: 13px;
        """)

        self.user_id_label = QLabel(
            f"当前用户：{self.agent_client.user_id or '未设置'}"
        )
        self.user_id_label.setStyleSheet("color: #75679A; font-size: 12px;")
        self.user_id_label.setToolTip("当前 AgentArts / MCP 使用的稳定用户 ID")

        self.user_profile_button = QPushButton("用户画像 / 切换用户")
        self.user_profile_button.setObjectName("SoftButton")
        # Enter in the chat input must only send the message, never activate this header button.
        self.user_profile_button.setAutoDefault(False)
        self.user_profile_button.setDefault(False)
        self.user_profile_button.clicked.connect(self.open_user_profile_dialog)

        header_layout.addLayout(title_box)
        header_layout.addStretch()
        header_layout.addWidget(self.user_id_label)
        header_layout.addWidget(self.user_profile_button)
        header_layout.addWidget(self.status_label)

        root.addWidget(header)

        # 主区
        main_row = QHBoxLayout()
        main_row.setSpacing(16)


        # ==========================================
        # 左侧边栏：独立滚动式布局
        # ==========================================

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(300)

        sidebar.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Expanding
        )

        # 左侧边栏外层布局
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        # 创建独立滚动区域
        self.sidebar_scroll = QScrollArea()
        sidebar_scroll = self.sidebar_scroll
        sidebar_scroll.setWidgetResizable(True)

        sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)

        sidebar_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        sidebar_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )

        sidebar_scroll.setStyleSheet("""
            QScrollArea {
                border: none;
                background: transparent;
            }

            QScrollBar:vertical {
                background: #F1EBFF;
                width: 7px;
                margin: 5px 2px;
                border-radius: 3px;
            }

            QScrollBar::handle:vertical {
                background: #C7B5EF;
                border-radius: 3px;
                min-height: 30px;
            }

            QScrollBar::handle:vertical:hover {
                background: #9B82DC;
            }

            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0px;
            }

            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {
                background: transparent;
            }
        """)

        # 创建滚动区域内部容器
        sidebar_content = QWidget()
        sidebar_content.setObjectName("SidebarContent")

        sidebar_content_layout = QVBoxLayout(sidebar_content)
        sidebar_content_layout.setContentsMargins(14, 14, 14, 14)
        sidebar_content_layout.setSpacing(12)

        # ==========================================
        # 1. 今日灵伴
        # ==========================================

        preview_title = QLabel("今日灵伴")
        preview_title.setStyleSheet(
            "font-size: 18px; font-weight: 700;"
        )

        # 桌宠预览
        self.preview = MascotWidget(mini=True)

        # 缩小预览区域，避免占据过多空间
        self.preview.setMinimumHeight(125)
        self.preview.setMaximumHeight(150)

        self.preview.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed
        )

        self.preview.set_emotion(self.pet_window.emotion)

        # ==========================================
        # 2. 当前心情
        # ==========================================

        self.mood_label = QLabel("当前心情：平静")

        self.mood_label.setStyleSheet("""
            background: #F8F3FF;
            border: 1px solid #E8DEFF;
            border-radius: 12px;
            padding: 10px 12px;
            color: #6B5B96;
            font-size: 14px;
        """)

        # 心情按钮第一行
        mood_buttons_row1 = QHBoxLayout()
        mood_buttons_row1.setSpacing(8)

        self.btn_calm = QPushButton("放松")
        self.btn_normal = QPushButton("平静")

        # 心情按钮第二行
        mood_buttons_row2 = QHBoxLayout()
        mood_buttons_row2.setSpacing(8)

        self.btn_happy = QPushButton("开心")
        self.btn_excited = QPushButton("激动")

        # 统一按钮样式
        for btn in [
            self.btn_calm,
            self.btn_normal,
            self.btn_happy,
            self.btn_excited
        ]:
            btn.setObjectName("SoftButton")
            btn.setMinimumHeight(38)

        mood_buttons_row1.addWidget(self.btn_calm)
        mood_buttons_row1.addWidget(self.btn_normal)

        mood_buttons_row2.addWidget(self.btn_happy)
        mood_buttons_row2.addWidget(self.btn_excited)

        # ==========================================
        # 3. 任务概览
        # ==========================================

        task_card = QFrame()
        task_card.setObjectName("Card")

        task_layout = QVBoxLayout(task_card)
        task_layout.setContentsMargins(12, 12, 12, 12)
        task_layout.setSpacing(8)

        task_title = QLabel("任务概览")
        task_title.setStyleSheet(
            "font-size: 16px; font-weight: 700;"
        )

        # 任务统计信息
        self.task_hint = QLabel("正在读取任务...")

        self.task_hint.setWordWrap(True)

        self.task_hint.setStyleSheet(
            "font-size: 13px; color: #7C6E9C;"
        )

        # 真实任务列表
        self.task_list = QListWidget()

        self.task_list.setMinimumHeight(85)
        self.task_list.setMaximumHeight(135)

        self.task_list.setToolTip(
            "选择一个待完成任务，可以使用快捷操作"
        )

        task_layout.addWidget(task_title)
        task_layout.addWidget(self.task_hint)
        task_layout.addWidget(self.task_list)

        # ==========================================
        # 4. 快捷操作
        # ==========================================

        quick_card = QFrame()
        quick_card.setObjectName("Card")

        quick_layout = QVBoxLayout(quick_card)
        quick_layout.setContentsMargins(12, 12, 12, 12)
        quick_layout.setSpacing(8)

        quick_title = QLabel("快捷操作")

        quick_title.setStyleSheet(
            "font-size: 16px; font-weight: 700;"
        )

        # 创建快捷操作按钮
        self.quick_add = QPushButton("＋ 新建任务")
        self.quick_sync = QPushButton("同步云端任务")
        self.quick_view = QPushButton("查看全部任务")
        self.quick_done = QPushButton("完成选中任务")
        self.quick_sync.setEnabled(self.task_panel.remote)
        self.quick_sync.setToolTip(
            "通过 AgentArts 查询当前用户的完整任务清单"
            if self.task_panel.remote else "连接 AgentArts 后可同步云端任务"
        )

        for btn in [
            self.quick_add,
            self.quick_sync,
            self.quick_view,
            self.quick_done
        ]:
            btn.setObjectName("SoftButton")
            btn.setMinimumHeight(38)

        quick_layout.addWidget(quick_title)
        quick_layout.addWidget(self.quick_add)
        quick_layout.addWidget(self.quick_sync)
        quick_layout.addWidget(self.quick_view)
        quick_layout.addWidget(self.quick_done)

        # ==========================================
        # 5. 将所有组件加入内部滚动容器
        # ==========================================

        sidebar_content_layout.addWidget(preview_title)
        sidebar_content_layout.addWidget(self.preview)

        sidebar_content_layout.addWidget(self.mood_label)

        sidebar_content_layout.addLayout(mood_buttons_row1)
        sidebar_content_layout.addLayout(mood_buttons_row2)

        sidebar_content_layout.addWidget(task_card)
        sidebar_content_layout.addWidget(quick_card)

        # 内容不足时自动填充，内容超出时允许滚动
        sidebar_content_layout.addStretch(1)

        # 将内部容器放入滚动区域
        sidebar_scroll.setWidget(sidebar_content)

        # 将滚动区域放入左侧边栏
        sidebar_layout.addWidget(sidebar_scroll)



        # ==========================================
        # 右侧聊天区域：升级版
        # ==========================================

        right_panel = QFrame()
        right_panel.setObjectName("Card")

        right_panel.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding
        )

        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(20, 18, 20, 18)
        right_layout.setSpacing(12)

        # ==========================================
        # 1. 聊天标题栏
        # ==========================================

        chat_title = QLabel("聊天区")
        chat_title.setStyleSheet("""
            font-size: 21px;
            font-weight: 700;
            color: #493C67;
        """)

        self.open_task_panel_btn = QPushButton("任务管理")
        self.open_task_panel_btn.setObjectName("SoftButton")
        self.open_task_panel_btn.setMinimumHeight(40)

        chat_header_row = QHBoxLayout()
        chat_header_row.addWidget(chat_title)
        chat_header_row.addStretch()
        chat_header_row.addWidget(self.open_task_panel_btn)

        right_layout.addLayout(chat_header_row)

        # 聊天提示
        chat_hint = QLabel(
            "和灵伴聊聊吧，让它帮你记录生活中的每一件小事。"
        )

        chat_hint.setWordWrap(True)

        chat_hint.setStyleSheet("""
            font-size: 13px;
            color: #9588AE;
        """)

        right_layout.addWidget(chat_hint)

        # ==========================================
        # 2. 聊天消息滚动区域
        # ==========================================

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)

        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )

        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.scroll_area.setMinimumHeight(200)

        self.scroll_area.setStyleSheet("""
            QScrollArea {
                background: #F8F6FC;
                border: none;
                border-radius: 16px;
            }

            QScrollArea QWidget#qt_scrollarea_viewport {
                background: #F8F6FC;
                border-radius: 16px;
            }

            QScrollBar:vertical {
                background: #F0EBF8;
                width: 7px;
                margin: 5px 2px;
                border-radius: 3px;
            }

            QScrollBar::handle:vertical {
                background: #C7B5EF;
                border-radius: 3px;
                min-height: 30px;
            }

            QScrollBar::handle:vertical:hover {
                background: #9B82DC;
            }

            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        # 消息容器
        self.message_container = QWidget()
        self.message_container.setObjectName(
            "ChatMessageContainer"
        )

        self.message_container.setStyleSheet(
            "background: transparent;"
        )

        self.message_layout = QVBoxLayout(
            self.message_container
        )

        self.message_layout.setContentsMargins(
            14, 16, 14, 16
        )

        self.message_layout.setSpacing(15)

        # 保证消息从顶部排列
        self.message_layout.addStretch(1)

        self.scroll_area.setWidget(
            self.message_container
        )

        # 消息区域占据剩余空间
        right_layout.addWidget(
            self.scroll_area,
            1
        )

        # ==========================================
        # 3. 底部输入区域
        # ==========================================

        input_card = QFrame()
        input_card.setObjectName("ChatInputCard")

        input_card.setStyleSheet("""
            QFrame#ChatInputCard {
                background: white;
                border: 1px solid #E8E0F7;
                border-radius: 17px;
            }
        """)

        input_layout = QHBoxLayout(input_card)

        input_layout.setContentsMargins(
            12, 10, 12, 10
        )

        input_layout.setSpacing(10)

        # 输入框
        self.input_edit = QLineEdit()

        self.input_edit.setPlaceholderText(
            "输入消息，和灵伴聊聊……"
        )

        self.input_edit.setClearButtonEnabled(True)

        self.input_edit.setMinimumHeight(46)

        self.input_edit.setStyleSheet("""
            QLineEdit {
                background: #FAF8FF;
                border: 1px solid #E5DCF7;
                border-radius: 13px;
                padding: 10px 14px;
                color: #493C67;
                font-size: 14px;
            }

            QLineEdit:focus {
                border: 1px solid #9B82DC;
                background: white;
            }
        """)

        # 发送按钮
        self.send_btn = QPushButton("发送")

        self.send_btn.setMinimumSize(84, 46)

        self.send_btn.setCursor(
            Qt.CursorShape.PointingHandCursor
        )

        self.send_btn.setStyleSheet("""
            QPushButton {
                background: #8D71E8;
                color: white;
                border: none;
                border-radius: 13px;
                padding: 0px 18px;
                font-size: 14px;
                font-weight: 700;
            }

            QPushButton:hover {
                background: #785BD0;
            }

            QPushButton:pressed {
                background: #684CBF;
            }
        """)

        input_layout.addWidget(
            self.input_edit,
            1
        )

        input_layout.addWidget(
            self.send_btn
        )

        # 输入区域固定在聊天窗口底部
        right_layout.addWidget(input_card)


        main_row.addWidget(sidebar)
        main_row.addWidget(right_panel, 1)

        root.addLayout(main_row)

        # 初始消息
        self.add_message(
            "assistant",
            "你好呀，我是灵伴。\n我现在已经升级成更像“小纸团”的形象啦！\n你可以试着和我聊天，也可以切换我的情绪状态看看动画效果。",
        )

        # 信号连接
        self.send_btn.clicked.connect(self.send_message)
        self.input_edit.returnPressed.connect(self.send_message)

        self.btn_calm.clicked.connect(lambda: self.change_emotion("calm"))
        self.btn_normal.clicked.connect(lambda: self.change_emotion("normal"))
        self.btn_happy.clicked.connect(lambda: self.change_emotion("happy"))
        self.btn_excited.clicked.connect(lambda: self.change_emotion("excited"))

        # 任务管理联动
        self.quick_add.clicked.connect(self.quick_create_task)
        self.quick_sync.clicked.connect(self.query_remote_tasks)
        self.quick_view.clicked.connect(self.open_task_panel)
        self.quick_done.clicked.connect(self.complete_selected_task)
        self.task_list.currentItemChanged.connect(self.update_quick_task_action)

        # 任务数据发生变化时，自动刷新聊天窗口
        self.task_panel.tasks_changed.connect(
            self.refresh_task_overview
        )

        if self._agent_config_error:
            self.add_message("assistant", f"AgentArts 配置错误：{self._agent_config_error}")
            self.send_btn.setDisabled(True)
            self.input_edit.setDisabled(True)

        # 初始化任务概览
        self.refresh_task_overview()

        # 打开任务管理面板
        self.open_task_panel_btn.clicked.connect(
            self.open_task_panel
        )

    def open_user_profile_dialog(self):
        if self._request_in_flight:
            QMessageBox.information(
                self, "请求处理中", "请等待当前 AgentArts 请求结束，再切换用户或修改画像。"
            )
            return
        local_preview = not self.agent_client.configured
        current_profile = (
            self._local_profile_preview.get(self.agent_client.user_id, {})
            if local_preview else {}
        )
        dialog = UserProfileDialog(
            self.agent_client.user_id,
            self,
            profile=current_profile,
            local_preview=local_preview,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        if not values["user_id"]:
            QMessageBox.warning(self, "用户 ID 不能为空", "请填写当前用户的稳定 ID。")
            return
        self.apply_user_profile(
            values["user_id"],
            values["profile"],
            read_only=(dialog.action == "read"),
        )

    def apply_user_profile(self, user_id, profile, read_only=False):
        """Switch the active identity safely and persist only in the configured backend."""
        if self._request_in_flight:
            return False
        try:
            changed = self.agent_client.switch_user(user_id)
        except AgentClientError as exc:
            QMessageBox.warning(self, "用户 ID 无效", str(exc))
            return False

        self.user_id_label.setText(f"当前用户：{self.agent_client.user_id}")
        if changed:
            self._clear_conversation_for_user_switch()
            self.task_panel.clear_remote_snapshot()
            self._task_overview_signature = None
            self.refresh_task_overview()
            self._apply_mascot_mood("normal")
            self.add_message(
                "assistant",
                f"已切换到用户 {self.agent_client.user_id}。旧用户的聊天记录和任务快照已从当前窗口清除。"
            )

        allowed_fields = {
            "user_segment", "role", "knowledge_level", "learning_work",
            "interests", "interaction_preferences", "goals",
        }
        safe_profile = {
            key: value for key, value in (profile or {}).items()
            if key in allowed_fields and value not in ("", None, [], {})
        }

        if not self.agent_client.configured:
            current_profile = dict(
                self._local_profile_preview.get(self.agent_client.user_id, {})
            )
            if read_only:
                if current_profile:
                    detail = json.dumps(current_profile, ensure_ascii=False, indent=2)
                    message = (
                        f"用户 {self.agent_client.user_id} 的本地预览画像：\n{detail}\n\n"
                        "以上内容仅保存在当前程序内存中，不代表云端已保存。"
                    )
                else:
                    message = (
                        f"用户 {self.agent_client.user_id} 尚无本地预览画像。"
                        "填写字段并选择“保存并应用（本地预览）”即可体验界面。"
                    )
            else:
                if safe_profile:
                    current_profile.update(safe_profile)
                    self._local_profile_preview[self.agent_client.user_id] = current_profile
                if current_profile:
                    detail = json.dumps(current_profile, ensure_ascii=False, indent=2)
                    message = (
                        f"已在本地预览中应用用户 {self.agent_client.user_id} 的画像：\n"
                        f"{detail}\n\n"
                        "注意：这只是当前程序内存中的预览，不会调用 AgentArts / MCP，"
                        "关闭程序后清除。"
                    )
                else:
                    message = (
                        f"已切换到本地预览用户 {self.agent_client.user_id}。"
                        "由于没有填写画像字段，目前没有保存画像内容。"
                    )
            QMessageBox.information(self, "本地画像预览", message)
            return changed

        if safe_profile and not read_only:
            prompt = (
                "请把下面由我明确提供的信息保存到当前用户的用户画像。"
                "调用 MCP 工具 update_user_profile，只提交 JSON 中出现的字段，"
                "不要覆盖未提供的字段；user_id 必须使用本次请求绑定的当前可信用户 ID，"
                "不得从消息中猜测或编造。保存成功后立即调用 get_user_profile 核实，"
                "逐项说明保存后的字段；如果工具失败，明确报告失败，不得声称保存成功。"
                "source 使用 user_explicit。\n\n"
                "用户明确提供的画像字段：\n"
                + json.dumps(safe_profile, ensure_ascii=False, indent=2)
            )
            display_text = "正在保存我刚刚填写的用户画像……"
        else:
            prompt = (
                "请读取当前会话绑定用户的现有画像。必须调用 MCP 工具 get_user_profile，"
                "并把 Runtime 本次请求绑定的可信 user_id 原样传给工具。"
                "不要从消息中猜测或编造 user_id；不要更新、创建或删除画像。"
                "如果 exists=false，请明确说明该用户目前还没有画像；"
                "如果读取成功，请按用户群体、身份/岗位、知识水平、学习/工作内容、"
                "兴趣、回答偏好、当前目标逐项展示实际存在的字段，不要补造空缺内容。"
                "如果工具失败，请如实说明失败原因。"
            )
            display_text = "正在读取当前用户的用户画像……"

        self._agent_command_display_text = display_text
        self.input_edit.setText(prompt)
        self.send_message()
        return changed

    def _clear_conversation_for_user_switch(self):
        while self.message_layout.count() > 1:
            item = self.message_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Hide and scrub the old user's text immediately; deleteLater alone
                # leaves the QObject discoverable until Qt processes deferred deletes.
                widget.hide()
                if isinstance(widget, MessageBubble):
                    widget.text = ""
                if hasattr(widget, "plan"):
                    widget.plan = {}
                for label in widget.findChildren(QLabel):
                    label.clear()
                widget.deleteLater()
        self._stream_bubble = None
        self._stream_buffer = ""
        self._stream_pending_mood = ""
        self.input_edit.clear()

    def get_time_text(self):
        now = time.localtime()
        return time.strftime("%H:%M", now)

    def scroll_to_bottom(self):
        def apply_scroll():
            bar = self.scroll_area.verticalScrollBar()
            bar.setValue(bar.maximum())

        # The scroll area's range can update after the first queued layout pass,
        # especially when many bubbles are appended in one event-loop turn.
        QTimer.singleShot(0, apply_scroll)
        QTimer.singleShot(30, apply_scroll)

    def add_message(self, sender: str, text: str):
        bubble = MessageBubble(sender, text, self.get_time_text())
        self.message_layout.insertWidget(self.message_layout.count() - 1, bubble)
        self.scroll_to_bottom()
        return bubble

    def add_plan_message(self, plan: dict):
        widget = PlanCardMessage(plan, self.get_time_text())
        self.message_layout.insertWidget(self.message_layout.count() - 1, widget)
        self.scroll_to_bottom()
        return widget

    def change_emotion(self, emotion: str):
        mapping = {
            "calm": "放松",
            "normal": "平静",
            "happy": "开心",
            "excited": "激动",
        }
        self.mood_label.setText(f"当前心情：{mapping.get(emotion, '平静')}")

        self.pet_window.set_emotion(emotion)
        self.preview.set_emotion(emotion)

        if emotion == "happy":
            self.pet_window.play_happy()
            self.preview.play_happy()
        elif emotion == "excited":
            self.pet_window.play_excited()
            self.preview.play_excited()


    def refresh_task_overview(self):
        """稳定刷新任务概览；相同快照不重建列表，并保留选中项和侧栏滚动位置。"""
        tasks = self.task_panel.get_tasks()
        if self.task_panel.remote and not self.task_panel.has_snapshot:
            self.task_hint.setText("AgentArts · 等待当前用户的完整任务清单")
            self._task_overview_signature = None
            self.task_list.clear()
            self.quick_done.setEnabled(False)
            self.quick_done.setText("完成选中任务")
            return
        source = "AgentArts 最近清单" if self.task_panel.remote else "本地演示"
        pending_count = sum(1 for task in tasks if task["status"] == "pending")
        completed_count = sum(1 for task in tasks if task["status"] == "completed")
        self.task_hint.setText(
            f"{source} · 共 {len(tasks)} 项 · 待完成 {pending_count} 项 · 已完成 {completed_count} 项"
        )
        priority_order = {"P0": 0, "P1": 1, "P2": 2}
        tasks.sort(key=lambda task: (
            task["status"] != "pending",
            priority_order.get(task["priority"], 3),
            task.get("deadline") or "9999",
            task["task_id"],
        ))
        signature = tuple((
            task["task_id"], task["title"], task["status"], task["priority"],
            task.get("deadline"), task.get("description", ""), task.get("estimated_minutes")
        ) for task in tasks)
        if signature == self._task_overview_signature:
            self.update_quick_task_action(self.task_list.currentItem(), None)
            return
        current = self.task_list.currentItem()
        selected_id = current.data(Qt.ItemDataRole.UserRole) if current else None
        scroll_value = self.sidebar_scroll.verticalScrollBar().value()
        self.task_list.setUpdatesEnabled(False)
        blocker = QSignalBlocker(self.task_list)
        self.task_list.clear()
        if not tasks:
            item = QListWidgetItem("暂时没有任务，点击新建任务添加")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.task_list.addItem(item)
        else:
            for task in tasks[:5]:
                status_text = "已完成" if task["status"] == "completed" else "待完成"
                item = QListWidgetItem(f"{task['title']} · {task['priority']} · {status_text}")
                item.setData(Qt.ItemDataRole.UserRole, task["task_id"])
                item.setToolTip(
                    f"任务：{task['title']}\n描述：{task.get('description') or '无'}\n"
                    f"优先级：{task['priority']}\n截止时间：{self.task_panel.format_deadline(task.get('deadline'))}\n"
                    f"状态：{status_text}"
                )
                self.task_list.addItem(item)
            if len(tasks) > 5:
                more = QListWidgetItem(f"还有 {len(tasks)-5} 项任务，请打开任务管理查看")
                more.setFlags(Qt.ItemFlag.NoItemFlags)
                self.task_list.addItem(more)
        if selected_id:
            for index in range(self.task_list.count()):
                item = self.task_list.item(index)
                if item.data(Qt.ItemDataRole.UserRole) == selected_id:
                    self.task_list.setCurrentItem(item)
                    break
        self._task_overview_signature = signature
        del blocker
        self.task_list.setUpdatesEnabled(True)
        self.task_list.viewport().update()
        QTimer.singleShot(0, lambda value=scroll_value:
            self.sidebar_scroll.verticalScrollBar().setValue(
                min(value, self.sidebar_scroll.verticalScrollBar().maximum())
            )
        )
        self.update_quick_task_action(self.task_list.currentItem(), None)

    def update_quick_task_action(self, current=None, previous=None):
        item = current if current is not None else self.task_list.currentItem()
        task_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        task = next((row for row in self.task_panel.get_tasks() if row["task_id"] == task_id), None)
        self.quick_done.setText(
            "恢复选中任务" if task and task["status"] == "completed" else "完成选中任务"
        )

    def quick_create_task(self):
        """打开任务管理面板并创建任务"""

        self.open_task_panel()

        QTimer.singleShot(
            0,
            self.task_panel.add_task
        )

    def complete_selected_task(self):
        """完成左侧列表中选中的待办任务"""

        item = self.task_list.currentItem()

        if item is None:
            QMessageBox.information(
                self,
                "提示",
                "请先在左侧任务概览中选择一个任务。"
            )
            return

        task_id = item.data(
            Qt.ItemDataRole.UserRole
        )

        if not task_id:
            return

        # 根据 task_id 找到真正的任务
        task = next(
            (
                t for t in self.task_panel.get_tasks()
                if t["task_id"] == task_id
            ),
            None
        )

        if not task:
            self.refresh_task_overview()
            return

        if task["status"] == "completed" and not self.task_panel.remote:
            QMessageBox.information(self, "提示", "这个任务已经完成啦！")
            return
        if self.task_panel.remote:
            self.task_panel.toggle_task(task_id)
            return
        if not self.task_panel.toggle_task(task_id):
            return

        self.pet_window.play_happy()
        self.preview.play_happy()

        self.add_message(
            "assistant",
            f"本地演示任务「{task['title']}」已完成。"
        )

    def open_task_panel(self):

        self.task_panel.show()
        self.task_panel.raise_()
        self.task_panel.activateWindow()

    def prepare_task_message(self, draft):
        if self._agent_config_error or self._request_in_flight:
            return
        if self.input_edit.text().strip():
            QMessageBox.information(self, "已有草稿", "请先发送或清空当前输入，再选择任务操作。")
            return
        self.task_panel.hide()
        self.pet_window.open_chat()
        self.input_edit.setText(draft)
        self.input_edit.setFocus()

    def query_remote_tasks(self):
        """Fetch a complete task snapshot from AgentArts on explicit user action."""
        if not self.task_panel.remote:
            self.open_task_panel()
            return False
        if self._agent_config_error:
            QMessageBox.warning(self, "AgentArts 配置错误", self._agent_config_error)
            return False
        if self._request_in_flight:
            QMessageBox.information(self, "请求处理中", "请等待当前 AgentArts 请求结束。")
            return False
        if self.input_edit.text().strip():
            QMessageBox.information(self, "已有草稿", "请先发送或清空当前输入，再同步云端任务。")
            return False
        self._agent_command_display_text = "同步云端任务"
        self.input_edit.setText(
            "请查询当前用户的全部任务。必须调用 MCP 工具 get_tasks，参数 status='all'。"
            "请返回完整 task_result JSON；task_snapshot 必须包含 status='all'、准确 count 和完整 tasks 列表。"
        )
        self.send_message()
        return True

    def build_mock_reply(self, user_text: str):
        lower_text = user_text.lower()

        if "任务" in user_text or "记" in user_text or "待办" in user_text:
            return "我明白啦！当前还是演示版，所以我先模拟帮你记录任务。后续接入 AgentArts 后，我就能真正调用任务工具。", "happy"

        if "完成" in user_text:
            return "收到！我先模拟把这个任务标记完成。等后续接入真实后端后，就会真正更新数据库里的任务状态。", "happy"

        if "紧急" in user_text or "着急" in user_text:
            return "我感受到你现在有点着急！我们先把最紧急的一步拆开。", "excited"

        if "累" in user_text or "困" in user_text or "休息" in user_text:
            return "辛苦啦，先给自己一点休息时间吧。我可以陪你慢慢来。", "calm"

        return "我收到啦！目前我是界面演示版，已经可以展示聊天、情绪切换和动画效果。下一步我们再把我接入真实的 AgentArts 智能体。", "normal"

    def send_message(self):
        if self._request_in_flight or self._agent_config_error:
            return

        text = self.input_edit.text().strip()
        if not text:
            return

        display_text = self._agent_command_display_text
        self._agent_command_display_text = None
        self.add_message("user", display_text or text)
        self.input_edit.clear()

        self.pet_window.start_talking(1500)
        self.preview.start_talking(1500)
        self._request_in_flight = True
        self.input_edit.setEnabled(False)
        self.send_btn.setEnabled(False)
        self.send_btn.setText("处理中…")
        self.status_label.setText("正在等待灵伴回复…")

        if not self.agent_client.configured:
            # 明确的本地演示路径：不会伪装成 AgentArts 回复。
            QTimer.singleShot(420, lambda: self._finish_mock_reply(text))
            return

        self._agent_thread = AgentReplyThread(self.agent_client, text, self)
        self._agent_thread.partial.connect(self._handle_agent_delta)
        self._agent_thread.progress.connect(self._handle_agent_progress)
        self._agent_thread.succeeded.connect(self._handle_agent_reply)
        self._agent_thread.failed.connect(self._handle_agent_error)
        self._agent_thread.finished.connect(self._worker_finished)
        self._agent_thread.start()

    def _finish_mock_reply(self, text):
        if not self._request_in_flight:
            return
        reply, emotion = self.build_mock_reply(text)
        self._show_reply(f"【本地演示】{reply}", emotion)
        self._request_finished()

    def _handle_agent_delta(self, fragment):
        combined = self._stream_pending_mood + fragment
        visible, self._stream_pending_mood = split_stream_mood_fragment(combined)
        if not visible:
            return
        if self._stream_bubble is None:
            self._stream_buffer += visible
            candidate = self._stream_buffer.lstrip()
            if not candidate:
                return
            # Structured plan/task JSON is buffered until the final result is parsed,
            # so raw JSON and mood markers never flash in the chat transcript.
            if candidate.startswith("{") or candidate.startswith(chr(96) * 3):
                return
            self._stream_bubble = self.add_message("assistant", self._stream_buffer)
            self._stream_buffer = ""
        else:
            self._stream_bubble.text += visible
            self._stream_bubble.text_label.setText(self._stream_bubble.text)
            self.scroll_to_bottom()

    def _handle_agent_progress(self, event, content):
        if event == "plugin_start":
            self.status_label.setText(content.strip()[:120] or "正在执行工具…")
        elif event == "plugin_end":
            self.status_label.setText("工具执行完成，正在整理回复…")

    def _handle_agent_reply(self, reply):
        if reply.plan is not None:
            if self._stream_bubble is not None:
                self.message_layout.removeWidget(self._stream_bubble)
                self._stream_bubble.deleteLater()
                self._stream_bubble = None
            self._stream_buffer = ""
            self.add_plan_message(reply.plan)
            self._apply_mascot_mood(reply.mood)
        else:
            self._show_reply(reply.text, reply.mood)
        if reply.tasks is not None:
            self.task_panel.apply_remote_tasks(reply.tasks)
        if reply.snapshot_warning:
            self.add_message("assistant", reply.snapshot_warning)
        self.status_label.setText(self.agent_client.mode_label)

    def _handle_agent_error(self, message):
        self.add_message("assistant", f"请求失败：{message}")
        self.status_label.setText("AgentArts 请求失败")

    def _apply_mascot_mood(self, emotion):
        if emotion not in ("calm", "normal", "happy", "excited"):
            emotion = "normal"
        self.pet_window.set_emotion(emotion)
        self.preview.set_emotion(emotion)
        if emotion == "happy":
            self.pet_window.play_happy()
            self.preview.play_happy()
        elif emotion == "excited":
            self.pet_window.play_excited()
            self.preview.play_excited()
        mood_name = {
            "calm": "放松",
            "normal": "平静",
            "happy": "开心",
            "excited": "激动",
        }
        self.mood_label.setText(f"当前心情：{mood_name[emotion]}")

    def _show_reply(self, reply, emotion):
        if self._stream_bubble is None:
            self.add_message("assistant", reply)
        else:
            self._stream_bubble.text = reply
            self._stream_bubble.text_label.setText(reply)
            self.scroll_to_bottom()
        self._apply_mascot_mood(emotion)

    def _request_finished(self):
        self._request_in_flight = False
        self._stream_bubble = None
        self._stream_buffer = ""
        self._stream_pending_mood = ""
        self.input_edit.setEnabled(True)
        self.send_btn.setEnabled(True)
        self.send_btn.setText("发送")
        self.input_edit.setFocus()
        if self.status_label.text() == "正在等待灵伴回复…":
            self.status_label.setText(self.agent_client.mode_label)

    def _worker_finished(self):
        thread = self._agent_thread
        self._agent_thread = None
        thread.deleteLater()
        self._request_finished()
        if self._quit_after_reply:
            QApplication.quit()

    def quit_when_ready(self):
        if self._agent_thread is None:
            QApplication.quit()
            return
        self._quit_after_reply = True
        self.status_label.setText("正在退出，等待当前请求结束…")
        self.pet_window.open_chat()

    def wait_for_worker(self):
        # Also protect shutdown initiated externally (e.g. QApplication.quit).
        if self._agent_thread is not None:
            self._agent_thread.wait()


# ==========================================
# 桌宠悬浮窗口
# ==========================================

class PetWindow(MascotWidget):
    def __init__(self):
        super().__init__(mini=False)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.setFixedSize(190, 180)
        self.drag_position = None

        self.chat_window = ChatWindow(self)

        self.setToolTip("灵伴：双击打开聊天，右键打开菜单")
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 顶部标题
        painter.setPen(QColor("#7867A3"))
        painter.setFont(QFont("Microsoft YaHei UI", 10))
        painter.drawText(
            QRectF(0, 0, self.width(), 24),
            Qt.AlignmentFlag.AlignCenter,
            "LingBan · 小纸团灵伴"
        )

        # 绘制纸团：与聊天窗口预览共用方形绘制区域，避免横向拉伸。
        bounds = QRectF(24, 25, max(0, self.width() - 48), 122)
        rect = self.fit_mascot_rect(bounds, scale=0.94)
        self.draw_mascot(painter, rect)

        # 底部提示
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F4EEFF"))
        painter.drawRoundedRect(QRectF(22, 151, 146, 20), 10, 10)

        painter.setPen(QColor("#665691"))
        painter.setFont(QFont("Microsoft YaHei UI", 7))
        painter.drawText(
            QRectF(22, 151, 146, 20),
            Qt.AlignmentFlag.AlignCenter,
            "双击聊天 · 右键菜单"
        )

        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()

        elif event.button() == Qt.MouseButton.RightButton:
            self.show_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event):
        if self.drag_position is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_position)
            event.accept()

    def mouseReleaseEvent(self, event):
        self.drag_position = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.open_chat()

    def open_chat(self):
        self.chat_window.show()
        self.chat_window.raise_()
        self.chat_window.activateWindow()

    def show_menu(self, position):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background: white;
                border: 1px solid #DDD3F4;
                border-radius: 12px;
                padding: 8px;
            }
            QMenu::item {
                padding: 8px 24px;
                color: #4A3C70;
            }
            QMenu::item:selected {
                background: #F2EBFF;
                border-radius: 8px;
            }
        """)

        open_action = menu.addAction("打开聊天窗口")
        menu.addSeparator()

        calm_action = menu.addAction("切换为：放松")
        normal_action = menu.addAction("切换为：平静")
        happy_action = menu.addAction("切换为：开心")
        excited_action = menu.addAction("切换为：激动")

        menu.addSeparator()
        talk_action = menu.addAction("演示：说话动画")
        menu.addSeparator()
        exit_action = menu.addAction("退出灵伴")

        selected = menu.exec(position)

        if selected == open_action:
            self.open_chat()

        elif selected == calm_action:
            self.set_emotion("calm")
            self.chat_window.preview.set_emotion("calm")
            self.chat_window.mood_label.setText("当前心情：放松")

        elif selected == normal_action:
            self.set_emotion("normal")
            self.chat_window.preview.set_emotion("normal")
            self.chat_window.mood_label.setText("当前心情：平静")

        elif selected == happy_action:
            self.set_emotion("happy")
            self.play_happy()
            self.chat_window.preview.set_emotion("happy")
            self.chat_window.preview.play_happy()
            self.chat_window.mood_label.setText("当前心情：开心")

        elif selected == excited_action:
            self.set_emotion("excited")
            self.play_excited()
            self.chat_window.preview.set_emotion("excited")
            self.chat_window.preview.play_excited()
            self.chat_window.mood_label.setText("当前心情：激动")

        elif selected == talk_action:
            self.start_talking(1600)
            self.chat_window.preview.start_talking(1600)

        elif selected == exit_action:
            self.chat_window.quit_when_ready()


# ==========================================
# 程序入口
# ==========================================

def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = QApplication(sys.argv)
    app.setApplicationName("LingBan 灵伴")
    app.setQuitOnLastWindowClosed(False)

    pet = PetWindow()
    app.aboutToQuit.connect(pet.chat_window.wait_for_worker)

    screen = app.primaryScreen()
    if screen:
        geometry = screen.availableGeometry()
        x = geometry.x() + geometry.width() - pet.width() - 38
        y = geometry.y() + geometry.height() - pet.height() - 52
        pet.move(x, y)

    pet.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
