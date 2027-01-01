/* global document, innerWidth, window */
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { env } from "node:process";
import { URL } from "node:url";
import { log } from "node:console";

const { chromium } = await import(env.VERISCOPE_PLAYWRIGHT_MODULE ?? "playwright-core");
const origin = env.VERISCOPE_BROWSER_ORIGIN ?? "http://127.0.0.1:4327";
const screenshotDir = env.VERISCOPE_SCREENSHOTS;
const executablePath = env.VERISCOPE_CHROME;
const example = "How does reciprocal rank fusion combine rankings?";
const abstentionExample = "How does PostgreSQL schedule autovacuum jobs?";
const sourceRoot = "https://github.com/Akkiafk/VeriScope/blob/465be0e1461c4928648fb53cf5ec84c98341eecc/corpora/veriscope-technical-notes";
const fixture = {
  status: "answered",
  answer: "Reciprocal rank fusion combines ranked lists by adding a contribution from each list in which a passage appears. [S1]\nHigher ranks contribute more, so passages found near the top by both methods tend to rise. [S1]",
  corpus_id: "veriscope-technical-notes-v1",
  citations: [{ label: "S1", chunk_id: "mock-rrf" }],
  passages: [
    {
      chunk_id: "mock-rrf", rank: 1, label: "S1", score: 0.032786,
      title: "Hybrid Retrieval and Reciprocal Rank Fusion",
      section_heading: "How reciprocal ranks become a single order",
      text: "Reciprocal rank fusion combines ranked lists by giving each result a contribution based on its position in each list. A passage can receive a contribution from both dense and lexical retrieval.",
      attribution: "VeriScope original technical notes",
      source_version: "1.0.0", source_url: `${sourceRoot}/hybrid-retrieval-rrf.md`,
    },
    {
      chunk_id: "mock-bm25", rank: 2, label: null, score: 0.016129,
      title: "BM25 and Lexical Retrieval", section_heading: "Exact identifiers and precision",
      text: "Lexical retrieval can locate passages containing rare identifiers and domain-specific terms.",
      attribution: "VeriScope original technical notes",
      source_version: "1.0.0", source_url: `${sourceRoot}/bm25-lexical-retrieval.md`,
    },
  ],
  metrics: {
    retrieval_ms: 124, generation_ms: 837,
    token_usage: { embedding_tokens: null, prompt_tokens: 462, output_tokens: 91, total_tokens: 553 },
  },
};

