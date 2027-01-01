import artifacts from "../../evaluation/runs.v1.json";
import { loadRuns } from "../../evaluation/presentation";
import { Dashboard } from "./dashboard";

export const metadata = { title: "Evaluation" };

export default function EvaluationPage() {
  const { runs, unavailable } = loadRuns(artifacts);
  return (
    <>
      <header className="page-intro">
        <p className="eyebrow">Recorded experiments</p>
        <h1>Evaluation dashboard</h1>
        <p className="lede">Inspect retrieval quality, grounded generation, and provider usage on original synthetic fixtures.</p>
      </header>
      <Dashboard runs={runs} unavailable={unavailable} />
    </>
  );
}
