import { diagnostics } from "./diagnostics.ts";

export const runtime = "nodejs";
export const maxDuration = 20;

export function POST(request: Request) {
  return diagnostics(request);
}
