#!/usr/bin/env python3
"""A separate application derived from the XmlCls 1.x PyQt6 tree editor."""

from datetime import date
from html import escape
import os
import re
import sys
from pathlib import Path

from PyQt6.QtCore import QEvent, QIODevice, QSaveFile, Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QFontMetrics, QKeySequence, QPalette
from PyQt6.QtWidgets import QApplication, QFileDialog, QHeaderView, QInputDialog, QMessageBox, QStyledItemDelegate

HERE = Path(__file__).resolve().parent
XMLCLS = Path(os.getenv("XMLCLS_DIR", HERE.parent / "XmlCls")).expanduser().resolve()
sys.path.insert(0, str(XMLCLS))
from XmlCls import Error, Position, XmlCls, XmlElement, XmlNode
from XmlClsEdit import XmlClsEditor, ErrorPopup, XML_NODE_ROLE
from Mermaid import Mermaid

# WebEngine requires this flag before QApplication, even when imported on demand.
if not QApplication.instance():
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)


PROGRESS = 5
NOTE_LINK = XML_NODE_ROLE + 1
DAY = 86400000
UNITS = {"ms": 1, "s": 1000, "m": 60000, "h": 3600000, "d": DAY, "w": 7 * DAY}


def display_weight(task):
    """Nominal elapsed milliseconds for display. Leave scheduling to Mermaid."""
    length = task.XPath("normalize-space(Duration)", str)
    match = re.fullmatch(r"([0-9]{1,7})(ms|s|m|h|d|w)", length)
    if match:
        return int(match[1]) * UNITS[match[2]]
    try:
        start = date.fromisoformat(task.XPath("normalize-space(Start)", str))
        finish = date.fromisoformat(task.XPath("normalize-space(Finish)", str))
        return (finish - start).days * DAY if finish >= start else None
    except ValueError:
        return None


def valid_percent(value):
    return bool(re.fullmatch(r"0|[1-9][0-9]?|100", value))


def progress(node):
    """Compute from leaf tasks so summaries never count their children twice."""
    tasks = node.XPath(".//Task[not(Summary=1)]", list[XmlNode])
    if not tasks:
        return None, "No tasks"
    weighted = total = unweighted = 0
    for task in tasks:
        value = task.XPath("normalize-space(PercentComplete)", str) or "0"
        if not valid_percent(value):
            return None, "Invalid task percentage"
        weight = display_weight(task)
        if weight is None:
            return None, "A task needs Duration or both Start and Finish for weighting"
        total += weight
        weighted += weight * int(value)
        unweighted += int(value)
    if not total:
        return unweighted // len(tasks), "All durations are zero. Each task has equal weight."
    return weighted // total, "Weighted by nominal duration. Zero-duration tasks carry no weight."


