import assert from "node:assert/strict";
import { X509Certificate } from "node:crypto";
import { setImmediate as nextTurn, setTimeout as delay } from "node:timers/promises";
import { rootCertificates } from "node:tls";
import { test, type TestContext } from "node:test";
import type { ClientConfig } from "pg";
import { diagnostics } from "../app/api/internal/diagnostics/diagnostics.ts";
import { checkGemini } from "../app/api/internal/diagnostics/gemini.ts";
import { checkSupabase, poolerConfig } from "../app/api/internal/diagnostics/supabase.ts";

const token = "ab".repeat(32);
const rawError = "private upstream detail";
const headerSecret = "private diagnostic header value";
const fixture = {
  DIAGNOSTICS_ENABLED: "true",
  DIAGNOSTICS_TOKEN: token,
  GEMINI_API_KEY: "mock-gemini-key-value",
  SUPABASE_DIAGNOSTICS_DB_URL:
    "postgresql://postgres.fixture:fake%40password@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
  SUPABASE_DIAGNOSTICS_CA_PEM: rootCertificates.find(pem => {
    const cert = new X509Certificate(pem);
    return cert.ca && Date.parse(cert.validFrom) < Date.now() && Date.now() < Date.parse(cert.validTo);
  })!,
  VERCEL_REGION: "bom1",
};

function post(authorization?: string, body?: string) {
  const headers = new Headers({ "x-test-sensitive": headerSecret });
  if (authorization !== undefined) headers.set("authorization", authorization);
  return new Request("https://example.test/api/internal/diagnostics", {
    method: "POST",
    headers,
    body,
  });
}

function assertNoStore(response: Response) {
  for (const header of ["cache-control", "cdn-cache-control", "vercel-cdn-cache-control"]) {
    assert.equal(response.headers.get(header), "no-store");
  }
}

function embedding(values: unknown[] = Array(768).fill(0.5)) {
  return { embeddings: [{ values }] };
}

function generation(...parts: object[]) {
  return { candidates: [{ finishReason: "STOP", content: { parts } }] };
}

const validGeneration = generation({ text: "VERISCOPE_" }, { text: "OK\n" });
const versionRow = {
  postgres_version: "17.12 (fixture)",
  vector_version: "0.8.2",
  dimensions: 768,
  same: 0,
  orthogonal: 1,
  opposite: 2,
};

function mockClient(
  queryImplementation: (sql: string) => Promise<{ rows: object[] }> =
    async () => ({ rows: [versionRow] }),
  connectImplementation = async () => {},
) {
  const queries: string[] = [];
  let closed = 0;
  const client = {
    on() {},
    connect: connectImplementation,
    async query(sql: string) {
      queries.push(sql);
      return queryImplementation(sql);
    },
    async end() {
      closed++;
    },
  };
  return {
    queries,
    get closed() { return closed; },
    // The mock supplies only the methods called by the diagnostic.
    create: () => client as unknown as ReturnType<NonNullable<Parameters<typeof checkSupabase>[1]>>,
  };
}

const invalidCases = [
  ["disabled", { DIAGNOSTICS_ENABLED: undefined, GEMINI_API_KEY: undefined }, post(`Bearer ${token}`), 404],
  ["enable flag requires exact value", { DIAGNOSTICS_ENABLED: "TRUE" }, post(`Bearer ${token}`), 404],
  ["missing configured token", { DIAGNOSTICS_TOKEN: undefined }, post(`Bearer ${token}`), 404],
  ["invalid configured token", { DIAGNOSTICS_TOKEN: "short" }, post("Bearer short"), 404],
  ["missing bearer", { GEMINI_API_KEY: undefined }, post(), 401],
  ["invalid scheme", {}, post(`Basic ${token}`), 401],
  ["wrong bearer length", {}, post("Bearer short"), 401],
  ["wrong equal-length bearer", {}, post(`Bearer ${"ba".repeat(32)}`), 401],
  ["body supplied", { GEMINI_API_KEY: undefined }, post(`Bearer ${token}`, "{}"), 400],
  ["query supplied", {}, new Request("https://example.test/diagnostics?model=other", {
    method: "POST", headers: { authorization: `Bearer ${token}` },
  }), 400],
] as const;

