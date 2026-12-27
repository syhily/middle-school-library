.DEFAULT_GOAL := all

PYTHON ?= python3
PASSES ?= 3
COMPRESS ?= 1
PORT ?= 8765
JOBS ?= $(shell nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo 4)
FIGCACHE ?= 1

BOOK_IDS := 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 43 44 45 46 47 48

BUILD_FLAGS := --passes $(PASSES) --jobs $(JOBS) $(if $(filter 0,$(COMPRESS)),--no-compress,) $(if $(filter 0,$(FIGCACHE)),--no-figcache,)

.PHONY: all list clean review help $(BOOK_IDS) 1 2 3 4 5 6 7 8 9

all: $(BOOK_IDS)

$(BOOK_IDS):
	@$(PYTHON) scripts/build/build_book.py $@ $(BUILD_FLAGS)

1: 01
2: 02
3: 03
4: 04
5: 05
6: 06
7: 07
8: 08
9: 09

list:
	@$(PYTHON) -c "import json; [print(f\"{b['id']}  {b['title']}  ({b['pages']} pages)\") for b in json.load(open('books.json', encoding='utf-8'))]"

clean:
	rm -rf build output

review:
	@$(PYTHON) scripts/tools/review/server.py --port $(PORT) $(if $(NO_BROWSER),--no-browser,)

help:
	@echo "Usage (books numbered 01-48 in catalog order, then remaining books; see CATALOG.md):"
	@echo "  make 01          Build book 01 (思维的技巧, catalog serial 010) -> output/01.pdf"
	@echo "  make 02          Build book 02 (怎样列方程解应用题, catalog serial 150); 1..9 alias 01..09"
	@echo "  make 01 02 48    Build several specific books"
	@echo "  make all         Build all 48 books (default target; 'make -j8 JOBS=4 all' to run books in parallel)"
	@echo "  make list        List all book IDs, titles and typeset page counts"
	@echo "  make clean       Remove build/ and output/ directories (also drops the TikZ figure cache in build/*/figcache)"
	@echo "  make review      Start the side-by-side review tool (original_pdfs/<id>.pdf vs output/<id>.pdf) and open the browser"
	@echo "Options: PASSES=3 COMPRESS=1 PYTHON=python3 PORT=8765 NO_BROWSER=1 JOBS=<n> FIGCACHE=1"
	@echo "  PASSES    maximum xelatex passes; xelatex reruns only until .aux/.toc/.out are stable (normally 2 passes)"
	@echo "  JOBS      parallel xelatex processes used to pre-render TikZ figures (default: CPU count)"
	@echo "  FIGCACHE  1 = reuse pre-rendered TikZ figure PDFs from build/<id>/figcache (re-rendered only when changed); 0 = always typeset inline"
