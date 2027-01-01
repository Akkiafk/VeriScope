// The same field allowlist drives publication and strict runtime decoding.
type Decoder<T> = (value: unknown, project: boolean, path: string) => T;
type Decoded<T> = T extends Decoder<infer Value> ? Value : never;

function invalid(path: string): never {
  throw new Error(`Invalid evaluation artifact at ${path}`);
}

function record(value: unknown, path: string): Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) invalid(path);
  return value as Record<string, unknown>;
}

function object<S extends Record<string, Decoder<unknown>>>(shape: S): Decoder<{ [K in keyof S]: Decoded<S[K]> }> {
  return (value, project, path) => {
    const input = record(value, path);
    if (!project && Object.keys(input).some((key) => !Object.hasOwn(shape, key))) invalid(path);
    return Object.fromEntries(Object.entries(shape).map(([key, decode]) =>
      [key, decode(Object.hasOwn(input, key) ? input[key] : undefined, project, `${path}.${key}`)])) as { [K in keyof S]: Decoded<S[K]> };
  };
}

function oneOf<const T extends string | number>(...options: T[]): Decoder<T> {
  return (value, _, path) => options.includes(value as T) ? value as T : invalid(path);
}

function pattern(expression: RegExp): Decoder<string> {
  return (value, _, path) => typeof value === "string" && expression.test(value) ? value : invalid(path);
}

function number(min: number, max: number, integer = false): Decoder<number> {
  return (value, _, path) => typeof value === "number" && Number.isFinite(value) &&
    value >= min && value <= max && (!integer || Number.isSafeInteger(value)) ? value : invalid(path);
}

const count = number(0, Number.MAX_SAFE_INTEGER, true);
const positive = number(1, Number.MAX_SAFE_INTEGER, true);
const duration = number(0, Number.MAX_VALUE);
const depth = number(1, 100, true);
const boolean: Decoder<boolean> = (value, _, path) => typeof value === "boolean" ? value : invalid(path);

function nullable<T>(decode: Decoder<T>): Decoder<T | null> {
  return (value, project, path) => value === null ? null : decode(value, project, path);
}

function distinct<T>(decode: Decoder<T>, limit: number): Decoder<T[]> {
  return (value, project, path) => {
    if (!Array.isArray(value) || !value.length || value.length > limit) invalid(path);
    const items = value.map((item, index) => decode(item, project, `${path}.${index}`));
    if (new Set(items).size !== items.length) invalid(path);
    return items;
  };
}

function dictionary<T>(key: Decoder<string>, decode: Decoder<T>): Decoder<Record<string, T>> {
  return (value, project, path) => Object.fromEntries(Object.entries(record(value, path)).map(([name, item]) =>
    [key(name, project, path), decode(item, project, `${path}.${name}`)]));
}

