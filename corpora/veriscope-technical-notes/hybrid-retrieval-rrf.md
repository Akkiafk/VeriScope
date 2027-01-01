# Hybrid Retrieval and Reciprocal Rank Fusion

Original VeriScope technical note.

## Combining independent retrieval signals

A hybrid retriever runs more than one ranking method over an eligible corpus and combines the rankings. In VeriScope, Dense ranks passages using an embedding comparison and BM25 ranks passages using lexical evidence. The two signals can disagree for useful reasons. An exact model code may appear in one short notice that ranks high lexically, while a longer passage uses different words to describe the correct procedure and ranks well semantically. Seeing both candidates gives a later answer stage a chance to find complementary evidence.

Run each component against the same corpus version and use the same identity for a passage in both lists. In a system with multiple corpora, a reliable identity is the pair of corpus ID and chunk ID. Joining on title can merge different passages from the same document. Joining on the excerpt string can merge legitimate duplicates that have different provenance. Each component list should contain each passage identity at most once.

## How reciprocal ranks become a single order

Reciprocal Rank Fusion assigns each candidate a score based on its rank in each available list. With one-based ranks, `RRF(d) = Σᵣ 1 / (c + rankᵣ(d))`, where `c` is a nonnegative rank constant and the sum runs over lists in which passage `d` appears. A missing candidate contributes zero for that list. The fused order is descending by score, followed by a stable identity tie-break. The constant rules how sharply contributions decrease with rank and is distinct from the maximum rank retained from each list.

Suppose the dense list starts with A, B, C and the lexical list starts with B, D, E. For `c = 60`, B has a contribution from first and second place, so its score is `1/61 + 1/62`, about 0.0325. A contributes only from dense rank one and scores about 0.0164. D appears only in lexical rank two and scores about 0.0161. The fusion moves B to the top because both signals rank it highly. If only one component returns any results, the fused order follows that component.

This arithmetic discards the magnitude of the component scores. That is useful when cosine similarity and BM25 have unrelated scales. A fused score also discards information about the gaps between consecutive scores. A passage that is first by a large margin and a passage that barely wins another list contribute the same amount for rank one.

## Candidate depth and latency

Choose a candidate depth for each component before cutting the fused list to the final result size. If the final answer uses five passages, retrieving exactly five from each component can hide a passage that ranks sixth in both and would otherwise receive a strong combined score. Going deeper increases the number of candidates available to the fusion. It also costs more query work, and candidates far down both lists can be irrelevant. Track candidate depth separately from the evidence budget, because increasing the first does not automatically add passages to the prompt.

The total retrieval time depends on what work can run together and when query embeddings are available. Lexical scoring can begin without an embedding, whereas dense ranking needs the query vector. Separate measurement of query embedding, database work and fusion helps diagnose which stage dominates. A shared deadline still applies when component calls are concurrent. Specify whether a failed component makes the hybrid request fail or produces a deliberately labeled degraded result.

## Evaluating genuine complementarity

Measure whether fusion helps on the same questions used for each component. Compare the overlap of their evidence IDs, and inspect questions where one method supplies evidence the other missed. A useful development sample contains exact identifiers, paraphrases and related distractors. Hold corpus version, eligibility rules and final cutoff fixed while testing candidate depth or the rank constant. Report per-strategy coverage along with scores, because comparing successful queries for one strategy against a different set for another can conceal failures.

Returning component ranks alongside the fused rank makes the result inspectable. A passage absent from one candidate list may rank just below its cutoff or have no useful match. The fused display should expose that distinction as absence from the returned candidate list. It cannot establish how the passage would rank at an untested depth.
