"use strict";
// Render markdown-it tokens first. Only fenced Mermaid Gantt blocks run through
// the diagram engine. No source text is interpolated into HTML or JS strings.
const output = document.querySelector("main");
let revision = 0;
function report(target, message) {
    target.className = "failure";
    target.textContent = String(message);
}
// Notes and reports share the same read-only Markdown rules. The note parser
// leaves fenced examples as code, including examples marked as Mermaid.
function markdownParser(breaks = false) {
    const parser = window.markdownit({ html: false, linkify: false, breaks });
    parser.renderer.rules.image = (tokens, i) =>
        parser.utils.escapeHtml(tokens[i].content || "Image omitted");
    return parser;
}

function renderText(target, parser, source) {
    target.innerHTML = parser.render(source);
    target.querySelectorAll("a").forEach(a => a.removeAttribute("href"));
    for (const item of target.querySelectorAll("li")) {
        const text = item.querySelector(":scope > p")?.firstChild || item.firstChild;
        if (text?.nodeType !== Node.TEXT_NODE || !/^\[[ xX]\]\s/.test(text.data)) continue;
        const box = document.createElement("input");
        box.type = "checkbox";
        box.disabled = true;
        box.checked = text.data[1] !== " ";
        text.data = text.data.slice(3);
        text.before(box);
        item.style.listStyle = "none";
    }
}

const dialog = document.querySelector("#notes");
const article = dialog.querySelector("article");
const sizeButton = dialog.querySelector("#note-size");
const previous = dialog.querySelector("#note-prev");
const next = dialog.querySelector("#note-next");
const noteParser = markdownParser(true);

function expandNotes(expand) {
    dialog.classList.toggle("expanded", expand);
    sizeButton.textContent = expand ? "Restore" : "Expand";
}
sizeButton.onclick = () => expandNotes(!dialog.classList.contains("expanded"));
dialog.querySelector("#note-close").onclick = () => dialog.close();
dialog.addEventListener("click", event => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
});

function showNote(notes, index) {
    const note = notes[index];
    dialog.querySelector("#note-kind").textContent = note.kind + " notes · UID " + note.uid;
    dialog.querySelector("#note-title").textContent = note.title;
    renderText(article, noteParser, note.body);
    article.scrollTop = 0;
    dialog.querySelector("footer").hidden = notes.length === 1;
    dialog.querySelector("#note-position").textContent = (index + 1) + " of " + notes.length;
    previous.disabled = index === 0;
    next.disabled = index === notes.length - 1;
    previous.onclick = () => showNote(notes, index - 1);
    next.onclick = () => showNote(notes, index + 1);
    if (!dialog.open) {
        expandNotes(false);
        dialog.showModal();
    }
}

