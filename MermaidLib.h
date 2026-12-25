#pragma once
#ifdef __cplusplus
extern "C" {
#endif

/* UTF-8. Returned strings are borrowed until the next conversion on this thread.
   A null result leaves an explanation in Mermaid_Error(). */
const char* Mermaid_Copy(const char* project_xml);
const char* Mermaid_Convert(const char* markdown);
const char* Mermaid_Error(void);

#ifdef __cplusplus
}
#endif
