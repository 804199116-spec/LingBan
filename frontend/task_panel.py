
import os
import json
import uuid
import logging
from contextlib import contextmanager

from pathlib import Path
from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QDateTime, Signal, QLockFile, QSaveFile, QIODevice
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QPushButton, QLineEdit, QTextEdit,
    QComboBox, QCheckBox, QSpinBox, QDateTimeEdit,
    QDialogButtonBox, QMessageBox, QFrame,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView
)


# ==========================================
# 1. 本地演示任务数据仓库
# ==========================================

logger = logging.getLogger(__name__)


class TaskRepository:

    def __init__(self):

        local_app_data = Path(
            os.environ.get("LOCALAPPDATA", str(Path.home()))
        )

        self.data_dir = local_app_data / "LingBan"
        self.file_path = self.data_dir / "tasks_demo.json"
        self.tasks = []
        self.load_error = None
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            with self._locked():
                if self.file_path.exists():
                    self.tasks = self._read()
                else:
                    self.tasks = self.create_demo_tasks()
                    self._write(self.tasks)
        except (OSError, ValueError) as exc:
            self.load_error = f"本地演示任务读取失败，请检查 {self.file_path}"
            logger.warning("Demo task storage unavailable (%s)", type(exc).__name__)

    @contextmanager
    def _locked(self):
        lock = QLockFile(str(self.file_path) + ".lock")
        if not lock.tryLock(300):
            raise OSError("演示任务文件正被占用或无法访问，请重试")
        try:
            yield
        finally:
            lock.unlock()

    def _read(self):
        with self.file_path.open(encoding="utf-8") as stream:
            tasks = json.load(stream)
        if not isinstance(tasks, list) or any(
            not isinstance(row, dict)
            or not all(isinstance(row.get(key), str)
                       for key in ("title", "priority", "task_id", "status"))
            or not isinstance(row.get("description", ""), str)
            or not isinstance(row.get("estimated_minutes"), (int, type(None)))
            or not isinstance(row.get("deadline"), (str, type(None)))
            for row in tasks
        ):
            raise ValueError("演示任务文件格式错误")
        return tasks

    def _write(self, tasks):
        data = json.dumps(tasks, ensure_ascii=False, indent=4).encode("utf-8")
        target = QSaveFile(str(self.file_path))
        if not target.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(target.errorString())
        if target.write(data) != len(data) or not target.commit():
            raise OSError(target.errorString())

    @contextmanager
    def _transaction(self):
        with self._locked():
            tasks = self._read()
            yield tasks
            self._write(tasks)
            self.tasks = tasks
            self.load_error = None

    def create_demo_tasks(self):

        now = datetime.now().astimezone()

        return [
            {
                "task_id": uuid.uuid4().hex,
                "title": "完成创新赛项目报告",
                "description": "完善灵伴项目的前端设计",
                "priority": "P0",
                "deadline": (
                    now + timedelta(days=1)
                ).isoformat(timespec="minutes"),
                "estimated_minutes": 120,
                "status": "pending",
                "created_at": now.isoformat(),
                "completed_at": None
            },
            {
                "task_id": uuid.uuid4().hex,
                "title": "优化灵伴桌宠形象",
                "description": "完善小纸团的表情动画",
                "priority": "P1",
                "deadline": (
                    now + timedelta(days=3)
                ).isoformat(timespec="minutes"),
                "estimated_minutes": 60,
                "status": "pending",
                "created_at": now.isoformat(),
                "completed_at": None
            }
        ]

    def get_all(self):
        return [dict(task) for task in self.tasks]

    def add_task(self, data):
        task = {
            **data,
            "task_id": uuid.uuid4().hex,
            "status": "pending",
            "created_at": datetime.now().astimezone().isoformat(),
            "completed_at": None,
        }
        with self._transaction() as tasks:
            tasks.append(task)
        return dict(task)

    def update_task(self, task_id, data):
        with self._transaction() as tasks:
            for task in tasks:
                if task["task_id"] == task_id:
                    task.update(data)
                    return True
        return False

    def toggle_task(self, task_id):
        with self._transaction() as tasks:
            for task in tasks:
                if task["task_id"] == task_id:
                    completed = task["status"] == "pending"
                    task["status"] = "completed" if completed else "pending"
                    task["completed_at"] = datetime.now().astimezone().isoformat() if completed else None
                    return True
        return False

    def delete_task(self, task_id):
        with self._transaction() as tasks:
            for index, task in enumerate(tasks):
                if task["task_id"] == task_id:
                    del tasks[index]
                    return True
        return False