function captureConsole(t: TestContext) {
  const methods = ["debug", "info", "log", "warn", "error"] as const;
  const mocks = methods.map(method => t.mock.method(console, method, () => {}));
  return () => mocks.flatMap(mock => mock.mock.calls.map(call => call.arguments));
}

for (const [name, overrides, request, status] of invalidCases) {
  test(`POST rejects ${name} before any service calls`, async t => {
    const logArguments = captureConsole(t);
    let calls = 0;
    const unexpected = async (): Promise<never> => {
      calls++;
      throw new Error(rawError);
    };
    const response = await diagnostics(request, { ...fixture, ...overrides }, {
      checkGemini: unexpected,
      checkSupabase: unexpected,
    });
    assert.equal(response.status, status);
    assertNoStore(response);
    if (status === 401) assert.equal(response.headers.get("www-authenticate"), "Bearer");
    assert.match(await response.text(), /^\{"status":"(unavailable|unauthorized|invalid_request)"\}$/);
    assert.equal(calls, 0);
    assert.deepEqual(logArguments(), []);
  });
}

const uri = fixture.SUPABASE_DIAGNOSTICS_DB_URL;
const caCertificate = new X509Certificate(fixture.SUPABASE_DIAGNOSTICS_CA_PEM);
const invalidApiKeys = {
  "leading space": ` ${fixture.GEMINI_API_KEY}`,
  "trailing tab": `${fixture.GEMINI_API_KEY}\t`,
  "embedded space": `${fixture.GEMINI_API_KEY} invalid`,
  "embedded line break": `${fixture.GEMINI_API_KEY}\r\ninvalid`,
  "nonbreaking space": `${fixture.GEMINI_API_KEY}\u00a0invalid`,
  "NUL": `${fixture.GEMINI_API_KEY}\0`,
  "DEL": `${fixture.GEMINI_API_KEY}\x7f`,
  "C1 control": `${fixture.GEMINI_API_KEY}\x85`,
  "character outside Fetch's byte range": `${fixture.GEMINI_API_KEY}\u0100`,
};

const configCases = [
  ["GEMINI_API_KEY_MISSING", { GEMINI_API_KEY: undefined }],
  ["GEMINI_API_KEY_MISSING", { GEMINI_API_KEY: "" }],
  ["DB_URL_MISSING", { SUPABASE_DIAGNOSTICS_DB_URL: undefined }],
  ["DB_URL_INVALID_URL", { SUPABASE_DIAGNOSTICS_DB_URL: `invalid ${uri}` }],
  ["DB_URL_INVALID_SCHEME", { SUPABASE_DIAGNOSTICS_DB_URL: uri.replace("postgresql:", "postgres:") }],
  ["DB_URL_INVALID_HOST", { SUPABASE_DIAGNOSTICS_DB_URL: uri.replace("pooler.supabase.com", "example.test") }],
  ["DB_URL_INVALID_PORT", { SUPABASE_DIAGNOSTICS_DB_URL: uri.replace(":6543", ":5432") }],
  ["DB_URL_QUERY_PRESENT", { SUPABASE_DIAGNOSTICS_DB_URL: `${uri}?sslmode=disable` }],
  ["DB_URL_FRAGMENT_PRESENT", { SUPABASE_DIAGNOSTICS_DB_URL: `${uri}#${headerSecret}` }],
  ["DB_URL_INVALID_USERNAME_ENCODING", { SUPABASE_DIAGNOSTICS_DB_URL: uri.replace("postgres.fixture", "%ZZ") }],
  ["DB_URL_INVALID_PASSWORD_ENCODING", { SUPABASE_DIAGNOSTICS_DB_URL: uri.replace("%40", "%ZZ") }],
  ["DB_URL_INVALID_DATABASE_ENCODING", { SUPABASE_DIAGNOSTICS_DB_URL: `${uri}%ZZ` }],
  ["DB_URL_INVALID_USERNAME", { SUPABASE_DIAGNOSTICS_DB_URL: uri.replace("postgres.fixture", "postgres") }],
  ["DB_URL_MISSING_PASSWORD", { SUPABASE_DIAGNOSTICS_DB_URL: uri.replace(":fake%40password", "") }],
  ["DB_URL_INVALID_DATABASE", { SUPABASE_DIAGNOSTICS_DB_URL: `${uri}/extra` }],
  ["DB_URL_PASSWORD_CONTAINS_NUL", { SUPABASE_DIAGNOSTICS_DB_URL: uri.replace("%40", "%00") }],
  ["CA_PEM_MISSING", { SUPABASE_DIAGNOSTICS_CA_PEM: undefined }],
  ["CA_PEM_INVALID_CERTIFICATE", { SUPABASE_DIAGNOSTICS_CA_PEM: rawError }],
  ["CA_PEM_NOT_CA", {}, (t: TestContext) => t.mock.getter(X509Certificate.prototype, "ca", () => false)],
  ["CA_PEM_NOT_YET_VALID", {}, (t: TestContext) =>
    t.mock.method(Date, "now", () => Date.parse(caCertificate.validFrom) - 1)],
  ["CA_PEM_EXPIRED", {}, (t: TestContext) =>
    t.mock.method(Date, "now", () => Date.parse(caCertificate.validTo) + 1)],
] as const;

