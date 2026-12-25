"""Exercise the C ABI and real editor commands with annotated and plain charts."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from ProjectEdit import QApplication, ProjectEditor, QInputDialog, PROGRESS, XmlCls, progress
from Mermaid import Mermaid

app = QApplication.instance() or QApplication(["ProjectEdit"])


def fields(element):
    """Compare field values, allowing output formatting and scalar reordering."""
    if not len(element):
        return element.tag, (element.text or "").strip()
    # Python's stable sort retains order within repeated Tasks and links.
    return element.tag, [fields(child) for child in sorted(element, key=lambda n: n.tag)]


class RoundTrip(unittest.TestCase):
    def setUp(self):
        self.m = Mermaid()

    def check_chart(self, xml):
        md = self.m.Copy(xml)
        self.assertTrue(md, self.m.err)
        back = self.m.Convert(md)
        self.assertTrue(back, self.m.err)
        self.assertEqual(fields(ET.fromstring(back)), fields(ET.fromstring(xml)))
        self.assertEqual(self.m.Copy(back), md)
        return md

    def test_all_percentages(self):
        for n in range(101):
            with self.subTest(percent=n):
                md = self.check_chart(f"""<Project><Tasks><Task><Name>R&amp;D</Name>
                    <UID>79</UID><Start>2027-02-05</Start><Duration>8h</Duration>
                    <PercentComplete>{n}</PercentComplete></Task></Tasks></Project>""")
                self.assertIn(f'PercentComplete="{n}"', md)
                self.assertEqual("done," in md, n == 100)
                self.assertEqual("active," in md, 0 < n < 100)

    def test_original_fields_and_links(self):
        for name in ("examples/Progress.xml", "examples/PonziCoin.xml", "template.xml"):
            self.check_chart(Path(name).read_text(encoding="utf-8"))
        for options in ("", "<Mermaid/>", "<Mermaid><TodayMarker>off</TodayMarker></Mermaid>"):
            for active in ("", "<Active>1</Active>", "<Active>0</Active>"):
                for pct in ("", "<PercentComplete>0</PercentComplete>",
                            "<PercentComplete>65</PercentComplete>", "<PercentComplete>100</PercentComplete>"):
                    self.check_chart(f"""<Project>{options}<Tasks><Task>
                      <UID>43</UID><Name>Example</Name><Start>2027-02-01</Start>
                      <Finish>2027-02-05</Finish><Critical>0</Critical><Summary>0</Summary>
                      <Milestone>0</Milestone>{active}{pct}</Task></Tasks></Project>""")

    def test_mixed_and_plain(self):
        chart = """gantt
