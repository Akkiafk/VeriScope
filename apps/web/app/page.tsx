export default function HomePage() {
  return (
    <div className="mx-auto flex min-h-dvh max-w-5xl flex-col px-6 sm:px-12">
      <header className="border-b border-stone-200 py-6">
        <span className="text-xl font-semibold tracking-tight text-emerald-900">
          VeriScope
        </span>
      </header>

      <main className="flex flex-1 items-center py-16 sm:py-24">
        <section aria-labelledby="project-title" className="max-w-3xl">
          <p className="mb-6 inline-flex items-center gap-2 rounded-full bg-emerald-100 px-3 py-1 text-sm font-medium text-emerald-900">
            <span
              aria-hidden="true"
              className="size-2 rounded-full bg-emerald-700"
            />
            In development
          </p>
          <h1
            id="project-title"
            className="text-balance font-serif text-4xl tracking-tight sm:text-6xl"
          >
            Research Paper RAG and Evaluation
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-stone-700">
            VeriScope is a retrieval-augmented generation system designed to answer
            questions with citations to research papers and evaluate retrieval and
            answer quality through reproducible experiments.
          </p>
        </section>
      </main>
    </div>
  );
}
