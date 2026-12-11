"""Turn one textbook PDF into chapter folders of named, tagged figures.

Stages, in order:

1. Read the PDF page by page (text blocks and image positions).
2. Split the pages into chapters from the outline, or from headings.
3. Pair every caption with its image. Render vector diagrams. Set margin
   art aside.
4. Attach the caption, the sentences that cite the figure, and the page text.
5. Name the file and write tags.
6. Write one folder per chapter, plus catalog.json.

Later steps should pick figures from catalog.json. They should match a lesson
sentence to placement_hint and tags, and they should leave decorations unused.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from pdf_image_catalog.chapters import chapter_for_page, detect_chapters
from pdf_image_catalog.export import write_catalog
from pdf_image_catalog.extract import extract_assets, open_pdf, read_pages
from pdf_image_catalog.models import CatalogError, ExtractedAsset, TagInput
from pdf_image_catalog.tagging import HeuristicTagger, Tagger


def catalog_pdf(
    pdf_path: str | Path,
    output_dir: str | Path,
    *,
    tagger: Tagger | None = None,
    replace: bool = False,
    zoom: float = 2.0,
) -> dict:
    """Extract figures from pdf_path into output_dir and return the catalog."""

    if zoom <= 0 or zoom > 4:
        raise CatalogError("Zoom must be greater than 0 and at most 4.")
    source = Path(pdf_path)
    target = Path(output_dir)
    _prepare_output(target, replace)
    chosen = tagger or HeuristicTagger()
    document = open_pdf(str(source))
    try:
        if document.page_count == 0:
            raise CatalogError("This PDF has no pages.")
        pages, warnings = read_pages(document)
        chapters, chapters_from = detect_chapters(pages, document.get_toc() or [])
        assets, extract_warnings = extract_assets(document, pages, zoom=zoom)
        warnings.extend(extract_warnings)
        page_count = document.page_count
    finally:
        document.close()

    figures = [asset for asset in assets if asset.role == "figure"]
    decorations = [asset for asset in assets if asset.role == "decoration"]
    _attach_chapters(figures, chapters)
    tagged = [(asset, chosen.tag(_tag_input(asset))) for asset in figures]
    return write_catalog(
        target,
        source_name=source.name,
        chapters=chapters,
        figures=tagged,
        decorations=decorations,
        warnings=warnings,
        page_count=page_count,
        chapters_from=chapters_from,
        zoom=zoom,
    )


def _attach_chapters(figures: list[ExtractedAsset], chapters) -> None:
    for asset in figures:
        chapter = chapter_for_page(chapters, asset.occurrences[0].page_number)
        asset.chapter_title = chapter.title
        asset.chapter_index = chapter.index
        asset.chapter_folder = chapter.folder_name
        asset.chapter_kind = chapter.kind


def _tag_input(asset: ExtractedAsset) -> TagInput:
    return TagInput(
        caption=asset.caption,
        title=asset.title,
        figure_label=asset.figure_label,
        chapter_title=asset.chapter_title,
        page_number=asset.occurrences[0].page_number,
        page_text=asset.context,
        nearby_text=asset.nearby_text,
        relevant_sentences=asset.relevant_sentences,
        extraction=asset.extraction,
        name_source=asset.name_source,
        image_png=asset.image_png,
    )


def _prepare_output(path: Path, replace: bool) -> None:
    if path.exists():
        if not path.is_dir():
            raise CatalogError(f"{path} is not a directory.")
        if any(path.iterdir()):
            if not replace:
                raise CatalogError(
                    f"{path} is not empty. Pass replace=True to overwrite it."
                )
            if path.resolve() == Path(path.anchor).resolve():
                raise CatalogError("Refusing to replace the filesystem root.")
            shutil.rmtree(path)
            path.mkdir(parents=True)
    else:
        path.mkdir(parents=True)
