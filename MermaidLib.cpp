#include "Mermaid.h"
#include "MermaidLib.h"

namespace {
thread_local std::string result, message;

const char* Translate(const char* text, bool copy) noexcept
{
    try {
        Mermaid m;
        message.clear();
        result = copy ? m.Copy(std::string(text ? text : "")) : m.Convert(text ? text : "");
        if (!m.err && !result.empty()) return result.c_str();
        message = m.err.msg;
        if (!m.err.data.empty()) message += "\n" + m.err.data;
    } catch (...) {
        return nullptr;  // Keep allocation and library failures inside the C boundary.
    }
    return nullptr;
}
}

extern "C" const char* Mermaid_Copy(const char* xml) { return Translate(xml, true); }
extern "C" const char* Mermaid_Convert(const char* text) { return Translate(text, false); }
extern "C" const char* Mermaid_Error(void)
{
    return message.empty() ? "Mermaid conversion could not complete." : message.c_str();
}
