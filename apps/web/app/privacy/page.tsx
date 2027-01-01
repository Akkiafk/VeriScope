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
          your age, purpose, and agreement to this submission policy.</p>
        <h2>What gets processed</h2>
        <p>Vercel hosts the app and handles requests. When a query needs an embedding, VeriScope sends the
          selected question to Google Gemini. When it generates an answer, VeriScope sends that question and selected
          passages from the six VeriScope technical notes to Gemini. Google may use inputs and generated
          answers to improve its products and technologies under its unpaid terms. Human reviewers may
          process that content. See the <a href="https://aistudio.google.com/docs/terms#unpaid-services">Gemini unpaid terms</a> for details.</p>
        <p>VeriScope does not keep a question history or log raw questions. Supabase stores the notes, their
          embeddings, and shared admission timestamps. It receives the query vector for similarity search
          when one is used.</p>
        <h2>What you can submit</h2>
        <p>The public playground accepts only the predefined questions shown in the selector. The server
          rejects other question text before sending a query to Gemini. The protected owner Preview supports
          custom questions for authorized testing. Keep personal, sensitive, and confidential information out of those questions.</p>
        <p><Link href="/playground">Back to the playground</Link></p>
      </section>
    </>
  );
}
