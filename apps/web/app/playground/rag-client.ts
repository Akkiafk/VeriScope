import type { queryRag } from "../api/rag/query.ts";
import type { Strategy } from "../api/rag/retrieval.ts";

type ApiResult = Awaited<ReturnType<typeof queryRag>>;
type Passage = Pick<ApiResult["passages"][number],
  "chunk_id" | "rank" | "title" | "section_heading" | "text" | "score" | "label" | "attribution">;

export type Result = Pick<ApiResult, "status" | "answer" | "citations" | "retrieval_strategy"> & {
  passages: Passage[];
  metrics?: {
    retrieval_ms?: number | null;
    generation_ms?: number | null;
    token_usage?: Partial<ApiResult["metrics"]["token_usage"]> | null;
  } | null;
};

export const MAX_QUESTION_CHARS = 512;

export function questionProblem(rawQuestion: string, strategy: Strategy) {
  // Match the limits in api/rag/handler.ts for the JSON request sent below.
  const question = rawQuestion.trim();
  const byteLength = (text: string) => new TextEncoder().encode(text).length;
  if (/[\p{Cc}\p{Cs}]/u.test(rawQuestion.replace(/[\t\n\r]/g, ""))) return "Remove unsupported control characters.";
  if (!question) return "Enter a question.";
  if (Array.from(question).length > MAX_QUESTION_CHARS) return "Keep the question to 512 characters.";
  if (byteLength(question) > 1024 || byteLength(JSON.stringify({ question, strategy })) > 2048) {
    return "The question is too large to send. Shorten it and try again.";
  }
  return null;
}

const INVALID_RESPONSE = "The answer service returned an invalid response. Try again.";

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isResult(value: unknown, strategy: Strategy): value is Result {
  if (!isRecord(value) || value.retrieval_strategy !== strategy || typeof value.answer !== "string"
      || (value.status !== "answered" && value.status !== "insufficient_evidence")
      || !Array.isArray(value.passages) || !Array.isArray(value.citations)) return false;

  const passages: unknown[] = value.passages;
  const citations: unknown[] = value.citations;
  return passages.every(passage => isRecord(passage) && Number.isInteger(passage.rank)
    && typeof passage.chunk_id === "string" && typeof passage.title === "string"
    && typeof passage.text === "string" && typeof passage.attribution === "string"
    && (passage.section_heading === null || typeof passage.section_heading === "string")
    && (passage.label === null || typeof passage.label === "string"))
    && citations.every(citation => isRecord(citation) && typeof citation.label === "string"
      && typeof citation.chunk_id === "string");
}

function responseProblem(httpStatus: number, code: unknown) {
  if (httpStatus === 429) return "Query limit reached. Wait and try again later.";
  if (code === "provider_unavailable") return "The answer provider is temporarily unavailable. Try again later.";
  if (httpStatus === 404 || httpStatus === 503 || httpStatus === 401 || httpStatus === 403) {
    return "Query serving is currently unavailable. You can still explore evaluation results.";
  }
  if (httpStatus === 408 || httpStatus === 504) return "The request timed out. Try again.";
  if (httpStatus === 400 || httpStatus === 413) return "The service could not accept the question. Check its length and try again.";
  if (code === "invalid_response") return INVALID_RESPONSE;
  return "Could not generate an answer. Try again later.";
}

export async function requestAnswer(question: string, strategy: Strategy): Promise<
  { result: Result } | { error: string }
> {
  const timeout = AbortSignal.timeout(30_000);
  let response: Response;
  let payload: unknown;
  try {
    response = await fetch("/api/rag", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: question.trim(), strategy }),
      signal: timeout,
    });
    payload = await response.json().catch(() => null);
  } catch {
    return { error: timeout.aborted ? "The request timed out. Try again." : "Could not reach VeriScope. Check your connection and try again." };
  }
  if (timeout.aborted) return { error: "The request timed out. Try again." };
  if (!response.ok) return { error: responseProblem(response.status, isRecord(payload) ? payload.status : undefined) };
  return isResult(payload, strategy) ? { result: payload } : { error: INVALID_RESPONSE };
}
