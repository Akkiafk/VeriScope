import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { ABSTENTION, packEvidence, parseAnswer } from "../app/api/rag/generation.ts";
import { gemini } from "../app/api/rag/gemini.ts";
import { UnavailableError, queryRag } from "../app/api/rag/query.ts";
import { STRATEGIES, rankPassages, tokenize, type Passage, type SearchRow } from "../app/api/rag/retrieval.ts";

const fixture = JSON.parse(readFileSync(new URL("./fixtures/rag-parity.json", import.meta.url), "utf8"));
const rows: SearchRow[] = (fixture.rankings.dense as Array<{ chunk_id: string; score: number; rank: number }>)
  .map(({ chunk_id, score, rank }) => ({
    passage: (fixture.passages as Passage[]).find(row => row.chunk_id === chunk_id)!,
    dense_score: score,
    dense_rank: rank,
  }));
const lexical = rows.map(row => ({ ...row, dense_score: null, dense_rank: null }));
const matches = rankPassages(rows, fixture.question, "dense");
const { evidence, context } = packEvidence(matches, fixture.budget);
const deadline = new AbortController().signal;
const vector = [1, ...Array<number>(767).fill(0)];

test("NFKC, full case folding and lexical tokens match Python", () => {
  assert.deepEqual(tokenize(fixture.token_input), fixture.tokens);
});

test("dense, BM25 and hybrid scores and ranks match Python independently of row arrival order", () => {
  for (const strategy of STRATEGIES) {
    const ranking = rankPassages([...(strategy === "bm25" ? lexical : rows)].reverse(), fixture.question, strategy);
    assert.equal(ranking.length, fixture.rankings[strategy].length);
    ranking.forEach(({ chunk_id, rank, dense_rank, bm25_rank, score }, index) => {
      const expected = fixture.rankings[strategy][index];
      assert.deepEqual({ chunk_id, rank, dense_rank, bm25_rank }, {
        chunk_id: expected.chunk_id, rank: expected.rank, dense_rank: expected.dense_rank, bm25_rank: expected.bm25_rank,
      });
      assert.ok(Math.abs(score - expected.score) < 1e-12);
    });
  }
  assert.deepEqual(rankPassages(lexical, "unmatched query", "bm25"), []);
  assert.throws(() => rankPassages([{ ...rows[0], dense_score: Infinity }], "query", "dense"));
});

test("RRF breaks equal scores by chunk ID", () => {
  const tied = rows.filter(row => row.passage.chunk_id === "a" || row.passage.chunk_id === "b")
    .map((row, index) => ({ ...row, dense_rank: index + 1 }));
  const result = rankPassages(tied, "strasse café 42", "hybrid");
  assert.deepEqual(result.map(row => [row.chunk_id, row.dense_rank, row.bm25_rank]), [
    ["a", 2, 1], ["b", 1, 2],
  ]);
  assert.equal(result[0].score, result[1].score);
});

test("exact evidence bytes and validated citations match Python", () => {
  assert.equal(evidence, fixture.evidence);
  const byteLength = Buffer.byteLength(evidence);
  assert.equal(packEvidence(matches, byteLength).evidence, evidence);
  assert.notEqual(packEvidence(matches, byteLength - 1).evidence, evidence);
  const withOversized = [{ ...matches[0], text: "é".repeat(1000) }, ...matches];
  assert.equal(packEvidence(withOversized, fixture.budget).evidence, evidence);
  assert.deepEqual(parseAnswer(fixture.raw, context), fixture.answer);
});

test("citation validation rejects missing, unassigned and inline citations and duplicate fields", () => {
  for (const raw of [
    '{"status":"answered","claims":[{"text":"claim","citations":[]}]}',
    '{"status":"answered","claims":[{"text":"claim","citations":["S9"]}]}',
    '{"status":"answered","claims":[{"text":"claim"}]}',
    '{"status":"answered","claims":[{"text":"claim [S٢]","citations":["S1"]}]}',
    '{"status":"answered","claims":[{"text":"claim","text":"override","citations":["S1"]}]}',
    '{"status":"answered","status":"insufficient_evidence","claims":[]}',
    '{"status":"insufficient_evidence","claims":[{"text":"claim","citations":["S1"]}]}',
  ]) assert.throws(() => parseAnswer(raw, context), SyntaxError);
  assert.deepEqual(parseAnswer('{"status":"insufficient_evidence","claims":[]}', context), {
    status: "insufficient_evidence", answer: ABSTENTION, citations: [],
  });
});