export const strategies = ["dense", "bm25", "hybrid"] as const;
export const metricKeys = ["recall", "precision", "mrr", "ndcg", "hit_rate"] as const;
const strategy = oneOf(...strategies);
const score = nullable(number(0, 1));
const ms = nullable(duration);
const latency = object({ count, mean: ms, median: ms, p95: ms });
const ranking = object({ recall: score, precision: score, mrr: score, ndcg: score, hit_rate: score });
const retrieval = object({
  statuses: dictionary(oneOf("retrieved", "provider_error", "retrieval_error"), count),
  scored_cases: count, latency_ms: latency, successful_latency_ms: latency,
  macro: dictionary(pattern(/^(?:[1-9][0-9]?|100)$/), ranking),
});
const judgeStatuses = dictionary(oneOf(
  "disabled", "not_applicable", "claim_limit", "no_references", "scored", "provider_error", "validation_error",
), count);
const generation = object({
  statuses: dictionary(oneOf("answered", "insufficient_evidence", "provider_error", "validation_error", "retrieval_failed"), count),
  answer_metrics: object({ eligible_cases: count, scored_cases: count, coverage: score, exact_match: score, token_f1: score }),
  abstention: object({
    confusion_matrix: object({ tp: count, fp: count, tn: count, fn: count }),
    denominators: object({ accuracy: count, precision: count, recall: count, f1: count,
      false_abstention_rate: count, unanswerable_answering_rate: count }),
    eligible_cases: count, scored_cases: count, execution_failures: count, excluded_answerability: count,
    coverage: score, accuracy: score, precision: score, recall: score, f1: score,
    false_abstention_rate: score, unanswerable_answering_rate: score,
  }),
  citation_references: object({
    statuses: dictionary(oneOf("valid", "reference_error", "not_applicable", "unavailable"), count),
    missing_claims: nullable(count), invalid_claims: nullable(count),
  }),
  judge: object({
    correctness: score, groundedness: score, citation_support: score,
    scored_claims: count, scored_support_cases: count, scored_correctness_cases: count,
    unsupported_claims: nullable(count), partially_supported_claims: nullable(count),
    statuses: object({ correctness: judgeStatuses, support: judgeStatuses }),
  }),
  answer_latency_ms: latency,
  judge_latency_ms: latency,
});
const token = object({ observed_total: nullable(count), reported_responses: count });
const stage = object({
  attempts: count, retries: count, failed_attempts: count, attempt_latency_ms: latency,
  token_usage: object({ prompt_tokens: token, output_tokens: token, total_tokens: token, thinking_tokens: token }),
});
const sha256 = pattern(/^[a-f0-9]{64}$/);
const model = oneOf("gemini-3.5-flash-lite");
const queryTemplate = oneOf("task: search result | query: {content}");
const schema = object({
  schema_version: oneOf(1),
  run_id: pattern(/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/),
  timestamp_utc: pattern(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)$/),
  git: object({ commit: nullable(pattern(/^[a-f0-9]{40}$/)), dirty: nullable(boolean) }),
  status: oneOf("completed", "completed_with_failures", "failed"),
  provider_mode: oneOf("live", "mocked"),
  runtime_ms: duration,
  dataset: object({
    schema_version: oneOf(1), id: oneOf("veriscope-evaluation-fixture"), version: oneOf("1"),
    source: oneOf("veriscope/original-evaluation-fixture-v1"), kind: oneOf("synthetic"),
    authorization: oneOf("original_synthetic"), split: oneOf("dev", "test"), sha256, max_questions: nullable(positive),
  }),
  corpus: nullable(object({
    dataset_name: oneOf("veriscope-synthetic"), dataset_version: oneOf("retrieval-1"),
    purpose: oneOf("integration_fixture"), chunker_version: oneOf("section-words-v1"),
    eligible_chunks: count, eligible_content_sha256: sha256, manifest_sha256: sha256,
    overlap_words: count, target_words: positive,
  })),
  configuration: object({
    strategies: distinct(strategy, strategies.length), ks: distinct(depth, 100),
    retrieval: object({ b: number(0, 1), k1: number(0, 100), candidate_depth: number(1, 1000, true),
      rrf_k: number(0, 1_000_000, true), top_k: depth }),
    embedding: object({ model: oneOf("gemini-embedding-2"), query_template: queryTemplate,
      configuration: object({ api_version: oneOf("v1beta"), document_template: oneOf("title: {title} | text: {content}"),
        output_dimensionality: positive, query_template: queryTemplate }) }),
    generation: object({ enabled: boolean, model, context_bytes: positive, max_output_tokens: positive,
      retrieval_depth: depth, temperature: oneOf(0) }),
    judge: object({ enabled: boolean, model, rubric_version: oneOf("veriscope-judge-v1"), reference_processing_authorized: boolean }),
    provider_attempt_limits: object({ embeddings: count, generation_and_judge: count, total: count }),
  }),
  aggregate: object({
    coverage: object({ common_retrieval_coverage: score, common_scored_cases: count, completed_cases: count,
      expected_cases: count, mapped_retrieval_cases: count, selected_cases: count }),
    strategies: dictionary(strategy, object({ retrieval, generation: nullable(generation) })),
  }),
  provider: object({ attempts: count, failed_attempts: count, retries: count, stages: object({
    fixture_embedding: stage, query_embedding: stage, generation: stage, judge: stage,
  }) }),
});

export type EvaluationRun = Decoded<typeof schema>;
export type Latency = Decoded<typeof latency>;
export type Strategy = Decoded<typeof strategy>;

