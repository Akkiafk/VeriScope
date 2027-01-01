# RAG Architecture and Document Chunking

Original VeriScope technical note.

## Preparing a corpus before a request

Retrieval-augmented generation starts with two workloads. An offline workflow collects authorized sources, normalizes text, extracts provenance, and builds passage indexes. A request workflow validates a question, retrieves relevant passages from one corpus snapshot, and supplies bounded evidence to a language model. Keeping these workloads separate makes the request path shorter and the stored corpus reproducible. It also makes it possible to evaluate retrieval with no answer-generation calls.

A corpus manifest can bind the original file hash, the normalized document hash, and the version of the chunker. The file hash detects changes in exact source bytes. The normalized hash describes the representation used to produce passages. For example, a change from one newline convention to another can change the original hash while leaving the normalized text equivalent. Retain both checks when rights approval is tied to a reviewed original file. A change to the reviewed bytes should trigger review even if the text presented to the retriever remains the same.

Source intake also determines what belongs in the index. A heading may identify a procedure or version, while a repeated navigation footer adds little evidence and can dominate search terms. Keep source page or section locators and omit unrelated navigation. Keep evaluation questions and answer labels in a separate scoring input. They should never become source material for a benchmark against that corpus.

## Chunk boundaries and overlap

A passage should be small enough to fit alongside other evidence and large enough to preserve the context required to interpret it. Suppose a handbook section has 180 words about configuring a sensor, followed by a separate section whose first sentence gives an important safety condition. A global fixed-width split could combine unrelated parts of these sections. A section-aware splitter produces independent passages with labels. If a procedure relies on the adjacent safety condition, the document can make that dependency explicit or the retrieval system can deliberately fetch associated evidence.

A typical word-window splitter selects up to `W` words, then retains `O` words from the end as the start of the next window, with `0 ≤ O < W`. For a long continuous section using `W = 200` and `O = 35`, a full window advances by 165 words. If the splitter prefers paragraph boundaries, the selected window can be shorter. A section that already fits produces one window. Overlap reduces the chance that adjacent words needed together land in disjoint passages, but duplicates tokens across windows and can place similar passages next to one another in the ranking.

Document structure matters beyond splitting. A table of settings can lose the meaning of its values if row labels are separated from the entries, and a code or formula example can break at an arbitrary boundary. Preserve the nearest usable context or prefer a format that can represent the structure. Word counts are convenient for chunk construction. Apply a separate provider input limit because model tokens and UTF-8 bytes do not track words exactly.

## Traceability from an answer to the source

Use stable document identifiers and a deterministic passage ID that incorporates normalized input, chunk configuration, and location. A citation can then name the corpus version, document, section, and passage. Store paragraph indices and half-open character offsets, where the start is included and the end is excluded. These offsets let a verifier recover the exact excerpt from the normalized document. Offsets in normalized paragraphs are distinct from byte offsets in a PDF or Markdown file. Preserve the mapping to the original edition when readers need to find the same material there.

Snapshot boundaries prevent silent mixing of content and indexes. A new revision can be built and checked separately, while queries continue using the previous allowed snapshot. Replace the serving selection only after the new version has a complete index and matching rights metadata. A failed embedding batch then leaves the active corpus consistent.

## Choosing a first configuration

Start with a modest section-aware window and measure how many passages it produces, how often evidence crosses a boundary, and how much repeated text reaches the prompt. Keep a few development questions that need a definition, a list of conditions, or information from two sections. An index can return a relevant topic passage while omitting the condition that supports the requested conclusion. Inspect that failure before raising the context budget or changing the model.
