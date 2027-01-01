# BM25 and Lexical Retrieval

Original VeriScope technical note.

## From text to searchable terms

Lexical retrieval matches terms in a question to terms in a document or passage. An analyzer decides which characters form a token and how to normalize them. For general English prose, it might normalize Unicode, fold case, and take runs of letters or digits. Another analyzer might preserve hyphens in part numbers or index both the original identifier and its pieces. The query and indexed text must be processed by compatible analyzers. If one side stores “RX-17” intact and the other produces “rx” and “17,” a direct match will fail unless the index supports both representations.

An inverted index maps each term to passages and their term frequencies. A query visits postings for the terms it contains. In a very small corpus, the same statistics can be computed from the eligible passages in memory. Each passage still contributes to corpus size and average passage length, even if it contains no query terms. Distinct boilerplate and punctuation can influence scores indirectly through the tokenizer and length statistics.

## How BM25 builds a score

One common scoring variant sums a contribution for each distinct query term. For a term `t` occurring in passage `d`, the contribution is `IDF(t) × f(t,d) × (k1 + 1) / (f(t,d) + k1 × (1 - b + b × |d| / avgdl))`. Here `f(t,d)` is the term frequency, `|d|` is the passage length in analyzed tokens and `avgdl` is the mean length across eligible passages. A common nonnegative inverse document frequency is `IDF(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))`. The count `df(t)` measures passages containing the term, whereas `N` counts all eligible passages.

The term-frequency fraction saturates. With `k1 = 1.5` and a passage exactly the average length, one occurrence earns a multiplier of 1, two earn about 1.43, and ten earn about 2.17. Repeating a word can increase the score, but the increase per occurrence shrinks. The parameter `b` adjusts length normalization. With `b = 0`, length has no effect on a term’s contribution. Increasing `b` makes long passages pay a larger length penalty for a given term frequency. These effects apply to each contribution, and the final ranking can change as multiple matching terms accumulate.

## Exact identifiers and precision

Imagine querying “relay RX-17 reset” across operational notes. If the tokenizer preserves the identifier, “rx-17” might appear in only one candidate, while “reset” appears in many. The rare term can help find the matching model. A long overview about resets might contain the generic term several times, yet lose to a short bulletin that mentions the exact model. If the analyzer instead splits the identifier into common pieces, nearby model numbers can rank unexpectedly high. Inspect the tokenization before adjusting ranking parameters.

BM25 with a bag-of-words analyzer does not distinguish “enable logging after restart” from “restart after enabling logging” based on order alone. Phrase matching or a separate field for identifiers can help when the application requires those semantics. Approximate spelling, paraphrases, and unknown terminology can produce zero useful overlap. Report an empty lexical ranking when no terms match and let the product’s chosen behavior decide how to proceed.

## Corpus scope and operating trade-offs

BM25 scores change when the candidate collection changes, because document frequency and average length are corpus statistics. Compute those statistics over the entire eligible corpus, or use a precomputed index that represents exactly that snapshot. Computing statistics only over the top candidates from a dense search changes the lexical method and makes a comparison with the standalone baseline misleading.

Chunking can alter ranking by changing term frequency, passage length, and the number of passages that repeat a term at overlap boundaries. Track the analyzer, chunking settings, and corpus version together. Review common terms, identifier misses, and paraphrase cases using development questions before tuning `k1` or `b`. A BM25 score has no fixed interpretation across queries or snapshots. Use it to order the results of a query and expose ranked text so the reader can judge relevance.
