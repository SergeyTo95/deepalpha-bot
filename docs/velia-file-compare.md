# First VELIA coordinated workflow: compare PDFs

In signed-in normal web chat attach two or three text PDFs and choose
**Сравнить PDF**, or ask for a comparison directly with the files attached.
This first version accepts up to 8 MB and 12 physical pages per PDF,
and up to 22,000 extracted characters across all files. It refuses unreadable
or over-limit sets before making a model request. Unreadable individual pages
are disclosed; no OCR starts. Other comparison features are unchanged.

The local reader extracts text using the already shipped PDF.js worker, with
page identifiers; the coordinator requests one answer from the selected
model through the current authenticated no-web planning path; a deterministic
validator checks exact excerpts and physical page numbers in at least two
documents per substantive contrast. A reference value must contain at least
12 characters. If any reference is invalid the comparison is withheld rather
than retried or quietly presented with fewer citations. Valid references prove
where quotations came from, not that every interpretation is correct.

Only the question and bounded page text with synthetic document IDs are
sent to the selected model; no web search, original PDF upload, filenames,
unrelated chat history, output to external services, new service, new fee,
or separate agents with paid model calls. Comparison results and cited
excerpts live in the existing device-local protected chat history; the
originals remain in memory only. A successful report has a one-click plain
text download with its citations. For comparisons made with this update,
the local history stores a SHA-256 fingerprint for each cited PDF. After a
reload, choose the original again for that document; the browser verifies
the bytes locally, accepts an identical file even if renamed, and then
reopens the stored physical page. The fingerprint, the original and the
local report download do not go to a service; restoring links never calls
the model. Older reports without a fingerprint retain their page numbers
but cannot use this reattachment flow.

Do not use test mocks to claim live supplier quality or price per review:
billing follows the existing selected model's rules.
