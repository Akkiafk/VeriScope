import { timingSafeEqual } from "node:crypto";
import { checkGemini } from "./gemini.ts";
import { checkSupabase, poolerConfig, PoolerConfigError } from "./supabase.ts";

// A random 32-byte token encoded as 64 lowercase hexadecimal characters.
const TOKEN_PATTERN = /^[a-f0-9]{64}$/;
const noStore = {
  "Cache-Control": "no-store",
  "CDN-Cache-Control": "no-store",
  "Vercel-CDN-Cache-Control": "no-store",
};

let running = false;

function reply(status: number, data: object, headers: Record<string, string> = {}) {
  return Response.json(data, { status, headers: { ...noStore, ...headers } });
}

function invalidConfiguration(reason:
  | "GEMINI_API_KEY_MISSING"
  | "GEMINI_API_KEY_INVALID_FORMAT"
  | "DB_URL_MISSING"
  | "CA_PEM_MISSING"
  | PoolerConfigError["reason"],
) {
  // Temporary instrumentation. Remove when retiring the deployed diagnostic.
  console.warn("diagnostics_config_invalid", reason);
  return reply(503, { status: "unavailable" });
}

async function hasEmptyBody(request: Request): Promise<boolean> {
  const length = request.headers.get("content-length");
  if ((length !== null && length !== "0") || request.headers.has("transfer-encoding")) return false;
  // Next.js can supply a stream even for a POST with no payload.
  if (!request.body) return true;
  const reader = request.body.getReader();
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      reader.read().then(result => result.done),
      new Promise<false>(resolve => { timer = setTimeout(() => resolve(false), 1000); }),
    ]);
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
    void reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function diagnostics(
  request: Request,
  env: Readonly<Record<string, string | undefined>> = process.env,
  services = { checkGemini, checkSupabase },
) {
  const token = env.DIAGNOSTICS_TOKEN;
  if (env.DIAGNOSTICS_ENABLED !== "true" || !token || !TOKEN_PATTERN.test(token)) {
    return reply(404, { status: "unavailable" });
  }

  const supplied = request.headers.get("authorization")?.match(/^Bearer ([a-f0-9]{64})$/i)?.[1];
  if (!supplied || !timingSafeEqual(Buffer.from(token), Buffer.from(supplied))) {
    return reply(401, { status: "unauthorized" }, { "WWW-Authenticate": "Bearer" });
  }
  if (new URL(request.url).search || !await hasEmptyBody(request)) {
    return reply(400, { status: "invalid_request" });
  }

  const apiKey = env.GEMINI_API_KEY;
  const databaseUrl = env.SUPABASE_DIAGNOSTICS_DB_URL;
  const ca = env.SUPABASE_DIAGNOSTICS_CA_PEM;
  if (!apiKey) return invalidConfiguration("GEMINI_API_KEY_MISSING");
  // Fetch header values use ByteString. Reject whitespace and controls before Fetch can normalize them.
  if (/[\s\p{Cc}\u{100}-\u{10ffff}]/u.test(apiKey)) {
    return invalidConfiguration("GEMINI_API_KEY_INVALID_FORMAT");
  }
  if (!databaseUrl) return invalidConfiguration("DB_URL_MISSING");
  if (!ca) return invalidConfiguration("CA_PEM_MISSING");

  let config;
  try {
    config = poolerConfig(databaseUrl, ca);
  } catch (error) {
    if (error instanceof PoolerConfigError) return invalidConfiguration(error.reason);
    return reply(503, { status: "unavailable" });
  }
  if (running) return reply(429, { status: "busy" });
  running = true;

  try {
    const [geminiResult, supabaseResult] = await Promise.allSettled([
      services.checkGemini(apiKey),
      services.checkSupabase(config),
    ]);
    if (geminiResult.status === "rejected" || supabaseResult.status === "rejected") {
      return reply(502, { status: "fail" });
    }
    const gemini = geminiResult.value;
    const supabase = supabaseResult.value;
    const passed = gemini.embedding.status === "pass" && gemini.generation.status === "pass"
      && supabase.status === "pass";
    const region = env.VERCEL_REGION;
    return reply(passed ? 200 : 502, {
      status: passed ? "pass" : "fail",
      runtime: { node: process.version, ...(region && /^[a-z]{3}\d{1,3}$/.test(region) && { region }) },
      gemini,
      supabase,
    });
  } catch {
    return reply(502, { status: "fail" });
  } finally {
    running = false;
  }
}
