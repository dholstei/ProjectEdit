# ProjectEdit | C++ Gantt converter, shared C ABI and PyQt6 XML editor
# make             Build Mermaid.a and libMermaid.so
# make test        Check both libraries and run the offscreen editor and preview tests
# make run         Open the editor (optional FILE=plan.xml or report.md)
# make clean       Remove local build products only

XMLCLS_DIR ?= ../XmlCls
BASE64_DIR ?= $(abspath $(XMLCLS_DIR)/../cpp-base64)
PYTHON ?= python3
LOG ?= Install.log
export XMLCLS_DIR
CXXFLAGS ?= -O2 -Wall -Wextra -Wpedantic
XML_FLAGS := $(shell pkg-config --cflags libxml-2.0)
CPPFLAGS += -isystem $(XMLCLS_DIR) -isystem $(BASE64_DIR) $(XML_FLAGS)
XMLCLS_STATIC := $(XMLCLS_DIR)/XmlCls.a
LDLIBS += $(XMLCLS_STATIC) $(shell pkg-config --libs libxml-2.0) -lcrypto
SOFLAGS := -shared -Wl,-z,defs,--version-script=Mermaid.map

# Keep diagnostics intact, including when running multiple jobs.
ifneq ($(wildcard /dev/log),)
LOGGER ?= logger --tag "$$tag" -- "$$message" || :
endif
define step
@log_step() { \
 tag="ProjectEdit/$(@F): $$(date -u +%FT%TZ)"; message="--- $(1): $$1 ---"; \
 printf '[%s] %s\n' "$$tag" "$$message" | tee -a "$(LOG)"; $(if $(LOGGER),$(LOGGER);) \
}; log_step Starting; \
if ( $(if $(filter 1,$(V)),set -x;) $(2) ); then log_step Success; \
else rc=$$?; log_step "FAILURE! (exit $$rc)" >&2; exit $$rc; fi
endef
ifneq ($(findstring n,$(firstword -$(MAKEFLAGS))),)
step = $(2)
endif

.PHONY: all test run clean foundation
all: Mermaid.a libMermaid.so

# Allow XmlCls to own the base64 build. Require its versioned API.
foundation:
	$(call step,Check XmlCls checkout in $(XMLCLS_DIR),test -f "$(XMLCLS_DIR)/XmlClsVersion.h" && test -f "$(XMLCLS_DIR)/XmlClsEdit.py" || { echo "Point XMLCLS_DIR at an XmlCls 1.x checkout." >&2; exit 1; })
	+$(call step,Build XmlCls C++ and C libraries,$(MAKE) -C "$(XMLCLS_DIR)" XmlCls.a libXmlCls.so BASE64_DIR="$(abspath $(BASE64_DIR))" INCLUDES="-I. -I$(abspath $(BASE64_DIR)) $(XML_FLAGS)" LOG="$(abspath $(LOG))")
	$(call step,Check XmlCls version 1.0.0 to below 2.0.0,PYTHONPATH="$(abspath $(XMLCLS_DIR))" $(PYTHON) -c 'from XmlCls import XmlCls; import sys; v=XmlCls.Version(); print("XmlCls",v); sys.exit(0 if v.startswith("1.") else "Require XmlCls 1.x")')

$(XMLCLS_STATIC): foundation
	@test -f "$@"

Mermaid.o: Mermaid.cpp Mermaid.h $(XMLCLS_DIR)/XmlCls.h $(XMLCLS_DIR)/XmlClsVersion.h $(XMLCLS_DIR)/Error.h $(BASE64_DIR)/base64.h
MermaidLib.o: MermaidLib.cpp MermaidLib.h Mermaid.h $(XMLCLS_DIR)/XmlCls.h $(XMLCLS_DIR)/XmlClsVersion.h $(XMLCLS_DIR)/Error.h
Mermaid.o MermaidLib.o: | foundation
	$(call step,Compile $< into $@,$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++17 -fPIC -c $< -o $@)

Mermaid.a: Mermaid.o
	$(call step,Archive $^ into C++ library $@,$(AR) rcs $@ $^)

libMermaid.so: MermaidLib.o Mermaid.a Mermaid.map $(XMLCLS_STATIC)
	$(call step,Link C ABI $@ with Mermaid.a and XmlCls.a,$(CXX) $(LDFLAGS) $(SOFLAGS) -o $@ MermaidLib.o Mermaid.a $(LDLIBS))

test_cpp: tests/test_cpp.cpp Mermaid.a $(XMLCLS_STATIC)
	$(call step,Link C++ tests,$(CXX) $(CPPFLAGS) $(CXXFLAGS) -I. -std=c++17 -o $@ $< Mermaid.a $(LDFLAGS) $(LDLIBS))

test: all test_cpp
	$(call step,Run C++ round trips,./test_cpp)
	$(call step,Run PyQt6 editor and Markdown preview tests,QT_QPA_PLATFORM=offscreen $(PYTHON) -m unittest discover -s tests -v)
run: all
	@$(PYTHON) ProjectEdit.py $(if $(FILE),"$(FILE)")
clean:
	$(call step,Clean Mermaid build products,rm -f Mermaid.o MermaidLib.o Mermaid.a libMermaid.so test_cpp)
