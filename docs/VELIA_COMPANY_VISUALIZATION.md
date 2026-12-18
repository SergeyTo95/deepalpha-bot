# Company visualization studio

From Company, choose **Визуализировать** or open an existing project and choose
**Визуализировать проект**. Five tabs share the currently selected project.

| View | Renderer | Data / behavior |
| --- | --- | --- |
| Отчёт | AntV Infographic, MIT | Last seven calendar days in the company timezone, plus current backlog; SVG |
| Карта | AntV G6, MIT | Explicit project-to-record relationships, not inferred task dependencies; click to open record |
| Процесс | React Flow, MIT | Local editable draft, import/export the VELIA JSON format |
| Доска | Excalidraw, MIT | Local editable board, blank or seeded with project; SVG, PNG and editable Excalidraw export |
| Графики | Apache ECharts, Apache-2.0 | Task completions and, for owner/manager only, recorded expected/received payments separately per currency |

The data comes from the authorized Company snapshot already on screen; the panel
makes no model calls, sends no mutations and provides no synchronization for the
editors. Drafts are not persisted by VELIA; download before leaving. The graph
and editors start with at most 48 records, while totals still cover the entire
visible project scope. Use the text/table alternative when a renderer is
unavailable. The renderer bundles, styles, fonts and notices are built from two
lockfiles and served through the existing gateway under `/web/vis/`, never from
a CDN. Existing ECharts is reused. Routine Company and chat visits do not load
these assets.

Verify before publishing: a 390-pixel mobile browser and desktop, one owner
and one observer, download/reopen a flow draft, download each board format,
and confirm no network writes, foreign asset requests, or CSP violations. Be
explicit that opening local downloads never shares them with the team.
