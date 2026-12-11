# Online demo (Render free static site)

The `demo-site` branch publishes the existing frontend as a **static website** with a
built-in **Demo Mode**. There is no Flask server and no Oracle database online, so it is
free, needs no credit card, and never sleeps. The full system (Flask + Oracle) is unchanged
and still runs locally with `python app.py`.

## How Demo Mode works

- `frontend/demo/demo-data.js`: fictional sample data. University tables come from
  `data/seed_small.sql`, the Student Performance rows from
  `data/dataset/sample_student_performance.csv`, plus one week of backup, alert, recovery and
  audit history. Built by `python scripts/build_demo_data.py` using the project's own table
  registry, dataset profiler, target-fit and offline AI assistant code.
- `frontend/demo/demo-mode.js`: loaded before `js/api.js` on every page. It answers the app's
  `/api/...` requests inside the browser. Dates are moved to the current week when the page opens.
- Demo login: `shahriarreyad` / `11111111`.

| Works with sample data | Shown as "Not available in Demo Mode" |
|---|---|
| Login and logout, dashboard and charts | Create, edit and delete records |
| Database Explorer (7 tables, search, sort, paging) | Create or verify backups, backup download, schedule changes |
| Backup list and details | Restore (the recovery preview is shown, clearly labelled as simulated) |
| Recovery timeline, nearest snapshot, recovery history | File upload, mapping, validation, import, revert |
| Recovery preview (simulated) | Anomaly scan, acknowledging or resolving alerts |
| Anomaly rules, alerts, 24-hour change stats | Settings and notification changes, test email |
| Audit log with filters | Oracle sample-schema check |
| Dataset files, file preview, target fit, import history, records and errors | |
| AI assistant (offline rule-based answers; Gemini is not connected) | |

## Deploy (one time)

1. Push the `demo-site` branch to GitHub.
2. Sign in at https://render.com with GitHub (no card needed).
3. **New → Static Site** → select `shahriarreyad/Recovery-Guardian`.
   - Branch: `demo-site`
   - Build command: `echo ok` (nothing to build)
   - Publish directory: `frontend`
4. **Create Static Site.** The site is live at `https://<name>.onrender.com`.

Pushing new commits to `demo-site` redeploys automatically.

## Updating the demo data

```powershell
python scripts/build_demo_data.py    # rewrites frontend/demo/demo-data.js
```
