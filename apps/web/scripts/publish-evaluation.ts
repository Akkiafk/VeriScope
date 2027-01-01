import { readFile, writeFile } from "node:fs/promises";
import { projectRun } from "../evaluation/contract.ts";

const names = ["phase5-synthetic-live", "phase5-judge-live", "phase5-synthetic-mocked"];
const runs = await Promise.all(names.map(async (name) => {
  const source = new URL(`../../../data/processed/evaluation/${name}.json`, import.meta.url);
  return projectRun(JSON.parse(await readFile(source, "utf8")));
}));
if (new Set(runs.map((run) => run.run_id)).size !== names.length ||
    runs.map((run) => `${run.provider_mode}/${run.dataset.split}/${run.configuration.judge.enabled}`).join(",") !==
      "live/test/false,live/dev/true,mocked/test/false") {
  throw new Error("Unexpected run identities or evaluation modes");
}
await writeFile(new URL("../evaluation/runs.v1.json", import.meta.url), JSON.stringify(runs, null, 2) + "\n");
