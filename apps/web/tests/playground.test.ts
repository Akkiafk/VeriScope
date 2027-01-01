import assert from "node:assert/strict";
import test from "node:test";
import { questionProblem } from "../app/playground/rag-client.ts";

test("playground accepts trimmed Unicode and multiline questions within API bounds", () => {
  for (const question of ["  How does BM25 work?\nWhen is it useful?  ", "é".repeat(512), "🧪".repeat(256), '"'.repeat(512)]) {
    assert.equal(questionProblem(question, "hybrid"), null);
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
    const problem = questionProblem(question, "bm25");
    assert.match(problem ?? "", expected);
  }
});
