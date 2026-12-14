import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton

from task_panel import TaskEditDialog, TaskPanel, TaskRepository


class TaskPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {"LOCALAPPDATA": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.file = Path(tmp.name) / "LingBan" / "tasks_demo.json"

    def test_demo_actions_emit_once_and_survive_restart(self):
        panel = TaskPanel()
        changes = []
        panel.tasks_changed.connect(lambda: changes.append(panel.table.rowCount()))
        original = panel.table.rowCount()
        task = dict(title="写报告", description="", deadline=None,
                    priority="P1", estimated_minutes=None)
        with patch.object(TaskEditDialog, "exec", return_value=QDialog.DialogCode.Accepted), \
             patch.object(TaskEditDialog, "get_data", return_value=task):
            panel.add_button.click()
            row = next(t for t in panel.get_tasks() if t["title"] == "写报告")
            task["title"] = "提交报告"
            self.assertTrue(panel.edit_task(row["task_id"]))
        for expected in ("completed", "pending"):
            self.assertTrue(panel.toggle_task(row["task_id"]))
            restored = next(t for t in TaskRepository().get_all() if t["task_id"] == row["task_id"])
            self.assertEqual((restored["title"], restored["status"]), ("提交报告", expected))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(panel.delete_task(row["task_id"]))
        self.assertEqual(changes, [original + 1] * 4 + [original])
        self.assertEqual(len(TaskPanel().get_tasks()), original)

    def test_failed_write_leaves_cached_and_persisted_tasks_unchanged(self):
        repo = TaskRepository()
        before = repo.get_all()
        with patch.object(repo, "_write", side_effect=OSError("cannot write")), self.assertRaises(OSError):
            repo.add_task({"title": "未写入", "priority": "P1"})
        self.assertEqual(repo.get_all(), before)
        self.assertEqual(TaskRepository().get_all(), before)

    def test_remote_panel_uses_only_snapshots(self):
        panel = TaskPanel(remote=True)
        self.assertFalse(self.file.exists())
        self.assertFalse(panel.has_snapshot)
        drafts, changes = [], []
        panel.chat_requested.connect(drafts.append)
        panel.tasks_changed.connect(lambda: changes.append(panel.table.rowCount()))
        panel.apply_remote_tasks([
            dict(task_id="task_7", title="实验报告", status="pending",
                 priority="P1", user_id="fixture-user")
        ])
        self.assertEqual(panel.table.item(0, 1).text(), "实验报告")
        panel.add_button.click()
        buttons = panel.table.cellWidget(0, 5).findChildren(QPushButton)
        complete = next(button for button in buttons if button.text() == "完成")
        edit = next(button for button in buttons if button.text() == "编辑")
        delete = next(button for button in buttons if button.text() == "删除")
        self.assertTrue(all(button.isEnabled() for button in (complete, edit, delete)))
        complete.click()
        self.assertIn("complete_task", drafts[-1])
        self.assertIn("task_7", drafts[-1])
        self.assertEqual(panel.get_tasks()[0]["status"], "pending")
        with patch.object(TaskEditDialog, "exec", return_value=QDialog.DialogCode.Accepted), \
             patch.object(TaskEditDialog, "get_data", return_value={
                 "title": "更新后的标题", "description": "更新描述",
                 "priority": "P0", "deadline": None, "estimated_minutes": 30,
             }):
            edit.click()
        self.assertIn("update_task", drafts[-1])
        self.assertIn('"title":"更新后的标题"', drafts[-1])
        self.assertIn("task_7", drafts[-1])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            delete.click()
        self.assertIn("delete_task", drafts[-1])
        self.assertIn("task_7", drafts[-1])
        panel.apply_remote_tasks([
            dict(task_id="task_7", title="实验报告", status="completed",
                 priority="P1", user_id="fixture-user")
        ])
        restore_buttons = panel.table.cellWidget(0, 5).findChildren(QPushButton)
        restore = next(button for button in restore_buttons if button.text() == "恢复")
        self.assertTrue(restore.isEnabled())
        restore.click()
        self.assertIn("restore_task", drafts[-1])
        self.assertEqual(panel.get_tasks()[0]["status"], "completed")
        panel.apply_remote_tasks([])
        self.assertEqual(changes, [1, 1, 0])
        self.assertTrue(panel.has_snapshot)
        panel.clear_remote_snapshot()
        self.assertFalse(panel.has_snapshot)
        self.assertEqual(panel.get_tasks(), [])
        self.assertIn("等待当前用户", panel.footer.text())
        self.assertFalse(self.file.exists())

    def test_independent_instances_preserve_each_others_additions(self):
        first, second = TaskRepository(), TaskRepository()
        first.add_task({"title": "A", "priority": "P1"})
        second.add_task({"title": "B", "priority": "P1"})
        self.assertTrue({"A", "B"} <= {t["title"] for t in TaskRepository().get_all()})

    def test_invalid_demo_file_is_preserved(self):
        self.file.parent.mkdir()
        self.file.write_text("{", encoding="utf-8")
        panel = TaskPanel()
        self.assertIn("读取", panel.footer.text())
        with patch.object(QMessageBox, "warning"), \
             patch.object(TaskEditDialog, "exec", return_value=QDialog.DialogCode.Accepted):
            self.assertFalse(panel.add_task())
        self.assertEqual(self.file.read_text(encoding="utf-8"), "{")
