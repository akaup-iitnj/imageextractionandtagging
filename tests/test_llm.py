import pytest

from pdf_image_catalog.llm_tagger import OpenAICompatibleTagger, llm_tagger_from_env, parse_tag_json
from pdf_image_catalog.models import CatalogError, TagInput
from pdf_image_catalog.tagging import HeuristicTagger


def _figure() -> TagInput:
    return TagInput(
        caption="Figure 1.1: A simple animal cell.",
        title="A simple animal cell",
        figure_label="Figure 1.1",
        chapter_title="Introduction to Cells",
        page_number=1,
        page_text="As shown in Figure 1.1, the membrane encloses the cytoplasm.",
        nearby_text="Cells are the basic units of living things.",
        relevant_sentences=["As shown in Figure 1.1, the membrane encloses the cytoplasm."],
        extraction="raster",
        name_source="caption",
        image_png=b"\x89PNG\r\n",
    )


def test_llm_tagger_sends_the_caption_and_uses_the_model_tags():
    seen = {}

    def post(url, payload, headers):
        seen["url"] = url
        seen["payload"] = payload
        seen["auth"] = headers["Authorization"]
        return {
            "choices": [
                {
                    "message": {
                        "content": (
                            '```json\n{"title": "Animal cell", "tags": ["image", "animal cell"], '
                            '"description": "A cell with a nucleus.", '
                            '"placement_hint": "Use when teaching the animal cell."}\n```'
                        )
                    }
                }
            ]
        }

    tagger = OpenAICompatibleTagger(
        api_key="secret",
        model="demo",
        base_url="https://example.test/v1",
        post=post,
        use_vision=True,
    )
    result = tagger.tag(_figure())
    assert result.title == "Animal cell"
    assert result.tags == ["animal cell"]
    assert result.warning is None
    assert seen["url"] == "https://example.test/v1/chat/completions"
    assert seen["auth"] == "Bearer secret"
    encoded = json_dump(seen["payload"])
    assert "animal cell" in encoded
    assert "image_url" in encoded


def test_llm_tagger_keeps_heuristic_tags_when_the_model_fails():
    def post(url, payload, headers):
        raise TimeoutError("timed out")

    tagger = OpenAICompatibleTagger(
        api_key="secret",
        model="demo",
        base_url="https://example.test/v1",
        fallback=HeuristicTagger(),
        post=post,
    )
    result = tagger.tag(_figure())
    assert "animal cell" in result.tags
    assert result.warning


def test_parse_tag_json_reads_a_fenced_object():
    parsed = parse_tag_json('```json\n{"title": "Cell"}\n```')
    assert parsed["title"] == "Cell"


def test_llm_tagger_requires_a_key(monkeypatch):
    monkeypatch.delenv("PDF_CATALOG_LLM_API_KEY", raising=False)
    with pytest.raises(CatalogError):
        llm_tagger_from_env()


def json_dump(payload) -> str:
    import json

    return json.dumps(payload)
