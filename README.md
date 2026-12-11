# Textbook figures

This is step 1 of a video-course pipeline. It reads one textbook PDF and writes the figures the later steps are allowed to use.

A later model should not invent or attach pictures. It should choose from this catalog: match the lesson sentence to `placement_hint`, `tags`, and `caption`, then use that file. Margin art is stored separately and marked `not-a-lesson-figure`.

The extraction logic is a Python library. The small web page only calls that library, so it can be copied into another stack or run as a command.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m pdf_image_catalog sample -o examples/sample-textbook.pdf
python -m pdf_image_catalog extract examples/sample-textbook.pdf -o output --replace
python -m pdf_image_catalog serve
```

Open http://127.0.0.1:8000 and drop in a textbook PDF. `serve` does not send the PDF anywhere. Tags come from the caption and the page text.

From Python:

```python
from pdf_image_catalog import catalog_pdf

catalog = catalog_pdf("textbook.pdf", "output", replace=True)
```

The same dictionary is written to `output/catalog.json`.

## What you get

```text
output/
  catalog.json
  01-introduction-to-cells/
    manifest.json
    p001-figure-1-1-simple-animal-cell.png
    p001-figure-1-1-simple-animal-cell.tags.json
    p002-figure-1-2-mitochondrion.png
    p002-figure-1-2-mitochondrion.tags.json
  02-tissues/
    manifest.json
    ...
  decorations/
    repeated-header.png
    repeated-header.tags.json
```

Chapters come from the PDF outline when the file has one. Otherwise a prominent line near the top of a page starts a chapter: `Chapter 1` plus a short subtitle (`Water`), or a large section title (`Europe`). A contents line with leader dots is not a chapter, and a body-sized `Chapter 5` in a review list is not one either. The next heading closes the previous chapter. Pages before the first chapter are front matter and do not get a folder unless they contain a figure.

Each lesson figure is one PNG plus a sidecar `.tags.json` with the same base name. The PNG also stores the title, the placement hint, and the tags in its text metadata. File names are ASCII so the folders copy onto Windows. Captions and tags keep the original script, including Hindi.

`catalog.json` is the handoff to the next step. `contract_version` is `"1"`. A figure record looks like this:

```json
{
  "id": "ch01-p001-figure-1-1",
  "file": "01-introduction-to-cells/p001-figure-1-1-simple-animal-cell.png",
  "tags_file": "01-introduction-to-cells/p001-figure-1-1-simple-animal-cell.tags.json",
  "page": 1,
  "figure_label": "Figure 1.1",
  "title": "A simple animal cell",
  "caption": "Figure 1.1: A simple animal cell.",
  "tags": ["simple animal cell", "animal cell", "introduction to cells", "figure 1.1"],
  "placement_hint": "Use this figure when the lesson is about A simple animal cell in Introduction to Cells (Figure 1.1). The textbook says: As shown in Figure 1.1, the membrane encloses the cytoplasm.",
  "relevant_sentences": ["As shown in Figure 1.1, the membrane encloses the cytoplasm."],
  "context": "The text of the page, in reading order.",
  "extraction": "raster"
}
```

`extraction` is `raster` for a photo stored in the PDF, `rendered-region` for a diagram that was drawn on the page rather than embedded as an image, and `full-page-scan` when one image covers the page.

## How the logic is split

Copy these modules, in this order:

| Module | What it does |
| --- | --- |
| `extract.py` | Walks each page. Reads text and images with their positions. Pairs a caption with the image above or below it. Renders the page region when the caption has no embedded image. |
| `chapters.py` | Turns the outline, or `Chapter` / `Unit` headings, into page ranges. |
| `textutil.py` | Caption parsing, ASCII file names, and the sentences that cite `Figure 1.1`. |
| `tagging.py` | Builds the title, tags, and placement hint from the caption and those sentences. |
| `export.py` | Writes the chapter folders, sidecars, and `catalog.json`. |
| `pipeline.py` | Runs the stages. `catalog_pdf` is the function to call. |

A caption is a line such as `Figure 1.1: A simple animal cell.`, `Table C–6. Refrigerant Tank Color Coding`, or `FIGURE 1.2 Selena Gomez`. A credit or attribution in parentheses stays in the caption and is left out of the file name. A sentence that only mentions the figure (`Figure 1.2 shows the cell`, `As shown in Figure 1.1, ...`, or `Table C–1 provides a list...`) stays out of the caption. Text on the far side of another figure, and a sentence that names a different figure, are not stored as this figure's nearby text. The chapter title is kept on `chapter_title` and is not repeated in `tags`. A sentence that cites this figure (`As shown in Figure 1.1, ...`) stays in `relevant_sentences`. A short label under an image, such as `Root hair cells.`, is kept when it has no figure number. A longer sentence set in smaller type directly under a photo, such as `The Border Grill Truck serves up gourmet tacos...`, is kept as that photo's caption. Body text at the normal size is not, and it is not used as the file name.

A picture with no printed caption is named `Image on page N`. `name_source` is `page`, the tags are `no-printed-caption`, and `placement_hint` says there is no caption and quotes the nearby text. A line that is a phone number, email, or web address is not a caption. A line that tells the teacher what to do (`Distribute copies of the Student Book`) is not a caption. The same credit line is not given to every picture on the page. A full-page picture is named from the page heading (`name_source` `heading`); a logo on that page stays with the furniture. A page titled `Map of …` is rendered once and named from that title. The same photo on several pages is one file, and `occurrences` lists every page. Quiz thumbnails labeled `3. 4.` or `4. a.` are furniture, as are empty frames and specks of a few pixels.

A small square callout mark (a tip or warning icon) is stored with the page furniture, not as a lesson figure. The same small image in the top or bottom margin of many pages is written once under `decorations/` and tagged `not-a-lesson-figure`.

## Swap in your own tagger

The default tagger does not call a model. To name figures with your own model, pass any object with `tag(figure) -> TagResult`. `figure` is a `TagInput`: caption, chapter, page text, citing sentences, and the PNG bytes.

```python
from pdf_image_catalog import TagResult, catalog_pdf

class GatewayTagger:
    def tag(self, figure):
        return TagResult(
            title="Animal cell",
            tags=["animal cell", "nucleus"],
            description="A labeled animal cell.",
            placement_hint="Use when the lesson explains the animal cell.",
        )

catalog_pdf("textbook.pdf", "output", tagger=GatewayTagger(), replace=True)
```

`pdf_image_catalog.llm_tagger.OpenAICompatibleTagger` is one implementation. It posts to an OpenAI-compatible chat endpoint and sends the figure image. On a failure it keeps the caption-based tags and sets `warning` on that figure.

```bash
export PDF_CATALOG_LLM_API_KEY=...
export PDF_CATALOG_LLM_BASE_URL=https://api.openai.com/v1   # optional
export PDF_CATALOG_LLM_MODEL=gpt-4o-mini                     # optional
python -m pdf_image_catalog extract textbook.pdf -o output --replace --tagger llm
```

File names stay on the caption either way, so a model rename does not move the files.

## Limits

- A scanned textbook whose pages are each one image is kept as `full-page-scan`. This step does not cut figures out of a scan.
- A picture with no printed caption is named `Image on page N`. The nearby paragraph stays in `placement_hint` and is not the file name.
- Two chapters that start on the same PDF page share that page; the later chapter receives its figures.
- Password-protected PDFs are refused.
