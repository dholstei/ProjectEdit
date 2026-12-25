#pragma once

#include "XmlCls.h"

/** @brief Translate one small, tree-oriented Project into a Markdown Gantt block and back.
 * Empty output means failure. Inspect err before touching the clipboard.
 */
class Mermaid {
public:
    Error err;
    std::string Copy(XmlNode project);
    std::string Copy(const std::string& projectXML);
    std::string Convert(const std::string& clipboard);
};
