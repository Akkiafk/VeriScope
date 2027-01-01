# Dense Retrieval and Embeddings

Original VeriScope technical note.

## Embedding a question and its evidence

Dense retrieval compares numeric representations of a question and candidate passages. An embedding model maps each input to a fixed-length vector whose coordinates are typically nonzero. The ranking system uses the vector as a summary of how the model represents the text. The passage remains the evidence that the reader sees. A vector alone cannot show whether a passage includes the exception, number, or condition needed to answer the question.

Consider an equipment handbook that uses the phrase “resume after a power interruption.” A technician asks how to restart a controller after an outage. Dense retrieval can connect these descriptions through their meaning even when the words overlap only weakly. The system can still choose the wrong controller model or confuse an automatic restart with a manual procedure. Supplying the product name in the question and preserving it in the indexed passage gives the model information it can use to make that distinction.

The embedding contract includes the model version, output dimension, input formatting, and any normalization applied by the application. Some models expect distinct query and document instructions. Reusing the same dimensionality across incompatible models does not put their embeddings in a shared coordinate system. A model or document template change generally requires a new document index, with the query configuration changed in coordination.

## Cosine similarity and ranking

Cosine similarity between nonzero vectors is `cos(q, d) = (q · d) / (||q||₂ ||d||₂)`. It compares direction and ignores positive rescaling of either vector. If both vectors have already been normalized to unit length, cosine similarity equals their dot product. In two dimensions, the query vector (3, 4) has cosine 0.8 with (0, 2) and 0.6 with (2, 0). The first candidate ranks higher despite both candidates having the same length. A cosine distance defined as `1 - cos(q, d)` gives the same ordering when sorted from smallest to largest.

A score is useful within its ranking context. A cosine of 0.8 does not represent an 80 percent probability that the passage answers the question. Nearby vectors may share a topic while disagreeing about timing or describing different preconditions. Different models and corpora can produce different score distributions. A threshold for returning or suppressing evidence requires calibration on representative questions, especially if the corpus contains many passages with a similar writing style.

Validate vector length, finiteness, and nonzero norm before searching. Use the exact same eligibility filter for writing and reading the active index. The stored vector should match the current text hash and document embedding configuration. A deterministic tie-break by passage identifier makes equal-score ordering reproducible even when the database returns rows in a different physical order.

## Exact search and approximate indexes

Exact search evaluates the similarity against every eligible vector. For `N` vectors of dimension `D`, this requires roughly `N × D` coordinate operations plus the cost of retaining or sorting candidates. A small portfolio corpus can often use exact search with simpler deployment and predictable rankings. The elementary vector at 768 dimensions occupies 3,072 bytes if stored as 32-bit floats, before database overhead.

Large indexes may need approximate nearest-neighbor search to limit work. An approximate index searches a subset of candidates or uses a compressed representation. It can miss one of the exact nearest neighbors. Compare its returned neighbors with the exact ranking before adopting it, and also test retrieval against independently labeled evidence. Agreement with geometric neighbors measures index fidelity. Human evidence labels measure whether the neighbors help answer the question.

Filtering can change the useful search population. If a database retrieves an approximate candidate list first and applies a selective corpus filter afterward, too few eligible results may remain. Measure with the intended scope and filters when selecting the index design.

## Practical failure modes

Embedding inputs arrive as a service dependency and can fail independently of the database. A query timeout should produce a bounded failure or a visibly labeled fallback if that behavior is part of the product contract. Quietly returning a lexical result labeled as Dense makes timing and quality comparisons unreliable.

Dense search is well suited to paraphrases, but exact identifiers, dates, and distinctions such as “before” versus “after” can matter more than broad semantic similarity. Inspect the source passages and record which cases are missed. Lexical retrieval offers a complementary signal for exact terms.
