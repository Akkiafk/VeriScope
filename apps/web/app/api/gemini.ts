const API_BASE = "https://generativelanguage.googleapis.com/v1beta/models";
export const EMBEDDING_MODEL = "gemini-embedding-2";
export const GENERATION_MODEL = "gemini-3.5-flash-lite";
export const DIMENSIONS = 768;

export function field(value: unknown, key: string): unknown {
  return value && typeof value === "object"
    ? (value as Record<string, unknown>)[key]
    : undefined;
}

export function postGemini(path: string, apiKey: string, body: object, signal: AbortSignal, send: typeof fetch) {
  return send(`${API_BASE}/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "x-goog-api-key": apiKey },
    body: JSON.stringify(body),
    redirect: "error",
    cache: "no-store",
    signal,
  });
}

export class BodyLimitError extends SyntaxError {}

export async function readBoundedJson(
  message: Request | Response, maxBytes: number, signal: AbortSignal,
): Promise<unknown> {
  signal.throwIfAborted();
  if (!message.body) throw new SyntaxError("Missing JSON body");
  const reader = message.body.getReader();
  const cancel = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener("abort", cancel, { once: true });
  const chunks: Uint8Array[] = [];
  let bytes = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      signal.throwIfAborted();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > maxBytes) throw new BodyLimitError();
      chunks.push(value);
    }
    const decoded = new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(chunks, bytes));
    return JSON.parse(decoded);
  } finally {
    signal.removeEventListener("abort", cancel);
    cancel();
    reader.releaseLock();
  }
}
