import Link from "next/link";

export const metadata = { title: "Privacy and submission policy" };

export default function PrivacyPage() {
  return (
    <>
      <section className="page-intro">
        <h1>Privacy and submission policy</h1>
        <p className="lede">This policy covers live questions in the VeriScope playground.</p>
      </section>
      <section className="panel privacy-policy" aria-label="Live query policy">
        <h2>Who can submit questions</h2>
        <p>The public live demo is for adults aged 18 and over in India using it for professional purposes.
          VeriScope uses Vercel’s IP-derived country signal to enforce the region limit and asks you to confirm
          your age, purpose, and permission to share your question.</p>
        <h2>What gets processed</h2>
        <p>Vercel hosts the app and handles requests. When a query needs an embedding, VeriScope sends the
          question to Google Gemini. When it generates an answer, VeriScope sends the question and selected
          passages from the six VeriScope technical notes to Gemini. Because this uses Gemini Free Tier,
          Google may use submitted prompts and generated answers to improve its products and machine learning
          technologies under the unpaid-service terms. Human reviewers may read or annotate that content.
          See the <a href="https://aistudio.google.com/docs/terms#unpaid-services">Gemini unpaid terms</a> for details.</p>
        <p>VeriScope does not keep a question history or log raw questions. Supabase stores the notes, their
          embeddings, and shared admission timestamps. It receives the query vector for similarity search
          when one is used.</p>
        <h2>What you can submit</h2>
        <p>Public live questions are limited to the four owner-reviewed technical presets. The presets contain
          no personal, sensitive, or confidential information supplied by you. Do not attempt to replace or
          alter those presets with third-party or confidential material.</p>
        <p><Link href="/playground">Back to the playground</Link></p>
      </section>
    </>
  );
}
