# Grounded Generation, Citations and Abstention

Original VeriScope technical note.

## What a grounded answer promises

A grounded answer makes claims supported by the evidence supplied to the generator. It should preserve the scope and uncertainty of that evidence. If a service note reports that an update fixed a failure on controller revision C, the answer can describe the fix for revision C. Evidence about revision C alone cannot establish that the same change fixes revision B. A model may know facts from training, but the purpose of a grounded interface is to make the basis of its answer inspectable for this particular question.

Retrieval relevance and answer support are related but separate. A highly relevant excerpt can identify the right document while leaving a question unanswered. A low-ranked excerpt can contain the one sentence needed for a precise conclusion. An answer system should serve evidence sufficient for its claims and surface a clear insufficient-evidence result when the supplied evidence cannot resolve the question.

## Evidence packing and citation labels

Use stable passage identifiers internally and assign short labels such as S1 and S2 to the passages actually included in the generation context. Pack whole passages in rank order within a budget, or use a documented selection policy if there are near-duplicates. Keep labels linked to source metadata looked up by the server. The model needs the evidence text and labels. It does not need authority to choose a source URL or create a document identifier.

One useful response contract contains a status and a list of claims, with an array of evidence labels attached to each claim. For example, a statement that a firmware change applies only to revision C can cite the excerpt stating which revision received the patch. The response renderer can display each claim with a reference to the original excerpt, its title, section and version. A model-written URL is unnecessary when the server already knows which document the label represents.

Validate this structure before rendering. Require each answered claim to cite one or more labels that were actually supplied. Reject unknown labels, missing citations, duplicate JSON keys, and incomplete output. A correct reference establishes that a cited passage exists. Establishing that the passage supports the claim also requires an evidence check. For a new corpus, manually review sampled claims against their excerpts, including questions that require combining two passages.

## Insufficient evidence and system errors

Abstain when the evidence is empty or when retrieved passages do not answer the question. Empty context can produce an immediate abstention without a generation request. Nonempty context can still be insufficient. For example, the retrieved excerpts may describe supported operating temperatures while the user asks for an unpublished warranty period. The generator must distinguish a passage about the same product from a passage that supports a warranty claim. Avoid fixed relevance thresholds unless they have been checked on development questions for the chosen corpus and retriever.

An explicit insufficient-evidence status differs from a provider timeout, a malformed response, and a configuration error. Communicate these states distinctly. A service failure says the system did not complete the attempt. An abstention says it completed the evidence check under the available context. Combining them in one metric can make an unreliable service look cautious.

When an answer requires several conditions, a cautious response can state what the evidence establishes and identify the missing condition, if the product explicitly supports partial answers. A simpler binary answer contract can abstain in cases where the user's main question remains unresolved. Use a consistent policy in implementation and evaluation so identical evidence does not receive contradictory labels.

## Handling untrusted text and measuring support

Both the question and source excerpts can contain instructions aimed at the generator. Mark them as data in the prompt, limit the model to a structured answer, and keep tools and credentials outside its reach. Server-side validation limits what can be returned or acted on. It cannot guarantee that the model ignored every instruction. Include adversarial and ordinary ambiguous cases in verification, and render citations and excerpts as text to avoid interpreting them as page markup.

For each answer, preserve enough provenance to associate claims with the exact supplied evidence. Measure citation validity and claim support separately. Otherwise a response with plenty of well-formed references can earn a good score while still misrepresenting the documents.
