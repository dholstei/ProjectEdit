"""Drive the actual Qt actions, clipboard, file saver and tree."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PyQt6.QtTest import QTest
from ProjectEdit import QApplication, ProjectEditor, Error, QInputDialog, Qt
from Mermaid import Mermaid

app = QApplication.instance() or QApplication(["ProjectEdit"])
md = Path("examples/PonziCoin.md").read_text(encoding="utf-8")


class Translate(unittest.TestCase):
    def test_language(self):
        m = Mermaid()
        raw = """gantt
    title R&D <α>
    dateFormat YYYY-MM-DD
    excludes weekends
    section Δ
    Prototype :crit, done, a, 2027-01-04, 1w
    Compare A & B :active, b, 2027-01-04, 2027-01-08
    Test :c, after a b, 2d
    Ship :milestone, d, after c, 0d
"""
        xml = m.Convert(raw)
        self.assertIn("R&amp;D &lt;α&gt;", xml)
        visible = "".join(line for line in m.Copy(xml).splitlines(True) if not line.strip().startswith("%%"))
        self.assertEqual(visible, "```mermaid\n" + raw + "```\n")
        self.assertIn("after changed b", m.Copy(xml.replace(">a</MermaidID>", ">changed</MermaidID>")))
        for invalid in (xml.replace("<UID>2", "<UID>1"),
                        xml.replace("<PredecessorUID>2", "<PredecessorUID>99"),
                        xml.replace("<Duration>1w", "<Duration>bad"),
                        xml.replace("<Name>Ship", "<Name>A\nB"),
                        xml.replace("<Name>Ship", "<Name>X</Name><Name>Y")):
            self.assertFalse(m.Copy(invalid))
            self.assertTrue(m.err)
        self.assertTrue(m.Copy(xml))
        self.assertFalse(m.err)

    def test_implicit(self):
        m = Mermaid()
        canonical = m.Copy(m.Convert("gantt\r\nA :2027-01-04, 1d\r\nB :2d\r\n"))
        self.assertIn("A :t1, 2027-01-04, 1d", canonical)
        self.assertIn("B :t2, 2d", canonical)
        self.assertEqual(m.Copy(m.Convert(canonical)), canonical)

    def test_task_notes(self):
        m = Mermaid()
        xml = Path("template.xml").read_text(encoding="utf-8")
        detail = "  Check α &amp; β &lt; 5; 100%\n\n%%{init}\n```\n  Keep indentation.  "
        for note in ("<Notes/>", "<Notes>" + detail + "</Notes>"):
            original = xml.replace("<Notes/>", note)
            chart = m.Copy(original)
            self.assertTrue(chart, m.err)
            self.assertNotIn("Check α", chart)
            self.assertEqual(chart.count("Notes64="), 4)
            restored = m.Convert(chart)
            self.assertTrue(restored, m.err)
            self.assertEqual(m.Copy(restored), chart)
            self.assertEqual(restored.count(note), 4)
        for invalid in ("<Notes/><Notes/>", "<Notes><Name>Nested</Name></Notes>"):
            self.assertFalse(m.Copy(xml.replace("<Notes/>", invalid, 1)))
            self.assertIn("Notes", m.err)
        for invalid in ("bad", "====", "AAAA", "/w==", "AQ==", "wK8="):
            self.assertFalse(m.Convert('gantt\n%% <Task UID="1" Notes64="' + invalid +
                                       '"/>\nA :a, 2027-01-04, 1d'))
            self.assertIn("Notes64", m.err)


class Editor(unittest.TestCase):
    def setUp(self):
        self.errors = []
        Error.publisher = lambda e: self.errors.append(e.msg)
        self.w = ProjectEditor()
        self.w._error = lambda title, msg: self.errors.append(msg)
        self.new, self.copy, self.render, self.convert, self.notes = self.w.project_menu.actions()
        self.clip = app.clipboard()
        self.w.show()
        app.processEvents()

    def tearDown(self):
        self.w._set_dirty(False)
        self.w.close()
        self.w.deleteLater()
        app.processEvents()

    def test_tree_is_independent_of_gantt_library(self):
        with patch("ProjectEdit.Mermaid", side_effect=OSError("Missing adapter")):
            self.new.trigger()
            self.assertTrue(self.w.dom.XPath("boolean(/Projects/Project/Tasks)", bool))
            self.assertFalse(self.errors)
            self.clip.setText("keep")
            self.copy.trigger()
            self.assertIn("Missing adapter", self.errors.pop())
            self.assertEqual(self.clip.text(), "keep")

    def test_new_and_multiple(self):
        self.clip.setText("keep")
        self.new.trigger()
        self.assertEqual(self.clip.text(), "keep")
        self.assertTrue(self.w.dirty)
        self.assertEqual(self.w._selected_path(), "/Projects/Project")
        self.new.trigger()
        self.assertEqual(self.w.dom.XPath("count(/Projects/Project)", int), 2)
        self.w._restore_selection("/Projects/Project[2]/Name")
        with patch.object(QInputDialog, "getText", return_value=("Prototype & β", True)):
            self.w.edit_value(self.w.tree.currentItem(), 1)
        self.copy.trigger()
        self.assertIn("title Prototype & β", self.clip.text())
        self.w._restore_selection("/Projects/Project[1]/Tasks")
        self.copy.trigger()
        self.assertEqual(self.w._selected_path(), "/Projects/Project[1]/Tasks")
        self.assertEqual([node.GetPath() for node in self.w.select()], ["/Projects/Project[1]/Tasks"])
        self.assertFalse(self.errors)
        self.assertIn("title New project", self.clip.text())
        self.assertFalse(self.errors)

    def test_convert_paste_save_reopen(self):
        self.clip.setText(md)
        self.convert.trigger()
        self.assertIsNone(self.w.dom)
        self.assertTrue(self.clip.text().startswith("<Project>"))
        QTest.keyClick(self.w.tree, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        app.processEvents()
        self.assertTrue(self.w.dirty)
        self.copy.trigger()
        self.assertEqual(self.clip.text(), md)
        with tempfile.TemporaryDirectory() as directory:
            name = str(Path(directory) / "test.xml")
            with patch("XmlClsEdit.QFileDialog.getSaveFileName", return_value=(name, "")):
                self.w.save_action.trigger()
            self.assertTrue(Path(name).is_file())
            self.w.open_file(name)
            self.assertFalse(self.w.dirty)
            self.copy.trigger()
            self.assertEqual(self.clip.text(), md)
        self.assertFalse(self.errors)

    def test_clipboard_only(self):
        self.new.trigger()
        before = self.w.dom.XML()
        self.clip.setText(md)
        self.convert.trigger()
        self.assertEqual(self.w.dom.XML(), before)
        self.w.tree.setCurrentItem(self.w.tree.topLevelItem(0))
        self.w.paste_action.trigger()
        self.assertEqual(self.w.dom.XPath("count(/Projects/Project)", int), 2)
        self.assertFalse(self.errors)

    def test_failure_preserves_clipboard_and_document(self):
        self.new.trigger()
        before = self.w.dom.XML()
        for case in ("", "flowchart TD", "gantt\nT :bad, after nowhere, 2d",
                     "```mermaid\ngantt\nT :2027-02-01, 1d", "gantt\nT :a, 2027-01-01, 2d\nU :a, 1d"):
            self.clip.setText(case)
            self.convert.trigger()
            self.assertTrue(self.errors.pop())
            self.assertEqual(self.clip.text(), case)
            self.assertEqual(self.w.dom.XML(), before)
        self.w._restore_selection("//Task[UID=2]/Duration")
        with patch.object(QInputDialog, "getText", return_value=("bad", True)):
            self.w.edit_value(self.w.tree.currentItem(), 1)
        self.copy.trigger()
        self.assertTrue(self.errors.pop())
        self.assertEqual(self.clip.text(), case)

    def test_notes_edit_and_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xml"
            path.write_bytes(Path("examples/Progress.xml").read_bytes())
            self.w.open_file(str(path))
            self.w.create_journal()
            task = "//Task[UID=20]"
            self.w._restore_selection(task + "/Duration")
            before = self.w.dom.XML()
            with patch.object(QInputDialog, "getMultiLineText", return_value=("discard", False)):
                self.notes.trigger()
            self.assertEqual(self.w.dom.XML(), before)
            text = "Test <svg> & α\n\n  Check output."
            with patch.object(QInputDialog, "getMultiLineText", return_value=(text, True)):
                self.notes.trigger()
            self.assertEqual(self.w.dom.XPath("string(//Notes)", str), text)
            self.assertEqual(self.w.tree.currentItem().text(0), "Notes")
            self.assertIn("&lt;svg&gt;", self.w.tree.currentItem().parent().toolTip(1))
            self.w.undo_journal()
            self.assertFalse(self.w.dom.XPath("boolean(//Notes)", bool))
            self.w.redo_journal()
            self.w._restore_selection(task + "/Notes")
            edited = text + "\nDone."
            with patch.object(QInputDialog, "getMultiLineText", return_value=(edited, True)) as prompt:
                self.w.tree.itemDoubleClicked.emit(self.w.tree.currentItem(), 1)
                self.assertEqual(prompt.call_args.args[-1], text)
            self.w.undo_journal()
            self.assertEqual(self.w.dom.XPath("string(//Notes)", str), text)
            self.w.redo_journal()
            self.w.save()
            self.w.open_file(str(path))
            self.assertEqual(self.w.dom.XPath(f"string({task}/Notes)", str), edited)
            self.assertEqual(self.w.dom.XPath("count(//Notes)", int), 1)
            self.copy.trigger()
            self.assertFalse(self.errors)
            self.assertNotIn("JID", self.clip.text())
            self.convert.trigger()
            self.assertIn("Check output.\nDone.</Notes>", self.clip.text())
        self.assertFalse(self.errors)

    def test_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            self.new.trigger()
            self.w.filename = str(Path(directory) / "demo.xml")
            self.w.save()
            self.w.create_journal()
            self.assertTrue(self.w.dom.HasJournal())
            self.w._restore_selection("//Task[UID=2]/Name")
            with patch.object(QInputDialog, "getText", return_value=("Changed", True)):
                self.w.edit_value(self.w.tree.currentItem(), 1)
            self.copy.trigger()
            self.assertIn("Changed :build", self.clip.text())
            self.w.undo_journal_action.trigger()
            self.copy.trigger()
            self.assertIn("Build prototype :build", self.clip.text())
            self.w.redo_journal_action.trigger()
            self.copy.trigger()
            self.assertIn("Changed :build", self.clip.text())
            with patch.object(self.w, "_journal_comment", return_value=("tested", True)):
                self.w.mark_restore_point_action.trigger()
            self.assertTrue(self.w.dom.RestorePoints())
            self.w.save()
            self.w.dom.close()
        self.assertFalse(self.errors)
