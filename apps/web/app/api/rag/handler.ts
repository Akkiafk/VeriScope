import { BodyLimitError, field, readBoundedJson } from "../gemini.ts";
import { poolerConfig } from "../supabase.ts";
import { PUBLIC_QUESTION_PRESETS } from "../../playground/question-presets.ts";
import { openRagDatabase } from "./database.ts";
import { ProviderError, gemini } from "./gemini.ts";
import { hasPublicDeclarations } from "./public-submission.ts";
import { queryRag } from "./query.ts";
import { STRATEGIES, type Strategy } from "./retrieval.ts";

const MAX_BODY_BYTES = 2 * 1024;
const MAX_QUESTION_BYTES = 1024;
const MAX_QUESTION_CHARS = 512;
const MAX_RESPONSE_BYTES = 32 * 1024;
const REQUEST_TIMEOUT_MS = 24_000;
const BODY_TIMEOUT_MS = 2_000;
const DB_CLIENT_TIMEOUT_MS = 2_000;
const RAG_LOGIN = "veriscope_rag_api.";
const PRODUCTION_HOST = "veriscope-ochre.vercel.app";

function reply(status: number, body: string) {
  return new Response(body, { status, headers: {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
    "CDN-Cache-Control": "no-store",
    "Vercel-CDN-Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  } });
}

function errorReply(status: number, code: string) {
  return reply(status, JSON.stringify({ status: code }));
}

function parseQuery(value: unknown, production: boolean) {
  const rawQuestion = field(value, "question");
  const strategy = field(value, "strategy");
  if (!value || typeof value !== "object" || Array.isArray(value)
      || Object.keys(value).length !== (production && Object.hasOwn(value, "declarations") ? 3 : 2)
      || typeof rawQuestion !== "string" || typeof strategy !== "string"
      || !STRATEGIES.includes(strategy as Strategy)
      || /[\p{Cc}\p{Cs}]/u.test(rawQuestion.replace(/[\t\n\r]/g, ""))) {
    return null;
  }
  const question = rawQuestion.trim();
  if (!question || Array.from(question).length > MAX_QUESTION_CHARS || Buffer.byteLength(question) > MAX_QUESTION_BYTES) {
    return null;
  }
  return { question, strategy: strategy as Strategy };
}

export async function handleRag(
  request: Request,
  env: Readonly<Record<string, string | undefined>> = process.env,
  services = { openDatabase: openRagDatabase, send: fetch },
) {
  const production = env.VERCEL_ENV === "production";
  const host = production ? PRODUCTION_HOST : env.VERCEL_URL;
  const enabled = production ? env.RAG_PUBLIC_ENABLED === "true"
    : env.VERCEL_ENV === "preview" && env.RAG_ENABLED === "true";
  if (env.VERCEL !== "1" || !enabled || !host || !/^[a-z0-9-]+\.vercel\.app$/.test(host)) {
    return errorReply(404, "unavailable");
  }
  // Vercel supplies the accessed domain in Host. Next can reconstruct request.url with an internal authority.
  if (request.headers.get("host") !== host || request.headers.get("origin") !== `https://${host}`) {
    return errorReply(403, "forbidden");
  }
  // Trust only Vercel's IP country signal on the canonical Production deployment.
  if (production && request.headers.get("x-vercel-ip-country") !== "IN") {
    return errorReply(403, "region_unavailable");
  }
  const contentType = request.headers.get("content-type")?.split(";")[0].trim().toLowerCase();
  const encoding = request.headers.get("content-encoding");
  if (contentType !== "application/json" || (encoding && encoding !== "identity")) {
    return errorReply(415, "unsupported_media_type");
  }
  const length = request.headers.get("content-length");
  if (new URL(request.url).search || (length !== null && !/^\d+$/.test(length))) {
    return errorReply(400, "invalid_request");
  }
  if (length !== null && Number(length) > MAX_BODY_BYTES) return errorReply(413, "payload_too_large");

  const deadline = AbortSignal.any([request.signal, AbortSignal.timeout(REQUEST_TIMEOUT_MS)]);
  const bodyDeadline = AbortSignal.any([deadline, AbortSignal.timeout(BODY_TIMEOUT_MS)]);
  let payload: unknown;
  try {
    payload = await readBoundedJson(request, MAX_BODY_BYTES, bodyDeadline);
  } catch (error) {
    if (bodyDeadline.aborted) return errorReply(408, "timeout");
    return error instanceof BodyLimitError ? errorReply(413, "payload_too_large") : errorReply(400, "invalid_request");
  }
  const query = parseQuery(payload, production);
  if (!query) return errorReply(400, "invalid_request");
  if (production) {
    if (!hasPublicDeclarations(field(payload, "declarations"))) return errorReply(403, "eligibility_required");
  }
  const question = production ? PUBLIC_QUESTION_PRESETS.find(preset => preset === query.question) : query.question;
  if (question === undefined) return errorReply(400, "question_unavailable");

  const apiKey = env.GEMINI_API_KEY;
  const databaseUrl = env.SUPABASE_RAG_DB_URL;
  const ca = env.SUPABASE_RAG_CA_PEM;
  if (!apiKey || /[\s\p{Cc}\u{100}-\u{10ffff}]/u.test(apiKey) || !databaseUrl || !ca) {
    return errorReply(503, "unavailable");
  }

  try {
    const config = poolerConfig(databaseUrl, ca, DB_CLIENT_TIMEOUT_MS);
    if (!config.user?.startsWith(RAG_LOGIN)) return errorReply(503, "unavailable");
    const db = await services.openDatabase(config, deadline);
    try {
      const admitted = await db.admit();
      if (admitted === "quota_exhausted") return errorReply(429, "quota_exhausted");
      if (admitted !== "admitted") return errorReply(503, "unavailable");
      const result = await queryRag(question, query.strategy, db, gemini(apiKey, deadline, services.send));
      deadline.throwIfAborted();
      const body = JSON.stringify(result);
      if (Buffer.byteLength(body) > MAX_RESPONSE_BYTES) return errorReply(502, "invalid_response");
      return reply(200, body);
    } finally {
      await db.close();
    }
  } catch (error) {
    if (deadline.aborted || field(error, "code") === "57014"
        || ["timeout expired", "Query read timeout"].includes(String(field(error, "message")))) {
      return errorReply(504, "timeout");
    }
    if (error instanceof ProviderError) {
      if (error.reason === "quota") return errorReply(503, "provider_unavailable");
      if (error.reason === "timeout") return errorReply(504, "timeout");
      return errorReply(502, error.reason === "invalid_response" ? "invalid_response" : "provider_unavailable");
    }
    return errorReply(503, "unavailable");
  }
}
