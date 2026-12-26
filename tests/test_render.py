"""Exercise the packaged scripts and actual Qt WebEngine page offscreen."""
import base64
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtCore import Qt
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
        self.assertFalse(self.rendered("!!root.querySelector('figcaption')"))
        self.assertEqual(self.rendered("""(() => {
            root.querySelector('text[data-id="build"]').dispatchEvent(new MouseEvent('click'));
            return document.querySelector('#notes article').innerText;
        })()"""), "Hidden details\n%%{init}")
        self.editor._restore_selection("//Task[UID=2]/Name")
        with patch.object(QInputDialog, "getText", return_value=("Rebuild α", True)):
            self.editor.edit_value(self.editor.tree.currentItem(), 1)
        view = self.editor.render_window
        view.refresh()
        self.assertTrue(self.rendered("root.textContent.includes('Rebuild α')"))
        self.assertFalse(self.rendered("document.querySelector('#notes').open"))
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
        self.assertFalse(self.rendered("!!root.querySelector('figcaption, .has-note')"))

    def test_note_dialog(self):
        self.editor.open_file("examples/Notes.xml")
        self.action.trigger()
        self.assertEqual(self.rendered("""(() => {
            root.querySelector('rect[data-id="startup"]').dispatchEvent(new MouseEvent('click'));
            const note = document.querySelector('#notes');
            return [note.open, note.querySelector('h2').textContent,
                    note.querySelectorAll('input:disabled').length,
                    note.querySelectorAll('input:checked').length,
                    note.querySelector('pre code').textContent.trim(),
                    note.querySelector('#note-position').textContent,
                    root.querySelectorAll('text.has-note').length];
        })()"""), [True, "Verify startup", 3, 1, "python3 tests/test_server.py", "2 of 3", 3])
        self.assertEqual(self.rendered("""(() => {
            const note = document.querySelector('#notes');
            note.querySelector('#note-size').click();
            note.querySelector('#note-next').click();
            return [note.classList.contains('expanded'), note.querySelector('h2').textContent,
                    note.querySelectorAll('tbody tr').length, note.querySelector('#note-next').disabled];
        })()"""), [True, "Review results", 2, True])
        self.assertEqual(self.rendered("""(() => {
            const note = document.querySelector('#notes');
            note.querySelector('#note-size').click();
            note.querySelector('#note-prev').click();
            note.querySelector('#note-prev').click();
            return [note.classList.contains('expanded'), note.querySelector('strong').textContent,
                    note.querySelector('#note-prev').disabled];
        })()"""), [False, "server lifecycle", True])
        window = self.editor.render_window
        window.view.setFocus()
        QTest.keyClick(window.view.focusProxy(), Qt.Key.Key_Escape)
        # WebEngine dispatches the native dialog's cancel event asynchronously.
        deadline = time.monotonic() + 2
        while self.rendered("document.querySelector('#notes').open"):
            if time.monotonic() >= deadline:
                self.fail("Escape did not dismiss the chart note")
        self.assertTrue(window.isVisible())
        self.assertFalse(self.editor.dirty)
        self.assertEqual(self.clip.text(), "Keep this")

    def test_tree_links_read_live_notes(self):
        self.editor.project_new()
        tree = self.editor.tree
        self.editor._restore_selection("//Task[UID=2]/Notes")
        with patch.object(QInputDialog, "getMultiLineText", return_value=("**Unsaved** β", True)):
            self.editor.edit_value(tree.currentItem(), 1)
        self.editor._restore_selection("//Task[UID=2]")
        index = tree.currentIndex().siblingAtColumn(1)
        pos = tree.visualRect(index).center()
        pos.setX(tree.visualRect(index).left() + 12)
        before = self.editor.dom.XML()
        QTest.mouseMove(tree.viewport(), pos)
        QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        QTest.qWait(40)
        window = app.activeModalWidget()
        self.assertIsNotNone(window)
        try:
            self.assertIn("Build prototype", window.windowTitle())
            result = []
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and "Unsaved" not in result:
                window.view.page().runJavaScript("document.querySelector('main strong')?.textContent",
                                                 result.append)
                QTest.qWait(50)
            self.assertIn("Unsaved", result)
            self.assertIsNone(self.editor.render_window)
            self.assertEqual(self.editor.dom.XML(), before)
            self.assertTrue(self.editor.dirty)
            self.assertEqual(self.clip.text(), "Keep this")
            QTest.keyClick(window.view.focusProxy(), Qt.Key.Key_Escape)
            QTest.qWait(50)
        finally:
            if app.activeModalWidget() is window:
                window.close()
                self.fail("Escape did not close the note")

    def test_link_selection_and_rename(self):
        self.editor.open_file("examples/Notes.xml")
        tree = self.editor.tree
        with patch.object(self.editor, "_error") as error, patch("Render.NoteWindow") as viewer:
            for uid, linked in [(10, True), (11, True), (12, False), (13, True)]:
                self.editor._restore_selection(f"//Task[UID={uid}]")
                self.assertEqual(tree.currentItem().font(1).underline(), linked)
                index = tree.currentIndex().siblingAtColumn(1)
                QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton,
                                 pos=tree.visualRect(index).center())
                QTest.qWait(10)
            viewer.assert_not_called()
            self.editor._restore_selection("//Task[UID=11]/Name")
            item = tree.currentItem()
            self.assertTrue(item.font(1).underline())
            index = tree.currentIndex().siblingAtColumn(1)
            pos = tree.visualRect(index).center()
            pos.setX(tree.visualRect(index).left() + 12)
            QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            QTest.qWait(app.doubleClickInterval() + 80)
            viewer.assert_called_once()
            viewer.reset_mock()
            with patch.object(QInputDialog, "getText", return_value=("Renamed", True)):
                QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=pos)
                QTest.mouseDClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=pos)
                QTest.mouseRelease(tree.viewport(), Qt.MouseButton.LeftButton, pos=pos)
                QTest.qWait(app.doubleClickInterval() + 80)
            self.assertEqual(self.editor.dom.XPath("string(//Task[UID=11]/Name)", str), "Renamed")
            viewer.assert_not_called()
            error.assert_not_called()

    def test_notes_are_scoped_and_inert(self):
        def chart(text):
            encoded = base64.b64encode(text.encode()).decode()
            return f'''~~~mermaid
gantt
%% <Task UID="1" Notes64="!!"/>
Repeated :one, 2027-01-04, 1d
%% <Task UID="2" Notes64="{encoded}"/>
Repeated :active, two, after one, 1d
~~~
'''
        self.editor.preview_file(markdown=chart("First chart") + "\n" + chart(
            "**Café β**\n\n<script>alert(1)</script>\n\n[link](https://example.org) "
            "![image](https://example.org/image)\n\n~~~mermaid\ngantt\n~~~"))
        self.assertEqual(self.rendered("""(() => {
            const labels = root.querySelectorAll('text.has-note');
            labels[1].dispatchEvent(new KeyboardEvent('keydown', {key:'Enter'}));
            const note = document.querySelector('#notes');
            return [labels.length, labels[1].dataset.id, note.querySelector('strong').textContent,
                    note.querySelectorAll('script, img, a[href], svg').length,
                    note.querySelector('pre code').textContent.trim(),
                    note.querySelector('footer').hidden];
        })()"""), [2, "two", "Café β", 0, "gantt", True])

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

    def test_section_boundaries(self):
        # Uneven groups, a single section and a chart that reuses section colours.
        schedule = """~~~mermaid
gantt
section Desktop
A :a, 2027-01-01, 1d
B :b, after a, 2d
C :c, after b, 1d
D :d, after c, 2d
section Web
E :e, after d, 1d
F :f, after e, 1d
~~~
"""
        chart = Path("examples/PonziCoin.md").read_text(encoding="utf-8")
        self.editor.preview_file(markdown=schedule + schedule.replace("section Web", "") + chart)
        self.assertEqual(self.rendered("""Array.from(root.querySelectorAll('figure'), figure =>
            figure.querySelectorAll('line.section-rule').length)"""), [1, 0, 4])
        self.assertTrue(self.rendered("""(() => {
            const bars = root.querySelectorAll('figure:first-of-type rect.task');
            const rule = root.querySelector('line.section-rule');
            const y = rule.y1.baseVal.value;
            return y === rule.y2.baseVal.value && y > bars[3].getBBox().y + bars[3].getBBox().height
                && y < bars[4].getBBox().y && getComputedStyle(rule).pointerEvents === 'none'
                && getComputedStyle(root.querySelector('text.sectionTitle')).fontWeight === '700';
        })()"""))
