import Link from "next/link";

export const metadata = { title: "Playground" };

export default function PlaygroundPage() {
  return (
    <section className="page-intro">
      <h1>Playground</h1>
      <p className="lede">The recorded synthetic playground is currently unavailable. Explore published retrieval and generation measurements in the evaluation dashboard.</p>
      <Link className="button button-primary" href="/evaluation">Explore evaluation <span aria-hidden="true">→</span></Link>
    </section>
  );
}