class ProgressBar(QStyledItemDelegate):
    """Paint the label on the track so mouse events still reach the tree."""
    def paint(self, painter, option, index):
        label = index.data()
        if not label or not label.endswith("%"):
            return super().paint(painter, option, index)
        amount = int(label[:-1])
        painter.save()
        rect = option.rect.adjusted(6, 3, -6, -3)
        painter.fillRect(rect, QColor("#e5edf2"))
        fill = rect.adjusted(0, 0, 0, 0)
        fill.setWidth(rect.width() * amount // 100)
        painter.fillRect(fill, QColor("#72cfb7" if amount == 100 else "#96c8e9"))
        painter.setPen(QColor("#102e40"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()


class ProjectEditor(XmlClsEditor):
    """Reuse XmlClsEdit's selection, mutation, journal and file-watching code."""

    def __init__(self, filename=None):
        self.render_window = None
        self.mermaid = None
        super().__init__()
        self.resize(1210, 730)
        self.tree.setHeaderLabels(["Element", "Name or value", "UID", "Start / after", "Duration / finish", "% Complete"])
        self.tree.setItemDelegateForColumn(PROGRESS, ProgressBar(self.tree))
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column, width in [(0, 275), (2, 70), (3, 160), (4, 150), (PROGRESS, 138)]:
            self.tree.setColumnWidth(column, width)
        self.tree.setUniformRowHeights(True)
        self.tree.setIndentation(18)
        self.tree.setRootIsDecorated(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setSelectionBehavior(self.tree.SelectionBehavior.SelectRows)
        self.tree.setStyleSheet("QTreeView::item { padding: 4px 1px; }"
                                "QHeaderView::section { padding: 5px; font-weight: bold; }")
        self.tree.headerItem().setTextAlignment(0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.path_edit.setMinimumHeight(29)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setMouseTracking(True)
        self.tree.viewport().installEventFilter(self)
        self.tree.installEventFilter(self)
        self.name_click = QTimer(self)
        self.name_pressed = False
        self.name_click.setSingleShot(True)
        self.name_click.timeout.connect(self._open_task_note)
        self.tree.currentItemChanged.connect(self.name_click.stop)
        self.tree.itemDoubleClicked.connect(self.edit_value)
        self.tree.setFocus()
        self.statusBar().showMessage("Project → New to start   ·   Project → Convert to import a clipboard Gantt")
        if filename and Path(filename).suffix.lower() in (".md", ".markdown"):
            QTimer.singleShot(0, lambda: self.preview_file(Path(filename)))
        elif filename:
            self.open_file(filename)

    def _create_menus(self):
        super()._create_menus()
        self.save_as_action = QAction("Save &As…", self)
        self.save_as_action.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.save_as_action.triggered.connect(self.save_as)
        # XmlClsEdit keeps its File menu local to _create_menus().
        file_menu = next(a.menu() for a in self.menuBar().actions()
                         if a.menu() and self.save_action in a.menu().actions())
        actions = file_menu.actions()
        file_menu.insertAction(actions[actions.index(self.save_action) + 1], self.save_as_action)
        self.project_menu = self.menuBar().addMenu("&Project")
        for label, shortcut, tip, action in [
            ("&New", "Ctrl+N", "Insert the editable XML project template", self.project_new),
            ("&Copy", "Ctrl+Shift+C", "Copy the enclosing project as a Markdown Gantt block", self.project_copy),
            ("&Render", "Ctrl+R", "Preview this project locally or open a Markdown file", self.project_render),
            ("Con&vert", "Ctrl+Shift+V", "Convert clipboard Gantt to XML for Edit → Paste", self.project_convert),
            ("Task N&otes…", "Ctrl+Shift+N", "Add or edit notes for the selected task", self.project_notes),
        ]:
            item = QAction(label, self)
            item.setShortcut(shortcut)
            item.setStatusTip(tip)
            item.triggered.connect(action)
            self.project_menu.addAction(item)

    def _update_title(self):
        name = Path(self.filename).name if self.filename else "Untitled"
        self.setWindowTitle(f"{name}{'*' if self.dirty else ''} — ProjectEdit")
        self.save_as_action.setEnabled(bool(self.dom))

    def save_as(self):
        if not self.dom:
            return
        dialog = QFileDialog(self, "Save As", self.filename or "", "XML files (*.xml);;All files (*)")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix("xml")
        if dialog.exec():
            self._save_as(dialog.selectedFiles()[0])
        dialog.deleteLater()

    def _save_as(self, filename):
        target = Path(filename).resolve()
        if self.filename and target == Path(self.filename).resolve():
            self.save()
            return
        xml = self.dom.XML()
        if not xml or self.dom.err:
            self._error("Save As", self._dom_error())
            return
        journal = self.dom.XPath("string(/*/@JRNL)", str)
        if journal or self.dom.HasJournal():
            if journal and self.filename and target == (Path(self.filename).parent / journal).resolve():
                self._error("Save As", "Choose a different filename from the current journal.")
                return
            # Loading a copy with JRNL in XmlCls would reopen the source journal.
            # Strip bookkeeping from a detached snapshot, preserving document comments.
            from xml.dom.minidom import parseString
            from xml.parsers.expat import ExpatError
            try:
                snapshot = parseString(xml)
            except ExpatError as exc:
                self._error("Save As", str(exc))
                return
            with snapshot:
                root = snapshot.documentElement
                for key in ("JRNL", "STATE_JID"):
                    if root.hasAttribute(key):
                        root.removeAttribute(key)
                for node in snapshot.getElementsByTagName("*"):
                    if node.hasAttribute("JID"):
                        node.removeAttribute("JID")
                xml = snapshot.toxml()

        data = xml.encode("utf-8")
        output = QSaveFile(filename)
        if (not output.open(QIODevice.OpenModeFlag.WriteOnly) or
                output.write(data) != len(data) or not output.commit()):
            self._error("Save As", output.errorString())
            return
        # Rebind XmlCls's document URL as well as the window and file watcher.
        selection = self._selected_path()
        self.open_file(filename)
        self._restore_selection(selection)
        if journal:
            self.statusBar().showMessage("Saved without history. Use Journal → Create to start a new journal.")

    def _file_changed(self, filename):
        # Ignore a delayed notification from the previous file after Save As.
        if self.filename and Path(filename) == Path(self.filename):
            super()._file_changed(filename)

    def _add_node(self, parent, node):
        super()._add_node(parent, node)
        item = self.node_items[node.node.value]
        kind = item.text(0)
        if kind not in ("Project", "Task"):
            return
        item.setText(1, node.XPath("string(Name)", str))
        item.setText(2, node.XPath("string(UID)", str))
        summary = node.XPath("Summary = 1", bool)
        if kind == "Project" or summary:
            amount, tip = progress(node)
            item.setText(PROGRESS, "—" if amount is None else f"{amount}%")
            item.setToolTip(PROGRESS, tip)
            dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 128
            if kind == "Project":
                bg, fg = "#21475a", "#ffffff"
            else:
                bg, fg = ("#204743", "#baf4e5") if dark else ("#daefec", "#11564e")
            for col in range(self.tree.columnCount()):
                item.setBackground(col, QColor(bg))
                item.setForeground(col, QColor(fg))
                font = item.font(col)
                font.setBold(True)
                item.setFont(col, font)
        else:
            value = node.XPath("normalize-space(PercentComplete)", str) or "0"
            item.setText(PROGRESS, value + "%" if valid_percent(value) else "Invalid")
            item.setToolTip(PROGRESS, "Double-click to set completion from 0 to 100")
            links = [p.XPath("string(.)", str) for p in
                     node.XPath("PredecessorLink/PredecessorUID", list[XmlNode])]
            start = "After " + ", ".join(links) if links else node.XPath("string(Start)", str)
            item.setText(3, start)
            item.setText(4, node.XPath("string(Duration | Finish)", str))
            if node.XPath("Milestone = 1", bool):
                item.setText(1, "◆  " + item.text(1))
            if node.XPath("PercentComplete = 100", bool):
                font = item.font(1)
                font.setStrikeOut(True)
                item.setFont(1, font)

        if kind == "Task" and node.XPath("boolean(ancestor::Project)", bool):
            notes = node.XPath("string(Notes)", str)
            if notes.strip() and node.XPath("normalize-space(Name)", str):
                self._link_name(item, notes)
                for i in range(item.childCount()):
                    if item.child(i).text(0) == "Name":
                        self._link_name(item.child(i), notes)

    def _link_name(self, item, notes):
        item.setData(1, NOTE_LINK, True)
        font = item.font(1)
        font.setUnderline(True)
        item.setFont(1, font)
        dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 128
        item.setForeground(1, QColor("#8dd8ff" if dark else "#075da8"))
        item.setToolTip(1, "<qt>" + escape(notes).replace("\n", "<br>") + "</qt>")

    def eventFilter(self, watched, event):
        # Only the name text acts as a link. Leave the rest of the cell for selection.
        kind = event.type()
        if kind == QEvent.Type.MouseButtonDblClick:
            self.name_pressed = False
            self.name_click.stop()
        elif kind in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            if watched is not self.tree.viewport():
                return super().eventFilter(watched, event)
            pos = event.position().toPoint()
            index = self.tree.indexAt(pos)
            linked = index.column() == 1 and index.data(NOTE_LINK)
            if linked:
                width = QFontMetrics(index.data(Qt.ItemDataRole.FontRole)).horizontalAdvance(index.data())
                linked = pos.x() - self.tree.visualRect(index).left() <= width + 5
            if kind == QEvent.Type.MouseMove:
                watched.setCursor(Qt.CursorShape.PointingHandCursor if linked else Qt.CursorShape.ArrowCursor)
            elif kind == QEvent.Type.MouseButtonPress:
                self.name_click.stop()
                self.name_pressed = linked and not event.modifiers()
            elif (self.name_pressed and linked and event.button() == Qt.MouseButton.LeftButton and
                  not event.modifiers() and index == self.tree.currentIndex()):
                self.name_pressed = False
                # Allow double-clicking the XML Name field to rename as usual.
                delay = QApplication.doubleClickInterval() if self.tree.currentItem().text(0) == "Name" else 0
                self.name_click.start(delay)
        elif kind == QEvent.Type.KeyPress and not event.modifiers():
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.tree.currentIndex().data(NOTE_LINK):
                self._open_task_note()
                return True
        return super().eventFilter(watched, event)

    def _open_task_note(self):
        self.name_click.stop()
        item = self.tree.currentItem()
        if not item or not item.data(1, NOTE_LINK):
            return
        task = self.current_node().XPath("ancestor-or-self::Task[1]")
        try:
            from Render import NoteWindow
        except ImportError as exc:
            self._error("Task notes", str(exc))
            return
        NoteWindow(self, task.XPath("string(Name)", str), task.XPath("string(Notes)", str)).open()

    def populate_tree(self):
        self.name_pressed = False
        self.name_click.stop()
        self.tree.viewport().unsetCursor()
        super().populate_tree()
        if self.dom:
            for node in self.dom.XPath("//Project | //Tasks | //Task[Summary=1]", list[XmlNode]):
                self.node_items[node.node.value].setExpanded(True)
            for node in self.dom.XPath("//Project/Mermaid", list[XmlNode]):
                self.node_items[node.node.value].setExpanded(False)
            self.path_edit.clear()
            self.statusBar().showMessage("Double-click % Complete to edit   ·   Ctrl+Shift+N edits notes   ·   F2 edits XML   ·   Ctrl+R previews   ·   Ctrl+Shift+C copies Markdown")

    def _restore_selection(self, path):
        # Restoring a programmatic selection is unambiguous even with Ctrl down.
        self.tree.clearSelection()
        super()._restore_selection(path)

    def _journal_action(self, operation, *args):
        """XmlCls 1.0.0 exposes journal operations directly on the document."""
        if not self.dom or not self.dom.HasJournal():
            return
        self.cancel_cut()
        getattr(self.dom, operation)(*args)
        if self.dom.err:
            self.dom.err.publish()
            return
        self.populate_tree()
        self._set_dirty(True)
        self.refresh_journal_menu()

    def undo_journal(self):
        self._journal_action("Undo")

    def redo_journal(self):
        self._journal_action("Redo")

    def mark_release(self):
        note, accepted = self._journal_comment("Mark Release")
        if accepted:
            self._journal_action("MarkRelease", note)

    def mark_restore_point(self):
        note, accepted = self._journal_comment("Mark Restore Point")
        if accepted:
            self._journal_action("MarkRestorePoint", note)

    def edit_progress(self, task):
        """Update the sole scalar, preserving its journal identity if present."""
        fields = task.XPath("./PercentComplete", list[XmlNode])
        if len(fields) > 1:
            self._error("Progress", "Remove duplicate PercentComplete fields with F2.")
            return
        value = task.XPath("normalize-space(PercentComplete)", str)
        current = int(value) if valid_percent(value) else 0
        number, ok = QInputDialog.getInt(self, "Percent complete", task.XPath("string(Name)", str),
                                         current, 0, 100, 1)
        if not ok or str(number) == value:
            return
        path = task.GetPath()
        if fields:
            self._replace_scalar(fields[0], "PercentComplete", str(number))
        else:
            self._mutate(task, "Add", Position.Child, XmlElement,
                         XmlElement({}, "PercentComplete", str(number)))
        self._restore_selection(path)

    def project_notes(self):
        node = self.current_node()
        task = node.XPath("ancestor-or-self::Task[ancestor::Project][1]") if node else None
        if not task or len(self.tree.selectedItems()) != 1:
            self._error("Task notes", "Select one task or a field inside it.")
            return
        self.edit_notes(task)

    def edit_notes(self, task):
        fields = task.XPath("./Notes", list[XmlNode])
        if len(fields) > 1 or task.XPath("boolean(Notes/node()[not(self::text())])", bool):
            self._error("Task notes", "Use F2 to keep one plain-text Notes element per task.")
            return
        value = task.XPath("string(Notes)", str)
        text, ok = QInputDialog.getMultiLineText(self, "Task notes", task.XPath("string(Name)", str), value)
        if not ok or text == value:
            return
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", text):
            self._error("Task notes", "Notes contain a character that XML cannot store.")
            return
        if fields:
            self._replace_scalar(fields[0], "Notes", text)
        else:
            path = task.GetPath()
            self._mutate(task, "Add", Position.Child, XmlElement, XmlElement({}, "Notes", text))
            self._restore_selection(path + "/Notes")

    def edit_value(self, item, column):
        """Double-click a scalar to edit its value through XmlCls's journaled parse."""
        self.name_click.stop()
        if column == PROGRESS and item.text(0) in ("Project", "Task"):
            node = XmlNode(self.dom, item.data(0, XML_NODE_ROLE))
            if item.text(0) == "Task" and not node.XPath("Summary = 1", bool):
                self.edit_progress(node)
            else:
                self.statusBar().showMessage(item.toolTip(PROGRESS))
            return
        if item.text(0) == "Notes":
            node = XmlNode(self.dom, item.data(0, XML_NODE_ROLE))
            if node.XPath("boolean(parent::Task/ancestor::Project)", bool):
                self.edit_notes(node.XPath(".."))
                return
        if item.text(0) == "PercentComplete":
            node = XmlNode(self.dom, item.data(0, XML_NODE_ROLE))
            if node.XPath("boolean(parent::Task[not(Summary=1)]/ancestor::Project)", bool):
                self.edit_progress(node.XPath(".."))
                return
        if item.childCount():
            item.setExpanded(not item.isExpanded())
            return
        node = XmlNode(self.dom, item.data(0, XML_NODE_ROLE))
        if not node.XPath("boolean(ancestor::Project)", bool) or node.XPath("boolean(./comment()|./processing-instruction())", bool):
            self.direct_edit()
            return
        name, value = item.text(0), node.XPath("string(.)", str)
        text, ok = QInputDialog.getText(self, "Edit project value", name, text=value)
        if not ok or text == value:
            return
        self._replace_scalar(node, name, text)

    def _replace_scalar(self, node, name, text):
        path = node.GetPath()
        scratch = XmlCls("<Edit/>")
        element = XmlElement(node.Attributes(), name, text)
        result = scratch.XPath("/*").Add(Position.Child, XmlElement, element)
        if not result:
            self._error("Edit value", getattr(scratch.err, "msg", "Could not construct the XML element"))
            return
        self._mutate(node, "parse", result.XML())
        self._restore_selection(path)

    def _new_collection(self):
        self.cancel_cut()
        self.dom = XmlCls("<Projects/>")
        self.filename = None
        self._watch_file()
        self._set_dirty(False)
        self.populate_tree()
        self.refresh_journal_menu()
        self.tree.setCurrentItem(self.tree.topLevelItem(0))

    def project_new(self):
        try:
            template = (HERE / "template.xml").read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            self._error("Project template", str(exc))
            return
        # A template need only describe a Project. Validate its format on export.
        prototype = XmlCls("<Template/>")
        if ("<!DOCTYPE" in template or "\0" in template or
                not prototype.XPath("/*").Add(Position.Child, str, template) or
                not prototype.XPath("boolean(/Template/Project[Tasks] and count(/Template/*)=1)", bool)):
            self._error("Project template", "Expected one Project with a Tasks element.")
            return
        if not self.dom:
            self._new_collection()
        if self.dom.XPath("boolean(/Projects)", bool):
            parent = self.dom.XPath("/Projects")
        elif self.dom.XPath("boolean(/Project)", bool):
            # A single-Project document has no parent for a second project.
            if not self._confirm_discard():
                return
            self._new_collection()
            parent = self.dom.XPath("/Projects")
        else:
            parent = self.current_node() or self.dom.XPath("/*")
            if parent.XPath("boolean(ancestor-or-self::Project)", bool):
                parent = parent.XPath("ancestor-or-self::Project[1]/..")
        self._mutate(parent, "Add", Position.Child, str, template)
        self._restore_selection(parent.GetPath() + "/Project[last()]")

    def _mermaid(self, operation):
        """Load the Gantt adapter only when an operation needs it."""
        if self.mermaid is None:
            try:
                self.mermaid = Mermaid()
            except OSError as exc:
                self._error(operation, f"{exc}\nRun make in {HERE}.")
        return self.mermaid

    def _selected_project(self, operation):
        """Resolve the shared XML input for project exporters."""
        if not self.dom:
            self._error(operation, "Open a project or use Project → New.")
            return
        projects = self.dom.XPath("//Project", list[XmlNode])
        if len(projects) != 1:
            node = self.current_node()
            projects = node.XPath("ancestor-or-self::Project[1]", list[XmlNode]) if node else []
        if len(projects) != 1 or len(self.tree.selectedItems()) > 1:
            self._error(operation, "Select a single Project or one of its descendants.")
            return
        return projects[0]

    def _project_markdown(self, operation):
        node = self._selected_project(operation)
        if not node:
            return
        adapter = self._mermaid(operation)
        if not adapter:
            return
        text = adapter.Copy(node.XML())
        if not text:
            self._error(operation, adapter.err)
            return
        return text

    def project_render(self):
        text = self._project_markdown("Project Render") if self.dom else None
        if self.dom and not text:
            return
        self.preview_file(markdown=text)

    def preview_file(self, path=None, markdown=None):
        if self.render_window is None:
            try:
                from Render import RenderWindow
            except ImportError as exc:
                self._error("Project Render", f"{exc}\nInstall the dependencies with python3 -m pip install -r requirements.txt")
                return
            self.render_window = RenderWindow(self)
        if path is not None:
            self.render_window.load_markdown(path)
        elif markdown is not None:
            self.render_window.show_markdown(markdown)
        else:
            self.render_window.open_markdown()

    def project_copy(self):
        text = self._project_markdown("Project Copy")
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.statusBar().showMessage("Copied a fenced Mermaid Gantt. Paste it into Markdown.")

    def project_convert(self):
        clipboard = QApplication.clipboard()
        adapter = self._mermaid("Project Convert")
        if not adapter:
            return
        xml = adapter.Convert(clipboard.text())
        if not xml:
            self._error("Project Convert", adapter.err)
            return
        clipboard.setText(xml)
        self.tree.setFocus()
        self.statusBar().showMessage("Project XML copied. Use Edit → Paste in a blank window or on a Projects container.")

    def paste_xml(self, pos):
        """A fresh window can accept a converted Project before the first New."""
        xml = QApplication.clipboard().text().strip()
        if pos == Position.Child and not self.cut_node and xml.startswith("<Project>"):
            if not self.dom:
                self._new_collection()
            if not self.current_node() and self.dom.XPath("boolean(/Projects)", bool):
                self.tree.setCurrentItem(self.tree.topLevelItem(0))
            node = self.current_node()
            if node and node.XPath("boolean(ancestor-or-self::Project)", bool):
                self._error("Paste Project", "Select the Projects container to insert a sibling project, or paste in a fresh window.")
                return
        super().paste_xml(pos)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("ProjectEdit")
    Error.publisher = ErrorPopup
    try:
        window = ProjectEditor(sys.argv[1] if len(sys.argv) > 1 else None)
    except OSError as exc:
        QMessageBox.critical(None, "ProjectEdit", f"{exc}\nRun make in {HERE}.")
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
