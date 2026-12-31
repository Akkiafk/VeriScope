import { X509Certificate } from "node:crypto";
import { Socket } from "node:net";
import { Client, type ClientConfig } from "pg";

const CONNECT_TIMEOUT_MS = 5_000;
const QUERY_TIMEOUT_MS = 5_000;
const RUN_TIMEOUT_MS = 12_000;
const CLOSE_TIMEOUT_MS = 500;

type PoolerConfigFailure =
  | "DB_URL_INVALID_URL"
  | "DB_URL_INVALID_SCHEME"
  | "DB_URL_INVALID_HOST"
  | "DB_URL_INVALID_PORT"
  | "DB_URL_QUERY_PRESENT"
  | "DB_URL_FRAGMENT_PRESENT"
  | "DB_URL_INVALID_USERNAME_ENCODING"
  | "DB_URL_INVALID_PASSWORD_ENCODING"
  | "DB_URL_INVALID_DATABASE_ENCODING"
  | "DB_URL_INVALID_USERNAME"
  | "DB_URL_MISSING_PASSWORD"
  | "DB_URL_INVALID_DATABASE"
  | "DB_URL_PASSWORD_CONTAINS_NUL"
  | "CA_PEM_INVALID_CERTIFICATE"
  | "CA_PEM_NOT_CA"
  | "CA_PEM_NOT_YET_VALID"
  | "CA_PEM_EXPIRED";

export class PoolerConfigError extends Error {
  readonly reason: PoolerConfigFailure;

  constructor(reason: PoolerConfigFailure) {
    super(reason);
    this.reason = reason;
  }
}

function decodeUrlComponent(value: string, reason: PoolerConfigFailure) {
  try {
    return decodeURIComponent(value);
  } catch {
    throw new PoolerConfigError(reason);
  }
}

export function poolerConfig(uri: string, ca: string): ClientConfig {
  const url = URL.parse(uri);
  if (!url) throw new PoolerConfigError("DB_URL_INVALID_URL");
  if (url.protocol !== "postgresql:") throw new PoolerConfigError("DB_URL_INVALID_SCHEME");
  if (!/^aws-\d+-[a-z0-9-]+\.pooler\.supabase\.com$/.test(url.hostname)) {
    throw new PoolerConfigError("DB_URL_INVALID_HOST");
  }
  if (url.port !== "6543") throw new PoolerConfigError("DB_URL_INVALID_PORT");
  if (url.search) throw new PoolerConfigError("DB_URL_QUERY_PRESENT");
  if (url.hash) throw new PoolerConfigError("DB_URL_FRAGMENT_PRESENT");

  const user = decodeUrlComponent(url.username, "DB_URL_INVALID_USERNAME_ENCODING");
  const password = decodeUrlComponent(url.password, "DB_URL_INVALID_PASSWORD_ENCODING");
  const database = decodeUrlComponent(url.pathname.slice(1), "DB_URL_INVALID_DATABASE_ENCODING");
  if (!/^[^\s.]+\.[a-z0-9]+$/.test(user)) throw new PoolerConfigError("DB_URL_INVALID_USERNAME");
  if (!password) throw new PoolerConfigError("DB_URL_MISSING_PASSWORD");
  if (!/^[a-zA-Z0-9_-]+$/.test(database)) throw new PoolerConfigError("DB_URL_INVALID_DATABASE");
  if (password.includes("\0")) throw new PoolerConfigError("DB_URL_PASSWORD_CONTAINS_NUL");

  let certificate;
  try {
    certificate = new X509Certificate(ca);
  } catch {
    throw new PoolerConfigError("CA_PEM_INVALID_CERTIFICATE");
  }
  const now = Date.now();
  if (!certificate.ca) throw new PoolerConfigError("CA_PEM_NOT_CA");
  if (now < Date.parse(certificate.validFrom)) throw new PoolerConfigError("CA_PEM_NOT_YET_VALID");
  if (now > Date.parse(certificate.validTo)) throw new PoolerConfigError("CA_PEM_EXPIRED");
  return {
    host: url.hostname,
    port: 6543,
    user,
    password,
    database,
    ssl: {
      ca: certificate.toString(),
      servername: url.hostname,
      rejectUnauthorized: true,
      minVersion: "TLSv1.2",
    },
    sslnegotiation: "postgres",
    pipeline: false,
    connectionTimeoutMillis: CONNECT_TIMEOUT_MS,
    query_timeout: QUERY_TIMEOUT_MS,
  };
}

