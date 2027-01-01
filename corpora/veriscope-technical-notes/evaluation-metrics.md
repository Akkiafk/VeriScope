# Retrieval and Generation Evaluation Metrics

Original VeriScope technical note.

## Separating what the system retrieves and what it says

Retrieval evaluation asks whether the ranked passages contain the evidence needed for a question. Generation evaluation asks whether the answer is correct, supported, and appropriately cautious. Checking both makes failures easier to diagnose. A system might retrieve the right paragraph and still compose an unsupported answer. Another might abstain correctly when its retrieved passages miss the answer, while the retriever itself performs poorly.

Define the evidence unit before scoring. Passage-level labels can distinguish two paragraphs in the same document, while document-level labels may be sufficient for a first search-quality check. When multiple overlapping chunks contain equivalent evidence, define whether they count as a single evidence unit or as multiple relevant passages. Deduplicate according to that rule before computing metrics. Otherwise long overlap can increase apparent recall by counting repeated text as new evidence.

## Ranking measures at a cutoff

For a question with labeled evidence, recall at cutoff `K` is the number of distinct relevant units retrieved in the first `K` positions divided by the number of labeled relevant units. Precision at `K` is the number of relevant results in that prefix divided by `K` when missing positions count as misses. If a project uses retrieved count in the denominator, document that convention so shorter lists do not silently change comparisons.

Reciprocal rank is `1/r` for the rank `r` of the first relevant result, and zero if the cutoff contains none. Mean reciprocal rank, or MRR, averages that value across questions. Hit rate measures the fraction of questions with any relevant result in the prefix. In an illustrative case with three relevant passages and a five-result list containing the first two relevant passages at positions two and four, recall is `2/3`, precision is `2/5`, reciprocal rank is `1/2`, and the hit indicator is one. These values describe different properties of the same ranking.

Normalized discounted cumulative gain, or nDCG, can include graded labels. One common definition adds `(2^rel - 1) / log₂(r + 1)` at each rank, where `rel` is the relevance grade and `r` starts at one. Divide by the score of an ideal ordering under the same cutoff. Higher-ranked evidence receives more weight. Questions with no relevant labels have no meaningful ideal gain, so define how these questions enter coverage reports instead of silently scoring them as zero.

## Answer quality, support and abstention

Exact match checks equality after a defined answer normalization. Token F1 combines precision and recall of token overlap between the generated and reference answers. Both are useful for short facts, and both can penalize a valid paraphrase or reward a mostly copied answer with a reversed condition. Review claims against the evidence to capture support and contradictory statements. Count valid references separately from supported claims so an answer cannot earn a strong grounding result simply by naming existing passages.

For abstention, count outcomes for answerable and unanswerable questions separately. False abstention means declining a question for which the authorized corpus supplies enough evidence. Answering an unanswerable question risks unsupported claims. A timeout or parse error is an execution failure and belongs in coverage reporting. An informative report gives the denominators and shows how many questions produced a scorable outcome.

## Building a fair comparison

Use a development set to choose the retrieval and generation settings. Freeze the corpus snapshot, model and configuration before running a held-out comparison. During evaluation, the question can enter the system through the usual query interface. Reference answers and gold evidence mappings stay in scoring. An independent reviewer can check whether each question is answerable and whether its evidence reference actually supports the answer.

Compare strategies over the same questions and report which cases were excluded. A common scorable cohort supports a paired comparison, while per-strategy coverage makes clear how many attempts each strategy completed. Report counts, metrics and representative failure cases rather than treating a small score difference as conclusive. Record the corpus and split identifiers, cutoffs, model version and evaluation date so a later run can be interpreted against the same conditions.