if (screenshotDir) await mkdir(screenshotDir, { recursive: true });
const browser = await chromium.launch({ executablePath, headless: true });
try {
  for (const [name, width, height] of [["desktop", 1440, 960], ["mobile", 390, 844]]) {
    const context = await browser.newContext({ viewport: { width, height }, isMobile: name === "mobile", hasTouch: name === "mobile" });
    const page = await context.newPage();
    const unexpected = [];
    const requests = [];
    let respond;
    page.on("pageerror", error => unexpected.push(error.message));
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin === origin && url.pathname === "/api/rag") {
        assert.equal(route.request().method(), "POST");
        assert.equal(route.request().headers()["content-type"], "application/json");
        requests.push(route.request().postDataJSON());
        return respond(route);
      }
      if (url.origin === origin) return route.continue();
      unexpected.push(url.origin);
      await route.abort();
    });

    await page.goto(`${origin}/playground`);
    const question = page.getByRole("combobox", { name: "Question" });
    const alert = page.getByRole("main").getByRole("alert");
    const generate = page.getByRole("button", { name: "Generate answer" });
    const confirmDeclarations = async () => {
      await page.getByRole("checkbox", { name: /at least 18/ }).check();
      await page.getByRole("checkbox", { name: /professional purpose/ }).check();
      await page.getByRole("checkbox", { name: /agree to submit/ }).check();
    };
    await page.getByRole("link", { name: "Evaluation dashboard" }).waitFor();
    await page.getByText(/six original VeriScope technical notes/).waitFor();
    await page.getByRole("link", { name: "Privacy and submission policy" }).click();
    await page.getByText(/Human reviewers may process that content/).waitFor();
    await page.getByRole("link", { name: "Back to the playground" }).click();
    await generate.click();
    await alert.filter({ hasText: "Choose an approved question." }).waitFor();
    assert.equal(await question.getAttribute("aria-invalid"), "true");
    assert.equal(await page.getByRole("textbox", { name: "Question" }).count(), 0);
    assert.equal(requests.length, 0);
    await question.selectOption(example);
    assert.equal(await question.inputValue(), example);
    await generate.click();
    await alert.filter({ hasText: "Confirm all three statements" }).waitFor();
    assert.ok(await page.getByRole("checkbox", { name: /at least 18/ }).evaluate(element => element === document.activeElement));
    assert.equal(requests.length, 0);
    await confirmDeclarations();
    assert.ok(await page.getByRole("radio", { name: "Hybrid RRF" }).isChecked());
    await page.getByText("Dense", { exact: true }).click();
    assert.ok(await page.getByRole("radio", { name: "Dense" }).isChecked());
    await page.getByText("BM25", { exact: true }).click();
    await page.getByText("Ranks passages by matching query terms.").waitFor();

    const pending = Promise.withResolvers();
    respond = async route => {
      await pending.promise;
      await route.fulfill({ json: { ...fixture, retrieval_strategy: "bm25",
        answer: fixture.answer + '\n<script>window.fixtureExecuted = true</script> [S99]',
      } });
    };
    await generate.click();
    const loading = page.getByRole("button", { name: "Generating…" });
    await loading.waitFor();
    assert.ok(await loading.isDisabled());
    assert.ok(await page.getByRole("radio", { name: "BM25" }).isDisabled());
    assert.ok(await question.isDisabled());
    await page.locator("form").evaluate(form => form.requestSubmit());
    pending.resolve();

    const citation = page.getByRole("link", { name: "View evidence S1" }).first();
    await citation.waitFor();
    assert.deepEqual(requests, [{
      strategy: "bm25", question: example,
      declarations: { adult: true, professional: true, mayShare: true },
    }]);
    await page.getByText(/window\.fixtureExecuted/).waitFor();
    assert.equal(await page.evaluate(() => window.fixtureExecuted), undefined);
    assert.equal(await page.getByRole("link", { name: "View evidence S99" }).count(), 0);
    for (const value of ["124 ms", "837 ms", "462", "91", "553"]) {
      await page.getByText(value, { exact: true }).waitFor();
    }
    assert.equal(await page.getByText("Embedding tokens").count(), 0);
    assert.equal(await page.getByText("Thinking tokens").count(), 0);
    await citation.focus();
    await citation.press("Enter");
    const target = page.locator("li:target");
    await target.getByRole("heading", { name: fixture.passages[0].title }).waitFor();
    assert.equal(await target.evaluate(element => element === document.activeElement), true);
    await target.getByText("Rank 1").waitFor();
    await target.getByText("BM25 score", { exact: false }).waitFor();
    await target.getByText(fixture.passages[0].text).waitFor();
    assert.equal(await page.locator(".playground-evidence li").count(), 2);
    for (const [index, passage] of fixture.passages.entries()) {
      const card = page.locator(".playground-evidence li").nth(index);
      await card.getByText(/VeriScope original technical notes · Version 1\.0\.0/).waitFor();
      assert.equal(await card.getByRole("link", { name: "View source" }).getAttribute("href"), passage.source_url);
    }

    // Screenshot the mock success separately from the error and safety fixture.
    await page.goto(`${origin}/playground`);
    respond = route => route.fulfill({ json: { ...fixture, retrieval_strategy: "hybrid" } });
    await question.selectOption(example);
    await confirmDeclarations();
    await generate.click();
    await page.getByRole("heading", { name: "Retrieved evidence" }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    const [formBox, answerBox] = await Promise.all([
      page.locator("form").boundingBox(), page.getByRole("region", { name: "Answer", exact: true }).boundingBox(),
    ]);
    assert.ok(name === "desktop" ? answerBox.x > formBox.x : answerBox.y > formBox.y);
    if (screenshotDir) {
      await page.locator(".playground-grid").evaluate(grid => {
        const note = document.createElement("p");
        note.textContent = "Mocked API response for UI verification";
        note.style.cssText = "color:#c7d2fe;font-size:.8rem;margin-bottom:.7rem";
        grid.before(note);
      });
      await page.screenshot({ path: join(screenshotDir, `playground-${name}.png`), fullPage: true });
    }

    respond = route => route.fulfill({ json: {
      ...fixture, retrieval_strategy: "hybrid", status: "insufficient_evidence",
      answer: "The supplied evidence is insufficient to answer the question.", passages: [], citations: [],
    }, status: 200 });
    await question.selectOption(abstentionExample);
    await generate.click();
    await page.getByRole("heading", { name: "Insufficient evidence" }).waitFor();
    await page.getByText("No passages were retrieved.").waitFor();
    assert.equal(requests.at(-1).question, abstentionExample);
    assert.equal(await alert.count(), 0);

    respond = route => route.fulfill({ json: { ...fixture, retrieval_strategy: "hybrid", metrics: undefined } });
    await question.selectOption(example);
    await generate.click();
    await page.getByText("Retrieved passages", { exact: true }).waitFor();
    assert.equal(await page.getByText("Generation latency").count(), 0);
    assert.equal(await page.getByText("Retrieval latency").count(), 0);
    assert.equal(await page.getByText("Prompt tokens").count(), 0);

    for (const [reply, message] of [
      [route => route.fulfill({ status: 429, contentType: "text/html", body: "Rate limited" }), /Query limit reached/],
      [route => route.fulfill({ status: 503, json: { status: "unavailable" } }), /Query serving is currently unavailable/],
      [route => route.fulfill({ status: 404, json: { status: "unavailable" } }), /Query serving is currently unavailable/],
      [route => route.fulfill({ status: 503, json: { status: "provider_unavailable" } }), /provider is temporarily unavailable/],
      [route => route.fulfill({ status: 403, json: { status: "region_unavailable" } }), /Live questions are available only when your IP address is associated with India\./],
      [route => route.fulfill({ status: 403, json: { status: "eligibility_required" } }), /Confirm your age/],
      [route => route.fulfill({ status: 400, json: { status: "question_unavailable" } }), /Choose an approved question/],
      [route => route.fulfill({ status: 504, json: { status: "timeout" } }), /request timed out/],
      [route => route.fulfill({ status: 200, json: { answer: "Malformed" } }), /invalid response/],
      [route => route.abort("failed"), /Could not reach VeriScope/],
    ]) {
      respond = reply;
      await generate.click();
      await alert.filter({ hasText: message }).waitFor();
      assert.equal(await question.inputValue(), example);
    }
    assert.deepEqual(unexpected, []);
    await context.close();
    log(`${name}: mocked submission, citations, metrics, abstention, loading, and errors passed`);
  }
} finally {
  await browser.close();
}
