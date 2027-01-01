"use client";

import Link from "next/link";
import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { Strategy } from "../api/rag/retrieval.ts";
import { PUBLIC_QUESTION_PRESETS } from "./question-presets";
import { MAX_QUESTION_CHARS, questionProblem, requestAnswer, type Result } from "./rag-client";

const strategies = {
  dense: { name: "Dense", description: "Matches passages by semantic similarity." },
  bm25: { name: "BM25", description: "Ranks passages by matching query terms." },
  hybrid: { name: "Hybrid RRF", description: "Combines the Dense and BM25 rankings using reciprocal rank fusion." },
} satisfies Record<Strategy, { name: string; description: string }>;

const examples = [
  "How does reciprocal rank fusion combine rankings?",
  "When does BM25 help with exact identifiers?",
  "Why use overlap when chunking documents?",
  "When should a grounded answer abstain?",
];

const tokenLabels = {
  embedding_tokens: "Embedding tokens",
  prompt_tokens: "Prompt tokens",
  output_tokens: "Output tokens",
  thinking_tokens: "Thinking tokens",
  total_tokens: "Total generation tokens",
} satisfies Record<keyof NonNullable<NonNullable<Result["metrics"]>["token_usage"]>, string>;

function available(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function citedAnswer(answer: string, targets: Map<string, string>) {
  const parts: ReactNode[] = [];
  let cursor = 0;
  for (const match of answer.matchAll(/\[(S[1-9]\d*)\]/g)) {
    const [marker, label] = match;
    const target = targets.get(label);
    if (!target) continue;
    parts.push(answer.slice(cursor, match.index));
    parts.push(<a key={match.index} href={`#${target}`} aria-label={`View evidence ${label}`}>{marker}</a>);
    cursor = match.index + marker.length;
  }
  parts.push(answer.slice(cursor));
  return parts;
}

function Results({ result }: { result: Result }) {
  const { answer, citations, passages, metrics, status, retrieval_strategy } = result;
  const evidenceId = useId();
  const targets = new Map(citations.flatMap(({ label, chunk_id }) => {
    const index = passages.findIndex(passage => passage.label === label && passage.chunk_id === chunk_id);
    return index === -1 ? [] : [[label, `${evidenceId}-evidence-${index + 1}`] as const];
  }));
  const tokens = metrics?.token_usage;
  const stats: [string, string | number][] = [["Retrieved passages", passages.length]];
  if (available(metrics?.retrieval_ms)) stats.push(["Retrieval latency", `${metrics.retrieval_ms} ms`]);
  if (available(metrics?.generation_ms)) stats.push(["Generation latency", `${metrics.generation_ms} ms`]);
  const reportedTokens = (Object.keys(tokenLabels) as (keyof typeof tokenLabels)[]).flatMap(key => {
    const count = tokens?.[key];
    return available(count) ? [[tokenLabels[key], count] as const] : [];
  });

  return (
    <>
      <section className="panel playground-answer" aria-labelledby="answer-title">
        <div className="section-heading">
          <h2 id="answer-title">{status === "answered" ? "Answer" : "Insufficient evidence"}</h2>
          <span className="status">{strategies[retrieval_strategy].name}</span>
        </div>
        <p className="playground-answer-text">{citedAnswer(answer, targets)}</p>
        <dl className="playground-metrics" aria-label="Request metrics">
          {[...stats, ...reportedTokens].map(([label, value]) => (
            <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
          ))}
        </dl>
      </section>
      <section className="playground-evidence" aria-labelledby="evidence-title">
        <h2 id="evidence-title">Retrieved evidence</h2>
        {passages.length === 0 ? <p>No passages were retrieved.</p> : (
          <ol aria-label="Ranked passages">
            {passages.map((passage, index) => (
              <li key={passage.chunk_id} id={`${evidenceId}-evidence-${index + 1}`} tabIndex={-1}>
                <div className="playground-evidence-meta">
                  <span>Rank {passage.rank}</span>
                  {passage.label && <span className="status">{passage.label}</span>}
                  {available(passage.score) && (
                    <span>{strategies[retrieval_strategy].name} score <code>{Number(passage.score.toPrecision(5))}</code></span>
                  )}
                </div>
                <h3>{passage.title}</h3>
                {passage.section_heading && <p className="playground-section-name">{passage.section_heading}</p>}
                <blockquote>{passage.text}</blockquote>
                <p className="playground-attribution">
                  {passage.attribution} · Version {passage.source_version} ·{" "}
                  <a href={passage.source_url}>View source</a>
                </p>
              </li>
            ))}
          </ol>
        )}
      </section>
    </>
  );
}

type Submission =
  | { state: "idle" | "loading" }
  | { state: "success"; result: Result }
  | { state: "error"; message: string };

export function Playground({ publicMode }: { publicMode: boolean }) {
  const [question, setQuestion] = useState("");
  const [strategy, setStrategy] = useState<Strategy>("hybrid");
  const [validation, setValidation] = useState<string | null>(null);
  const [declarationError, setDeclarationError] = useState(false);
  const [submission, setSubmission] = useState<Submission>({ state: "idle" });
  const questionInput = useRef<HTMLTextAreaElement>(null);
  const presetInput = useRef<HTMLSelectElement>(null);
  const inFlight = useRef(false);
  const loading = submission.state === "loading";

  function changeQuestion(value: string) {
    setQuestion(value);
    setValidation(null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const declarations = publicMode ? {
      adult: fields.has("adult"),
      professional: fields.has("professional"),
      mayShare: fields.has("mayShare"),
    } : undefined;
    const problem = publicMode && !question ? "Choose an approved question." : questionProblem(question, strategy, declarations);
    setValidation(problem);
    if (problem) {
      (publicMode ? presetInput.current : questionInput.current)?.focus();
      return;
    }
    if (declarations && (!declarations.adult || !declarations.professional || !declarations.mayShare)) {
      setDeclarationError(true);
      form.querySelector<HTMLInputElement>('.playground-declarations input:not(:checked)')?.focus();
      return;
    }

    inFlight.current = true;
    setSubmission({ state: "loading" });
    try {
      const response = await requestAnswer(question, strategy, declarations);
      setSubmission("result" in response
        ? { state: "success", result: response.result }
        : { state: "error", message: response.error });
    } finally {
      inFlight.current = false;
    }
  }

  return (
    <div className="playground-grid">
      <form className="panel playground-form" onSubmit={submit} noValidate>
        <label className="playground-label" htmlFor="question">Question</label>
        {publicMode ? <select
          ref={presetInput}
          id="question"
          name="question"
          required
          disabled={loading}
          value={question}
          onChange={event => changeQuestion(event.target.value)}
          aria-invalid={!!validation}
          aria-describedby={validation ? "question-error" : undefined}
        >
          <option value="">Select a question</option>
          {PUBLIC_QUESTION_PRESETS.map(preset => <option key={preset}>{preset}</option>)}
        </select> : <textarea
          ref={questionInput}
          id="question"
          name="question"
          rows={4}
          required
          placeholder="Ask a question about the notes…"
          value={question}
          onChange={event => changeQuestion(event.target.value)}
          readOnly={loading}
          aria-invalid={!!validation}
          aria-describedby={validation ? "question-limit question-error" : "question-limit"}
        />}
        <div className="playground-input-note">
          {validation && <p id="question-error" role="alert">{validation}</p>}
          {!publicMode && <span id="question-limit">{Array.from(question.trim()).length} / {MAX_QUESTION_CHARS}</span>}
        </div>
        <fieldset disabled={loading} aria-describedby="strategy-help">
          <legend className="playground-label">Retrieval strategy</legend>
          <div className="playground-strategies">
            {(Object.keys(strategies) as Strategy[]).map(value => (
              <label key={value}>
                <input type="radio" name="strategy" value={value} checked={strategy === value}
                  onChange={() => setStrategy(value)} />
                <span>{strategies[value].name}</span>
              </label>
            ))}
          </div>
          <p className="playground-help" id="strategy-help">{strategies[strategy].description}</p>
        </fieldset>
        {publicMode && <fieldset className="playground-declarations" disabled={loading}
          aria-describedby={declarationError ? "submission-policy declaration-error" : "submission-policy"}
          onChange={() => setDeclarationError(false)}>
          <legend className="playground-label">Before you submit</legend>
          <p id="submission-policy">
            Public queries are limited to India. Google Gemini receives the selected question and relevant excerpts. {" "}
            <Link href="/privacy">Privacy and submission policy</Link>
          </p>
          <label><input type="checkbox" name="adult" required /> I am at least 18 years old.</label>
          <label><input type="checkbox" name="professional" required /> I am using this demo for a professional purpose.</label>
          <label><input type="checkbox" name="mayShare" required /> I agree to submit this question under the submission policy.</label>
          {declarationError && <p id="declaration-error" role="alert">Confirm all three statements to submit a question.</p>}
        </fieldset>}
        <button className="button button-primary playground-submit" type="submit" disabled={loading}>
          {loading ? "Generating…" : "Generate answer"}
        </button>
        {!publicMode && <div className="playground-examples">
          <h2>Try a question</h2>
          <ul>
            {examples.map(example => (
              <li key={example}>
                <button type="button" disabled={loading} onClick={() => {
                  changeQuestion(example);
                  questionInput.current?.focus();
                }}>
                  <span aria-hidden="true">↳</span>{example}
                </button>
              </li>
            ))}
          </ul>
        </div>}
      </form>
      <div className="playground-output">
        <p className="sr-only" role="status">
          {loading ? "Retrieving evidence and generating an answer."
            : submission.state === "success" ? (submission.result.status === "answered"
              ? "Answer and retrieved evidence ready." : "Insufficient evidence.") : ""}
        </p>
        {submission.state === "success" ? <Results result={submission.result} /> : (
          <section className="panel playground-answer playground-empty" aria-labelledby="answer-title">
            <h2 id="answer-title">Answer</h2>
            {submission.state === "error" ? <p role="alert">{submission.message}</p>
              : <p>{loading ? "Retrieving evidence and generating an answer…"
                : "Submit a question to see the answer and its supporting passages."}</p>}
          </section>
        )}
      </div>
    </div>
  );
}
