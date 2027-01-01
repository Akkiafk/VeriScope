import Link from "next/link";
import { Playground } from "./playground";

export const metadata = { title: "Playground" };

export default function PlaygroundPage() {
  return (
    <>
      <section className="page-intro playground-intro">
        <div>
          <h1>Playground</h1>
          <p className="lede">Ask about retrieval, grounding, and evaluation across six original VeriScope technical notes.</p>
        </div>
        <Link className="playground-link" href="/evaluation">Evaluation dashboard <span aria-hidden="true">↗</span></Link>
      </section>
      <Playground />
    </>
  );
}
