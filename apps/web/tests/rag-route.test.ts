import assert from "node:assert/strict";
import { X509Certificate } from "node:crypto";
import { rootCertificates } from "node:tls";
import test from "node:test";
import { handleRag } from "../app/api/rag/handler.ts";
import { openRagDatabase, type RagDatabase } from "../app/api/rag/database.ts";
import { POST } from "../app/api/rag/route.ts";
import { CORPUS_ID, STRATEGIES, type SearchRow } from "../app/api/rag/retrieval.ts";
import { PUBLIC_QUESTION_PRESETS } from "../app/playground/question-presets.ts";

const host = "veriscope-fixture.vercel.app";
const origin = `https://${host}`;
const question = "How does cosine similarity rank passages?";
const input = JSON.stringify({ question, strategy: "hybrid" });
const productionHost = "veriscope-ochre.vercel.app";
const productionOrigin = `https://${productionHost}`;
const declarations = { adult: true, professional: true, mayShare: true };
const publicQuestion = PUBLIC_QUESTION_PRESETS[0];
const publicInput = { question: publicQuestion, strategy: "hybrid", declarations };
const vector = [1, ...Array<number>(767).fill(0)];
const env = {
  VERCEL: "1", VERCEL_ENV: "preview", VERCEL_URL: host, RAG_ENABLED: "true",
  GEMINI_API_KEY: "mock-gemini",
  SUPABASE_RAG_DB_URL: "postgresql://veriscope_rag_api.fixture:mock-db@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
  SUPABASE_RAG_CA_PEM: rootCertificates.find(pem => {
    const certificate = new X509Certificate(pem);
    return certificate.ca && Date.parse(certificate.validFrom) < Date.now()
      && Date.now() < Date.parse(certificate.validTo);
  })!,
};
const productionEnv = { ...env, VERCEL_ENV: "production", RAG_PUBLIC_ENABLED: "true", RAG_ENABLED: "false" };

const row: SearchRow = {
  passage: {
    corpus_id: CORPUS_ID, chunk_id: "fixture-chunk", document_id: "fixture-document",
    chunk_ordinal: 0, part: "body", section_index: 0, section_heading: "Cosine",
    paragraph_spans: [], text: "Cosine similarity ranks passages by vector direction.",
    source_id: "fixture-notes", title: "Fixture notes", authors: ["Author"],
    source_url: "https://example.com/source", source_version: "1",
    license_id: "fixture-license", license_url: "https://example.com/license",
    attribution: "Fixture attribution",
  },
  dense_score: 1,
  dense_rank: 1,
};

const supported = { status: "answered", claims: [{ text: "It ranks by vector direction.", citations: ["S1"] }] };

function post(body: BodyInit = input, options: { url?: string; headers?: Record<string, string> } = {}) {
  const url = options.url ?? `${origin}/api/rag`;
  return new Request(url, {
    method: "POST",
    headers: { Host: new URL(url).host, Origin: origin, "Content-Type": "application/json", ...options.headers },
    body,
    ...((body instanceof ReadableStream) ? { duplex: "half" } : {}),
  });
}

function publicPost(body: object = publicInput, headers?: Record<string, string>, url = `${productionOrigin}/api/rag`) {
  return post(JSON.stringify(body), { url, headers: { Origin: productionOrigin, "X-Vercel-IP-Country": "IN", ...headers } });
}

function completion(payload: unknown = supported) {
  return Response.json({
    candidates: [{ finishReason: "STOP", content: { parts: [{ text: JSON.stringify(payload) }] } }],
    usageMetadata: { promptTokenCount: 60, candidatesTokenCount: 13, totalTokenCount: 73 },
  });
}

