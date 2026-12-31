const API_BASE = "https://generativelanguage.googleapis.com/v1beta/models";
const EMBEDDING_MODEL = "gemini-embedding-2";
const GENERATION_MODEL = "gemini-3.5-flash-lite";
const DIMENSIONS = 768;
const EXPECTED_TEXT = "VERISCOPE_OK";
const MAX_RESPONSE_BYTES = 64 * 1024;

const embeddingRequest = {
  requests: [{
    model: `models/${EMBEDDING_MODEL}`,
    content: { parts: [{ text: "VeriScope Gemini API connectivity check." }] },
    outputDimensionality: DIMENSIONS,
  }],
};
const generationRequest = {
  contents: [{
    parts: [{ text: `Reply with exactly ${EXPECTED_TEXT} and nothing else.` }],
  }],
  generationConfig: { maxOutputTokens: 128 },
};

function field(value: unknown, key: string): unknown {
  return value && typeof value === "object"
    ? (value as Record<string, unknown>)[key]
    : undefined;
}

function validEmbedding(payload: unknown): boolean {
  const embeddings = field(payload, "embeddings");
  if (!Array.isArray(embeddings) || embeddings.length !== 1) return false;
  const values = field(embeddings[0], "values");
  return Array.isArray(values) && values.length === DIMENSIONS
    && values.every(value => typeof value === "number" && Number.isFinite(value))
    && values.some(value => value !== 0);
}

function validGeneration(payload: unknown): boolean {
  const candidates = field(payload, "candidates");
  if (!Array.isArray(candidates) || candidates.length !== 1) return false;
  if (field(candidates[0], "finishReason") !== "STOP") return false;
  const parts: unknown = field(field(candidates[0], "content"), "parts");
  if (!Array.isArray(parts)) return false;
  const text = parts.flatMap(part => {
    const value = field(part, "text");
    return typeof value === "string" && field(part, "thought") !== true ? [value] : [];
  }).join("");
  return text.trim() === EXPECTED_TEXT;
}

async function readBoundedJson(response: Response): Promise<unknown> {
  if (!response.body) throw new SyntaxError("Missing response body");
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let bytes = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > MAX_RESPONSE_BYTES) throw new SyntaxError("Response body too large");
      chunks.push(value);
    }
    return JSON.parse(Buffer.concat(chunks, bytes).toString("utf8"));
  } finally {
    reader.releaseLock();
  }
}

export async function checkGemini(
  apiKey: string,
  send: typeof fetch = fetch,
  timeoutMs = 10_000,
) {
  async function check(path: string, body: object, validate: (value: unknown) => boolean) {
    const started = performance.now();
    const latency = () => Math.round(performance.now() - started);
    const deadline = AbortSignal.timeout(timeoutMs);
    const cleanup = new AbortController();
    const signal = AbortSignal.any([deadline, cleanup.signal]);
    try {
      const response = await send(`${API_BASE}/${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-goog-api-key": apiKey },
        body: JSON.stringify(body),
        redirect: "error",
        cache: "no-store",
        signal,
      });
      if (!response.ok) {
        const reason = response.status === 429 ? "quota"
          : [408, 504].includes(response.status) ? "timeout" : "upstream";
        return { status: "fail", reason, latencyMs: latency() } as const;
      }
      if (!validate(await readBoundedJson(response))) {
        return { status: "fail", reason: "invalid_response", latencyMs: latency() } as const;
      }
      return { status: "pass", latencyMs: latency() } as const;
    } catch (error) {
      const reason = deadline.aborted ? "timeout"
        : error instanceof SyntaxError ? "invalid_response" : "upstream";
      return { status: "fail", reason, latencyMs: latency() } as const;
    } finally {
      cleanup.abort();
    }
  }

  const [embedding, generation] = await Promise.all([
    check(`${EMBEDDING_MODEL}:batchEmbedContents`, embeddingRequest, validEmbedding),
    check(`${GENERATION_MODEL}:generateContent`, generationRequest, validGeneration),
  ]);
  return {
    embedding: embedding.status === "pass" ? { ...embedding, dimensions: DIMENSIONS } : embedding,
    generation,
  };
}