const invalidKeyCases = Object.entries(invalidApiKeys).map(([name, key]) =>
  ["GEMINI_API_KEY_INVALID_FORMAT", { GEMINI_API_KEY: key }, undefined, name] as const);

for (const [reason, overrides, setup, detail] of [...configCases, ...invalidKeyCases]) {
  test(`configuration failure logs only ${reason}${detail ? ` (${detail})` : ""}`, async t => {
    setup?.(t);
    const logArguments = captureConsole(t);
    const unexpected = t.mock.fn(async (): Promise<never> => { throw new Error(rawError); });
    const response = await diagnostics(post(`Bearer ${token}`), { ...fixture, ...overrides }, {
      checkGemini: unexpected,
      checkSupabase: unexpected,
    });
    assert.equal(response.status, 503);
    assertNoStore(response);
    assert.deepEqual(await response.json(), { status: "unavailable" });
    assert.equal(unexpected.mock.callCount(), 0);
    // Exact arguments exclude credentials, request headers, and parser exceptions.
    assert.deepEqual(logArguments(), [["diagnostics_config_invalid", reason]]);
  });
}

test("POST authenticates, runs fixed probes, and reports sanitized runtime metadata", async () => {
  const paths: string[] = [];
  const punctuationKey = "mock-gemini-key.+/=%!#?&";
  const db = mockClient();
  const request = new Request("https://example.test/api/internal/diagnostics", {
    method: "POST",
    headers: { authorization: `bearer ${token}`, "content-length": "0" },
    body: new ReadableStream({ start: controller => controller.close() }),
    duplex: "half",
  } as RequestInit & { duplex: "half" });
  const response = await diagnostics(request, { ...fixture, GEMINI_API_KEY: punctuationKey }, {
    checkGemini: apiKey => checkGemini(apiKey, async (url, options) => {
      paths.push(String(url));
      assert.equal(options?.method, "POST");
      assert.equal(options?.redirect, "error");
      assert.equal(options?.cache, "no-store");
      assert.ok(options?.signal);
      const outgoing = new Request(url, options);
      assert.equal(outgoing.headers.get("x-goog-api-key"), punctuationKey);
      const body = JSON.parse(String(options?.body));
      if (String(url).endsWith("batchEmbedContents")) {
        assert.deepEqual(body, { requests: [{
          model: "models/gemini-embedding-2",
          outputDimensionality: 768,
          content: { parts: [{ text: "VeriScope Gemini API connectivity check." }] },
        }] });
        return Response.json(embedding());
      }
      assert.deepEqual(body, {
        contents: [{ parts: [{ text: "Reply with exactly VERISCOPE_OK and nothing else." }] }],
        generationConfig: { maxOutputTokens: 128 },
      });
      return Response.json(validGeneration);
    }),
    checkSupabase: config => checkSupabase(config, db.create),
  });
  assert.equal(response.status, 200);
  assertNoStore(response);
  const body = await response.json();
  assert.deepEqual(body.runtime, { node: process.version, region: "bom1" });
  assert.equal(body.status, "pass");
  assert.deepEqual(body.gemini.embedding, {
    status: "pass", dimensions: 768, latencyMs: body.gemini.embedding.latencyMs,
  });
  assert.equal(body.gemini.generation.status, "pass");
  assert.equal(body.supabase.postgresVersion, "17.12");
  assert.equal(body.supabase.vectorVersion, "0.8.2");
  assert.equal(body.supabase.vectorSchema, "extensions");
  assert.equal(body.supabase.dimensions, 768);
  for (const check of [body.gemini.embedding, body.gemini.generation, body.supabase]) {
    assert.ok(Number.isInteger(check.latencyMs) && check.latencyMs >= 0);
  }
  assert.deepEqual(paths.sort(), [
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-2:batchEmbedContents",
  ]);
  assert.equal(db.closed, 1);
  assert.equal(db.queries.length, 4);
  assert.equal(db.queries[0], "BEGIN READ ONLY");
  assert.equal(db.queries[1], "SET LOCAL statement_timeout = '3s'");
  assert.match(db.queries[2], /::extensions\.vector\(768\)/);
  assert.match(db.queries[2], /OPERATOR\(extensions\.<=>\)/);
  assert.equal(db.queries[3], "COMMIT");
  assert.doesNotMatch(JSON.stringify(body), /VERISCOPE_OK|fake%40password|0\.5|mock-gemini-key/);
});

