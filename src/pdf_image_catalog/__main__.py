"""Command line for the textbook figure catalog."""

from __future__ import annotations

import argparse
from pathlib import Path

from pdf_image_catalog.llm_tagger import llm_tagger_from_env
from pdf_image_catalog.models import CatalogError
from pdf_image_catalog.pipeline import catalog_pdf
from pdf_image_catalog.sample import build_sample_pdf


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pdf-image-catalog",
        description="Extract textbook figures into chapter folders with captions and tags.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    extract = sub.add_parser("extract", help="Read a PDF and write chapter folders.")
    extract.add_argument("pdf", help="Textbook PDF.")
    extract.add_argument("-o", "--output", required=True, help="Folder to write.")
    extract.add_argument(
        "--replace",
        action="store_true",
        help="Replace the output folder when it already has files.",
    )
    extract.add_argument("--zoom", type=float, default=2.0, help="Render zoom for vector diagrams.")
    extract.add_argument(
        "--tagger",
        choices=("heuristic", "llm"),
        default="heuristic",
        help="heuristic reads the caption and page. llm needs PDF_CATALOG_LLM_API_KEY.",
    )

    serve = sub.add_parser("serve", help="Open the local workbench.")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    sample = sub.add_parser("sample", help="Write the sample textbook PDF.")
    sample.add_argument("-o", "--output", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "sample":
            build_sample_pdf(args.output)
            print(args.output)
            return 0
        if args.command == "serve":
            import uvicorn

            from pdf_image_catalog.server import create_app

            uvicorn.run(create_app(), host=args.host, port=args.port)
            return 0
        tagger = llm_tagger_from_env() if args.tagger == "llm" else None
        catalog = catalog_pdf(
            args.pdf,
            args.output,
            tagger=tagger,
            replace=args.replace,
            zoom=args.zoom,
        )
    except CatalogError as exc:
        parser.exit(1, f"{exc}\n")
    summary = catalog["summary"]
    print(
        f"{summary['figure_count']} figures in {summary['chapter_count']} chapters, "
        f"{summary['decoration_count']} margin images → {Path(args.output)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
