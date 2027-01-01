import Link from "next/link";

const stages = [
  ["Retrieve", "Dense · BM25 · Hybrid RRF", "Rank passages using semantic similarity, lexical matching, or reciprocal rank fusion."],
  ["Ground", "Evidence → Cited answer", "Generate answers from retrieved passages and validate that citation references resolve."],
  ["Evaluate", "Rankings · Answers · Coverage", "Score retrieval and generation separately and record coverage, errors, and provider usage."],
];

export default function HomePage() {
  return (
    <>
      <section className="home-hero">
        <p className="eyebrow">Research tools for RAG</p>
        <h1>Retrieve. Ground. <span>Evaluate.</span></h1>
        <p className="lede">VeriScope is a research-oriented retrieval-augmented generation system with grounded source citations and reproducible evaluation.</p>
        <div className="actions">
          <Link className="button button-primary" href="/evaluation">Explore evaluation <span aria-hidden="true">→</span></Link>
          <Link className="button" href="/playground">Playground status</Link>
        </div>
      </section>
      <section className="home-section" aria-labelledby="pipeline">
        <div className="section-heading">
          <h2 id="pipeline">From question to evidence</h2>
          <span className="eyebrow">Offline Python pipeline</span>
        </div>
        <ol className="pipeline">
          {stages.map(([title, flow, description]) => (
            <li key={title}>
              <h3>{title}</h3>
              <p className="pipeline-flow">{flow}</p>
              <p>{description}</p>
            </li>
          ))}
        </ol>
      </section>
      <section className="home-section" aria-labelledby="availability">
        <h2 id="availability">What’s available</h2>
        <div className="availability">
          <article className="panel">
            <h3>Synthetic evaluation</h3>
            <p>Explore recorded test runs and a separate development judge run on original synthetic fixtures. The dashboard reports the measured results and their coverage.</p>
            <Link href="/evaluation">Open evaluation dashboard <span aria-hidden="true">↗</span></Link>
          </article>
          <article className="panel">
            <h3>Research corpus and serving</h3>
            <p>QASPER corpus clearance is pending. Research benchmark results and live public queries are unavailable. A recorded synthetic playground is planned for the next checkpoint.</p>
          </article>
        </div>
      </section>
    </>
  );
}
