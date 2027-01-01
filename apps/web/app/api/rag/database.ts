import { Socket } from "node:net";
import { Client, type ClientConfig, type QueryResultRow } from "pg";
import type { RetrievalDatabase } from "./query.ts";
import type { SearchRow } from "./retrieval.ts";

export type RagDatabase = RetrievalDatabase & {
  admit(): Promise<string>;
  close(): Promise<void>;
};

export async function openRagDatabase(config: ClientConfig, signal: AbortSignal): Promise<RagDatabase> {
  signal.throwIfAborted();
  const socket = new Socket();
  const client = new Client({ ...config, stream: () => socket });
  client.on("error", () => {});
  const abort = () => { socket.destroy(); };
  signal.addEventListener("abort", abort, { once: true });

  async function close() {
    signal.removeEventListener("abort", abort);
    const timeout = setTimeout(abort, 250);
    try {
      await client.end();
    } finally {
      clearTimeout(timeout);
      socket.destroy();
    }
  }

  try {
    await client.connect();
    signal.throwIfAborted();
  } catch (error) {
    await close();
    throw error;
  }

  async function query<Row extends QueryResultRow>(statement: string, values?: unknown[], readOnly = true) {
    // An error abandons the request and closes the connection, rolling back the open transaction.
    signal.throwIfAborted();
    await client.query(readOnly ? "BEGIN READ ONLY" : "BEGIN");
    // Supavisor returns the server connection after COMMIT. Keep timeouts transaction-local.
    await client.query("SET LOCAL statement_timeout = '2s'");
    const { rows } = await client.query<Row>(statement, values);
    signal.throwIfAborted();
    await client.query("COMMIT");
    return rows;
  }

  return {
    async admit() {
      const [row] = await query<{ result: string }>("SELECT veriscope_rag.admit() AS result", undefined, false);
      return row.result;
    },
    async ready() {
      const [row] = await query<{ result: boolean }>("SELECT veriscope_rag.ready() AS result");
      return row.result === true;
    },
    search(vector, hybrid) {
      return query<SearchRow>("SELECT * FROM veriscope_rag.search($1::text, $2::boolean)",
        [vector === null ? null : JSON.stringify(vector), hybrid]);
    },
    close,
  };
}