# ==========================================
# 2. 新建 / 编辑任务对话框
# ==========================================

class TaskEditDialog(QDialog):

    def __init__(self, parent=None, task=None):

        super().__init__(parent)

        self.task = task

        self.setWindowTitle(
            "编辑任务" if task else "创建新任务"
        )

        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        title = QLabel(
            "编辑任务" if task else "创建一个新任务"
        )

        title.setStyleSheet(
            "font-size:22px;font-weight:bold;color:#514273;"
        )

        layout.addWidget(title)

        form = QFormLayout()
        form.setSpacing(12)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("请输入任务名称")

        self.description_edit = QTextEdit()
        self.description_edit.setPlaceholderText("填写任务描述（选填）")
        self.description_edit.setFixedHeight(85)

        self.priority_combo = QComboBox()

        self.priority_combo.addItem("P0 · 紧急", "P0")
        self.priority_combo.addItem("P1 · 普通", "P1")
        self.priority_combo.addItem("P2 · 较低", "P2")

        self.deadline_check = QCheckBox("设置截止时间")

        self.deadline_edit = QDateTimeEdit()
        self.deadline_edit.setCalendarPopup(True)
        self.deadline_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.deadline_edit.setDateTime(
            QDateTime.currentDateTime().addDays(1)
        )

        self.deadline_edit.setEnabled(False)

        self.deadline_check.toggled.connect(
            self.deadline_edit.setEnabled
        )

        self.estimate_check = QCheckBox("设置预计耗时")

        self.estimate_spin = QSpinBox()
        self.estimate_spin.setRange(1, 10080)
        self.estimate_spin.setValue(30)
        self.estimate_spin.setSuffix(" 分钟")
        self.estimate_spin.setEnabled(False)

        self.estimate_check.toggled.connect(
            self.estimate_spin.setEnabled
        )

        form.addRow("任务名称 *", self.title_edit)
        form.addRow("任务描述", self.description_edit)
        form.addRow("优先级", self.priority_combo)
        form.addRow("截止时间", self.deadline_check)
        form.addRow("", self.deadline_edit)
        form.addRow("预计耗时", self.estimate_check)
        form.addRow("", self.estimate_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

        if task:
            self.load_task(task)

        self.setStyleSheet("""
            QDialog {
                background: #F8F5FF;
            }

            QLabel {
                color: #514273;
            }

            QLineEdit, QTextEdit, QComboBox,
            QDateTimeEdit, QSpinBox {
                background: white;
                border: 1px solid #DCD0F5;
                border-radius: 9px;
                padding: 8px;
                color: #403451;
            }

            QPushButton {
                background: #8D71E8;
                color: white;
                border-radius: 9px;
                padding: 9px 18px;
            }
        """)

    def load_task(self, task):

        self.title_edit.setText(task["title"])

        self.description_edit.setPlainText(
            task.get("description", "")
        )

        index = self.priority_combo.findData(
            task.get("priority", "P1")
        )

        if index >= 0:
            self.priority_combo.setCurrentIndex(index)

        deadline = task.get("deadline")

        if deadline:

            self.deadline_check.setChecked(True)

            qdt = QDateTime.fromString(
                deadline,
                Qt.DateFormat.ISODate
            )

            if qdt.isValid():
                self.deadline_edit.setDateTime(qdt)

        estimated = task.get("estimated_minutes")

        if estimated:

            self.estimate_check.setChecked(True)
            self.estimate_spin.setValue(estimated)

    def accept(self):

        if not self.title_edit.text().strip():

            QMessageBox.warning(
                self,
                "提示",
                "任务名称不能为空！"
            )

            self.title_edit.setFocus()
            return

        super().accept()

    def get_data(self):

        deadline = None

        if self.deadline_check.isChecked():

            local_text = self.deadline_edit.dateTime().toString(
                "yyyy-MM-ddTHH:mm:ss"
            )

            deadline = datetime.fromisoformat(
                local_text
            ).astimezone().isoformat(timespec="minutes")

        estimated = None

        if self.estimate_check.isChecked():
            estimated = self.estimate_spin.value()

        return {
            "title": self.title_edit.text().strip(),
            "description": self.description_edit.toPlainText().strip(),
            "priority": self.priority_combo.currentData(),
            "deadline": deadline,
            "estimated_minutes": estimated
        }


# ==========================================
# 3. 任务管理面板
# ==========================================

class TaskPanel(QDialog):
    tasks_changed = Signal()
    chat_requested = Signal(str)

    def __init__(self, parent=None, *, remote=False):
        super().__init__(parent)

        self.remote = remote
        self.repo = None if remote else TaskRepository()
        self._remote_tasks = None

        self.setWindowTitle("灵伴 · 任务管理中心")
        self.resize(1000, 680)
        self.setMinimumSize(800, 550)

        self.setStyleSheet("""
            QDialog {
                background: #F7F3FF;
            }

            QLabel {
                color: #493C67;
            }

            QFrame#Card {
                background: white;
                border: 1px solid #E8E0F7;
                border-radius: 16px;
            }

            QFrame#StatCard {
                background: white;
                border: 1px solid #E8E0F7;
                border-radius: 15px;
            }

            QPushButton {
                background: #8D71E8;
                color: white;
                border: none;
                border-radius: 9px;
                padding: 9px 14px;
            }

            QPushButton#SoftButton {
                background: #F0EAFF;
                color: #624C9D;
                border: 1px solid #DFD3FA;
            }

            QPushButton#DangerButton {
                background: #FFF0F1;
                color: #D65D70;
            }

            QComboBox {
                background: white;
                border: 1px solid #DED3F5;
                border-radius: 8px;
                padding: 8px;
            }

            QTableWidget {
                background: white;
                border: none;
                gridline-color: #F0EAF8;
                selection-background-color: #F2EDFF;
                selection-color: #493C67;
            }

            QHeaderView::section {
                background: #F4F0FC;
                color: #65568A;
                padding: 12px;
                border: none;
                font-weight: bold;
            }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 22, 22, 22)
        root.setSpacing(16)

        # 顶部标题

        header = QHBoxLayout()

        title_box = QVBoxLayout()

        title = QLabel("我的任务")
        title.setStyleSheet(
            "font-size:27px;font-weight:bold;color:#514273;"
        )

        subtitle = QLabel(
            "把每一件小事整理好，一步一步完成目标。"
        )

        subtitle.setStyleSheet(
            "font-size:13px;color:#9588B0;"
        )

        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        self.add_button = QPushButton("+ 新建任务")
        self.add_button.setFixedHeight(42)
        header.addLayout(title_box)
        header.addStretch()
        if self.remote:
            subtitle.setText("在聊天中管理任务。这里展示 AgentArts 返回的完整任务清单。")
            query_button = QPushButton("查询任务")
            query_button.clicked.connect(
                lambda: self.chat_requested.emit("请列出我的全部任务，包括已完成和待完成任务。")
            )
            header.addWidget(query_button)

        header.addWidget(self.add_button)

        root.addLayout(header)

        # 统计卡片

        stats = QHBoxLayout()
        stats.setSpacing(12)

        card1, self.total_value = self.create_stat_card("全部任务")
        card2, self.pending_value = self.create_stat_card("待完成")
        card3, self.completed_value = self.create_stat_card("已完成")

        stats.addWidget(card1)
        stats.addWidget(card2)
        stats.addWidget(card3)

        root.addLayout(stats)

        # 筛选工具栏

        toolbar = QHBoxLayout()

        filter_label = QLabel("任务筛选：")

        self.filter_combo = QComboBox()

        self.filter_combo.addItem("全部任务", "all")
        self.filter_combo.addItem("待完成", "pending")
        self.filter_combo.addItem("已完成", "completed")

        toolbar.addWidget(filter_label)
        toolbar.addWidget(self.filter_combo)
        toolbar.addStretch()

        root.addLayout(toolbar)

        # 任务表格

        self.table = QTableWidget()

        self.table.setColumnCount(6)

        self.table.setHorizontalHeaderLabels([
            "状态",
            "任务名称",
            "优先级",
            "截止时间",
            "预计耗时",
            "操作"
        ])

        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.table.verticalHeader().setVisible(False)

        self.table.setAlternatingRowColors(True)

        self.table.setShowGrid(False)

        self.table.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel
        )

        header = self.table.horizontalHeader()

        header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )

        header.setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )

        for column in (2, 3, 4, 5):

            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents
            )

        root.addWidget(self.table, 1)

        self.empty_label = QLabel(
            "这里还没有任务，点击右上角创建第一个任务吧！"
        )

        self.empty_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.empty_label.setStyleSheet(
            "color:#9B8DB9;font-size:15px;padding:25px;"
        )

        root.addWidget(self.empty_label)

        # 底部说明

        self.footer = QLabel(
            "AgentArts 任务 · 等待完整任务清单"
            if self.remote else self.repo.load_error or "本地演示任务 · 仅保存在本机"
        )

        self.footer.setStyleSheet(
            "color:#A89CBD;font-size:11px;"
        )

        root.addWidget(self.footer)

        # 信号连接

        self.add_button.clicked.connect(self.add_task)

        self.filter_combo.currentIndexChanged.connect(
            self.refresh
        )

        self.refresh()

    @property
    def has_snapshot(self):
        return self._remote_tasks is not None

    def get_tasks(self):
        if self.remote:
            return [dict(task) for task in self._remote_tasks or []]
        return self.repo.get_all()

    def apply_remote_tasks(self, tasks):
        if self.remote and tasks is not None:
            self._remote_tasks = [dict(task) for task in tasks]
            stamp = datetime.now().strftime("%H:%M:%S")
            self.footer.setText(f"AgentArts 任务 · 最近完整清单 {stamp}")
            self.refresh()
            self.tasks_changed.emit()

    def clear_remote_snapshot(self):
        """Forget the previous user's remote snapshot before switching identity."""
        if not self.remote:
            return
        self._remote_tasks = None
        self.footer.setText("AgentArts 任务 · 等待当前用户的完整清单")
        self.refresh()
        self.tasks_changed.emit()

    def create_stat_card(self, name):

        card = QFrame()
        card.setObjectName("StatCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)

        name_label = QLabel(name)

        name_label.setStyleSheet(
            "font-size:13px;color:#9184AB;"
        )

        value_label = QLabel("0")

        value_label.setStyleSheet(
            "font-size:28px;font-weight:bold;color:#775DC2;"
        )

        layout.addWidget(name_label)
        layout.addWidget(value_label)

        return card, value_label

    def format_deadline(self, deadline):

        if not deadline:
            return "未设置"

        try:

            dt = datetime.fromisoformat(deadline)

            return dt.strftime("%m-%d %H:%M")

        except ValueError:

            return deadline

    def refresh(self, *_):

        all_tasks = self.get_tasks()

        pending = [
            task for task in all_tasks
            if task["status"] == "pending"
        ]

        completed = [
            task for task in all_tasks
            if task["status"] == "completed"
        ]

        self.total_value.setText(str(len(all_tasks)))
        self.pending_value.setText(str(len(pending)))
        self.completed_value.setText(str(len(completed)))

        if self.remote and not self.has_snapshot:
            for value in (self.total_value, self.pending_value, self.completed_value):
                value.setText("—")

        status = self.filter_combo.currentData()

        if status == "pending":
            tasks = pending

        elif status == "completed":
            tasks = completed

        else:
            tasks = all_tasks

        priority_order = {"P0": 0, "P1": 1, "P2": 2}

        tasks.sort(
            key=lambda task: (
                priority_order.get(task["priority"], 3),
                task.get("deadline") or "9999"
            )
        )

        self.table.setRowCount(len(tasks))

        for row, task in enumerate(tasks):

            task_id = task["task_id"]

            is_completed = task["status"] == "completed"

            status_text = "已完成" if is_completed else "待完成"

            status_item = QTableWidgetItem(status_text)

            title_item = QTableWidgetItem(task["title"])

            priority = task["priority"]

            priority_item = QTableWidgetItem(priority)

            if priority == "P0":
                priority_item.setForeground(
                    QBrush(QColor("#DF6578"))
                )

            elif priority == "P1":
                priority_item.setForeground(
                    QBrush(QColor("#9A79D7"))
                )

            else:
                priority_item.setForeground(
                    QBrush(QColor("#7199A4"))
                )

            deadline_item = QTableWidgetItem(
                self.format_deadline(task.get("deadline"))
            )

            estimated = task.get("estimated_minutes")

            estimate_item = QTableWidgetItem(
                f"{estimated} 分钟" if estimated else "未设置"
            )

            if is_completed:

                title_item.setForeground(
                    QBrush(QColor("#A59BB4"))
                )

            self.table.setItem(row, 0, status_item)
            self.table.setItem(row, 1, title_item)
            self.table.setItem(row, 2, priority_item)
            self.table.setItem(row, 3, deadline_item)
            self.table.setItem(row, 4, estimate_item)

            # 操作按钮

            action_widget = QFrame()

            action_layout = QHBoxLayout(action_widget)

            action_layout.setContentsMargins(3, 3, 3, 3)
            action_layout.setSpacing(5)

            toggle_button = QPushButton(
                "恢复" if is_completed else "完成"
            )

            toggle_button.setObjectName("SoftButton")

            edit_button = QPushButton("编辑")
            edit_button.setObjectName("SoftButton")

            delete_button = QPushButton("删除")
            delete_button.setObjectName("DangerButton")

            if self.remote:
                toggle_button.setToolTip("通过 AgentArts 完成或恢复此任务")
                edit_button.setToolTip("编辑后由 AgentArts 调用 update_task")
                delete_button.setToolTip("二次确认后由 AgentArts 永久删除")

            toggle_button.clicked.connect(
                lambda checked=False, tid=task_id:
                self.toggle_task(tid)
            )

            edit_button.clicked.connect(
                lambda checked=False, tid=task_id:
                self.edit_task(tid)
            )

            delete_button.clicked.connect(
                lambda checked=False, tid=task_id:
                self.delete_task(tid)
            )

            action_layout.addWidget(toggle_button)
            action_layout.addWidget(edit_button)
            action_layout.addWidget(delete_button)

            self.table.setCellWidget(
                row, 5, action_widget
            )

            self.table.setRowHeight(row, 55)

        self.table.setVisible(bool(tasks))

        self.empty_label.setVisible(not tasks)

        if not tasks and all_tasks:
            self.empty_label.setText(
                "当前筛选条件下没有任务。"
            )

        elif self.remote and not tasks:
            self.empty_label.setText(
                "当前完整清单中没有任务。" if self.has_snapshot else "等待智能体返回完整清单。关闭此窗口后，点击主窗口左侧“同步云端任务”加载。"
            )
        elif not tasks:
            self.empty_label.setText(
                "这里还没有任务，点击右上角创建第一个任务吧！"
            )

    def add_task(self):
        """创建新任务并通知所有视图刷新。"""
        if self.remote:
            self.chat_requested.emit("请帮我添加任务：")
            return False
        dialog = TaskEditDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False

        return self._change(self.repo.add_task, dialog.get_data())

    def edit_task(self, task_id):
        """编辑本地任务，或为远程任务生成带 task_id 的 AgentArts 更新请求。"""
        task = next((item for item in self.get_tasks() if item["task_id"] == task_id), None)
        if not task:
            return False
        dialog = TaskEditDialog(self, task)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        data = dialog.get_data()
        if self.remote:
            changes = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            self.chat_requested.emit(
                "请调用 MCP 工具 update_task 更新当前用户的指定任务。\n"
                f"task_id：{task_id}\nchanges：{changes}\n"
                "只修改 changes 中列出的字段；deadline 和 estimated_minutes 为 null 时表示清空。"
                "必须使用当前会话对应的 user_id。工具成功后调用 get_tasks(status='all')，"
                "并返回完整 task_result 快照；如果工具失败，明确报告失败，不要声称已更新。"
            )
            return True
        return self._change(self.repo.update_task, task_id, data)

    def toggle_task(self, task_id):
        """完成或恢复任务；远程操作交由 AgentArts 执行并回传完整快照。"""
        if self.remote:
            task = next((item for item in self.get_tasks() if item["task_id"] == task_id), None)
            if not task:
                return False
            tool_name = "complete_task" if task["status"] == "pending" else "restore_task"
            action_text = "完成" if task["status"] == "pending" else "恢复为待完成"
            self.chat_requested.emit(
                f"请调用 MCP 工具 {tool_name} {action_text}任务。\ntask_id：{task_id}\n"
                "必须使用当前会话对应的 user_id。工具成功后调用 get_tasks(status='all')，"
                "并返回完整 task_result 快照；如果工具失败，明确报告失败，不要声称已完成。"
            )
            return True
        return self._change(self.repo.toggle_task, task_id)

    def delete_task(self, task_id):
        """删除本地任务，或确认后请求 AgentArts 永久删除远程任务。"""
        task = next((item for item in self.get_tasks() if item["task_id"] == task_id), None)
        if not task:
            return False
        answer = QMessageBox.question(
            self, "删除任务",
            f"确定要永久删除任务「{task['title']}」吗？此操作不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        if self.remote:
            self.chat_requested.emit(
                "请调用 MCP 工具 delete_task 永久删除当前用户的任务。\n"
                f"task_id：{task_id}\n"
                "必须使用当前会话对应的 user_id。工具成功后调用 get_tasks(status='all')，"
                "并返回完整 task_result 快照；如果工具失败，明确报告失败，不要声称已删除。"
            )
            return True
        return self._change(self.repo.delete_task, task_id)

    def _change(self, operation, *args):
        try:
            changed = bool(operation(*args))
        except (OSError, ValueError) as exc:
            logger.warning("Demo task update failed (%s)", type(exc).__name__)
            QMessageBox.warning(self, "任务未保存", "无法更新本地演示文件，请检查文件内容和写入权限后重试。")
            return False
        if changed:
            self.footer.setText("本地演示任务 · 仅保存在本机")
            self.refresh()
            self.tasks_changed.emit()
        return changed
