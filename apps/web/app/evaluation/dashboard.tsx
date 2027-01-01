"use client";

import { useState, type ReactNode } from "react";
import { metricKeys, type EvaluationRun, type Strategy } from "../../evaluation/contract";
import { displayCoverage, displayMetric, runLabel, selectK } from "../../evaluation/presentation";
import { RetrievalChart } from "./retrieval-chart";

const strategyNames: Record<Strategy, string> = { dense: "Dense", bm25: "BM25", hybrid: "Hybrid RRF" };
const metricNames = { recall: "Recall", precision: "Precision", mrr: "MRR", ndcg: "nDCG", hit_rate: "Hit rate" };
const statusNames = { completed: "Completed", completed_with_failures: "Completed with failures", failed: "Failed" };
const stageNames = { fixture_embedding: "Fixture embedding", query_embedding: "Query embedding", generation: "Generation", judge: "Judge" };

function Table({ title, columns, rows }: { title: string; columns: string[]; rows: [string, ...ReactNode[]][] }) {
  return (
    <div className="table-scroll" role="region" aria-label={title} tabIndex={0}>
      <table>
        <caption>{title}</caption>
        <thead><tr>{columns.map((column) => <th key={column} scope="col">{column}</th>)}</tr></thead>
        <tbody>{rows.map(([label, ...cells]) => (
          <tr key={label}><th scope="row">{label}</th>{columns.slice(1).map((column, i) => <td key={column}>{cells[i]}</td>)}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function Facts({ items }: { items: [string, ReactNode][] }) {
  return <dl className="facts">{items.map(([label, value]) => (
    <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
  ))}</dl>;
}

function Provenance({ run }: { run: EvaluationRun }) {
  const { dataset, corpus, configuration: config, aggregate: { coverage }, git } = run;
  return (
    <div className="panel run-panel">
      <div className="section-heading">
        <h2>Run details</h2>
        <span className="status" data-status={run.status}>{statusNames[run.status]}</span>
      </div>
      <Facts items={[
        ["Dataset", `Original synthetic fixture v${dataset.version} · ${dataset.split === "dev" ? "Development" : "Test"}`],
        ["Corpus", corpus ? `Synthetic snapshot · ${corpus.eligible_chunks} eligible passages` : "Unavailable"],
        ["Questions", `${coverage.completed_cases} complete / ${coverage.selected_cases} selected / ${coverage.expected_cases} expected`],
        ["Common retrieval cohort", `${coverage.common_scored_cases} / ${coverage.mapped_retrieval_cases} mapped · ${displayCoverage(coverage.common_retrieval_coverage)}`],
        ["Timestamp (UTC)", <time key="time" dateTime={run.timestamp_utc}>{run.timestamp_utc.replace("T", " ").replace(/(?:Z|\+00:00)$/, "")}</time>],
        ["Provider mode", run.provider_mode === "live" ? "Recorded live provider" : "Mocked provider"],
        ["Run ID", <code key="run">{run.run_id}</code>],
        ["Git provenance", <span key="git"><code>{git.commit ?? "Unavailable"}</code>{git.dirty === null ? "" : git.dirty ? " · Dirty" : " · Clean"}</span>],
      ]} />
      <details>
        <summary>Recorded configuration and dataset fingerprints</summary>
        <Facts items={[
          ["Strategies and K", `${config.strategies.map((name) => strategyNames[name]).join(", ")} · K ${config.ks.join(", ")}`],
          ["Ranking", `Top ${config.retrieval.top_k} · candidate depth ${config.retrieval.candidate_depth} · RRF constant ${config.retrieval.rrf_k}`],
          ["BM25", `k1 ${config.retrieval.k1} · b ${config.retrieval.b}`],
          ["Embedding", `${config.embedding.model} · ${config.embedding.configuration.output_dimensionality} dimensions · ${config.embedding.configuration.api_version}`],
          ["Embedding templates", <span key="templates"><code>{config.embedding.configuration.document_template}</code><br /><code>{config.embedding.query_template}</code></span>],
          ["Generation", config.generation.enabled ? config.generation.model : "Disabled"],
          ["Generation settings", `Retrieval depth ${config.generation.retrieval_depth} · ${config.generation.context_bytes} context bytes · ${config.generation.max_output_tokens} max output tokens · temperature ${config.generation.temperature}`],
          ["Judge", config.judge.enabled ? `${config.judge.model} · ${config.judge.rubric_version}` : "Disabled"],
          ["Judge reference processing authorized", config.judge.reference_processing_authorized ? "Yes" : "No"],
          ["Attempt limits", `${config.provider_attempt_limits.total} total · ${config.provider_attempt_limits.embeddings} embedding · ${config.provider_attempt_limits.generation_and_judge} generation and judge`],
          ["Dataset fingerprint", <code key="dataset">{dataset.sha256}</code>],
          ["Corpus and manifest fingerprints", corpus ? <span key="corpus"><code>{corpus.eligible_content_sha256}</code><br /><code>{corpus.manifest_sha256}</code></span> : "Unavailable"],
        ]} />
      </details>
    </div>
  );
}

function Retrieval({ run, requestedK, setK }: { run: EvaluationRun; requestedK: number; setK: (value: number) => void }) {
  const [metric, setMetric] = useState<(typeof metricKeys)[number]>("recall");
  const { configuration: { strategies, ks }, aggregate } = run;
  const k = selectK(run, requestedK);
  const chartLabel = `${metricNames[metric]}@${k}`;
  const chartData = strategies.flatMap((name) => {
    const score = aggregate.strategies[name].retrieval.macro[k][metric];
    return score === null ? [] : [{ name: strategyNames[name], score }];
  });
  return (
    <section className="dashboard-section" aria-labelledby="retrieval-heading">
      <div className="section-heading">
        <h2 id="retrieval-heading">Retrieval</h2>
        <label className="control">Cutoff K <select value={k} onChange={(event) => setK(Number(event.target.value))}>
          {ks.map((value) => <option key={value} value={value}>{value}</option>)}
        </select></label>
      </div>
      <p>Macro averages use the same {aggregate.coverage.common_scored_cases} scored questions across the selected strategies.</p>
      <div className="panel chart-panel">
        <div className="section-heading">
          <h3>{chartLabel} by strategy</h3>
          <label className="control">Chart metric <select value={metric} onChange={(event) => {
            const next = metricKeys.find((key) => key === event.target.value);
            if (next) setMetric(next);
          }}>
            {metricKeys.map((key) => <option key={key} value={key}>{metricNames[key]}</option>)}
          </select></label>
        </div>
        <RetrievalChart data={chartData} label={chartLabel} />
      </div>
      <Table title={`Exact retrieval values at K=${k}`}
        columns={["Strategy", ...metricKeys.map((key) => `${metricNames[key]}@${k}`), "Strategy scored / mapped"]}
        rows={strategies.map((name) => {
          const retrieval = aggregate.strategies[name].retrieval;
          return [strategyNames[name], ...metricKeys.map((key) => displayMetric(retrieval.macro[k][key])),
            `${retrieval.scored_cases} / ${aggregate.coverage.mapped_retrieval_cases}`];
        })} />
    </section>
  );
}

function Generation({ run }: { run: EvaluationRun }) {
  const generations = run.configuration.strategies.flatMap((name) => {
    const generation = run.aggregate.strategies[name].generation;
    return generation ? [{ name, generation }] : [];
  });
  const judgeAvailable = generations.some(({ generation: { judge } }) =>
    judge.scored_correctness_cases > 0 || judge.scored_support_cases > 0);
  return (
    <section className="dashboard-section" aria-labelledby="generation-heading">
      <h2 id="generation-heading">Generation</h2>
      {!generations.length ? <p>Unavailable. Generation was disabled for this run.</p> : <>
        <p>Exact Match and Token F1 compare answer text with references. Abstention uses the answerability labels.</p>
        <Table title="Answer quality and coverage"
          columns={["Strategy", "Exact Match", "Token F1", "Answer scored / eligible", "Abstention accuracy", "Abstention scored / eligible", "Generation failures"]}
          rows={generations.map(({ name, generation: { answer_metrics: answer, abstention, statuses } }) => [
            strategyNames[name], displayMetric(answer.exact_match), displayMetric(answer.token_f1),
            `${answer.scored_cases} / ${answer.eligible_cases}`, displayMetric(abstention.accuracy),
            `${abstention.scored_cases} / ${abstention.eligible_cases}`,
            run.aggregate.coverage.completed_cases - (statuses.answered ?? 0) - (statuses.insufficient_evidence ?? 0),
          ])} />
        <Table title="Citation reference validation"
          columns={["Strategy", "Valid answers", "Reference errors", "Abstained", "Unavailable or blocked", "Missing claims", "Invalid claims"]}
          rows={generations.map(({ name, generation: { citation_references: citations, statuses } }) => [
            strategyNames[name], citations.statuses.valid ?? 0, citations.statuses.reference_error ?? 0,
            citations.statuses.not_applicable ?? 0, (citations.statuses.unavailable ?? 0) + (statuses.retrieval_failed ?? 0),
            displayMetric(citations.missing_claims), displayMetric(citations.invalid_claims),
          ])} />
        <p>Citation reference validation checks whether references resolve to retrieved passages. Factual correctness requires separate assessment.</p>
        {judgeAvailable ? <Table title="Model judge · synthetic development sample"
          columns={["Strategy", "Correctness", "Correctness cases", "Groundedness", "Citation support", "Support cases", "Claims scored"]}
          rows={generations.map(({ name, generation: { judge } }) => [
            strategyNames[name], displayMetric(judge.correctness), judge.scored_correctness_cases,
            displayMetric(judge.groundedness), displayMetric(judge.citation_support), judge.scored_support_cases, judge.scored_claims,
          ])} /> : <p>Judge results: Unavailable{run.configuration.judge.enabled ? "." : " (judging disabled)."} </p>}
      </>}
    </section>
  );
}

function Operations({ run }: { run: EvaluationRun }) {
  const { attempts, retries, failed_attempts, stages } = run.provider;
  const timingRows = run.configuration.strategies.flatMap((name): [string, ...ReactNode[]][] => {
    const { retrieval, generation } = run.aggregate.strategies[name];
    const samples = [
      ["Retrieval", retrieval.latency_ms],
      ["Generation", generation?.answer_latency_ms],
      ["Judge", generation?.judge_latency_ms],
    ] as const;
    return samples.filter(([, latency]) => latency && latency.count > 0).map(([label, latency]) => [
      `${strategyNames[name]} · ${label}`, latency?.count, displayMetric(latency?.mean),
      displayMetric(latency?.median), displayMetric(latency?.p95),
    ]);
  });
  return (
    <section className="dashboard-section" aria-labelledby="operations-heading">
      <h2 id="operations-heading">Operations</h2>
      <p>{run.provider_mode === "mocked" ? "Mock timing reflects test-double execution only." : "Recorded live timing includes the synthetic evaluation environment. Hybrid could reuse dense query embeddings."} Latencies are recorded aggregates.</p>
      <div className="panel compact-panel">
        <Facts items={[
          ["Run runtime", `${displayMetric(run.runtime_ms)} ms`],
          ["Provider attempts", attempts], ["Retries", retries], ["Failed attempts", failed_attempts],
        ]} />
      </div>
      {timingRows.length ? <Table title="Evaluation latency (ms)" columns={["Strategy and operation", "Samples", "Mean", "Median", "p95"]} rows={timingRows} /> :
        <p>Evaluation latency: Unavailable.</p>}
      <Table title="Provider requests and reported tokens"
        columns={["Stage", "Attempts", "Retries", "Failures", "Prompt tokens", "Prompt reports / attempts", "Output tokens", "Output reports / attempts"]}
        rows={(Object.keys(stageNames) as (keyof typeof stageNames)[]).map((key) => {
          const stage = stages[key];
          const { prompt_tokens: prompt, output_tokens: output } = stage.token_usage;
          return [stageNames[key], stage.attempts, stage.retries, stage.failed_attempts,
            displayMetric(prompt.observed_total), `${prompt.reported_responses} / ${stage.attempts}`,
            displayMetric(output.observed_total), `${output.reported_responses} / ${stage.attempts}`];
        })} />
    </section>
  );
}

export function Dashboard({ runs, unavailable }: { runs: EvaluationRun[]; unavailable: number }) {
  const [runId, setRunId] = useState(runs[0]?.run_id);
  const [k, setK] = useState(3);
  const run = runs.find((item) => item.run_id === runId) ?? runs[0];
  if (!run) return <p className="panel">Evaluation data is unavailable.</p>;
  return (
    <div className="dashboard">
      {unavailable > 0 && <p>Some evaluation runs are unavailable.</p>}
      <label className="control run-selector">Evaluation run
        <select value={run.run_id} onChange={(event) => setRunId(event.target.value)}>
          {runs.map((item) => <option key={item.run_id} value={item.run_id}>{runLabel(item)}</option>)}
        </select>
      </label>
      <Provenance run={run} />
      <Retrieval run={run} requestedK={k} setK={setK} />
      <Generation run={run} />
      <Operations run={run} />
      <aside className="panel limitations" aria-labelledby="limitations-heading">
        <h2 id="limitations-heading">Interpretation and limitations</h2>
        <ul>
          <li>These small samples use original synthetic data. Research benchmark results are unavailable pending corpus clearance.</li>
          <li>The recorded live test, mocked test, and recorded live development judge are separate runs. Mock timings describe test execution.</li>
          <li>Development judge scores are model assessments of a small development sample. Test-run judging was disabled.</li>
        </ul>
      </aside>
    </div>
  );
}