A :a, 2027-01-01, 1d
%% <Task UID="1" PercentComplete="65"/>
%% another comment
B :active, b, after a, 4d
C :done, c, after b, 3d
"""
        xml = self.m.Convert(chart)
        self.assertTrue(xml, self.m.err)
        first, second, last = ET.fromstring(xml).findall("Tasks/Task")
        self.assertIsNone(first.find("PercentComplete"))
        self.assertEqual(second.findtext("UID"), "1")
        self.assertEqual(second.findtext("PercentComplete"), "65")
        self.assertEqual(second.findtext("PredecessorLink/PredecessorUID"), first.findtext("UID"))
        self.assertEqual(last.findtext("PredecessorLink/PredecessorUID"), "1")
        self.assertEqual(last.findtext("PercentComplete"), "100")
        self.check_chart(xml)

    def test_reject_invalid(self):
        row = 'A :a, 2027-01-04, 5d'
        note = '%% <Task UID="3" PercentComplete="65"/>'
        for bad in ("-1", "101", "4.5", "50%", "1e2", "a", "", "9999999999999999999999999"):
            self.assertFalse(self.m.Copy(Path("template.xml").read_text().replace(
                "<PercentComplete>0", "<PercentComplete>" + bad, 1)))
            self.assertFalse(self.m.Convert("gantt\n"+note.replace("65", bad)+"\n"+row))
        for bad in (note, note+"\n"+note+"\n"+row, note+"\n"+row.replace(":a",":done, a"),
                    note+"\nsection A\n"+row, note+"\n"+row+"\n"+note+"\nB :b, 4d",
                    '%% <Task UID="0"/>\n'+row, '%% <Task UID="1" JRNL="other"/>\n'+row,
                    '%% <Task UID="1"/><Task/>\n'+row, '%% <Task UID="2">\n'+row,
                    '%% <Task UID="2" PercentComplete="&#53;"/>\n'+row):
            self.assertFalse(self.m.Convert("gantt\n"+bad), bad)
            self.assertTrue(self.m.err)


class Tree(unittest.TestCase):
    def setUp(self):
        self.w = ProjectEditor()
        self.errors = []
        self.w._error = lambda title, msg: self.errors.append(msg)
        self.w.show()
        app.processEvents()

    def tearDown(self):
        self.w._set_dirty(False)
        self.w.close()
        self.w.deleteLater()
        app.processEvents()
        self.assertFalse(self.errors)

    def item(self, path):
        return self.w.node_items[self.w.dom.XPath(path).node.value]

    def edit(self, path, n, ok=True):
        with patch.object(QInputDialog, "getInt", return_value=(n, ok)) as prompt:
            self.w.tree.itemDoubleClicked.emit(self.item(path), PROGRESS)
            self.assertEqual(prompt.call_args.args[4:6], (0, 100))

    def test_weighted_progress_and_clipboard(self):
        self.w.open_file("examples/Progress.xml")
        self.assertEqual(self.item("/Project").text(PROGRESS), "50%")
        self.assertEqual(self.item("//Task[UID=10]").text(PROGRESS), "55%")
        self.assertEqual(self.item("//Task[UID=20]").text(PROGRESS), "65%")
        self.edit("//Task[UID=20]", 90, False)
        self.assertFalse(self.w.dirty)
        self.edit("//Task[UID=20]", 100)
        self.assertEqual(self.item("//Task[UID=20]").text(PROGRESS), "100%")
        self.assertEqual(self.item("/Project").text(PROGRESS), "60%")
        self.w.project_copy()
        clip = app.clipboard()
        self.assertIn('UID="20" PercentComplete="100"', clip.text())
        self.w.project_convert()
        self.assertIn("<PredecessorUID>20</PredecessorUID>", clip.text())
        before = self.w.dom.XML()
        bad = 'gantt\n%% <Task UID="20" PercentComplete="105"/>\nA :a, 2027-01-01, 2d'
        clip.setText(bad)
        self.w.project_convert()
        self.assertIn("PercentComplete", self.errors.pop())
        self.assertEqual(clip.text(), bad)
        self.assertEqual(self.w.dom.XML(), before)

    def test_weighting_edges(self):
        for dates, duration, expected in [
                ("<Start>2027-01-01</Start><Finish>2027-01-04</Finish>", "24h", 75),
                ("<Finish>2027-01-04</Finish>", "24h", None),
                ("<Duration>0d</Duration>", "0d", 50),
                ("<Duration>1w</Duration>", "7d", 50),
                ("<Duration>999ms</Duration>", "1ms", 99)]:
            dom = XmlCls(f"""<Project><Tasks>
              <Task>{dates}<PercentComplete>100</PercentComplete></Task>
              <Task><Duration>{duration}</Duration></Task>
            </Tasks></Project>""")
            self.assertEqual(progress(dom.XPath("/Project"))[0], expected)

    def test_journal_update_and_add(self):
        for name, start in (("template.xml", True), ("examples/PonziCoin.xml", False)):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "document.xml"
                path.write_bytes(Path(name).read_bytes())
                self.w.open_file(str(path))
                self.w.create_journal()
                task = "//Task[UID=2]"
                self.edit(task, 65)
                self.assertEqual(self.item(task).text(PROGRESS), "65%")
                self.w.undo_journal()
                self.assertEqual(self.item(task).text(PROGRESS), "0%")
                self.assertEqual(self.w.dom.XPath(f"boolean({task}/PercentComplete)", bool), start)
                self.w.redo_journal()
                self.assertEqual(self.item(task).text(PROGRESS), "65%")
                self.w.project_copy()
                self.assertNotIn("JID=", app.clipboard().text())
                self.assertNotIn("JRNL=", app.clipboard().text())
                self.w.save()
                self.w.open_file(str(path))
                self.assertEqual(self.item(task).text(PROGRESS), "65%")
