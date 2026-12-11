# QC report: textbook figure catalog on a second textbook (EPA 608 Type I manual)

**For:** the agent that owns `cursor/textbook-figure-catalog-887d` (PR #1)
**Tested commit:** `9966fcd` ("Wrap long page lists on furniture cards.")
**Fix commit:** `64fb406` on branch `claude/vibrant-gates-58x5s8`. It is built on `9966fcd` and fast-forwards from it.
**Test book:** *EPA Section 608 Type I Open-Book Manual*, Rev. 1.1, 148 pages, 15 MB. It is not in the repo and must not be committed. Neither may `output/`.

---

## 1. Summary

On this book, the catalog at `9966fcd` gives a lesson builder mostly wrong material:

| Metric | At `9966fcd` | At `64fb406` |
|---|---|---|
| Lesson figures written | **110** | **33** |
| Callout icons filed as lesson figures | **76** | 0 |
| Decorations | **0** | 5 files (77 placements) |
| Figures from the book's List of Figures with the correct caption | **0 / 28** | **28 / 28** |
| File names taken from the real caption | 2 / 28, and both on the wrong picture | 28 / 28 |
| Stacked figure pairs with swapped names | 2 pairs (p48, p120) | 0 |
| PNGs damaged by lost transparency | 2 broken (p110, p143) and 77 icons on black | 0 |
| pytest | 17 passed, 1 skipped | 20 passed, 1 skipped |

The sample textbook in `examples/` did not show any of these problems. They come from three features of this book:

1. Figure numbers carry a section letter and an en dash: `Figure C–3.` and `Figure I–1.`
2. Callout mascots are about 1–1.4 inches wide, not tiny icons.
3. The layout program leaves a blank line (a lone space) at the top of each caption's text block.

---

## 2. How to reproduce

```bash
git fetch origin cursor/textbook-figure-catalog-887d
git checkout 9966fcd
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m pdf_image_catalog extract "<EPA-608-Type-1-manual.pdf>" -o output --replace
```

Ground truth is the book's own **List of Figures on PDF page 7**: Figures C–1 to C–19 and I–1 to I–9, 28 in all. Every figure in the book is an embedded raster image with its caption *below* it, in 11 pt Arial Bold. Body text is 12 pt Times.

The outline is present, so `chapters_from: "outline"`. The chapters are:

| Folder | Pages |
|---|---|
| Front matter | 1–2 |
| Preface | 3–8 |
| `02-introduction` | 9–14 |
| `03-core-section` | 15–100 |
| `04-type-ismall-appliance-certification` | 101–132 |
| Appendix 1 | 133–134 |
| Appendix 2 | 135–138 |
| `07-acronyms-and-definitions` | 139–148 |

Chapter folders were correct both before and after the fix.

---

## 3. Defects found at `9966fcd` (root cause, evidence, fix)

### D1. Captions with a lettered number are not recognised (checks 3 and 4)

- **Evidence:** `caption` was `""` for all 28 figures, and `figure_label` was `null` everywhere. File names came from nearby paragraphs instead, for example `p043-next-section-explains-how-these.png` for Figure C–1 and `p051-example.png` for Figure C–6.
- **Root cause:** in `textutil.py`, the `num` group of `_CAPTION_RE` was `\d+(?:[.\-]\d+)+|\d+`. It had no allowance for a letter prefix such as `C–` or `I-`, so `Figure C–3. Schematic…` failed both `parse_strong_caption` and `looks_like_caption_start`.
- **Fix:** a shared `_NUMBER` pattern (`textutil.py:29`) that accepts `[a-z]{1,2}` + optional space + hyphen, en dash or em dash + digits, as well as the old forms. Both `_CAPTION_RE` and `_CAPTION_START` use it.
- **Kept intact:** `"Figure C–14 shows a typical…"` still returns `None`. A sentence that only mentions a figure is still not a caption.

### D2. A blank line stretches the caption's box over the photo, so captions are missed and stacked figures swap names (checks 3 and 10)

- **Evidence, p48:** the top image is the schematic (C–3) and the bottom image is the photo (C–4). At `9966fcd` the top image was written as `p048-figure-c4-photo-of-two-valve-three-hose.png` and the bottom one as `p048-figure-c3-schematic-of-two-valve-three.png`. **The names were swapped.**
- **Evidence, p120:** the same swap happened between I–7 and I–8.
- **Root cause:** `_text_blocks` (`extract.py:334`) used PyMuPDF's block bbox. Each caption block starts with a whitespace-only 12 pt line that sits *above* the caption and overlaps the image bottom. For example, on p48 the block's y0 is 330 while the image ends at y = 341. As a result:
  - `_gap_below` returns `None`, so the caption is never a candidate for its own image.
  - `font_size` becomes 12, so the small-type test fails too.
  - `_title_from_nearby` then takes the *next* block below, which is the other figure's caption. That is how the names swapped.
- **Fix:** whitespace-only lines are skipped when computing a block's text, bbox and `max_size`.

### D3. A caption swallows the next body paragraph (checks 3 and 4)

- **Evidence:** after D1 was fixed, C–1, C–2, C–18 and I–8 got captions like `"Figure C–1. Components of a cooling system The next section explains how these c…"`. C–8, C–9, C–11, C–13, C–14, C–15, I–4, I–5 and I–6 got no caption at all, because the merged text was longer than 180 characters and so failed the caption test.
- **Root cause:** `_caption_continues` (`extract.py:551`) merges the next block when the gap is 12 pt or less, unless the next block starts with a capital *and* the caption ends with a period. These captions have no final period.
- **Fix:**
  - Do not continue into a block whose font size differs from the caption's by more than 0.5 pt.
  - Allow a gap down to −4 pt (was −2 pt). Tight leading makes line 2 of a two-line caption start inside line 1's box, as on p89: line 1 ends at y = 659 and line 2 starts at y = 656. Before this change, C–16, C–17, I–1, I–2, I–3 and I–9 got only line 2 as their caption, e.g. `"with some example refrigerants"`.

### D4. Callout mascots filed as lesson figures (checks 1 and 8)

- **Evidence:** 76 of the 110 "figures" were 4 cartoon refrigerant-tank mascots (Tip, Note, Example and Caution), repeated 12, 13, 24 and 27 times. A fifth variant appeared once on p90. Each was named from a neighbouring paragraph, e.g. `p049-caution.png` and `p119-tip.png`. One mascot borrowed a real figure's name: `p051-figure-c6-four-valve-four-hose-manifold.png` was **the Example mascot**, while the real C–6 photo was named `p051-example.png`. `decoration_count` was 0.
- **Root cause:** `_decoration_kind` (`extract.py:722`) only calls an in-body image an icon when it is ≤128 px **and** displayed ≤48 pt. These mascots are 151–209 px and displayed at 74–102 × 73 pt. For body images, repetition was never considered.
- **Fix:** an in-body image displayed at ≤120 × 100 pt is an `icon` if either:
  - the same image sha256 appears on ≥3 pages, or
  - a text block starting with a callout word (tip, note, caution, warning, example, important, remember or danger) begins within 24 pt to its right (`_beside_callout_word`, `extract.py:766`).

  All 77 placements had such a word beside them, and the old ≤48 pt rule is unchanged.
- **Result:** 4 `decorations/repeated-icon*.png` files plus `decorations/p090-icon.png`, all tagged `not-a-lesson-figure`. No real photo went to `decorations/`.

### D5. Transparent images come out black (check 1)

- **Evidence:**
  - Figure I–1 (p110), the flammability-limit bar: black bands hide the "Pure Air", "Lower/Upper Flammability Limit" and "Pure HC Refrigerant" labels.
  - p143, the leak-rate formula: **a solid black rectangle**.
  - All mascots and the p9 icon key: black backgrounds.
  - Figure C–10: on black.
- **Root cause:** `_raster_images` collected soft-mask xrefs only to *skip* them (`_soft_masks`). `_load_xref_image` then extracted the base image with no alpha, so transparent pixels became black.
- **Fix:** `_mask_by_image` maps each image xref to its smask. `_masked_on_white` (`extract.py:477`) builds the RGB base and the mask's alpha channel and composites the image onto white, falling back to the old path on error.

### D6. Footer text and other figures' captions leak into titles, tags and hints (checks 4 and 9)

- **Evidence:**
  - p96, the second page of Table C–6, which has no caption: it was named `p096-88-core-section.png` from the running footer "88 Core Section".
  - C–4's `placement_hint` said "The textbook says: Schematic of two-valve, three-hose manifold Figure C–4.", which is C–3's caption glued to C–4's label.
  - C–3, a schematic, was tagged `photograph` because its nearby text was C–4's caption ("Photo of…").
  - C–19 and I–8 had the same problem.
  - C–5's hint was "Step 1 Step 2 Figure C–5."
- **Root causes:**
  - `_nearby` (`extract.py:686`) considered every text block, including footers and other captions.
  - `relevant_sentences` (`textutil.py:244`) joined the whole page into one string before splitting sentences, so separate blocks ran together.
- **Fixes:**
  - `_body_texts(page)` (`extract.py:668`) drops blocks in the top and bottom 6% of the page and any block that is a strong caption. All three `_nearby` call sites use it.
  - `relevant_sentences` splits sentences within each `\n`-separated block and drops sentences that are only a label (`"Figure C–3."`).
- **Result:** p96 is now `p096-image-on-page-96.png`, as rule 9 allows. C–3 is tagged `diagram` and no longer `photograph`, and C–4/C–19/I–8 no longer quote a neighbour's caption.

### New regression tests (each fails at `9966fcd` and passes at `64fb406`)

- `tests/test_text.py::test_strong_captions_accept_a_section_letter`
- `tests/test_pipeline.py::test_repeated_callout_mascots_are_decorations`
- `tests/test_pipeline.py::test_transparent_picture_is_put_on_white`

All existing tests are unchanged and pass. Total: 20 passed, 1 skipped (it was already skipped at `9966fcd`).

---

## 4. Per-figure result at `64fb406` (PNGs checked by eye against the PDF pages)

Every row below is the correct picture, the caption is the full printed caption, and the file name comes from it.

| Page | File | Caption |
|---|---|---|
| 43 | `03-core-section/p043-figure-c1-components-of-a-cooling-system.png` | "Figure C–1. Components of a cooling system" |
| 46 | `…/p046-figure-c2-two-common-styles-of-low-loss-service.png` | "Figure C–2. Two common styles of low-loss service hose terminations" |
| 48 (top) | `…/p048-figure-c3-schematic-of-two-valve-three-hose-manifold.png` | "Figure C–3. Schematic of two-valve, three-hose manifold" |
| 48 (bottom) | `…/p048-figure-c4-photo-of-two-valve-three-hose-manifold.png` | "Figure C–4. Photo of two-valve, three-hose manifold" |
| 50 (top) | `…/p050-step-1.png` | "Step 1" (short line under the image; see §6) |
| 50 (bottom) | `…/p050-figure-c5-disconnecting-a-low-loss-fitting.png` | "Figure C–5. Disconnecting a low-loss fitting" |
| 51 | `…/p051-figure-c6-four-valve-four-hose-manifold.png` | "Figure C–6. Four-valve, four-hose manifold" |
| 55 | `…/p055-figure-c7-dot-approved-recovery-cylinders.png` | "Figure C–7. DOT-approved recovery cylinders" |
| 64 | `…/p064-figure-c8-typical-recovery-cylinder.png` | "Figure C–8. Typical recovery cylinder" |
| 65 | `…/p065-figure-c9-pressure-relief-valve-on-a-recovery.png` | "Figure C–9. Pressure relief valve on a recovery cylinder" |
| 68 | `…/p068-figure-c10-qwik-system-flush.png` | "Figure C–10. Qwik System Flush®" |
| 69 | `…/p069-figure-c11-qwikcheck-testing-for-acid-on-an.png` | "Figure C–11. QwikCheck® testing for acid on an operating system" |
| 70 | `…/p070-figure-c12-qwikshot-added-to-a-system-with-a.png` | "Figure C–12. QwikShot® added to a system with a QwikInjector®" |
| 72 | `…/p072-figure-c13-electronic-leak-detector.png` | "Figure C–13. Electronic leak detector" |
| 80 | `…/p080-figure-c14-two-stage-vacuum-pump-with-gas-ballast.png` | "Figure C–14. Two-stage vacuum pump with gas ballast valve shown" |
| 81 | `…/p081-figure-c15-electronic-micron-vacuum-gauge.png` | "Figure C–15. Electronic micron vacuum gauge" |
| 87 | `…/p087-figure-c16-ashrae-safety-classifications-with-some.png` | "Figure C–16. ASHRAE safety classifications with some example refrigerants" |
| 89 | `…/p089-figure-c17-red-tubing-to-inform-the-technician-of-a.png` | "Figure C–17. Red tubing to inform the technician of a flammable refrigerant" |
| 99 (top) | `…/p099-figure-c18-photo-of-dot-classification-tag.png` | "Figure C–18. Photo of DOT classification tag" |
| 99 (bottom) | `…/p099-figure-c19-typical-shipping-paperwork.png` | "Figure C–19. Typical shipping paperwork" |
| 110 | `04-type-ismall-appliance-certification/p110-figure-i1-example-of-flammability-limits-of-a.png` | "Figure I–1. Example of flammability limits of a possible hydrocarbon refrigerant" |
| 114 (top) | `…/p114-figure-i2-process-stub-on-a-small-appliance-with.png` | "Figure I–2. Process stub on a small appliance with flammable refrigerant" |
| 114 (bottom) | `…/p114-figure-i3-piercing-type-access-valve-on-a-small.png` | "Figure I–3. Piercing-type access valve on a small appliance with nonflammable refrigerant" |
| 115 | `…/p115-figure-i4-graduated-charging-cylinder.png` | "Figure I–4. Graduated charging cylinder" |
| 117 | `…/p117-figure-i5-nameplate-on-a-water-cooler.png` | "Figure I–5. Nameplate on a water cooler" |
| 119 | `…/p119-figure-i6-locking-pliers-piercing-access-valve.png` | "Figure I–6. Locking-pliers piercing access valve" (the image itself includes a "courtesy of C & D Valve" credit) |
| 120 (top) | `…/p120-figure-i7-basic-refrigeration-diagram-with-two.png` | "Figure I–7. Basic refrigeration diagram with two service ports" |
| 120 (bottom) | `…/p120-figure-i8-refrigeration-diagram-with-process-stubs.png` | "Figure I–8. Refrigeration diagram with process stubs shown" |
| 121 | `…/p121-figure-i9-process-stubs-on-a-small-appliance-with.png` | "Figure I–9. Process stubs on a small appliance with nonflammable refrigerant" |

Other lesson-folder images at `64fb406`:

| Page | File | What it is |
|---|---|---|
| 9 | `02-introduction/p009-all-tips-notes-examples-cautions-and.png` | Key to the four callout icons (see §5) |
| 95 | `03-core-section/p095-table-c6-refrigerant-tank-color-coding.png` | Table C–6, part 1. Title comes from the heading above the image |
| 96 | `03-core-section/p096-image-on-page-96.png` | Table C–6, part 2 |
| 143 | `07-acronyms-and-definitions/p143-d-the-shorter-of-the-number-of-days-since.png` | Leak-rate formula (see §5) |

**Misses:** none. The PDF contains 110 embedded image placements: 33 are in chapter folders and 77 are icon placements in `decorations/`. The book has no drawn diagrams with a Figure caption, and no full-page scans.

**Not extracted, and outside this step's rules:** these are text and line tables with "Table" captions, not figures.

- Tables C–1 to C–5 (pp. 17–21, 32, 52, 59–60). C–5 is the saturation pressure–temperature chart.
- Table I–1 (pp. 111–112).
- Appendix Tables 1–2 (p133).
- The boxed DANGER/CAUTION label texts on p105.

A lesson builder cannot show these as pictures. That needs a product decision, and is not a bug.

---

## 5. Still wrong at `64fb406`: suggested next work for the catalog owner

Ordered by how much each would mislead a lesson builder.

1. **Nearby text for stacked figures still describes the neighbour** (check 4).
   - Figure C–18 (p99, top) has `placement_hint` "…Nearby text: You must also properly complete the shipping paperwork as shown in Figure C–19." That paragraph sits between C–18 and C–19 and is about C–19.
   - Figure I–7 (p120, top) has nearby text "Figure I–9 shows a small appliance…". That text sits below I–8, but `_nearby` takes the nearest block below the box even when another image lies in between.
   - *Suggestion:* in `_nearby`, ignore a block when another content image on the page lies between it and the figure. Also ignore any block that names a different figure label in a "Figure X shows / as shown in Figure X" sentence.
2. **Table captions are not captions.**
   - p95: `caption` and `figure_label` are empty, even though "Table C–6. Refrigerant Tank Color Coding" is the bold caption directly *above* the image. The title only recovers it through nearby text.
   - p96 is Table C–6 continued but is named "Image on page 96", so a lesson builder will not know it belongs with p95.
   - *Suggestion:* add `table` to `_KIND`, and let the caption scorer accept a strong caption *above* an image. That path is already in `_caption_score`; it just needs the kind. A continuation page can be left as is or linked by its repeated table header.
3. **p143 formula is named from its footnote.** It is titled "D = the shorter of the number of days since". The image is the leak-rate formula from the glossary entry "Leak rate—…". This is acceptable under rule 9 (uncaptioned images are named from nearby text), but a better title would come from the bold run-in glossary term above it.
4. **p9 icon key is in a lesson folder.** It is one large image (346 pt) explaining what the Tip, Note, Example and Caution icons mean: page furniture rather than lesson content. Arguably it belongs in `decorations/` as `icon-key`. This is low priority; there is no generic rule for it that I'd trust.
5. **Generic tags.** Every figure's tags include its chapter title ("core section", "type i—small appliance certification") and its figure label. These do not help a lesson builder choose between figures in the same chapter. Consider dropping the chapter title from `tags`; it is already in `chapter_title`.

---

## 6. Acceptable limits (these are behaving as specified)

- **p50, upper image of a two-image figure.** `p050-step-1.png`, captioned "Step 1", the short label printed under it. The book's "Figure C–5. Disconnecting a low-loss fitting" stays on the lower image, which loses its own "Step 2" label line. This matches rule 10.
- **p96.** "Image on page 96": the page has no body text, so this follows rule 9.
- **p143.** Named from nearby text, which follows rule 9 (see §5.3 for a better option).
- **Full-page scans:** none in this book. The rule was not exercised.

---

## 7. Acceptance checks for any further change

- [ ] `pytest` is green, including the 3 new tests.
- [ ] On this book: 28/28 List-of-Figures entries have the exact printed caption, `figure_label` like `Figure C–3`, and a file name that starts `pNNN-figure-c3-…`.
- [ ] `decorations/` holds only the mascots (77 placements); no chapter folder contains a mascot.
- [ ] No PNG has a black background where the page is white (check p110, p143, p68).
- [ ] p48 and p120: the top image carries the lower-numbered caption.
- [ ] No `placement_hint` or `relevant_sentences` entry quotes another figure's caption.
- [ ] The sample book in `examples/` gives the same output as before. This is covered by `test_sample_textbook_is_split_by_chapter_with_captions_and_tags`.
- [ ] Neither the test PDF nor `output/` is committed.
