
import os
import json
import uuid

from pathlib import Path
from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QDateTime, Signal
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

class TaskRepository:

    def __init__(self):

        local_app_data = Path(
            os.environ.get("LOCALAPPDATA", str(Path.home()))
        )

        self.data_dir = local_app_data / "LingBan"
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.file_path = self.data_dir / "tasks_demo.json"

        if self.file_path.exists():

            with open(self.file_path, "r", encoding="utf-8") as f:
                self.tasks = json.load(f)

            if not isinstance(self.tasks, list):
                raise ValueError("任务数据文件格式不正确")

        else:
            self.tasks = self.create_demo_tasks()
            self.save()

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

    def save(self):

        with open(self.file_path, "w", encoding="utf-8") as f:

            json.dump(
                self.tasks,
                f,
                ensure_ascii=False,
                indent=4
            )

    def get_all(self):
        return [dict(task) for task in self.tasks]

    def add_task(self, data):

        task = {
            "task_id": uuid.uuid4().hex,
            **data,
            "status": "pending",
            "created_at": datetime.now().astimezone().isoformat(),
            "completed_at": None
        }

        self.tasks.append(task)
        self.save()
        return dict(task)

    def update_task(self, task_id, data):

        for task in self.tasks:

            if task["task_id"] == task_id:

                task.update(data)
                self.save()
                return True
        return False

    def toggle_task(self, task_id):

        for task in self.tasks:

            if task["task_id"] == task_id:

                if task["status"] == "pending":

                    task["status"] = "completed"

                    task["completed_at"] = (
                        datetime.now().astimezone().isoformat()
                    )

                else:

                    task["status"] = "pending"
                    task["completed_at"] = None

                self.save()
                return True
        return False

    def delete_task(self, task_id):

        before = len(self.tasks)
        self.tasks = [
            task for task in self.tasks
            if task["task_id"] != task_id
        ]
        if len(self.tasks) == before:
            return False
        self.save()
        return True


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

    def __init__(self, parent=None):
        super().__init__(parent)

        self.repo = TaskRepository()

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

        footer = QLabel(
            "当前为本地演示模式 · 任务保存在本机"
        )

        footer.setStyleSheet(
            "color:#A89CBD;font-size:11px;"
        )

        root.addWidget(footer)

        # 信号连接

        self.add_button.clicked.connect(self.add_task)

        self.filter_combo.currentIndexChanged.connect(
            self.refresh
        )

        self.refresh()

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

        all_tasks = self.repo.get_all()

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

        elif not tasks:
            self.empty_label.setText(
                "这里还没有任务，点击右上角创建第一个任务吧！"
            )

    def add_task(self):
        """创建新任务并通知所有视图刷新。"""
        dialog = TaskEditDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False

        self.repo.add_task(dialog.get_data())
        self.refresh()
        self.tasks_changed.emit()
        return True

    def edit_task(self, task_id):
        """编辑本地演示任务。远程任务编辑需后端提供对应 MCP 工具。"""
        task = next(
            (item for item in self.repo.get_all()
             if item["task_id"] == task_id),
            None,
        )
        if not task:
            return False

        dialog = TaskEditDialog(self, task)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False

        self.repo.update_task(task_id, dialog.get_data())
        self.refresh()
        self.tasks_changed.emit()
        return True

    def toggle_task(self, task_id):
        """切换任务完成状态并通知聊天窗口。"""
        changed = self.repo.toggle_task(task_id)
        if changed:
            self.refresh()
            self.tasks_changed.emit()
        return changed

    def delete_task(self, task_id):
        """删除本地演示任务。远程删除需后端提供对应 MCP 工具。"""
        answer = QMessageBox.question(
            self,
            "删除任务",
            "确定要删除这个任务吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False

        changed = self.repo.delete_task(task_id)
        if changed:
            self.refresh()
            self.tasks_changed.emit()
        return changed