test("pooler parser decodes credentials once and configures CA and hostname validation", () => {
  const options = poolerConfig(fixture.SUPABASE_DIAGNOSTICS_DB_URL, fixture.SUPABASE_DIAGNOSTICS_CA_PEM);
  assert.equal(options.password, "fake@password");
  assert.equal(options.port, 6543);
  assert.equal(options.pipeline, false);
  assert.equal(options.connectionTimeoutMillis, 5000);
  assert.equal(options.query_timeout, 5000);
  assert.deepEqual(options.ssl, {
    ca: new X509Certificate(fixture.SUPABASE_DIAGNOSTICS_CA_PEM).toString(),
    rejectUnauthorized: true,
    servername: options.host,
    minVersion: "TLSv1.2",
  });
});

const wrongEmbeddings = {
  "incorrect dimension": JSON.stringify(embedding([1])),
  "nonfinite value": JSON.stringify(embedding()).replace("0.5", "1e309"),
  "numeric string": JSON.stringify(embedding(["0.5", ...Array(767).fill(0.5)])),
  "zero norm": JSON.stringify(embedding(Array(768).fill(0))),
  "multiple vectors": JSON.stringify({ embeddings: [{ values: [1] }, { values: [1] }] }),
  "malformed JSON": rawError,
  "oversized body": JSON.stringify({ value: "a".repeat(65_536) }),
};
for (const [name, invalidBody] of Object.entries(wrongEmbeddings)) {
  test(`Gemini rejects ${name}`, async () => {
    const result = await checkGemini(fixture.GEMINI_API_KEY, async url =>
      String(url).endsWith("batchEmbedContents") ? new Response(invalidBody) : Response.json(validGeneration));
    assert.equal(result.embedding.status, "fail");
    if (result.embedding.status === "fail") assert.equal(result.embedding.reason, "invalid_response");
    assert.equal(result.generation.status, "pass");
  });
}

test("Gemini rejects empty and unexpected text, including a match in a thought part", async () => {
  for (const payload of [generation(), generation({ text: rawError }),
    generation({ thought: true, text: "VERISCOPE_OK" })]) {
    const result = await checkGemini(fixture.GEMINI_API_KEY, async url =>
      Response.json(String(url).endsWith("batchEmbedContents") ? embedding() : payload));
    assert.equal(result.generation.status, "fail");
    if (result.generation.status === "fail") assert.equal(result.generation.reason, "invalid_response");
  }
});

test("Gemini requires a STOP finish reason even when the text matches", async () => {
  for (const finishReason of ["MAX_TOKENS", undefined]) {
    const payload = { candidates: [{ finishReason, content: { parts: [{ text: "VERISCOPE_OK" }] } }] };
    const result = await checkGemini(fixture.GEMINI_API_KEY, async url =>
      Response.json(String(url).endsWith("batchEmbedContents") ? embedding() : payload));
    assert.equal(result.generation.status, "fail");
    assert.equal(result.generation.reason, "invalid_response");
  }
});

