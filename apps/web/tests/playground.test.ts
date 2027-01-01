import assert from "node:assert/strict";
import test from "node:test";
import { questionProblem, requestAnswer } from "../app/playground/rag-client.ts";

const declarations = { adult: true, professional: true, mayShare: true };
const source = "https://github.com/Akkiafk/VeriScope/blob/465be0e1461c4928648fb53cf5ec84c98341eecc/corpora/veriscope-technical-notes/dense-retrieval.md";

test("playground accepts trimmed Unicode and multiline questions within API bounds", () => {
  for (const question of ["  How does BM25 work?\nWhen is it useful?  ", "é".repeat(512), "🧪".repeat(256), '"'.repeat(512)]) {
    assert.equal(questionProblem(question, "hybrid", declarations), null);
  }
});

test("playground checks empty, oversized and unsupported question input before sending", () => {
  for (const [question, expected] of [
    [" \t\n ", /enter a question/i],
    ["x".repeat(513), /512 characters/],
    ["🧪".repeat(257), /too large/],
    ["hello\u0000", /control characters/],
    ["hello\ud800", /control characters/],
  ] as const) {
    const problem = questionProblem(question, "bm25", declarations);
    assert.match(problem ?? "", expected);
  }
});

test("client sends declarations and requires complete attribution with a pinned source link", async t => {
  const passage = {
    chunk_id: "fixture-chunk", rank: 1, title: "Dense Retrieval and Embeddings", text: "Fixture",
    section_heading: null, label: null, attribution: "VeriScope original technical notes",
    source_version: "1.0.0", source_url: source,
  };
  const question = "How does dense retrieval work?";
  const send = t.mock.method(globalThis, "fetch", async (url: RequestInfo | URL, init?: RequestInit) => {
    assert.equal(url, "/api/rag");
    assert.deepEqual(JSON.parse(String(init?.body)), { question, strategy: "dense", declarations });
    return Response.json({
      status: "answered", answer: "Fixture answer", retrieval_strategy: "dense", passages: [passage], citations: [],
    });
  });
  assert.ok("result" in await requestAnswer(question, "dense", declarations));

  for (const changes of [
    { source_url: undefined }, { source_url: "javascript:alert(1)" },
    { source_url: source.replace(/blob\/[a-f0-9]{40}/, "blob/main") },
    { source_url: source.replace("https:", "http:") },
    { source_version: undefined }, { source_version: " " }, { attribution: "" },
  ]) {
    send.mock.mockImplementationOnce(async () => Response.json({
      status: "answered", answer: "Fixture answer", retrieval_strategy: "dense",
      passages: [{ ...passage, ...changes }], citations: [],
    }));
    assert.ok("error" in await requestAnswer(question, "dense", declarations));
  }
});
