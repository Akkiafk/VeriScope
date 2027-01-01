import { handleRag } from "./handler.ts";

export const runtime = "nodejs";
export const maxDuration = 30;

export function POST(request: Request) {
  return handleRag(request);
}
