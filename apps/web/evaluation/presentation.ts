import { parseRun, type EvaluationRun } from "./contract.ts";

export function loadRuns(value: unknown) {
  const runs: EvaluationRun[] = [];
  let unavailable = 0;
  if (!Array.isArray(value)) return { runs, unavailable: 1 };
  for (const item of value) {
    const run = parseRun(item);
    if (!run || runs.some((existing) => existing.run_id === run.run_id)) unavailable++;
    else runs.push(run);
  }
  return { runs, unavailable };
}

export function runLabel(run: EvaluationRun) {
  return `Synthetic ${run.dataset.split === "dev" ? "development judge" : "test"} · ${run.provider_mode === "live" ? "Recorded live provider" : "Mocked provider"}`;
}

export function selectK(run: EvaluationRun, requested: number) {
  if (run.configuration.ks.includes(requested)) return requested;
  return run.configuration.ks[0];
}

export function displayMetric(value: number | null | undefined) {
  return value == null ? "Unavailable" : String(value);
}

export function displayCoverage(value: number | null) {
  return value === null ? displayMetric(value) : new Intl.NumberFormat("en", {
    style: "percent", maximumFractionDigits: 2,
  }).format(value);
}
