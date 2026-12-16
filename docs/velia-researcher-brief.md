# Researcher: on-demand public briefs

In signed-in ordinary VELIA chat say or type «Исследователь, как зелёные
крыши влияют на температуру в городе?» or “Researcher: …”. This does not
change ordinary chat search, DeepAlpha, or external action routing.
The feature accepts only an explicit short public topic and no files.
Do not put private account details, document text, personal contact
information, URLs or credentials into a public search query.

One bounded general search uses the current provider. If it returns
usable passages, at most one bounded Flash generation prepares a brief.
The gateway checks search passage IDs and literal short quotes before
showing the associated findings, rejects out-of-window metadata,
deduplicates similar publications, and distinguishes one source,
multiple sources and disagreement. Quote verification is not proof that
the model's interpretation is correct. Links open the original sources.
If evidence is missing or search fails, the UI does not invent a finding.
It does not call the separate DeepAlpha news discovery fallback.

Public research shares the existing DeepAlpha admission limits and
cannot be scheduled. No attachments, chat history, account ID or
credentials enter the public query. The ordinary owner/account check
applies before any search. No new provider, service, automatic tasks or
pricing changes. A provider search still uses the configured search quota.
