"""Optional tagger that asks an OpenAI-compatible chat model.

Set PDF_CATALOG_LLM_API_KEY. Optionally set PDF_CATALOG_LLM_BASE_URL
(default https://api.openai.com/v1) and PDF_CATALOG_LLM_MODEL (default
gpt-4o-mini). The model sees the caption, the page text, and the figure.
If the call fails, the heuristic tags are kept and the figure record carries
a warning.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from typing import Callable

from pdf_image_catalog.models import CatalogError, TagInput, TagResult
from pdf_image_catalog.tagging import HeuristicTagger, Tagger
from pdf_image_catalog.textutil import normalize_space, unique_keep_order

Post = Callable[[str, dict, dict], dict]

_GENERIC_TAGS = {
    "image",
    "images",
    "figure",
    "figures",
    "textbook",
    "picture",
    "photo",
    "page",
}

_SYSTEM = (
    "You name textbook figures so a later lesson generator can place the correct "
    "figure and no others. Use only the caption, the page text, and the image. "
    "Do not invent labels, organs, or events that those sources do not support. "
    'Return JSON with keys "title", "tags", "description", and "placement_hint". '
    "title is a short name of what the figure shows. "
    "tags is an array of 3 to 8 specific phrases a writer would search, with no "
    'generic tags such as "image" or "textbook". '
    "description is one or two sentences of what the figure shows. "
    "placement_hint is an instruction for when a lesson should show this figure."
)


class OpenAICompatibleTagger:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str,
        fallback: Tagger | None = None,
        post: Post | None = None,
        use_vision: bool = True,
        timeout: float = 60,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.fallback = fallback or HeuristicTagger()
        self.post = post or _post_json
        self.use_vision = use_vision
        self.timeout = timeout

    def tag(self, figure: TagInput) -> TagResult:
        backup = self.fallback.tag(figure)
        try:
            payload = self._payload(figure)
            data = self.post(
                f"{self.base_url}/chat/completions",
                payload,
                {"Authorization": f"Bearer {self.api_key}"},
            )
            content = _message_text(data)
            return _from_model_json(parse_tag_json(content), backup)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as exc:
            backup.warning = f"LLM tagger used the caption fallback ({exc.__class__.__name__})."
            return backup

    def _payload(self, figure: TagInput) -> dict:
        text = (
            f"Chapter: {figure.chapter_title}\n"
            f"Page: {figure.page_number}\n"
            f"Caption: {figure.caption or '(no caption)'}\n"
            f"Nearby text: {figure.nearby_text or '(none)'}\n"
            "Sentences that cite this figure: "
            f"{'; '.join(figure.relevant_sentences) or '(none)'}\n"
            f"Page text:\n{figure.page_text[:4000]}"
        )
        if self.use_vision and figure.image_png:
            encoded = base64.b64encode(figure.image_png).decode("ascii")
            user: str | list[dict] = [
                {"type": "text", "text": text},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{encoded}"},
                },
            ]
        else:
            user = text
        return {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": user},
            ],
        }


def llm_tagger_from_env(fallback: Tagger | None = None) -> OpenAICompatibleTagger:
    key = os.environ.get("PDF_CATALOG_LLM_API_KEY", "").strip()
    if not key:
        raise CatalogError(
            "The LLM tagger needs PDF_CATALOG_LLM_API_KEY in the environment."
        )
    base = os.environ.get("PDF_CATALOG_LLM_BASE_URL", "https://api.openai.com/v1")
    model = os.environ.get("PDF_CATALOG_LLM_MODEL", "gpt-4o-mini")
    return OpenAICompatibleTagger(
        api_key=key,
        model=model,
        base_url=base,
        fallback=fallback,
    )


def parse_tag_json(text: str) -> dict:
    raw = text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("LLM response was not a JSON object")
    return data


def _from_model_json(data: dict, backup: TagResult) -> TagResult:
    title = data.get("title")
    tags = data.get("tags")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("missing title")
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise ValueError("missing tags")
    clean: list[str] = []
    for tag in tags:
        piece = normalize_space(tag)
        if not piece or piece.casefold() in _GENERIC_TAGS:
            continue
        clean.append(piece[:80])
    clean = unique_keep_order(clean)
    if not clean:
        raise ValueError("no specific tags")
    description = data.get("description")
    hint = data.get("placement_hint")
    if not isinstance(description, str) or not description.strip():
        description = backup.description
    if not isinstance(hint, str) or not hint.strip():
        hint = backup.placement_hint
    return TagResult(
        title=normalize_space(title)[:120],
        tags=clean[:12],
        description=description.strip(),
        placement_hint=hint.strip(),
    )


def _message_text(data: dict) -> str:
    content = data["choices"][0]["message"]["content"]
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and part.get("text"):
                parts.append(str(part["text"]))
        return "\n".join(parts)
    raise ValueError("LLM response had no text")


def _post_json(url: str, payload: dict, headers: dict) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))
