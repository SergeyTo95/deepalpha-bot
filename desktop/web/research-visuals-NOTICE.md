# VELIA Research Visuals

The evidence-first, restrained visualization workflow is inspired by
[Google Gemini DemoLab / research-visuals](https://github.com/google-gemini/demolab/blob/main/skills/research-visuals/SKILL.md)
(Apache-2.0). VELIA's renderer is independent code; no DemoLab scripts, model
weights, or image generation SDK are shipped or executed.

This pilot renders local SVG figures from already available evidence records
or explicit citations in existing answers. Linked answer numbers are not
independently verified; publication-year counts are counts of the included
sources only. Source lists and report limitations remain accessible. Text-only
requests and missing evidence are respected; stale retracted reports do not
produce figures. No visual-specific AI call, service, or dependency is added.
PNG and SVG export are local, and PDF is via the browser print dialog.
Nano Banana and generated scientific cutaways are not enabled by this pilot.