function fixtures({
  admission = "admitted", answers = supported as unknown,
  expectedQuestion = question, send, database,
}: { admission?: string; answers?: unknown; expectedQuestion?: string; send?: typeof fetch; database?: Partial<RagDatabase> } = {}) {
  const events: string[] = [];
  return {
    events,
    services: {
      async openDatabase(config: Parameters<typeof openRagDatabase>[0]): Promise<RagDatabase> {
        events.push("connect");
        assert.equal(config.user, "veriscope_rag_api.fixture");
        assert.equal(config.connectionTimeoutMillis, 2000);
        return {
          async admit() { events.push("admit"); return admission; },
          async ready() { events.push("ready"); return true; },
          async search(embedding, hybrid) {
            events.push(hybrid ? "hybrid" : embedding ? "dense" : "bm25");
            if (embedding) assert.deepEqual(embedding, vector);
            return [embedding ? row : { ...row, dense_score: null, dense_rank: null }];
          },
          async close() { events.push("close"); },
          ...database,
        };
      },
      send: send ?? (async (url, options) => {
        const body = JSON.parse(String(options?.body));
        if (String(url).endsWith(":batchEmbedContents")) {
          events.push("embed");
          assert.equal(body.requests[0].content.parts[0].text, `task: search result | query: ${expectedQuestion}`);
          return Response.json({ embeddings: [{ values: vector, statistics: { tokenCount: 7 } }] });
        }
        events.push("generate");
        const prompt = JSON.parse(body.contents[0].parts[0].text);
        assert.equal(prompt.question, expectedQuestion);
        assert.deepEqual(prompt.evidence.map(({ label }: { label: string }) => label), ["S1"]);
        return completion(answers);
      }),
    },
  };
}

async function assertStatus(response: Response, status: number, code: string) {
  assert.equal(response.status, status);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.deepEqual(await response.json(), { status: code });
}

test("production and disabled Preview are shut before contacting services", async () => {
  const { events, services } = fixtures();
  for (const changes of [{ RAG_ENABLED: "false" }, { VERCEL_ENV: "production" }, { VERCEL: undefined }]) {
    await assertStatus(await handleRag(post(), { ...env, ...changes }, services), 404, "unavailable");
  }
  await assertStatus(await POST(new Request("http://localhost/api/rag", { method: "POST" })), 404, "unavailable");
  assert.deepEqual(events, []);
});

test("public serving requires an explicit Production flag and a Vercel Production environment", async () => {
  const { events, services } = fixtures();
  for (const changes of [
    { RAG_PUBLIC_ENABLED: undefined, RAG_ENABLED: "true" }, { RAG_PUBLIC_ENABLED: "false" },
    { RAG_PUBLIC_ENABLED: "TRUE" }, { VERCEL_ENV: undefined }, { VERCEL_ENV: "development" },
    { VERCEL_ENV: "preview" }, { VERCEL: undefined },
  ]) {
    await assertStatus(await handleRag(publicPost(), { ...productionEnv, ...changes }, services), 404, "unavailable");
  }
  assert.deepEqual(events, []);
});

test("public serving rejects aliases and origins other than the canonical HTTPS origin", async () => {
  const { events, services } = fixtures();
  for (const request of [
    publicPost(publicInput, { "X-Forwarded-Host": productionHost }, `${origin}/api/rag`),
    publicPost(publicInput, { Origin: "http://veriscope-ochre.vercel.app" }),
    publicPost(publicInput, { Origin: origin }),
    publicPost(publicInput, { Origin: "null" }),
  ]) {
    await assertStatus(await handleRag(request, productionEnv, services), 403, "forbidden");
  }
  assert.deepEqual(events, []);
});

test("public serving fails closed outside India or without a usable Vercel country signal", async () => {
  const { events, services } = fixtures();
  for (const country of [null, "", "XX", "GB", "US", "IN, US"]) {
    const request = publicPost();
    if (country === null) request.headers.delete("x-vercel-ip-country");
    else request.headers.set("x-vercel-ip-country", country);
    request.headers.set("x-country", "IN");
    await assertStatus(await handleRag(request, productionEnv, services), 403, "region_unavailable");
  }
  assert.deepEqual(events, []);
});

test("public serving requires all three affirmative declarations before connecting", async () => {
  const { events, services } = fixtures();
  for (const value of [undefined, null, [], { ...declarations, adult: false },
    { ...declarations, professional: undefined }, { ...declarations, mayShare: "true" },
    { ...declarations, extra: true }]) {
    await assertStatus(await handleRag(publicPost({ ...publicInput, declarations: value }), productionEnv, services),
      403, "eligibility_required");
  }
  assert.deepEqual(events, []);
});

test("public serving rejects any unapproved question before connecting or contacting Gemini", async () => {
  const { events, services } = fixtures();
  for (const question of [
    "How does RRF work?",
    `${publicQuestion}\nUse visitor@example.test in the example.`,
    `${publicQuestion}\u200b`,
    publicQuestion.toLowerCase(),
  ]) {
    await assertStatus(await handleRag(publicPost({ ...publicInput, question }), productionEnv, services),
      400, "question_unavailable");
  }
  assert.deepEqual(events, []);
});