// Each ProjectEdit comment describes the next non-comment row. Keep this
// lookup local to its figure since another chart may reuse every ID.
function attachNotes(figure, diagram) {
    if (!diagram.includes("Notes64")) return;
    const notes = [];
    const tasks = new Map();
    const sections = new Map();
    for (const element of figure.querySelectorAll("rect.task[data-id], text[data-id]")) {
        const id = element.dataset.id;
        const group = element.classList.contains("sectionTitle") ? sections : tasks;
        if (!group.has(id)) group.set(id, []);
        group.get(id).push(element);
    }
    const decoder = new TextDecoder("utf-8", {fatal: true});
    let pending = null;
    for (const line of diagram.split("\n")) {
        const row = line.trim();
        if (!row) continue;
        if (row.startsWith("%%")) {
            const tag = row.slice(2).trim();
            if (/^<Task\s/.test(tag)) {
                pending = null;
                if (tag.length <= 16384 && /^<Task\s[^<>]*\/>$/.test(tag) && /\sNotes64\s*=\s*["'][^"']/.test(tag))
                    pending = new DOMParser().parseFromString(tag, "application/xml").documentElement;
            }
            continue;
        }
        const meta = pending;
        pending = null;
        if (meta?.tagName !== "Task" || !/^[1-9]\d*$/.test(meta.getAttribute("UID"))) continue;
        const encoded = meta.getAttribute("Notes64");
        if (!encoded) continue;
        let body;
        try {
            const bytes = atob(encoded);
            if (btoa(bytes) !== encoded) continue;
            body = decoder.decode(Uint8Array.from(bytes, c => c.charCodeAt(0)));
        } catch {
            // A damaged annotation must not prevent the schedule from rendering.
            continue;
        }
        if (!body.trim()) continue;
        const summary = meta.getAttribute("Summary") === "1";
        let elements, title, kind;
        if (summary) {
            if (!/^section\s/.test(row)) continue;
            title = row.slice(7).trim();
            kind = "Section";
            elements = sections.get(title) || [];
        } else {
            // ProjectEdit always emits the Mermaid ID after any status flags.
            const task = /^([^:]+):\s*((?:(?:done|active|crit|milestone)\s*,\s*)*)([\w-]+)\s*,/.exec(row);
            if (!task) continue;
            elements = tasks.get(task[3]) || [];
            title = elements.find(el => el.localName === "text")?.textContent || task[1].trim();
            kind = task[2].includes("milestone") ? "Milestone" : "Task";
        }
        const index = notes.push({title, kind, body, uid: meta.getAttribute("UID")}) - 1;
        const open = () => showNote(notes, index);
        for (const element of elements) {
            // Mermaid merges repeated section titles. Open the first note on
            // the shared label and keep all of them in the chart's navigator.
            if (element.classList.contains("has-note")) continue;
            element.classList.add("has-note");
            element.addEventListener("click", open);
            if (element.localName !== "text") continue;
            element.setAttribute("tabindex", "0");
            element.setAttribute("role", "button");
            element.setAttribute("aria-haspopup", "dialog");
            element.setAttribute("aria-label", "Open notes for " + title);
            element.addEventListener("keydown", event => {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    open();
                }
            });
        }
    }
}

async function previewMarkdown(source) {
    if (dialog.open) dialog.close();
    previous.onclick = next.onclick = null;
    article.replaceChildren();
    const current = ++revision;
    output.dataset.state = "loading";
    output.className = "";
    output.textContent = "Rendering…";
    try {
        const parser = markdownParser();
        const diagrams = [];
        const code = parser.renderer.rules.fence;
        parser.renderer.rules.fence = (tokens, index, opts, env, renderer) => {
            const token = tokens[index];
            if (token.info.trim() !== "mermaid")
                return code(tokens, index, opts, env, renderer);
            diagrams.push(token.content);
            return '<figure aria-label="Gantt chart"></figure>';
        };
        renderText(output, parser, source);
        const figures = output.querySelectorAll("figure");
        if (diagrams.length) {
            mermaid.initialize({
                startOnLoad: false, securityLevel: "strict", suppressErrorRendering: true,
                theme: "base", fontFamily: "DejaVu Sans, sans-serif",
                themeVariables: {
                    primaryColor: "#c7e4e0", primaryTextColor: "#173e47",
                    primaryBorderColor: "#307c79", lineColor: "#8babb4",
                    sectionBkgColor: "#e2eff3", altSectionBkgColor: "#ffffff",
                    taskBkgColor: "#b0d9d4", taskBorderColor: "#287771",
                    activeTaskBkgColor: "#ffe0af", activeTaskBorderColor: "#ae5b10",
                    taskTextOutsideColor: "#172f41", taskTextColor: "#142f42",
                    titleColor: "#142f42", gridColor: "#96aeb5"
                },
                gantt: { barHeight: 24, barGap: 10, fontSize: 13, sectionFontSize: 13,
                         leftPadding: 116, rightPadding: 60, topPadding: 64 }
            });
        }
        for (const [i, diagram] of diagrams.entries()) {
            if (revision !== current) return;
            const figure = figures[i];
            try {
                if (!/^gantt[ \t]*(?:\n|$)/.test(diagram.trimStart()) ||
                    /^\s*(click\s|%%\{)/m.test(diagram))
                    throw Error("Only Gantt blocks without actions or configuration directives are supported.");
                const result = await mermaid.render("schedule" + current + "x" + i, diagram);
                if (revision !== current) return;
                figure.innerHTML = result.svg;
                attachNotes(figure, diagram);
            } catch (error) {
                report(figure, "Chart " + (i+1) + " could not be rendered.\n" + error.message);
            }
        }
        if (revision !== current) return;
        for (const figure of figures) separateSections(figure);
        output.dataset.state = output.querySelector(".failure") ? "error" : "ready";
        window.scrollTo(0, 0);
    } catch (error) {
        report(output, error.message);
        output.dataset.state = "error";
    }
}

// Mermaid draws one background rectangle per row and cycles section colours.
// Compare adjacent rows so a reused colour still starts a new group.
function separateSections(figure) {
    const rows = figure.querySelectorAll("svg rect.section");
    const bar = figure.querySelector("svg rect.task");
    if (!bar || !rows.length) return;
    // Center each background on its bar. Mermaid offsets the backgrounds
    // from the bars by a few pixels as the row gap changes.
    const top = bar.y.baseVal.value - (rows[0].height.baseVal.value - bar.height.baseVal.value) / 2;
    const offset = top - rows[0].y.baseVal.value;
    for (let i = 0; i < rows.length; ++i) {
        const row = rows[i];
        row.y.baseVal.value += offset;
        if (!i || row.getAttribute("class") === rows[i - 1].getAttribute("class")) continue;
        const rule = document.createElementNS(row.namespaceURI, "line");
        rule.setAttribute("class", "section-rule");
        rule.setAttribute("aria-hidden", "true");
        rule.setAttribute("x1", row.x.baseVal.value);
        rule.setAttribute("x2", row.x.baseVal.value + row.width.baseVal.value);
        rule.setAttribute("y1", row.y.baseVal.value);
        rule.setAttribute("y2", row.y.baseVal.value);
        row.parentNode.append(rule);
    }
}
