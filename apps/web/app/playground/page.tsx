import Link from "next/link";
import { Playground } from "./playground";

export const metadata = { title: "Playground" };

export default function PlaygroundPage() {
  const environment = process.env.VERCEL_ENV;
  const publicDisabled = environment === "production" && process.env.RAG_PUBLIC_ENABLED !== "true";
  return (
    <>
      <section className="page-intro playground-intro">
        <div>
          <h1>Playground</h1>
          <p className="lede">{environment === "preview" ? "Ask about" : "Choose a question about"} retrieval, grounding, and evaluation across six original VeriScope technical notes.</p>
          {publicDisabled && <p className="lede">Live questions are currently disabled. The evaluation dashboard is available.</p>}
        </div>
        <Link className="playground-link" href="/evaluation">Evaluation dashboard <span aria-hidden="true">↗</span></Link>
      </section>
      <Playground publicMode={environment !== "preview"} />
    </>
  );
}
