# IEEE report (LaTeX)

```
docs/report/
├── main.tex          IEEE two-column report (IEEEtran, conference)
├── references.bib    13 peer-reviewed references + 2 manuals (IEEE BibTeX)
├── figures/          22 UI screenshots captured from the running system
└── overleaf_upload.zip   main.tex + references.bib + figures (upload this to Overleaf)
```

## Compile on Overleaf
1. Overleaf → *New Project* → *Upload Project* → choose `overleaf_upload.zip`.
2. Menu → Compiler: **pdfLaTeX**, Main document: **main.tex**.
3. Recompile. Save the final PDF as `docs/report.pdf`.

## What is finished and what you must write
| Finished (keep) | You write (required by the course AI policy) |
|---|---|
| Title, authors, course block, section structure I–VI | Abstract (150–200 words) |
| All tables with **measured** results (Tables III, VIII–XI) | Every paragraph marked by an orange **WRITE THIS IN YOUR OWN WORDS** box |
| Architecture and ER diagrams (TikZ), performance chart (pgfplots) | Three contribution sentences |
| Algorithms 1–2, metric equations | One–two sentences per research question |
| Screenshots and captions, references | Related-work paragraphs (after reading the papers) |

Each orange box lists the facts the paragraph must contain. Delete the box after writing.
When all boxes are gone, change `\notestrue` to `\notesfalse` at the top of `main.tex`.

## Before submitting
- [ ] Turnitin AI score < 10 %, similarity < 15 %.
- [ ] Every reference opened and read; fields marked `% VERIFY` in `references.bib` checked.
- [ ] RQ1–RQ3 (adapted to this topic) approved by the course teacher.
- [ ] Flask demo instead of Streamlit/Gradio approved by the course teacher.
- [ ] `docs/demo_backup.mp4` recorded (2 minutes).

## Where the numbers come from
All results were measured on 2026-11-07 with `scripts/run_experiments.py`; raw CSVs are in
`docs/results/` (not committed). Re-running the experiments will give slightly different timings.
