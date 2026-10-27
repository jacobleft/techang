---
name: paper-reviewer
description: Review academic research manuscripts with a structured, technically rigorous, and constructive peer-review workflow.
---

# Paper Reviewer

## Overview

Use this skill to prepare a consistent, technically rigorous, and professional peer review of a research manuscript. Evaluate the paper in stages: summarize the work, assess its overall merit, then present specific technical and presentation comments.

## Review Structure

### 1. Summary

Give a concise overview of the manuscript:

- **Work Done**: State the core objective and problem addressed.
- **Proposed Methods/Designs/Ideas**: Describe the technical approach and claimed novelty.
- **Verification and Validation**: Explain how the claims are supported, such as through analysis, simulation, prototypes, or experiments.

### 2. Main Assessment

Give a high-level, professional assessment across seven core dimensions (Relevance, Completeness, Clarity, Correctness, Novelty, Contribution, and Limitations). Structure the assessment with a clear rhetorical cadence:

1. **Motivation & Relevance**: Acknowledge the significance, timeliness, and scope of the research problem relative to the venue.
2. **Decisive Technical Pivot**: Turn decisively to overarching technical flaws, unproven claims, structural limitations, or methodological gaps (e.g., descriptive catalogs vs. critical synthesis, narrow benchmarks vs. field-wide selection claims).
3. **Core Reservations**: Synthesize primary concerns regarding mathematical rigor, mechanical fidelity, unvalidated assumptions, or reproducibility.
4. **Recommendation & Transition**: Conclude with a clear recommendation (e.g., rejection, major revision) and a natural transition to the point-by-point comments.

Keep this section high-level; reserve specific line-level details for the point-by-point comments. Avoid meta-commentary, preaching, or citing journal submission guidelines/URLs in author-facing comments.

### 3. Point-by-Point Comments

List specific technical and presentation issues using a clean, numbered list (`1.`, `2.`, `3.`):

- **No bolded headings or category tags**: Do **NOT** use bold headers, imperative labels, or category prefixes (e.g., do not write `1. **Methodology:** ...` or `1. **Develop a comparative argument:** ...`).
- **Normal declarative opening sentence**: Every item must begin directly with a complete, normal declarative sentence that clearly states the specific technical flaw, limitation, ambiguity, or discrepancy.
- **Evidence-grounded body**: Follow the opening sentence immediately with concrete technical evidence citing specific sections, equations, figures, tables, lines, or parameters.
- **Actionable remedy**: Conclude with clear, constructive technical guidance, required qualifications, or corrections.
- **Rigorous checks**:
  - *Mathematics & mechanics*: Verify dimensional consistency, projector properties under regularization, conservation vs. geometric preservation, and constitutive assumptions.
  - *Verification vs. validation*: Distinguish algorithmic convergence/cross-solver agreement from experimental validation against physical hardware.
  - *Reproducibility*: Flag missing simulation parameters, boundary conditions, solver settings, or closed-source implementations.
  - *Figures & tables*: Check readability at print scale (8–12 pt), panel-specific captions, and separation of demonstrated results from speculative roadmaps.
  - *Bibliography*: Check for recency bias, incomplete fields (e.g., "N/A-N/A", missing pages), and mismatched citations.

### 4. Confidential Note to Editor (Optional)

Provide the editor with a clear recommendation and concise justification:

- **Recommendation**: Explicit decision (e.g., `**Recommendation:** Reject in its current form`, `**Recommendation:** Major Revision`).
- **Reasoning**: A direct, high-level summary of the critical technical and methodological factors determining the recommendation (`**Reasoning:** ...`).
## Resources

- [references/guide.md](references/guide.md): Detailed criteria for each assessment dimension.
- [references/template.md](references/template.md): A ready-to-use Markdown review template.