function check(condition: boolean, field: string) {
  if (!condition) invalid(field);
}

function sum(values: Record<string, number>) {
  return Object.values(values).reduce((total, value) => total + value, 0);
}

function checkCoverage(value: number | null, scored: number, eligible: number, field: string) {
  check(scored <= eligible && value === (eligible ? scored / eligible : null), field);
}

function checkAvailability(values: Record<string, number | null>, samples: number, field: string) {
  check(Object.values(values).every((value) => (value === null) === (samples === 0)), field);
}

function checkLatency({ count, ...values }: Latency, expected: number, field: string) {
  check(count === expected, field);
  checkAvailability(values, count, field);
}

function validateRun(run: EvaluationRun): EvaluationRun {
  const { configuration: config, aggregate, provider, dataset, status } = run;
  const { coverage, strategies: arms } = aggregate;
  const date = new Date(run.timestamp_utc);
  check(Number.isFinite(date.getTime()) && date.toISOString().slice(0, 19) === run.timestamp_utc.slice(0, 19), "timestamp_utc");
  check((run.git.commit === null) === (run.git.dirty === null), "git");
  const maxK = Math.max(...config.ks);
  const hybrid = config.strategies.includes("hybrid");
  check(config.retrieval.top_k === Math.max(maxK, config.generation.enabled ? config.generation.retrieval_depth : 1) &&
    (!hybrid || config.retrieval.candidate_depth >= config.retrieval.top_k), "configuration.retrieval");
  check(!config.judge.enabled || (dataset.split === "dev" && config.generation.enabled &&
    config.judge.reference_processing_authorized), "configuration.judge");
  check(Object.keys(arms).length === config.strategies.length && config.strategies.every((name) => Object.hasOwn(arms, name)),
    "aggregate.strategies");
  const completed = coverage.completed_cases;
  const common = coverage.common_scored_cases;
  const mapped = coverage.mapped_retrieval_cases;
  check(coverage.selected_cases === coverage.expected_cases && completed <= coverage.selected_cases &&
    mapped <= completed && (completed === coverage.selected_cases || status === "failed") &&
    (dataset.max_questions === null || coverage.selected_cases <= dataset.max_questions) &&
    (run.corpus !== null || status === "failed") && (run.corpus === null || run.corpus.overlap_words < run.corpus.target_words),
  "aggregate.coverage");
  checkCoverage(coverage.common_retrieval_coverage, common, mapped, "aggregate.coverage");
  for (const name of config.strategies) {
    const { retrieval: ranks, generation: answers } = arms[name];
    const retrieved = ranks.statuses.retrieved ?? 0;
    check(sum(ranks.statuses) === completed && ranks.scored_cases >= common &&
      ranks.scored_cases <= Math.min(mapped, retrieved) && (status !== "completed" || retrieved === completed), "retrieval.statuses");
    checkLatency(ranks.latency_ms, completed, "retrieval.latency_ms");
    checkLatency(ranks.successful_latency_ms, retrieved, "retrieval.successful_latency_ms");
    check(Object.keys(ranks.macro).length === config.ks.length && config.ks.every((k) => Object.hasOwn(ranks.macro, k)),
      "retrieval.macro");
    for (const values of Object.values(ranks.macro)) checkAvailability(values, common, "retrieval.macro");
    check((answers !== null) === config.generation.enabled, "generation");
    if (!answers) continue;
    const { answer_metrics: metrics, abstention, citation_references: citations, judge } = answers;
    const successful = (answers.statuses.answered ?? 0) + (answers.statuses.insufficient_evidence ?? 0);
    check(sum(answers.statuses) === completed && completed - retrieved === (answers.statuses.retrieval_failed ?? 0) &&
      (status !== "completed" || successful === completed), "generation.statuses");
    check(metrics.eligible_cases <= completed && metrics.scored_cases <= successful, "generation.answer_metrics");
    checkCoverage(metrics.coverage, metrics.scored_cases, metrics.eligible_cases, "generation.answer_metrics");
    checkAvailability({ exact_match: metrics.exact_match, token_f1: metrics.token_f1 }, metrics.scored_cases, "generation.answer_metrics");
    const { tp, fp, tn, fn } = abstention.confusion_matrix;
    const expected = { accuracy: tp + tn + fp + fn, precision: tp + fp, recall: tp + fn,
      f1: 2 * tp + fp + fn, false_abstention_rate: fp + tn, unanswerable_answering_rate: tp + fn };
    const numerators = { accuracy: tp + tn, precision: tp, recall: tp, f1: 2 * tp, false_abstention_rate: fp, unanswerable_answering_rate: fn };
    check(abstention.eligible_cases + abstention.excluded_answerability === completed &&
      abstention.scored_cases + abstention.execution_failures === abstention.eligible_cases &&
      abstention.scored_cases === expected.accuracy && abstention.scored_cases <= successful, "generation.abstention");
    checkCoverage(abstention.coverage, abstention.scored_cases, abstention.eligible_cases, "generation.abstention");
    for (const field of Object.keys(expected) as (keyof typeof expected)[]) {
      check(abstention.denominators[field] === expected[field], "generation.abstention.denominators");
      checkCoverage(abstention[field], numerators[field], expected[field], "generation.abstention");
    }
    check(sum(citations.statuses) === retrieved && (citations.statuses.valid ?? 0) === (answers.statuses.answered ?? 0) &&
      (citations.statuses.not_applicable ?? 0) === (answers.statuses.insufficient_evidence ?? 0), "generation.citation_references");
    check(Object.values(judge.statuses).every((counts) => sum(counts) === retrieved &&
      (config.judge.enabled ? !counts.disabled : (counts.disabled ?? 0) === retrieved)) &&
      judge.scored_correctness_cases === (judge.statuses.correctness.scored ?? 0) &&
      judge.scored_support_cases === (judge.statuses.support.scored ?? 0) &&
      judge.scored_claims >= judge.scored_support_cases &&
      (judge.scored_support_cases > 0 || judge.scored_claims === 0) &&
      (judge.unsupported_claims ?? 0) + (judge.partially_supported_claims ?? 0) <= judge.scored_claims,
    "generation.judge");
    checkAvailability({ correctness: judge.correctness }, judge.scored_correctness_cases, "generation.judge");
    checkAvailability({ groundedness: judge.groundedness, citation_support: judge.citation_support,
      unsupported: judge.unsupported_claims, partial: judge.partially_supported_claims }, judge.scored_claims, "generation.judge");
    checkLatency(answers.answer_latency_ms, retrieved, "generation.answer_latency_ms");
    const timedJudge = Object.values(judge.statuses).reduce((total, counts) =>
      total + (counts.scored ?? 0) + (counts.provider_error ?? 0) + (counts.validation_error ?? 0), 0);
    checkLatency(answers.judge_latency_ms, timedJudge, "generation.judge_latency_ms");
  }
  const stages = Object.values(provider.stages);
  for (const field of ["attempts", "failed_attempts", "retries"] as const) {
    check(provider[field] === stages.reduce((total, item) => total + item[field], 0), "provider");
  }
  check(provider.attempts <= config.provider_attempt_limits.total &&
    provider.stages.fixture_embedding.attempts + provider.stages.query_embedding.attempts <= config.provider_attempt_limits.embeddings &&
    provider.stages.generation.attempts + provider.stages.judge.attempts <= config.provider_attempt_limits.generation_and_judge,
  "provider.attempts");
  for (const item of stages) {
    check(item.retries <= item.attempts && item.failed_attempts <= item.attempts, "provider.stages");
    checkLatency(item.attempt_latency_ms, item.attempts, "provider.stages.attempt_latency_ms");
    for (const usage of Object.values(item.token_usage)) {
      check(usage.reported_responses <= item.attempts &&
        (usage.observed_total === null) === (usage.reported_responses === 0), "provider.stages.token_usage");
    }
  }
  return run;
}

export function projectRun(value: unknown) {
  return validateRun(schema(value, true, "run"));
}

export function parseRun(value: unknown): EvaluationRun | null {
  try {
    return validateRun(schema(value, false, "run"));
  } catch {
    return null;
  }
}
