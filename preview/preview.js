"use strict";
// Render markdown-it tokens first. Only fenced Mermaid Gantt blocks run through
// the diagram engine. No source text is interpolated into HTML or JS strings.
const output = document.querySelector("main");
let revision = 0;
function report(target, message) {
    target.className = "failure";
    target.textContent = String(message);
}
async function previewMarkdown(source) {
    const current = ++revision;
    output.dataset.state = "loading";
    output.className = "";
    output.textContent = "Rendering…";
    try {
        const parser = window.markdownit({ html: false, linkify: false });
        const diagrams = [];
        const code = parser.renderer.rules.fence;
        parser.renderer.rules.fence = (tokens, index, opts, env, renderer) => {
            const token = tokens[index];
            if (token.info.trim() !== "mermaid")
                return code(tokens, index, opts, env, renderer);
            diagrams.push(token.content);
            return '<figure aria-label="Gantt chart"></figure>';
        };
        parser.renderer.rules.image = (tokens, i) =>
            parser.utils.escapeHtml(tokens[i].content || "Image omitted");
        output.innerHTML = parser.render(source);
        // Links in a preview are for reading, never for navigation.
        output.querySelectorAll("a").forEach(a => a.removeAttribute("href"));
        // Show Markdown task lists as read-only checkboxes.
        for (const item of output.querySelectorAll("li")) {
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
                gantt: { barHeight: 24, barGap: 6, fontSize: 13, sectionFontSize: 13,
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
            } catch (error) {
                report(figure, "Chart " + (i+1) + " could not be rendered.\n" + error.message);
            }
        }
        if (revision !== current) return;
        output.dataset.state = output.querySelector(".failure") ? "error" : "ready";
        window.scrollTo(0, 0);
    } catch (error) {
        report(output, error.message);
        output.dataset.state = "error";
    }
}
