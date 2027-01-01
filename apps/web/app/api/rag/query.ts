import { abstain, packEvidence } from "./generation.ts";
import { gemini } from "./gemini.ts";
import { CORPUS_ID, rankPassages, type SearchRow, type Strategy } from "./retrieval.ts";

export class UnavailableError extends Error {}

export type RetrievalDatabase = {
  ready(): Promise<boolean>;
  search(vector: number[] | null, hybrid: boolean): Promise<SearchRow[]>;
};

async function requireReady(db: RetrievalDatabase) {
  if (!await db.ready()) throw new UnavailableError();
}

export async function queryRag(
  question: string, strategy: Strategy, db: RetrievalDatabase, provider: ReturnType<typeof gemini>,
) {
  const start = performance.now();
  let embedding: Awaited<ReturnType<typeof provider.embed>> | null = null;
  if (strategy !== "bm25") {
    await requireReady(db);
    embedding = await provider.embed(question);
  }
  const rows = await db.search(embedding?.vector ?? null, strategy === "hybrid");
  const matches = rankPassages(rows, question, strategy);
  const retrieval_ms = Math.round(performance.now() - start);
  const { context, evidence } = packEvidence(matches);
  let generated;
  if (context.size) {
    await requireReady(db);
    generated = await provider.generate(question, evidence, context);
  }
  await requireReady(db);

  const labels = new Map([...context].map(([label, match]) => [match.chunk_id, label]));
  const { status, answer, citations } = generated ?? abstain();
  return {
    status,
    answer,
    citations,
    corpus_id: CORPUS_ID,
    retrieval_strategy: strategy,
    passages: matches.map(match => ({ ...match, label: labels.get(match.chunk_id) ?? null })),
    metrics: {
      retrieval_ms,
      generation_ms: generated?.latency_ms ?? null,
      token_usage: {
        embedding_tokens: embedding?.token_count ?? null,
        prompt_tokens: generated?.token_usage.prompt_tokens ?? null,
        output_tokens: generated?.token_usage.output_tokens ?? null,
        total_tokens: generated?.token_usage.total_tokens ?? null,
        thinking_tokens: generated?.token_usage.thinking_tokens ?? null,
      },
    },
  };
}
