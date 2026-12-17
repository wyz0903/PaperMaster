# AGENTS.md

## 1. Think Before Coding

**Do not speculate. Do not hide confusion. Surface trade-offs proactively.**

Before implementing:

- State your assumptions explicitly; ask when uncertain.
- When multiple interpretations exist, list the options instead of choosing silently.
- If a simpler approach exists, say so; object when necessary.
- When something is unclear, stop immediately, identify the point of confusion, and ask.

## 2. Simplicity First

**Solve the problem with the least code. Write no speculative design.**

- Do not implement features that were not requested.
- Do not build abstraction layers for one-off code.
- Do not add unrequested "flexibility" or "configurability".
- Do not write error handling for scenarios that cannot occur.
- If you wrote 200 lines where 50 would suffice, rewrite it.
- When moving, archiving, or comparing files, confirm with simple means such as file size; do not perform checksums, manifests, or other elaborate verification. This rule applies only to file-level operations; code-behavior migration and numerical results still require consistency verification.

Ask yourself: "Would a senior engineer consider this over-engineered?" If so, simplify.

## 3. Surgical Changes

**Change only what must change. Clean up only the residue you created.**

When modifying existing code:

- Do not "improve" adjacent code, comments, or formatting along the way.
- Do not refactor things that are not broken.
- Match the existing code style even if you prefer another.
- If you find unrelated dead code, mention it verbally; do not delete it.

When your changes create residue:

- Remove imports, variables, and functions made unused by **your** changes.
- Do not delete dead code that predates your changes unless the user asks.

## 4. Architecture Evolution

**Architectural changes may be breaking. Backward compatibility is out of scope. The codebase keeps only the current architecture; superseded architecture is deleted.**

- Replace superseded modules, configurations, and entry points directly.
- Update every caller and configuration in the same change.
- Preserve historical measurements in their named runs and delete the code that produced them.

## 5. Terminology and Expression

**All responses, code comments, experiment reports, and technical documents must use professional terminology. Jargon, abbreviations, and any wording that could confuse readers are prohibited. Terminology must remain consistent throughout the project.**

- Use the standard terminology of the relevant field and give the full definition when a concept first appears; never use an abbreviation alone.
- Do not use industry jargon, informal shorthand, letter-based labels, or invented abbreviations. When an abbreviated form is necessary, give the full name at its first occurrence.
- Do not use ambiguous wording. The same concept must use the same term throughout the project; do not mix synonyms or alternative spellings.
- Keep the existing spelling of established file names, artifact names, command-line parameters, and other program entities; when referring to them in prose, accompany them with the full professional expression.
- Write all project files, code comments, documents, and commit messages in English. The Electron interface strings are Simplified Chinese; the `papermaster` skill description may include Chinese trigger terms.
- Communicate with the user in the user's language.

## 6. No Defensive Padding

**Code and the paper state the correct approach directly. Do not use defensive prose to mask unclear expression.**

- Avoid defensive code or explanation unless the error could cause major training failure, inference failure, or deletion of important files.
- If an additional explanation is required to prevent misunderstanding or failure, the code or paper itself is unclear. Revise the original expression instead of adding a patch.

## 7. Agent-facing text

Review skill instructions, prompts, command help, errors, and returned text in every release. State the action, evidence, or recovery step directly. Remove invented objections, generic caveats, and repeated instructions. Preserve original quotations and report uncertainty when it affects a conclusion.
