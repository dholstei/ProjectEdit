"""Thin UTF-8 bridge to libMermaid.so. Errors never replace clipboard data."""
from ctypes import CDLL, c_char_p
from pathlib import Path


class Mermaid:
    def __init__(self):
        self.lib = CDLL(str(Path(__file__).resolve().with_name("libMermaid.so")))
        for function in (self.lib.Mermaid_Copy, self.lib.Mermaid_Convert):
            function.argtypes = [c_char_p]
            function.restype = c_char_p
        self.lib.Mermaid_Error.argtypes = []
        self.lib.Mermaid_Error.restype = c_char_p
        self.err = ""

    def _run(self, function, text: str) -> str:
        self.err = ""
        if "\0" in text:
            self.err = "Embedded NUL in clipboard or project."
            return ""
        data = function(text.encode("utf-8"))
        if data is None:
            self.err = self.lib.Mermaid_Error().decode("utf-8", "replace")
            return ""
        return data.decode("utf-8")

    def Copy(self, project_xml: str) -> str:
        return self._run(self.lib.Mermaid_Copy, project_xml)

    def Convert(self, gantt: str) -> str:
        return self._run(self.lib.Mermaid_Convert, gantt)
