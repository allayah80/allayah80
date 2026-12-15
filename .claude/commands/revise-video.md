---
description: Revise an edited video (captions, graphics, cuts, style) and re-render it
argument-hint: "<project name> <what to change>"
---
Use the `video-editor` agent to revise a Layah Edit Studio project: $ARGUMENTS

Change `layah-edit-studio/projects/<project>/edit_plan.json` (or the transcript for caption
words) to match my request, re-render with `python studio.py render <project>`, check the QC
report and contact sheets, and tell me what changed and what to review.
