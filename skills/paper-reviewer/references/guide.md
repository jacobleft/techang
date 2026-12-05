# Review Criteria Guide: Two-Level Evaluation

## 1. Relevance

*Goal: Determine if the problem is worth solving.*

- **Level 1 (Evaluation)**: Is the problem significant and timely? Is the scope appropriate for the target journal or conference?
- **Level 2 (Sources)**:
  - **Abstract**: Is it engaging? Does it immediately state why the topic matters?
  - **Introduction**: Does it clearly motivate the research and state its broader impact on the field?

## 2. Completeness

*Goal: Ensure the research is a finished, cohesive study.*

- **Level 1 (Evaluation)**: Are all claims supported by data? Are essential parts of the research missing?
- **Level 2 (Sources)**:
  - **Proposed Method**: Is it fully described?
  - **Verification**: Are simulations or experiments sufficiently thorough?
  - **Appendix/Reproducibility**: Are the parameters needed to replicate the work present?

## 3. Clarity

*Goal: Assess how well information is communicated.*

- **Level 1 (Evaluation)**: Is the exposition professional and easy to follow? Is the language professional and free of grammatical errors?
- **Level 2 (Sources)**:
  - **Abstract**: Is it concise (for example, under 250 words when appropriate), representative, and precise?
  - **Introduction**: Does it clarify the lineage of the research and where this work fits?
  - **Figures and Tables**: Are they legible, well-captioned, and labeled with units?
  - **Citations**: Are citations correctly numbered and referenced? Are there duplicate entries or missing fields such as journal names or years? Are groups of citations explained rather than stacked without context?

## 4. Correctness

*Goal: Verify technical and scientific integrity.*

- **Level 1 (Evaluation)**: Are there flaws in the mathematics, physics, or experimental design? Are findings statistically significant where claimed?
- **Level 2 (Sources)**:
  - **Equations**: Check dimensional consistency and logical flow.
  - **Simulation**: Are parameters, such as friction and contact models, realistic and documented?
  - **Hardware/Experiments**: Are results from the physical prototype consistent with the theory?

## 5. Novelty

*Goal: Identify the unique new contribution.*

- **Level 1 (Evaluation)**: Is this a genuine advancement or a minor repetition of prior work?
- **Level 2 (Sources)**:
  - **Introduction**: Does it explicitly identify a research gap?
  - **Citations**: Does it distinguish this work from its cited precursors? Are citations relevant and explained?

## 6. Contribution

*Goal: Measure the impact of the research.*

- **Level 1 (Evaluation)**: What new capability or knowledge does the work add to the field?
- **Level 2 (Sources)**:
  - **Results**: Are key outcomes quantifiable and significant?
  - **Conclusions**: Do they match the initial claims in the Abstract?

## 7. Limitations

*Goal: Assess scientific honesty and failure modes.*

- **Level 1 (Evaluation)**: Do the authors acknowledge where the work fails and the boundaries of the design?
- **Level 2 (Sources)**:
  - **Discussion**: Does it critically discuss constraints of the hardware, experiments, or simulation?
  - **Future Work**: Are proposed next steps grounded in the limitations identified?

---

## Reviewer Writing Style & Phrasing Conventions

### Tone and Voice

- **Short Sentences & Oral Cadence**: Write like an engineer speaking plainly to a colleague across a desk. Use short, punchy sentences and active verbs. Cut verbosity, bloated passive clauses, and academic fluff.
- **Direct and Diagnostic**: State what is technically wrong, unverified, or ambiguous immediately. Avoid passive hedging, bureaucratic filler, or empty praise.
- **Evidence-Grounded**: Ground every critique in specific mathematical equations, lines, figures, tables, physical assumptions, or missing parameters.
- **Concise Main Assessment**: Keep the Main Assessment brief. Summarize the high-level conceptual concerns in one or two short sentences; never dump detailed technical points early, as they belong in the numbered comments below.
- **Constructive but Uncompromising**: Clearly distinguish fatal flaws from minor presentation defects. State what evidence or qualification is required to substantiate the claims.
- **No Meta-Commentary**: Never include reviewer instructions, prompts, or raw URLs to journal guidelines in author-facing comments.
### Comment Formatting Guidelines

- **No Bold Headings or Tags**: Do **NOT** use bold headers, topic labels, or category prefixes (e.g., avoid `1. **Methodology:** ...` or `1. **Develop a comparative framework:** ...`).
- **Problem-First Negative Assessment**: Every numbered comment must open with a direct, negative statement identifying the specific technical defect, flaw, or limitation (e.g., *"1. The simulation environment is a 'black box' in the current manuscript."*, *"2. The mathematical formulation of the null-space projector accompanying Equation (24) is incorrect when damping is applied."*). Never open with "The authors should...", "Clarify X", or "The manuscript needs to...".
- **Follow-up Evidence**: Immediately provide the technical reasoning, counter-examples, governing mechanics, or missing variables.
- **Actionable Remedy at the End**: State what needs to be done (additional experiments, formal proofs, toned-down claims, or qualifications) strictly at the end of the comment.

### Critical Technical Checks

- **Verification vs. Validation**: Cross-solver agreement, mesh refinement, and circular-arc checks establish *numerical verification* of the code; they do **not** establish *physical validation* against hardware.
- **Mathematical & Projection Rigor**: Check operations such as pseudoinverses, damping/regularization (which breaks exact null-space projection), Lie-group updates (which preserve configuration manifolds but do not guarantee energy/momentum conservation), and positive-definiteness claims on non-square matrices.
- **Nondimensional & Parametric Scaling**: Ensure nondimensional thresholds include all competing physical effects (e.g., actuation-to-bending stiffness ratio $\tau r L / EI$, aspect ratios, combined load vectors) rather than isolated load sweeps.
- **Visual Standards**: Check that font sizes in figures remain legible at final print dimensions (8–12 pt), captions describe every subpanel and symbol, and conceptual roadmaps are not depicted as established progressions.
