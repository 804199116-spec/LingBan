"""Exercise the real desktop entry point with an isolated demo profile."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPushButton

FRONTEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FRONTEND))

from main import PetWindow, main
from task_panel import TaskEditDialog


def probe(phase):
    # main() constructs the QApplication, pet, chat and panel before entering exec().
    def check_windows():
        try:
            pet = next(w for w in QApplication.topLevelWidgets() if isinstance(w, PetWindow))
            assert pet.isVisible()
            pet.open_chat()
            chat = pet.chat_window
            assert chat.isVisible()
            chat.open_task_panel_btn.click()
            panel = chat.task_panel
            assert panel.isVisible()
            if phase == "create":
                def fill_dialog():
                    dialog = QApplication.activeModalWidget()
                    assert isinstance(dialog, TaskEditDialog)
                    dialog.title_edit.setText("restart-probe")
                    dialog.priority_combo.setCurrentIndex(0)
                    dialog.accept()

                QTimer.singleShot(0, fill_dialog)
                panel.add_button.click()
                assert "restart-probe" in "\n".join(
                    chat.task_list.item(i).text() for i in range(chat.task_list.count())
                )
                panel.close()
                chat.close()
                pet.open_chat()
                chat.quick_view.click()
                assert pet.chat_window is chat and chat.task_panel is panel and panel.isVisible()
            else:
                row = next(i for i in range(panel.table.rowCount())
                           if panel.table.item(i, 1).text() == "restart-probe")
                buttons = panel.table.cellWidget(row, 5).findChildren(QPushButton)
                next(b for b in buttons if b.text() == "完成").click()
                assert any("restart-probe" in chat.task_list.item(i).text()
                           and "已完成" in chat.task_list.item(i).text()
                           for i in range(chat.task_list.count()))
            QApplication.exit(0)
        except BaseException:
            import traceback
            traceback.print_exc()
            QApplication.exit(1)

    # Schedule after the real entry point has built and shown its first window.
    from unittest.mock import patch
    original_show = PetWindow.show

    def show(pet):
        original_show(pet)
        QTimer.singleShot(0, check_windows)

    with patch.object(PetWindow, "show", show):
        main()


class DesktopStartupTests(unittest.TestCase):
    def test_startup_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith("AGENTARTS_")}
            env["LOCALAPPDATA"] = tmp
            env.setdefault("QT_QPA_PLATFORM", "offscreen")
            for phase in ("create", "reopen"):
                with self.subTest(phase=phase):
                    result = subprocess.run(
                        [sys.executable, __file__, "--probe", phase], cwd=FRONTEND,
                        env=env, capture_output=True, timeout=25,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--probe":
    probe(sys.argv[2])