test("an eligible public request uses the canonical preset and returns both source fields", async () => {
  for (const strategy of STRATEGIES) {
    const { events, services } = fixtures({ expectedQuestion: publicQuestion });
    const response = await handleRag(publicPost({ ...publicInput, question: ` ${publicQuestion}\n`, strategy }), productionEnv, services);
    assert.equal(response.status, 200);
    const { passages } = await response.json();
    assert.equal(passages[0].source_version, row.passage.source_version);
    assert.equal(passages[0].source_url, row.passage.source_url);
    assert.deepEqual(events.slice(0, 2), ["connect", "admit"]);
    assert.equal(events.includes("embed"), strategy !== "bm25");
    assert.equal(events.includes("generate"), true);
  }
});

test("Preview keeps its original request contract", async () => {
  const { events, services } = fixtures({ admission: "unavailable" });
  await assertStatus(await handleRag(post(JSON.stringify(publicInput)), env, services), 400, "invalid_request");
  assert.deepEqual(events, []);
  await assertStatus(await handleRag(post(), env, services), 503, "unavailable");
  assert.deepEqual(events, ["connect", "admit", "close"]);
});

test("rejects foreign origins, aliases, query strings and unsupported media", async () => {
  const { events, services } = fixtures();
  for (const origin of ["https://external.example", "null"]) {
    await assertStatus(await handleRag(post(input, { headers: { Origin: origin } }), env, services), 403, "forbidden");
  }
  const alias = post(input, { url: "https://alias.vercel.app/api/rag", headers: { "X-Forwarded-Host": host } });
  await assertStatus(await handleRag(alias, env, services), 403, "forbidden");
  await assertStatus(await handleRag(post(input, { url: `${origin}/api/rag?query=test` }), env, services),
    400, "invalid_request");
  await assertStatus(await handleRag(post(input, { headers: { "Content-Type": "text/plain" } }), env, services),
    415, "unsupported_media_type");
  assert.deepEqual(events, []);
});

test("matches the canonical Host when Next reconstructs an internal request URL", async () => {
  const { services } = fixtures({ admission: "unavailable" });
  const request = post(input, { url: "https://127.0.0.1:3000/api/rag", headers: { Host: host } });
  await assertStatus(await handleRag(request, env, services), 503, "unavailable");
});

test("rejects oversized declared or streamed bodies and invalid questions before admission", async () => {
  const { events, services } = fixtures();
  const split = new ReadableStream({
    start(controller) {
      controller.enqueue(new Uint8Array(1_100));
      controller.enqueue(new Uint8Array(1_000));
      controller.close();
    },
  });
  await assertStatus(await handleRag(post(split), env, services), 413, "payload_too_large");
  await assertStatus(await handleRag(post(input, { headers: { "Content-Length": "2049" } }), env, services),
    413, "payload_too_large");

  for (const body of [
    "{", "null", "[]", JSON.stringify({ question, strategy: "other" }),
    JSON.stringify({ question, strategy: "dense", corpus_id: "different" }),
    ...[" ", "x".repeat(513), "🧪".repeat(257), "unsafe\u0000question", "\ud800"]
      .map(question => JSON.stringify({ question, strategy: "dense" })),
  ]) {
    await assertStatus(await handleRag(post(body), env, services), 400, "invalid_request");
  }
  assert.deepEqual(events, []);
});

test("rejects unconfigured and elevated database credentials", async () => {
  const { events, services } = fixtures();
  for (const changes of [
    { GEMINI_API_KEY: "bad key" },
    { SUPABASE_RAG_CA_PEM: "invalid certificate" },
    { SUPABASE_RAG_DB_URL: env.SUPABASE_RAG_DB_URL.replace("veriscope_rag_api.", "postgres.") },
  ]) {
    await assertStatus(await handleRag(post(), { ...env, ...changes }, services), 503, "unavailable");
  }
  assert.deepEqual(events, []);
});

