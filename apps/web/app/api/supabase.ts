import { X509Certificate } from "node:crypto";
import type { ClientConfig } from "pg";

export function poolerConfig(uri: string, ca: string, timeoutMs = 5_000): ClientConfig {
  const url = new URL(uri);
  if (
    url.protocol !== "postgresql:"
    || !/^aws-\d+-[a-z0-9-]+\.pooler\.supabase\.com$/.test(url.hostname)
    || url.port !== "6543"
    || url.search || url.hash
  ) {
    throw new Error("Expected a shared Supabase transaction pooler URI");
  }
  const user = decodeURIComponent(url.username);
  const password = decodeURIComponent(url.password);
  const database = decodeURIComponent(url.pathname.slice(1));
  if (!/^[^\s.]+\.[a-z0-9]+$/.test(user) || !password || !/^[a-zA-Z0-9_-]+$/.test(database)
      || password.includes("\0")) {
    throw new Error("Invalid database credentials or name");
  }

  const certificate = new X509Certificate(ca);
  const now = Date.now();
  if (!certificate.ca || now < Date.parse(certificate.validFrom) || now > Date.parse(certificate.validTo)) {
    throw new Error("Expected a currently valid CA certificate");
  }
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
    connectionTimeoutMillis: timeoutMs,
    query_timeout: timeoutMs,
  };
}
