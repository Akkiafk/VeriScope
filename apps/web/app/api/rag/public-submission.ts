import { field } from "../gemini.ts";

export function hasPublicDeclarations(value: unknown) {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).length === 3
    && field(value, "adult") === true && field(value, "professional") === true && field(value, "mayShare") === true;
}

// Screen obvious disclosures before sending any part of the question upstream.
const restrictedPatterns = [
  /[\p{L}\p{N}._%+-]+@[\p{L}\p{N}.-]+\.[\p{L}]{2,}/iu,
  /\b(?:\d{4}[ -]?){2,3}\d{4}\b|\b[A-Z]{5}\d{4}[A-Z]\b/iu, // Aadhaar-style numbers, cards and PAN.
  /(?:\+91[ -]?)?\b[6-9][0-9]{4}[ -]?[0-9]{5}\b|\+\d{1,3}[ -](?:\d[ ().-]?){7,12}\d\b/u,
  /-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:AIza[\w-]{20,}|sk-[\w-]{16,}|gh[pousr]_[\w-]{16,})\b/u,
  /\b(?:password|passcode|otp|api[ _-]?key|access[ _-]?token|client[ _-]?secret|credit card|bank account|passport|aadhaar|pan)\s*(?::|=|\bis\b)\s*\S/iu,
  /\bmy (?:full name|name|home address|address|phone(?: number)?|email(?: address)?|date of birth|medical diagnosis|medical records?)\s*(?::|=|\bis\b|\bare\b)\s*\S/iu,
  /\b(?:confidential|internal only|not for distribution|privileged and confidential)\s*[:\n]|\b(?:company confidential|under (?:an? )?NDA)\b/iu,
];

export function hasRestrictedContent(question: string) {
  const normalized = question.normalize("NFKC").replace(/\p{Cf}/gu, "");
  return restrictedPatterns.some(pattern => pattern.test(normalized));
}