test("embedding uses the Python prompt, one request and 768 dimensions", async () => {
  let calls = 0;
  const provider = gemini("server-key", deadline, async (url, options) => {
    calls++;
    assert.equal(url, "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-2:batchEmbedContents");
    assert.equal(new Headers(options?.headers).get("x-goog-api-key"), "server-key");
    assert.equal(options?.redirect, "error");
    assert.deepEqual(JSON.parse(String(options?.body)), {
      requests: [{
        model: "models/gemini-embedding-2",
        content: { parts: [{ text: "task: search result | query: café" }] },
        outputDimensionality: 768,
      }],
    });
    return Response.json({ embeddings: [{ values: vector, statistics: { tokenCount: 8 } }] });
  });
  assert.deepEqual(await provider.embed("café"), { vector, token_count: 8 });
  assert.equal(calls, 1);
});

test("generation passes structured evidence, rejects truncation and reports Gemini token usage", async () => {
  let finishReason = "STOP";
  const provider = gemini("server-key", deadline, async (url, options) => {
    assert.equal(url, "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent");
    const body = JSON.parse(String(options?.body));
    assert.deepEqual(JSON.parse(body.contents[0].parts[0].text), {
      question: fixture.question, evidence: JSON.parse(evidence),
    });
    assert.equal(body.generationConfig.maxOutputTokens, 512);
    assert.equal(body.generationConfig.responseMimeType, "application/json");
    assert.deepEqual(body.generationConfig.responseJsonSchema.required, ["status", "claims"]);
    return Response.json({
      candidates: [{ finishReason, content: { parts: [{ thought: true, text: "private" }, { text: fixture.raw }] } }],
      usageMetadata: { promptTokenCount: 50, candidatesTokenCount: 16, totalTokenCount: 70, thoughtsTokenCount: 4 },
    });
  });
  const result = await provider.generate(fixture.question, evidence, context);
  assert.equal(result.answer, fixture.answer.answer);
  assert.ok(result.latency_ms >= 0);
  assert.deepEqual(result.token_usage, { prompt_tokens: 50, output_tokens: 16, total_tokens: 70, thinking_tokens: 4 });

  finishReason = "MAX_TOKENS";
  await assert.rejects(provider.generate(fixture.question, evidence, context), { reason: "invalid_response" });
});

test("quota, invalid embeddings, transport errors and deadlines are sanitized without retry", async () => {
  for (const [reply, reason] of [
    [() => new Response("private provider body", { status: 429 }), "quota"],
    [() => new Response("private provider body", { status: 504 }), "timeout"],
    [() => Response.json({ embeddings: [{ values: vector, statistics: { truncated: true } }] }), "invalid_response"],
    [() => Response.json({ embeddings: [{ values: vector.map(() => 1e-90) }] }), "invalid_response"],
    [() => new Response("x".repeat(65_537)), "invalid_response"],
    [() => { throw new Error("private error"); }, "upstream"],
  ] as const) {
    let calls = 0;
    const provider = gemini("server-key", deadline, async () => { calls++; return reply(); });
    await assert.rejects(provider.embed("café"), { message: reason });
    assert.equal(calls, 1);
  }

  const controller = new AbortController();
  let aborted = false;
  const provider = gemini("server-key", controller.signal, async () => new Response(new ReadableStream({
    cancel() { aborted = true; },
  })));
  const pending = provider.embed("café");
  setImmediate(() => controller.abort());
  await assert.rejects(pending, { message: "timeout" });
  assert.equal(aborted, true);
});

test("BM25 abstains locally without a provider call and rechecks the corpus before returning", async () => {
  const provider = gemini("server-key", deadline, async () => { assert.fail("Unexpected provider call"); });
  const result = await queryRag("unmatched query", "bm25", {
    ready: async () => true,
    search: async (supplied, hybrid) => {
      assert.equal(supplied, null);
      assert.equal(hybrid, false);
      return lexical;
    },
  }, provider);
  assert.equal(result.status, "insufficient_evidence");
  assert.equal(result.answer, ABSTENTION);
  assert.deepEqual(result.passages, []);
  assert.equal(result.metrics.generation_ms, null);

  await assert.rejects(queryRag("café", "dense", {
    ready: async () => false,
    search: async () => { assert.fail("Unexpected database search"); },
  }, provider), UnavailableError);
});