test("Gemini sanitizes provider failures and enforces the body read deadline without retrying", async () => {
  let requests = 0;
  const result = await checkGemini(fixture.GEMINI_API_KEY, async (url, options) => {
    requests++;
    if (String(url).endsWith("batchEmbedContents")) {
      return new Response(rawError, { status: 429 });
    }
    return new Response(new ReadableStream({
      start(controller) {
        // A referenced timer keeps this offline stand-in alive until the abort.
        const pending = setTimeout(() => controller.close(), 1000);
        options?.signal?.addEventListener("abort", () => {
          clearTimeout(pending);
          controller.error(new Error(rawError));
        }, { once: true });
      },
    }));
  }, 15);
  assert.equal(requests, 2);
  assert.deepEqual(result.embedding, { status: "fail", reason: "quota", latencyMs: result.embedding.latencyMs });
  assert.deepEqual(result.generation, { status: "fail", reason: "timeout", latencyMs: result.generation.latencyMs });
});

test("database connect and query failures still close the client and sanitize errors", async () => {
  for (const stage of ["connect", "query", "statement timeout"]) {
    const db = mockClient(async () => {
      throw Object.assign(new Error(rawError), { code: stage === "statement timeout" ? "57014" : "08006" });
    }, async () => {
      if (stage === "connect") throw new Error(rawError);
    });
    const result = await checkSupabase({}, db.create);
    assert.equal(db.closed, 1);
    assert.deepEqual(result, {
      status: "fail", reason: stage === "statement timeout" ? "timeout" : "upstream", latencyMs: result.latencyMs,
    });
  }
});

test("database deadline destroys the socket and closes the client", async () => {
  let options: ClientConfig;
  const db = mockClient(undefined, () => new Promise((_, reject) => {
    options.stream?.()?.once("close", () => reject(new Error(rawError)));
  }));
  const result = await checkSupabase({}, config => {
    options = config;
    return db.create();
  }, 15);
  assert.deepEqual(result, { status: "fail", reason: "timeout", latencyMs: result.latencyMs });
  assert.equal(db.closed, 1);
});

test("database rejects missing extension metadata or incorrect cosine distances", async () => {
  for (const rows of [[], [{ ...versionRow, opposite: 1 }]]) {
    const db = mockClient(async () => ({ rows }));
    const result = await checkSupabase({}, db.create);
    assert.equal(result.status, "fail");
    if (result.status === "fail") assert.equal(result.reason, "invalid_response");
    assert.equal(db.closed, 1);
  }
});

test("authenticated service failures respond with sanitized 502 and an idle instance can run again", async () => {
  const services = {
    checkGemini: async () => {
      await delay(15);
      return checkGemini(fixture.GEMINI_API_KEY, async () => { throw new Error(rawError); });
    },
    checkSupabase: () => checkSupabase({}, mockClient().create),
  };
  const active = diagnostics(post(`Bearer ${token}`), fixture, services);
  const busy = await diagnostics(post(`Bearer ${token}`), fixture, services);
  assert.equal(busy.status, 429);
  assertNoStore(busy);
  for (const response of [await active, await diagnostics(post(`Bearer ${token}`), fixture, services)]) {
    assert.equal(response.status, 502);
    assertNoStore(response);
    const body = await response.text();
    assert.doesNotMatch(body, /private upstream detail|mock-gemini-key|postgresql:|fake%40password/);
    assert.equal(JSON.parse(body).gemini.embedding.reason, "upstream");
  }
});

test("an unexpected rejection keeps the guard held until the other probe finishes", async t => {
  const logArguments = captureConsole(t);
  const finish = Promise.withResolvers<void>();
  const services = {
    checkGemini: async () => { throw new Error(rawError); },
    checkSupabase: async () => {
      await finish.promise;
      return checkSupabase({}, mockClient().create);
    },
  };
  const request = () => post(`Bearer ${token}`);
  const active = diagnostics(request(), fixture, services);
  try {
    await nextTurn();
    // Either 429 or an early 502 will resolve before the pending probe is released.
    const busy = await diagnostics(request(), fixture, {
      checkGemini: services.checkGemini,
      checkSupabase: () => checkSupabase({}, mockClient().create),
    });
    assert.equal(busy.status, 429);
    assertNoStore(busy);
  } finally {
    finish.resolve();
  }

  const failure = await active;
  assert.equal(failure.status, 502);
  assertNoStore(failure);
  assert.deepEqual(await failure.json(), { status: "fail" });
  assert.equal((await diagnostics(request(), fixture, services)).status, 502);
  assert.deepEqual(logArguments(), []);
});
