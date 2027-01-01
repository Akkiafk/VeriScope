import { field } from "../gemini.ts";

export function hasPublicDeclarations(value: unknown) {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).length === 3
    && field(value, "adult") === true && field(value, "professional") === true && field(value, "mayShare") === true;
}
