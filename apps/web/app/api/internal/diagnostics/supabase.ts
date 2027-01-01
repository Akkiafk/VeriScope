import { Socket } from "node:net";
import { Client, type ClientConfig } from "pg";

const RUN_TIMEOUT_MS = 12_000;
const CLOSE_TIMEOUT_MS = 500;

export { poolerConfig } from "../../supabase.ts";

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