// The typmod enforces dimensionality before the schema-qualified vector operations.
const VECTOR_PROBE = `
  WITH vectors AS (
    SELECT (ARRAY[1, 0] || array_fill(0, ARRAY[766]))::extensions.vector(768) AS a,
           (ARRAY[0, 1] || array_fill(0, ARRAY[766]))::extensions.vector(768) AS b,
           (ARRAY[-1, 0] || array_fill(0, ARRAY[766]))::extensions.vector(768) AS c
  )
  SELECT current_setting('server_version') AS postgres_version,
         ext.extversion AS vector_version,
         extensions.vector_dims(a) AS dimensions,
         a OPERATOR(extensions.<=>) a AS same,
         a OPERATOR(extensions.<=>) b AS orthogonal,
         a OPERATOR(extensions.<=>) c AS opposite
  FROM vectors
  JOIN pg_catalog.pg_extension AS ext ON ext.extname = 'vector'
  JOIN pg_catalog.pg_namespace AS ns ON ns.oid = ext.extnamespace AND ns.nspname = 'extensions'
`;

type ProbeRow = {
  postgres_version: string;
  vector_version: string;
  dimensions: number;
  same: number;
  orthogonal: number;
  opposite: number;
};

function validDistance(value: number, expected: number): boolean {
  return Number.isFinite(value) && Math.abs(value - expected) <= 1e-6;
}

export async function checkSupabase(
  config: ClientConfig,
  createClient: (options: ClientConfig) => Pick<Client, "connect" | "query" | "end" | "on">
    = options => new Client(options),
  runTimeoutMs = RUN_TIMEOUT_MS,
) {
  const started = performance.now();
  const latency = () => Math.round(performance.now() - started);
  const fail = (reason: "timeout" | "upstream" | "invalid_response") =>
    ({ status: "fail", reason, latencyMs: latency() }) as const;
  const socket = new Socket();
  let timedOut = false;
  try {
    const client = createClient({ ...config, stream: () => socket });
    // pg emits asynchronous connection errors even when no query is pending.
    client.on("error", () => {});
    const deadline = setTimeout(() => {
      timedOut = true;
      socket.destroy();
    }, runTimeoutMs);
    let row: ProbeRow | undefined;
    try {
      await client.connect();
      await client.query("BEGIN READ ONLY");
      await client.query("SET LOCAL statement_timeout = '3s'");
      [row] = (await client.query<ProbeRow>(VECTOR_PROBE)).rows;
      await client.query("COMMIT");
    } finally {
      const closeDeadline = setTimeout(() => {
        timedOut = true;
        socket.destroy();
      }, CLOSE_TIMEOUT_MS);
      try {
        await client.end();
      } finally {
        clearTimeout(closeDeadline);
        clearTimeout(deadline);
        socket.destroy();
      }
    }

    if (timedOut) return fail("timeout");
    const postgresVersion = row?.postgres_version.match(/^\d{1,3}(?:\.\d{1,4}){0,2}/)?.[0];
    if (!row || !postgresVersion || !/^\d{1,3}(?:\.\d{1,4}){1,2}$/.test(row.vector_version)
        || row.dimensions !== 768 || !validDistance(row.same, 0)
        || !validDistance(row.orthogonal, 1) || !validDistance(row.opposite, 2)) {
      return fail("invalid_response");
    }
    return {
      status: "pass",
      latencyMs: latency(),
      postgresVersion,
      vectorVersion: row.vector_version,
      vectorSchema: "extensions",
      dimensions: 768,
    } as const;
  } catch (error) {
    const detail = error as { code?: string; message?: string } | null;
    const timeout = timedOut || detail?.code === "57014" || detail?.code === "ETIMEDOUT"
      || detail?.message === "Query read timeout" || detail?.message === "timeout expired";
    return fail(timeout ? "timeout" : "upstream");
  }
}
