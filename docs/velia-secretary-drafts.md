# Secretary: tasks from one utterance

In the signed-in, ordinary VELIA chat type a short note beginning with
«Секретарь, …» or «Разложи по задачам …». The same commands work in the
existing voice conversation. Example: «Секретарь, Саша проверит Google, а
мне завтра доделать отчёт». See the draft in chat, select individual items,
then use **Сохранить выбранные задачи**. The result is one private checklist
in **Заметки**, not an assignment to a colleague or a calendar event.

One ordinary request to the selected model is used for extraction, via the
existing authenticated no-web path. It gets only the current utterance and
the extraction guide, not chat history or connectors. The browser verifies
that each cited phrase is literal and that the reported assignee/deadline
are explicitly written in the associated excerpt. A grounded quotation is
not proof of the model's interpretation; the user can inspect it before
confirming. Relative days like «завтра» are kept alongside their date
based on the local day when the request was sent; other deadlines stay as
written, are not scheduled, and can be edited in the saved list.

There are no automatic saves, notifications, messages, assignments, or
new services. Saving uses the existing encrypted notebook. One fixed list
ID per draft prevents duplicates if a response was lost. On an uncertain
save, a read verifies whether the list exists before offering a retry; an
existing edited list is never overwritten. Drafts remain in the existing
local protected chat, distinct from any confirmed checklist. The original
project-specific Secretary and individual reminder commands are unchanged.