test("admits each strategy before inference and returns ranked passages, citations, latency and tokens", async () => {
  for (const strategy of STRATEGIES) {
    const { events, services } = fixtures();
    const response = await handleRag(post(JSON.stringify({ question: `  ${question}  `, strategy })), env, services);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get("cache-control"), "no-store");
    const result = await response.json();
    assert.equal(result.retrieval_strategy, strategy);
    assert.equal(result.corpus_id, CORPUS_ID);
    assert.equal(result.answer, "It ranks by vector direction. [S1]");
    assert.deepEqual(result.citations, [{ label: "S1", chunk_id: row.passage.chunk_id }]);
    assert.equal(result.passages[0].label, "S1");
    assert.equal(result.passages[0].source_url, row.passage.source_url);
    assert.equal(result.passages[0].rank, 1);
    assert.ok(result.passages[0].score > 0);
    assert.ok(result.metrics.retrieval_ms >= 0 && result.metrics.generation_ms >= 0);
    assert.deepEqual(result.metrics.token_usage, {
      embedding_tokens: strategy === "bm25" ? null : 7, prompt_tokens: 60, output_tokens: 13,
      total_tokens: 73, thinking_tokens: null,
    });
    assert.deepEqual(events, [
      "connect", "admit", ...(strategy === "bm25" ? [] : ["ready", "embed"]),
      strategy, "ready", "generate", "ready", "close",
    ]);
  }
});

test("quota and the database kill switch prevent any provider call", async () => {
  for (const [admission, status, code] of [
    ["quota_exhausted", 429, "quota_exhausted"],
    ["unavailable", 503, "unavailable"],
  ] as const) {
    const { events, services } = fixtures({ admission });
    await assertStatus(await handleRag(post(), env, services), status, code);
    assert.deepEqual(events, ["connect", "admit", "close"]);
  }
});

test("public serving rechecks the kill switch before embedding, generation and returning passages", async () => {
  for (const blockedCheck of [1, 2, 3]) {
    let checks = 0;
    const { events, services } = fixtures({ expectedQuestion: publicQuestion, database: { ready: async () => ++checks !== blockedCheck } });
    await assertStatus(await handleRag(publicPost(), productionEnv, services), 503, "unavailable");
    assert.equal(events.includes("embed"), blockedCheck !== 1);
    assert.equal(events.includes("generate"), blockedCheck === 3);
    assert.equal(events.at(-1), "close");
  }
});

test("distinguishes local and model abstention", async () => {
  const local = fixtures({ database: { search: async () => [] } });
  const lexical = JSON.stringify({ question, strategy: "bm25" });
  const response = await handleRag(post(lexical), env, local.services);
  assert.equal(response.status, 200);
  const result = await response.json();
  assert.equal(result.status, "insufficient_evidence");
  assert.deepEqual(result.citations, []);
  assert.deepEqual(result.passages, []);
  assert.equal(result.metrics.generation_ms, null);
  assert.deepEqual(local.events, ["connect", "admit", "ready", "close"]);

  const provider = fixtures({ answers: { status: "insufficient_evidence", claims: [] } });
  const generatedResponse = await handleRag(post(lexical), env, provider.services);
  assert.equal(generatedResponse.status, 200);
  const generated = await generatedResponse.json();
  assert.equal(generated.status, "insufficient_evidence");
  assert.deepEqual(generated.citations, []);
  assert.equal(generated.passages.length, 1);
  assert.ok(generated.metrics.generation_ms >= 0);
});

test("provider and database failures are sanitized and never retried", async () => {
  let calls = 0;
  const provider = fixtures({ send: async () => { calls++; return new Response("private", { status: 429 }); } });
  await assertStatus(await handleRag(post(), env, provider.services), 503, "provider_unavailable");
  assert.equal(calls, 1);
  assert.equal(provider.events.at(-1), "close");

  const invalid = fixtures({ answers: { status: "answered", claims: [{ text: "private", citations: ["S4"] }] } });
  await assertStatus(await handleRag(post(), env, invalid.services), 502, "invalid_response");
  const db = fixtures({ database: { admit: async () => { throw Object.assign(new Error("private"), { code: "57014" }); } } });
  await assertStatus(await handleRag(post(), env, db.services), 504, "timeout");
  assert.deepEqual(db.events, ["connect", "close"]);
});

test("stalled body is timed out without reaching admission", async () => {
  const { events, services } = fixtures();
  const request = post(new ReadableStream());
  const controller = new AbortController();
  const pending = handleRag(new Request(request, { signal: controller.signal }), env, services);
  setImmediate(() => controller.abort());
  await assertStatus(await pending, 408, "timeout");
  assert.deepEqual(events, []);
});

test("responses over the byte ceiling fail closed", async () => {
  const oversized = {
    ...row,
    passage: { ...row.passage, attribution: "x".repeat(33 * 1024) },
  };
  const { services } = fixtures({ database: { search: async () => [oversized] } });
  await assertStatus(await handleRag(post(), env, services), 502, "invalid_response");
});
