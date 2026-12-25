"""Exercise the packaged scripts and actual Qt WebEngine page offscreen."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtTest import QTest
from ProjectEdit import QApplication, ProjectEditor, QInputDialog

app = QApplication.instance() or QApplication(["ProjectEdit"])


class Preview(unittest.TestCase):
    def setUp(self):
        self.editor = ProjectEditor()
        self.errors = []
        self.editor._error = lambda title, msg: self.errors.append(msg)
        self.editor.show()
        app.processEvents()
        self.clip = app.clipboard()
        self.clip.setText("Keep this")
        self.action = self.editor.project_menu.actions()[2]

    def tearDown(self):
        self.editor._set_dirty(False)
        self.editor.close()
        self.editor.deleteLater()
        QTest.qWait(30)
        self.assertFalse(self.errors)

    def rendered(self, expression, state="ready"):
        """Wait for the SVG to be inserted, including asynchronous refreshes."""
        window = self.editor.render_window
        self.assertIsNotNone(window, self.errors)
        deadline = time.monotonic() + 15
        query = "(() => { const root = document.querySelector('main'); " \
                "if (!root || !['ready','error'].includes(root.dataset.state)) return null; " \
                "return [root.dataset.state, root.innerText.slice(0, 256), " + expression + "]; })()"
        while time.monotonic() < deadline:
            QTest.qWait(20)
            if not window.loaded:
                continue
            result = []
            window.page.runJavaScript(query, result.append)
            while not result and time.monotonic() < deadline:
                QTest.qWait(10)
            if result and result[0]:
                actual, text, value = result[0]
                self.assertEqual(actual, state, text)
                return value
        self.fail(f"Preview timed out. {self.errors}")

    def test_unsaved_xml_and_refresh(self):
        self.editor.project_new()
        self.editor._restore_selection("//Task[UID=2]/Notes")
        with patch.object(QInputDialog, "getMultiLineText", return_value=("Hidden details\n%%{init}", True)):
            self.editor.edit_value(self.editor.tree.currentItem(), 1)
        self.action.trigger()
        count = "root.querySelectorAll('svg rect.task').length"
        self.assertEqual(self.rendered(count), 3)
        self.assertFalse(self.rendered("root.innerText.includes('Hidden details')"))
        self.editor._restore_selection("//Task[UID=2]/Name")
        with patch.object(QInputDialog, "getText", return_value=("Rebuild α", True)):
            self.editor.edit_value(self.editor.tree.currentItem(), 1)
        view = self.editor.render_window
        view.refresh()
        self.assertTrue(self.rendered("root.textContent.includes('Rebuild α')"))
        self.assertTrue(self.editor.dirty)
        self.assertEqual(self.clip.text(), "Keep this")
        self.editor.project_copy()
        self.assertEqual(view.markdown, self.clip.text())
        view.toggle.click()
        self.assertEqual(view.source.toPlainText(), self.clip.text())
        self.assertIs(view.content.currentWidget(), view.source)
        view.toggle.click()
        self.assertIs(view.content.currentWidget(), view.view)
        view.close()
        self.editor._set_dirty(False)
        self.editor.open_file("examples/PonziCoin.xml")
        self.action.trigger()
        self.assertIs(view, self.editor.render_window)
        self.assertEqual(self.rendered(count), 17)

    def test_markdown_document(self):
        chart = Path("examples/PonziCoin.md").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "report.md"
            file.write_text("# Plan\n\n|A|B|\n|-|-|\n|x|1|\n\n- [x] Test\n\n"
                            "<script>alert(0)</script>\n\n![alt](https://example.org/img)\n\n"
                            + chart + "\n" + chart, encoding="utf-8")
            with patch("Render.QFileDialog.getOpenFileName", return_value=(str(file), "")):
                self.action.trigger()
            self.assertEqual(self.rendered("""['h1','table','input:checked','script','img','figure svg',
                'svg rect.task'].map(s => root.querySelectorAll(s).length)"""), [1, 1, 1, 0, 0, 2, 34])
            file.write_text("# Changed\n", encoding="utf-8")
            self.editor.render_window.refresh()
            self.assertEqual(self.rendered("root.innerText.trim()"), "Changed")
            self.assertIsNone(self.editor.dom)
            self.assertEqual(self.clip.text(), "Keep this")

    def test_progress_comments_render(self):
        self.editor.open_file("examples/Progress.xml")
        self.action.trigger()
        self.assertEqual(self.rendered("""[root.querySelectorAll("svg rect.task").length,
            root.innerText.includes("PercentComplete"), root.innerText.includes("Gantt renderer")]"""),
            [5, False, True])

    def test_reject_action_and_recover(self):
        self.editor.preview_file(markdown="~~~mermaid\ngantt\nclick a call test()\n~~~")
        self.assertIn("could not be rendered", self.rendered("root.innerText", state="error"))
        self.editor.preview_file(markdown="# Recovery")
        self.assertEqual(self.rendered("root.innerText.trim()"), "Recovery")
