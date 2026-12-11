"""Write one folder per chapter and a catalog.json the next step can read."""

from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image
from PIL.PngImagePlugin import PngInfo

from pdf_image_catalog.models import Chapter, ExtractedAsset, TagResult
from pdf_image_catalog.textutil import figure_filename, slug

USAGE = (
    "Use only the figures in this catalog when building lessons from this textbook. "
    "Match a lesson sentence to placement_hint, tags, and caption. "
    "Page furniture is listed under decorations and is marked not-a-lesson-figure."
)


def write_catalog(
    output_dir: Path,
    *,
    source_name: str,
    chapters: list[Chapter],
    figures: list[tuple[ExtractedAsset, TagResult]],
    decorations: list[ExtractedAsset],
    warnings: list[str],
    page_count: int,
    chapters_from: str,
    zoom: float,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    chapter_records = []
    used_ids: set[str] = set()
    for chapter in chapters:
        owned = [
            (asset, tag)
            for asset, tag in figures
            if asset.chapter_folder == chapter.folder_name
        ]
        folder = chapter.folder_name if owned else None
        images = []
        names: set[str] = set()
        if folder:
            (output_dir / folder).mkdir(parents=True, exist_ok=True)
        for asset, tag in owned:
            record, filename = _write_image(
                output_dir,
                folder or "",
                asset,
                tag,
                names,
                used_ids,
            )
            images.append(record)
        chapter_records.append(
            {
                "id": chapter.folder_name,
                "title": chapter.title,
                "heading": chapter.heading,
                "kind": chapter.kind,
                "start_page": chapter.start_page,
                "end_page": chapter.end_page,
                "folder": folder,
                "images": images,
            }
        )
        if folder and images:
            _dump(output_dir / folder / "manifest.json", {
                "id": chapter.folder_name,
                "title": chapter.title,
                "heading": chapter.heading,
                "kind": chapter.kind,
                "start_page": chapter.start_page,
                "end_page": chapter.end_page,
                "images": images,
            })

    decoration_records = []
    decoration_names: set[str] = set()
    if decorations:
        (output_dir / "decorations").mkdir(parents=True, exist_ok=True)
    for asset in decorations:
        tag = _decoration_tag(asset)
        record, _filename = _write_image(
            output_dir,
            "decorations",
            asset,
            tag,
            decoration_names,
            used_ids,
        )
        decoration_records.append(record)

    catalog = {
        "contract_version": "1",
        "usage": USAGE,
        "source_pdf": source_name,
        "summary": {
            "page_count": page_count,
            "chapter_count": sum(1 for chapter in chapter_records if chapter["images"]),
            "figure_count": sum(len(chapter["images"]) for chapter in chapter_records),
            "decoration_count": len(decoration_records),
            "chapters_from": chapters_from,
            "render_zoom": zoom,
        },
        "chapters": chapter_records,
        "decorations": decoration_records,
        "warnings": warnings,
    }
    _dump(output_dir / "catalog.json", catalog)
    return catalog


def _write_image(
    output_dir: Path,
    folder: str,
    asset: ExtractedAsset,
    tag: TagResult,
    used_names: set[str],
    used_ids: set[str],
) -> tuple[dict, str]:
    page = asset.occurrences[0].page_number
    filename = _unique_name(
        used_names,
        _filename_for(asset, page),
    )
    relative = f"{folder}/{filename}" if folder else filename
    path = output_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    _save_png(path, asset.image_png, tag)
    stem = slug(asset.figure_label or "") or slug(asset.title) or "image"
    image_id = _unique_id(used_ids, f"ch{asset.chapter_index:02d}-p{page:03d}-{stem}")
    record = {
        "id": image_id,
        "role": asset.role,
        "file": relative,
        "tags_file": f"{folder}/{Path(filename).stem}.tags.json" if folder else f"{Path(filename).stem}.tags.json",
        "page": page,
        "page_label": asset.occurrences[0].page_label,
        "chapter_id": asset.chapter_folder,
        "chapter_title": asset.chapter_title,
        "figure_label": asset.figure_label,
        "title": tag.title,
        "caption": asset.caption,
        "tags": tag.tags,
        "description": tag.description,
        "placement_hint": tag.placement_hint,
        "context": asset.context,
        "nearby_text": asset.nearby_text,
        "relevant_sentences": asset.relevant_sentences,
        "extraction": asset.extraction,
        "name_source": asset.name_source,
        "bbox": list(asset.occurrences[0].box),
        "width": asset.width,
        "height": asset.height,
        "sha256": asset.image_sha256,
        "occurrences": [
            {
                "page": item.page_number,
                "page_label": item.page_label,
                "bbox": list(item.box),
            }
            for item in asset.occurrences
        ],
    }
    if asset.role == "decoration":
        record["decoration_kind"] = asset.decoration_kind
    if tag.warning:
        record["warning"] = tag.warning
    _dump(output_dir / record["tags_file"], record)
    return record, filename


def _filename_for(asset: ExtractedAsset, page: int) -> str:
    if asset.role == "decoration":
        kind = asset.decoration_kind or "ornament"
        if len(asset.occurrences) > 1:
            return f"repeated-{kind}.png"
        return f"p{page:03d}-{kind}.png"
    return figure_filename(page, asset.figure_label, asset.title)


def _decoration_tag(asset: ExtractedAsset) -> TagResult:
    kind = asset.decoration_kind or "ornament"
    repeated = len(asset.occurrences) > 1
    titles = {
        "header": "Repeated header" if repeated else "Header mark",
        "footer": "Repeated footer" if repeated else "Footer mark",
        "ornament": "Page ornament",
        "icon": "Callout icon",
        "choice": "Quiz choice",
    }
    if kind == "choice":
        return TagResult(
            title=titles["choice"],
            tags=["choice", "decoration", "not-a-lesson-figure"],
            description="A numbered or lettered answer choice, separate from the lesson figures.",
            placement_hint="Do not use this as a lesson figure. It is a quiz thumbnail from the textbook.",
        )
    if kind == "icon":
        description = "A small callout mark, such as a tip or warning icon, separate from the lesson figures."
        hint = "Do not use this as a lesson figure. It marks a tip, warning, or sidebar in the textbook."
    else:
        description = "Artwork that sits in the page margin, separate from the lesson figures."
        hint = "Do not use this as a lesson figure. It is page furniture from the textbook margin."
    return TagResult(
        title=titles.get(kind, "Page ornament"),
        tags=[kind, "decoration", "not-a-lesson-figure"],
        description=description,
        placement_hint=hint,
    )


def _save_png(path: Path, png_bytes: bytes, tag: TagResult) -> None:
    image = Image.open(io.BytesIO(png_bytes))
    info = PngInfo()
    info.add_text("Title", tag.title[:200])
    info.add_text("Description", tag.placement_hint[:800])
    info.add_text("Keywords", ", ".join(tag.tags)[:500])
    image.save(path, format="PNG", pnginfo=info)


def _unique_name(used: set[str], filename: str) -> str:
    if filename not in used:
        used.add(filename)
        return filename
    stem, ext = filename.rsplit(".", 1)
    number = 2
    while True:
        candidate = f"{stem}-{number}.{ext}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        number += 1


def _unique_id(used: set[str], image_id: str) -> str:
    if image_id not in used:
        used.add(image_id)
        return image_id
    number = 2
    while True:
        candidate = f"{image_id}-{number}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        number += 1


def _dump(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
