# ProjectEdit

Edit a project as an XML tree, preview the schedule locally and copy a Gantt chart directly into Markdown. Mermaid is the first supported interchange format. The included PonziCoin example has five collapsible phases, eleven tasks and six milestones.

![ProjectEdit showing task and summary completion](examples/Progress.png)

## Build on Linux

Use sibling checkouts of ProjectEdit, [XmlCls](https://github.com/dholstei/XmlCls) and [cpp-base64](https://github.com/ReneNyffenegger/cpp-base64). The Makefile accepts XmlCls 1.x. This release was tested with XmlCls 1.0.0 at `4f33613fd14872a33c3ac1733b3f62c47b6b9d32`.

Install a C++17 compiler, GNU Make, binutils, pkg-config, libxml2 and OpenSSL development packages, Python 3.10+, PyQt6 and PyQt6-WebEngine. The preview uses the packaged browser libraries and needs no Node.js server or CDN. From the ProjectEdit directory run the following commands.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
make -j2 test
make run FILE=examples/PonziCoin.xml
```

Both requirements files ask pip to use prebuilt wheels only. On x86-64 Linux with glibc 2.28, the WebEngine 6.140.1 wheel requires a newer glibc (2.34). Allowing source archives can lead pip into a Qt build that fails during metadata preparation at `qmake`.

To keep PyQt6 6.7.1 on Python 3.11, substitute these installation steps inside the virtual environment. This compatibility set pairs WebEngine 6.7.0 with matching Qt and WebEngine 6.7.3 runtimes.

```bash
python3 -m pip install -r requirements-qt67.txt
python3 -m pip check
```

For an empty window, use `make run` or `python3 ProjectEdit.py` after building. If your checkouts are elsewhere, export the paths before building and running.

```bash
export XMLCLS_DIR="$HOME/Repos/XmlCls"
export BASE64_DIR="$HOME/Repos/cpp-base64"
make -j2 test
make run
```

The build delegates XmlCls.a and libXmlCls.so to their own Makefile. It logs status to the console, Install.log and syslog when available. Set `V=1` for command traces or `LOG=build.log` to choose another log. Use `make clean` when switching between dependency trees. Clean removes only local build products.

## First five minutes

Use **File → Save As** (**Ctrl+Shift+S**) to turn an edited template into a separate project. For example, open `template.xml`, edit the project name, then save as `PonziServer.xml`. The editor switches to the new file and subsequent **Ctrl+S** saves go there. Choosing a different filename copies all current edits and leaves the original file in place. Journal history stays with the original. Use **Journal → Create** on the copy to start its own history.

| Project menu | Shortcut | Result |
|---|---|---|
| New | Ctrl+N | Insert [template.xml](template.xml). Customize that file to change the starting plan. |
| Copy | Ctrl+Shift+C | Put one complete fenced Mermaid block on the clipboard. Paste directly into a Markdown file. |
| Render | Ctrl+R | Open a read-only preview of the selected project, including unsaved changes. With no XML open, choose a Markdown file. |
| Convert | Ctrl+Shift+V | Replace a bare Gantt or a single fenced Mermaid block on the clipboard with one Project XML element. The open document stays unchanged. |
| Task Notes | Ctrl+Shift+N | Add or edit multiline notes for the selected task, milestone or summary. |

1. Choose **Project → New**. Expand the prototype task and double-click its Duration value. Change `5d` to `8d`. Press **Ctrl+R** to see the dependent tasks move.
2. Select any field in that project and choose **Project → Copy**. Paste into Markdown. The clipboard already includes the opening and closing fences. **Edit → Copy** still copies ordinary XML.
3. Copy the chart from Markdown and choose **Project → Convert**. Select the top-level **Projects** container and use **Edit → Paste** (Ctrl+V). A second project appears alongside the first. In an empty window Ctrl+V creates the container for you. Invalid input leaves both the document and clipboard intact.
4. Use **File → Save** to name the document. Use **Journal → Create** after saving if you want journaled changes. F2 opens the original direct XML editor for larger edits.

A standalone `<Project>` file also opens directly. In this case **New** starts a new collection after checking for unsaved edits. Inside another XML document **New** inserts a project under the selected container. In a collection select a single project or one of its descendants to export it. To keep a standalone project intact while importing another one, use a second empty window.

Try the [PonziCoin XML](examples/PonziCoin.xml) with **Project → Copy** and compare with [the original chart](examples/PonziCoin.md). The included tests check byte-for-byte equality for this example.

## Task notes

Keep `Name` short for the Gantt chart. Use the optional `Notes` child of a `Task` for instructions, acceptance criteria or open questions. For example, the prototype task can include these two fields.

```xml
<Name>Build prototype</Name>
<Notes>Record startup time with the default settings.
Attach the log and flag any run over 30 seconds.</Notes>
```

Double-click **Notes** in a new project to open the multiline editor. In an existing project, select a task or one of its fields and press **Ctrl+Shift+N**. The first saved entry adds the node if needed. Click a blue underlined task name to read its Markdown notes. This works directly in the tree, including when a schedule is incomplete. Double-click the XML `Name` value to rename the task. Journal undo and redo cover both adding and editing notes.

Each task accepts one `Notes` element containing plain text or Markdown. The editor escapes XML characters for you. **Project → Copy** stores the UTF-8 text in the task's Mermaid comment as a Base64 `Notes64` attribute. **Project → Convert** restores the text and line breaks. The chart leaves notes out of the labels, but **anyone with the Markdown source can recover them**. The existing 16 KiB limit per Markdown line includes the encoded note and other task metadata.

### Read notes on the Gantt chart

Open [the PonziServer example](examples/Notes.xml) with `make run FILE=examples/Notes.xml` and press **Ctrl+R**. Click **Verify startup** or its bar to read the checklist and command. Underlined labels identify tasks, milestones and sections with notes. You can also use **Tab** and **Enter** or **Space**.

Use **Previous** and **Next** to browse in source order, **Expand** for a larger view and **Esc** to return to the chart. If Mermaid combines sections with the same name, their shared label opens the first note. The other notes remain available through **Next**.

Notes preserve line breaks and support Markdown formatting, tables, read-only checklists and code blocks. To edit a note, use **Ctrl+Shift+N** in the tree and refresh the preview. The dialog also works when you open exported Markdown in ProjectEdit with the `Notes64` comments intact. Other Mermaid viewers ignore these comments.

## Tracking completion

Open the demonstration with `make run FILE=examples/Progress.xml`. Double-click a leaf task's **% Complete** bar to enter a whole number from 0 through 100. You can also edit its `PercentComplete` element. A missing field displays as zero. The first edit adds the element through XmlCls, including when you explicitly choose zero. When journaling is enabled, both insertion and subsequent edits support undo and redo.

The project and section bars are read-only. Each uses the sum of duration times percentage divided by the sum of durations across its leaf tasks, rounded down. In the sample, three five-day tasks at 100%, 65% and 0% give Development 55%. Adding 36 hours of review work at 0% gives the project 50%.

- Weights use elapsed time with 24-hour days and seven-day weeks. Calendar exclusions affect Mermaid's scheduling only.
- Explicit Start and Finish dates use their elapsed difference. A Finish without a known Start gives an em dash on the affected summaries.
- Zero-duration milestones carry no weight. If all durations are zero, the bar shows the unweighted mean.

### Keeping XML data in Markdown

**Project → Copy** inserts a standalone XML comment line immediately above each task and section in the Mermaid source. For example, a task already marked active produces the following pair.

```text
    %% <Task UID="20" PercentComplete="65"/>
    Build renderer :active, render, after editor, 5d
```

**Keep each comment with its row when editing or moving tasks.** Mermaid ignores the comment. **Project → Convert** reads it through XmlCls, retains the original UID and percentage and resolves links by Mermaid ID. Copy the Markdown source, including the comments, when converting back. A screenshot or rendered SVG cannot recover those values.

- Partial progress supplies `active` unless the XML explicitly sets `Active` to zero. A completed task uses `done`. The Gantt itself shows status. The editor's bars show exact percentages.
- `AutoActive`, `AutoID` and `AutoDate` distinguish generated defaults from explicitly stored XML fields. Section comments carry `Summary="1"`. Missing fields and explicit zeroes stay distinct.
- Without comments, import assigns unused positive UIDs. A bare `done` means 100%. A bare `active` means active with no known percentage. Invalid metadata, duplicate UIDs and contradictory values such as `done` with 65% stop conversion and leave the clipboard intact.
- Round trips preserve supported project field values and link order. Formatting, surrounding whitespace, scalar field order, journal attributes, arbitrary comments and Markdown prose are outside that guarantee. Unsupported fields are rejected on export.

Compare [Progress.xml](examples/Progress.xml) with [Progress.md](examples/Progress.md). The task name “Gantt renderer” begins with a reserved word. Its initial letter appears as `#71;` in the chart source and as G in both the preview and the recovered XML.

## Project → Render

![Project preview showing the five PonziCoin phases](examples/Preview.png)

**Copy** and **Render** use the same C++ export. Render opens a separate window and leaves the clipboard, XML file and journal alone. Keep it open beside the editor. Press **Ctrl+R** in the editor after each change to show the current project. The **Markdown** button shows the exact source. **Preview** returns to the rendered page. Use **−**, **100%** and **+** to adjust the scale.

To read a complete report, choose **Open .md…** in the preview or launch it directly.

```bash
make run FILE=examples/PonziCoin.md
```

**Refresh** or **Ctrl+R** inside the preview updates its current source. For a Markdown file this rereads the file from disk. For a project it reads the editor selection. Opening a report leaves the XML tree in place. Markdown files are read-only UTF-8 documents up to 4 MiB.

The local renderer handles headings, tables, task lists, code and multiple fenced Mermaid Gantt charts. It displays HTML as text, substitutes image descriptions for images, blocks navigation and restricts page requests to the packaged files. Unsupported chart types or actions show an error at the chart. Local styling and Mermaid versions can differ from GitHub.

## XML conventions

The format borrows field names from [Microsoft Project task XML](https://learn.microsoft.com/en-us/office-project/xml-data-interchange/task-elements-and-xml-structure?view=project-client-2016). It is an editable subset tailored to [Mermaid Gantt](https://mermaid.js.org/syntax/gantt.html), with no MSPDI import or export guarantee.

- A `Project` holds the chart title in `Name`, display options in `Mermaid` and rows in `Tasks`. The outer `Projects` collection exists only in the editor.
- A summary task has `Summary` set to `1` and contains its own `Tasks`. This nesting represents one collapsible Mermaid section. Ordinary tasks may precede the first section. Each section must contain a task.
- Give every task, including each summary, a unique positive numeric `UID`. Set `MermaidID` to a unique ASCII identifier made of letters, digits, underscores or hyphens. The default is `t` plus the UID. UIDs are local to the project. Annotated imports preserve them, even when they are nonconsecutive.
- Use a `Start` date in YYYY-MM-DD format or one `PredecessorLink` per dependency. Its `PredecessorUID` must identify an earlier leaf task. Link by UID and you can change the predecessor's MermaidID in one place. An omitted start follows the previous task.
- Supply either `Duration` in Mermaid units such as `5d`, `8h` or `2w`, or an explicit ISO `Finish`. A milestone normally has `Milestone` set to `1` and `Duration` set to `0d`.
- Use 0 or 1 for `Critical`, `Active` and `Milestone`. Use integers from 0 through 100 for `PercentComplete`. Omit unused fields.
- Double-click scalar fields to edit them. For structural changes use Add, F2 or the regular XML clipboard commands. When duplicating a task, change its UID and MermaidID before export.

```xml
<Project>
  <Name>Prototype</Name>
  <Tasks>
    <Task>
      <UID>1</UID>
      <Name>Build</Name>
      <Start>2027-01-04</Start>
      <Duration>5d</Duration>
      <PercentComplete>65</PercentComplete>
    </Task>
    <Task>
      <UID>2</UID>
      <Name>Review</Name>
      <PredecessorLink><PredecessorUID>1</PredecessorUID></PredecessorLink>
      <Milestone>1</Milestone>
      <Duration>0d</Duration>
    </Task>
  </Tasks>
</Project>
```

## Conversion scope

Mermaid Gantt is the first converter. The converter accepts the title, dateFormat YYYY-MM-DD, axisFormat, tickInterval, todayMarker, excludes, includes and weekday options before the tasks. It normalizes whitespace and directive order. It reads ProjectEdit annotations and discards other comments and surrounding prose. Keep the original Markdown when importing. The chart renderer handles the calendar and visual layout.

Use one line per task. Avoid colons in task labels, semicolons, embedded fences and inline comments. Use earlier predecessors and integer durations. Other diagram types, front matter, click actions, custom date formats, nested sections and `until` are outside this first version. The converter performs a subset of Mermaid validation. Check the final document on your Markdown host before publishing.

## Implementation

[ProjectEdit.py](ProjectEdit.py) subclasses [XmlClsEditor](https://github.com/dholstei/XmlCls/blob/4f33613fd14872a33c3ac1733b3f62c47b6b9d32/XmlClsEdit.py). The base editor stays in XmlCls. This repository supplies the Project menu, tree summaries and scalar editing. The journal actions use XmlCls 1.0.0's document methods. Open trusted project files, since XmlCls can open a journal declared by an XML root.

- `Mermaid.a` supplies the C++17 class in `Mermaid.h`. `Copy(XmlNode)` exports a live Project node. The string overload imports a detached snapshot under a temporary root. `Convert()` constructs nodes with XmlDoc, XmlNode and XmlElement. Check `err` before consuming a result.
- `libMermaid.so` exposes `Mermaid_Copy`, `Mermaid_Convert` and `Mermaid_Error`. Returned UTF-8 strings are borrowed until the next conversion on the same thread. The boundary passes strings only.
- `Mermaid.py` is the ctypes bridge. The C++ class owns the mapping. Qt owns the clipboard and the open document. Neither conversion invokes an online service.
- [Render.py](Render.py) embeds Qt WebEngine. [preview.js](preview/preview.js) uses markdown-it for the document and Mermaid for the SVG charts. [Vendor sources and checksums](preview/vendor/README.md) identify both local builds.
- `make test` runs C++ tests and offscreen PyQt6 tests. These use Qt's offscreen clipboard and the actual WebEngine page. Run as a regular user with Chromium sandbox support.

## Adding formats

The editor owns the XML tree and selects a Project node independently of the output format. It loads the Mermaid C ABI on demand for Gantt export and conversion. Existing files retain the optional `Mermaid` options and task `MermaidID` fields. The project uses numeric UIDs for its links.

A future Microsoft Project CSV adapter can read the same Project node through XmlCls. Define the target column mapping and test a sample import and export in Microsoft Project before committing to duration units, dependency IDs and summary rows. CSV and full Microsoft Project XML interchange remain future work.
