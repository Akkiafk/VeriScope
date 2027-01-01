export const CORPUS_ID = "veriscope-technical-notes-v1";
export const STRATEGIES = ["dense", "bm25", "hybrid"] as const;
export type Strategy = typeof STRATEGIES[number];

const TOP_K = 5;
const HYBRID_DEPTH = 20;
const K1 = 1.5;
const B = 0.75;
const RRF_K = 60;

export type Passage = {
  corpus_id: typeof CORPUS_ID;
  chunk_id: string;
  document_id: string;
  chunk_ordinal: number;
  text: string;
  part: "abstract" | "body";
  section_index: number | null;
  section_heading: string | null;
  paragraph_spans: Record<string, number>[];
  source_id: string;
  title: string;
  authors: string[];
  source_url: string;
  source_version: string;
  license_id: string;
  license_url: string;
  attribution: string;
};

export type SearchRow = { passage: Passage; dense_score: number | null; dense_rank: number | null };
export type ScoredPassage = Passage & { score: number; dense_rank: number | null; bm25_rank: number | null };
export type Match = ScoredPassage & { rank: number };

export function tokenize(text: string): string[] {
  // Apply full case folding per code point after NFKC, matching Python for shared Unicode characters.
  const folded = Array.from(text.normalize("NFKC"), char => {
    if (char === "ı") return char;
    if (char === "ẞ") return "ss";
    const upper = char.toUpperCase();
    return /[\u13a0-\u13f5]/u.test(upper) ? upper : upper.toLowerCase();
  }).join("");
  return folded.match(/[\p{L}\p{N}]+/gu) ?? [];
}

function orderByScore(left: ScoredPassage, right: ScoredPassage) {
  return right.score - left.score || Buffer.compare(Buffer.from(left.chunk_id), Buffer.from(right.chunk_id));
}

function rankBm25(passages: Passage[], question: string, limit: number): ScoredPassage[] {
  const terms = [...new Set(tokenize(question))].sort(
    (left, right) => Buffer.compare(Buffer.from(left), Buffer.from(right)),
  );
  if (!terms.length || !passages.length) return [];

  const documents = passages.map(passage => {
    const tokens = tokenize(passage.text);
    const frequencies = new Map<string, number>();
    for (const token of tokens) frequencies.set(token, (frequencies.get(token) ?? 0) + 1);
    return { length: tokens.length, frequencies, passage };
  });
  const average = documents.reduce((total, document) => total + document.length, 0) / documents.length;
  const scores = new Map<Passage, number>();
  for (const term of terms) {
    const matches = documents.filter(({ frequencies }) => frequencies.has(term));
    const idf = Math.log1p((documents.length - matches.length + 0.5) / (matches.length + 0.5));
    for (const { passage, length, frequencies } of matches) {
      const frequency = frequencies.get(term)!;
      const normalization = K1 * (1 - B + B * length / average);
      const contribution = idf * frequency * (K1 + 1) / (frequency + normalization);
      scores.set(passage, (scores.get(passage) ?? 0) + contribution);
    }
  }
  return [...scores].map(([passage, score]) => ({ ...passage, score, dense_rank: null, bm25_rank: null }))
    .sort(orderByScore).slice(0, limit)
    .map((passage, index) => ({ ...passage, bm25_rank: index + 1 }));
}

function fuse(dense: ScoredPassage[], lexical: ScoredPassage[]): ScoredPassage[] {
  const candidates = new Map<string, ScoredPassage>();
  for (const row of [...dense, ...lexical]) {
    const previous = candidates.get(row.chunk_id);
    const rank = row.dense_rank ?? row.bm25_rank!;
    candidates.set(row.chunk_id, {
      ...row,
      score: (previous?.score ?? 0) + 1 / (RRF_K + rank),
      dense_rank: row.dense_rank ?? previous?.dense_rank ?? null,
      bm25_rank: row.bm25_rank,
    });
  }
  return [...candidates.values()].sort(orderByScore).slice(0, TOP_K);
}

export function rankPassages(rows: SearchRow[], question: string, strategy: Strategy): Match[] {
  if (rows.some(row => row.passage.corpus_id !== CORPUS_ID)) throw new Error("Unexpected corpus");
  const limit = strategy === "hybrid" ? HYBRID_DEPTH : TOP_K;
  const dense = rows.flatMap(({ passage, dense_score, dense_rank }) => {
    if (dense_score === null && dense_rank === null) return [];
    if (dense_score === null || !Number.isFinite(dense_score)
        || dense_rank === null || !Number.isInteger(dense_rank) || dense_rank < 1 || dense_rank > limit) {
      throw new Error("Invalid dense result");
    }
    return [{ ...passage, score: dense_score, dense_rank, bm25_rank: null }];
  }).sort((left, right) => left.dense_rank - right.dense_rank);
  const lexical = strategy === "dense" ? [] : rankBm25(rows.map(row => row.passage), question, limit);
  const matches = strategy === "hybrid" ? fuse(dense, lexical) : strategy === "dense" ? dense : lexical;
  return matches.slice(0, TOP_K).map((match, index) => ({ ...match, rank: index + 1 }));
}
