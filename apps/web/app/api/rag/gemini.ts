import { DIMENSIONS, EMBEDDING_MODEL, GENERATION_MODEL, field, postGemini, readBoundedJson } from "../gemini.ts";
import { MAX_OUTPUT_TOKENS, RESPONSE_SCHEMA, SYSTEM_INSTRUCTION, parseAnswer } from "./generation.ts";
import type { Match } from "./retrieval.ts";

const EMBEDDING_TIMEOUT_MS = 5_000;
const GENERATION_TIMEOUT_MS = 12_000;
const MAX_RESPONSE_BYTES = 64 * 1024;
const QUERY_PREFIX = "task: search result | query: ";

export class ProviderError extends Error {
  readonly reason: "timeout" | "quota" | "upstream" | "invalid_response";

  constructor(reason: ProviderError["reason"]) {
    super(reason);
    this.reason = reason;
  }
}

function tokenCount(value: unknown): number | null {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

export function gemini(apiKey: string, deadline: AbortSignal, send: typeof fetch = fetch) {
  async function call(path: string, body: object, timeoutMs: number): Promise<unknown> {
    const timeout = AbortSignal.timeout(timeoutMs);
    const cleanup = new AbortController();
    const signal = AbortSignal.any([deadline, timeout, cleanup.signal]);
    try {
      signal.throwIfAborted();
      const response = await postGemini(path, apiKey, body, signal, send);
      if (!response.ok) {
        throw new ProviderError(response.status === 429 ? "quota"
          : [408, 504].includes(response.status) ? "timeout" : "upstream");
      }
      try {
        return await readBoundedJson(response, MAX_RESPONSE_BYTES, signal);
      } catch {
        throw new ProviderError("invalid_response");
      }
    } catch (error) {
      if (deadline.aborted || timeout.aborted) throw new ProviderError("timeout");
      if (error instanceof ProviderError) throw error;
      throw new ProviderError("upstream");
    } finally {
      cleanup.abort();
    }
  }

  return {
    async embed(question: string) {
      const result = await call(`${EMBEDDING_MODEL}:batchEmbedContents`, {
        requests: [{
          model: `models/${EMBEDDING_MODEL}`,
          content: { parts: [{ text: QUERY_PREFIX + question }] },
          outputDimensionality: DIMENSIONS,
        }],
      }, EMBEDDING_TIMEOUT_MS);
      const embeddings = field(result, "embeddings");
      if (!Array.isArray(embeddings) || embeddings.length !== 1) throw new ProviderError("invalid_response");
      const values = field(embeddings[0], "values");
      const statistics = field(embeddings[0], "statistics");
      if (!Array.isArray(values) || values.length !== DIMENSIONS || field(statistics, "truncated") === true
          || !values.every(value => typeof value === "number" && Number.isFinite(value)
            && Math.abs(value) <= 3.4028234663852886e38)) {
        throw new ProviderError("invalid_response");
      }
      const vector = values.map(Math.fround);
      if (!vector.some(value => value !== 0)) throw new ProviderError("invalid_response");
      return { vector, token_count: tokenCount(field(statistics, "tokenCount")) };
    },

    async generate(question: string, evidence: string, context: Map<string, Match>) {
      const start = performance.now();
      const response = await call(`${GENERATION_MODEL}:generateContent`, {
        systemInstruction: { parts: [{ text: SYSTEM_INSTRUCTION }] },
        contents: [{ parts: [{ text: `{"question":${JSON.stringify(question)},"evidence":${evidence}}` }] }],
        generationConfig: {
          temperature: 0,
          maxOutputTokens: MAX_OUTPUT_TOKENS,
          responseMimeType: "application/json",
          responseJsonSchema: RESPONSE_SCHEMA,
        },
      }, GENERATION_TIMEOUT_MS);
      const latency_ms = Math.round(performance.now() - start);
      const candidates = field(response, "candidates");
      if (!Array.isArray(candidates) || candidates.length !== 1 || field(candidates[0], "finishReason") !== "STOP") {
        throw new ProviderError("invalid_response");
      }
      const parts = field(field(candidates[0], "content"), "parts");
      if (!Array.isArray(parts)) throw new ProviderError("invalid_response");
      const raw = parts.flatMap(part => {
        const value = field(part, "text");
        return typeof value === "string" && field(part, "thought") !== true ? [value] : [];
      }).join("");
      const usage = field(response, "usageMetadata");
      try {
        return {
          ...parseAnswer(raw, context),
          latency_ms,
          token_usage: {
            prompt_tokens: tokenCount(field(usage, "promptTokenCount")),
            output_tokens: tokenCount(field(usage, "candidatesTokenCount")),
            total_tokens: tokenCount(field(usage, "totalTokenCount")),
            thinking_tokens: tokenCount(field(usage, "thoughtsTokenCount")),
          },
        };
      } catch {
        throw new ProviderError("invalid_response");
      }
    },
  };
}
