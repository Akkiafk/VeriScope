import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { parseRun, projectRun } from "../evaluation/contract.ts";
import { displayCoverage, displayMetric, loadRuns, runLabel, selectK } from "../evaluation/presentation.ts";

const artifacts: unknown[] = JSON.parse(readFileSync(new URL("../evaluation/runs.v1.json", import.meta.url), "utf8"));
const names = ["phase5-synthetic-live", "phase5-judge-live", "phase5-synthetic-mocked"];
const { runs } = loadRuns(artifacts);
const [live, development, mocked] = runs;

test("three separately identified runs satisfy the public contract", () => {
  assert.equal(runs.length, 3);
  assert.equal(new Set(runs.map((run) => run.run_id)).size, 3);
  assert.deepEqual(runs.map(runLabel), [
    "Synthetic test · Recorded live provider",
    "Synthetic development judge · Recorded live provider",
    "Synthetic test · Mocked provider",
  ]);
  assert.deepEqual(development.configuration.strategies, ["bm25"]);
  assert.deepEqual(runs.map((run) => run.configuration.judge.enabled), [false, true, false]);
  assert.equal(live.git.dirty, true);
});

for (const [index, name] of names.entries()) {
  const path = new URL(`../../../data/processed/evaluation/${name}.json`, import.meta.url);
  test(`published values match ${name} when the local export is available`, { skip: !existsSync(path) }, () => {
    const source = JSON.parse(readFileSync(path, "utf8"));
    const run = runs[index];
    assert.deepEqual(projectRun(source), artifacts[index]);
    for (const key of ["run_id", "timestamp_utc", "git", "configuration", "provider", "runtime_ms", "status"] as const) {
      assert.deepEqual(run[key], source[key]);
    }
    assert.deepEqual(run.aggregate.strategies, source.aggregate.strategies);
    for (const [key, value] of Object.entries(run.aggregate.coverage)) assert.equal(value, source.aggregate.coverage[key]);
  });
}

test("publication removes unknown fields even when nested and rejects unreviewed metadata values", () => {
  const input = {
    ...live, fixture: { counts: { rows: "internal-fixture" } },
    questions: [{ id: "private-question", paper_id: "private-paper", gold: "protected content" }],
    dataset: { ...live.dataset, selected_question_ids: ["private-question"], path: "/private/source" },
    corpus: { ...live.corpus, id: "internal-corpus" },
    configuration: { ...live.configuration, generation: { ...live.configuration.generation, secret: "secret-value" } },
    aggregate: { ...live.aggregate, coverage: { ...live.aggregate.coverage, excluded_retrieval_cases: { private: "unanswerable" } } },
  };
  assert.deepEqual(projectRun(input), live);
  assert.equal(parseRun(input), null);
  assert.throws(() => projectRun({ ...input, dataset: { ...input.dataset, source: "https://private.test/export" } }));
  assert.throws(() => projectRun({ ...input, dataset: { ...input.dataset, kind: "research" } }));
});

test("missing metrics and token totals remain distinct from measured zeros", () => {
  assert.equal(displayMetric(live.aggregate.strategies.dense.generation?.answer_metrics.exact_match), "0");
  assert.equal(displayMetric(live.aggregate.strategies.dense.generation?.judge.correctness), "Unavailable");
  assert.equal(displayMetric(mocked.provider.stages.generation.token_usage.thinking_tokens.observed_total), "Unavailable");
  assert.equal(displayMetric(0), "0");
  assert.equal(displayCoverage(0), "0%");
  assert.equal(displayCoverage(null), "Unavailable");
  const input = structuredClone(live);
  input.provider.stages.generation.token_usage.output_tokens.observed_total = 0;
  assert.equal(parseRun(input)?.provider.stages.generation.token_usage.output_tokens.observed_total, 0);
});

test("unsupported schema, malformed values, invalid ranges and impossible counts are rejected", () => {
  assert.equal(parseRun({ ...live, schema_version: 2 }), null);
  assert.equal(parseRun({ ...live, timestamp_utc: "2027-02-31T00:00:00Z" }), null);
  assert.equal(parseRun({ ...live, run_id: "<script>alert(1)</script>" }), null);
  for (const score of [-1, 1.01, Infinity, NaN, "0", null]) {
    const input = structuredClone(live);
    Object.assign(input.aggregate.strategies.dense.retrieval.macro[3], { recall: score });
    assert.equal(parseRun(input), null);
  }
  const input = structuredClone(live);
  input.aggregate.strategies.dense.generation!.answer_metrics.scored_cases = 42;
  assert.equal(parseRun(input), null);
  input.aggregate.strategies.dense.generation!.answer_metrics.scored_cases = 3;
  input.provider.stages.generation.token_usage.prompt_tokens.reported_responses = 100;
  assert.equal(parseRun(input), null);
});

test("unsupported strategy and K combinations cannot be published or selected", () => {
  for (const ks of [[], [0], [3, 3], [11], [1, 3, 5, 10, 100], [1, 3, 5]]) {
    assert.equal(parseRun({ ...live, configuration: { ...live.configuration, ks } }), null);
  }
  for (const strategies of [["unsupported"], ["dense"], ["dense", "dense", "hybrid"]]) {
    assert.equal(parseRun({ ...live, configuration: { ...live.configuration, strategies } }), null);
  }
  assert.equal(selectK(live, 10), 10);
  assert.equal(selectK(live, 8), 1);
});

test("failed and partial runs retain available cohorts while inconsistent status is rejected", () => {
  const input = structuredClone(development);
  input.aggregate.coverage.expected_cases = 3;
  input.aggregate.coverage.selected_cases = 3;
  assert.equal(parseRun(input), null);
  input.status = "failed";
  assert.equal(parseRun(input)?.aggregate.coverage.completed_cases, 1);
  const noMeasurements = { count: 0, mean: null, median: null, p95: null };
  input.corpus = null;
  Object.assign(input.aggregate.coverage, {
    completed_cases: 0, mapped_retrieval_cases: 0, common_scored_cases: 0, common_retrieval_coverage: null,
  });
  input.configuration.generation.enabled = false;
  input.configuration.judge.enabled = false;
  const arm = input.aggregate.strategies.bm25;
  arm.generation = null;
  arm.retrieval.statuses = {};
  arm.retrieval.scored_cases = 0;
  arm.retrieval.latency_ms = noMeasurements;
  arm.retrieval.successful_latency_ms = noMeasurements;
  for (const metric of Object.values(arm.retrieval.macro)) {
    for (const key of Object.keys(metric) as (keyof typeof metric)[]) metric[key] = null;
  }
  assert.equal(parseRun(input)?.aggregate.strategies.bm25.retrieval.macro[1].recall, null);
});

test("malformed, repeated and empty data yield safe dashboard inputs", () => {
  assert.deepEqual(loadRuns(null), { runs: [], unavailable: 1 });
  assert.deepEqual(loadRuns([]), { runs: [], unavailable: 0 });
  assert.deepEqual(loadRuns([{}, live, live, null]), { runs: [live], unavailable: 3 });
});
