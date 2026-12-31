# VeriScope engineering instructions

## Workflow

- Read AGENTS.md, PROJECT_PLAN.md, PROGRESS.md, and DECISIONS.md before implementation. Inspect the working tree and relevant files. Identify the scope, dependencies, and acceptance criteria.
- ChatGPT provides architecture, mentorship, and review. Codex makes focused repository changes in small, independently testable phases. Ask for clarification when a material architectural decision is unresolved.
- Follow the roadmap. Establish a working Vercel deployment with the required service connections before building the RAG pipeline. Prioritize a deployed MVP, keep dependencies lightweight, and introduce frameworks or abstractions only when justified.
- Run the relevant tests and checks. Use targeted Pytest tests for Python, and lint, type, build, or runtime checks as applicable for the web app. Verify integration and deployment claims through the relevant runtime. Report skipped or blocked checks and why.
- Update PROGRESS.md with verified results and the next checkpoint. Update DECISIONS.md when an architectural choice changes status and PROJECT_PLAN.md when scope or milestones change.
- Report changed files, key decisions, actual verification results, blockers, remaining risks, and a proposed commit message. Commit or push only when explicitly instructed.

## Security and operations

- Keep API secrets server-side. Use environment variables or managed secrets. Never hardcode, commit, expose, or log secrets. Commit only sanitized environment templates.
- Validate public inputs and bound request size, runtime, and response size. Handle upstream errors, timeouts, and rate limits. Account for abuse and quota exhaustion before exposing endpoints.
- Respect dataset licenses, redistribution terms, and attribution. Obtain explicit approval before adding paid infrastructure. Avoid hosting large ML models or operating an always-running application backend.

## Evaluation integrity

- Establish measurable baselines before tuning. Keep retrieval evaluation separate from generation evaluation and use held-out data for final comparisons.
- Record dataset versions and split assignments. Keep held-out labels and reference answers out of indexing, prompting, and tuning. Perform tuning on development data and fix configurations before measuring held-out performance.
- Record configurations, corpus and split identifiers, metric definitions, and measured results. Compare configurations under consistent conditions, document failures and limitations, and never fabricate benchmark results. Mark features complete only after verification.
