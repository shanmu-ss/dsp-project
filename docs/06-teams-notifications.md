# Phase 4 & 5 — Teams Notifications & Branch Protection

## Teams Notification System

### Three notification channels

| Channel | Secret Key | Events |
|---|---|---|
| **CI/CD Pipeline** | `TEAMS_CICD_WEBHOOK_URL` | Docker build start/result, deployment start/result |
| **GitHub Events** | `TEAMS_GITHUB_WEBHOOK_URL` | PR opened, updated, reviewed, merged, closed |
| **App Alerts** | `TEAMS_WEBHOOK_URL` | Airflow data quality alerts (medium/high criticality) |

---

### PR lifecycle events handled

| GitHub Event | Teams Card Title |
|---|---|
| PR opened (regular) | 🔔 Pull Request Opened |
| PR opened (draft) | 📝 Draft PR Opened |
| New commits pushed to PR | 🔄 PR Updated — New Commits Pushed |
| Review requested | 👀 Code Review Requested |
| PR marked ready for review | 👀 PR Ready for Review |
| Review approved | ✅ PR Approved |
| Changes requested | 🔁 Changes Requested |
| Review comment submitted | 💬 Review Comment Submitted |
| PR merged | 🎉 Pull Request Merged |
| PR closed (not merged) | 🚪 Pull Request Closed (Not Merged) |

---

### Information included in every Teams card

Every card includes:
- Repository name
- Branch (source → target for PRs)
- Actor / PR author / reviewer
- Commit SHA (7-char short form)
- PR number and title
- Changed files count, additions/deletions (PR events)
- Merge commit SHA and merged-by user (merge events)
- Direct action buttons linking back to GitHub

---

### Airflow data quality alerts

The `send_alerts` task in `ingestion_dag` posts to `TEAMS_WEBHOOK_URL` when data quality is **medium** or **high** criticality:

```
⚠️ Data Quality Alert

File: data_13.csv
Criticality: HIGH
Rules checked: 8
Rules failed: 5
Success rate: 37.5%

GX Validation Report: /opt/airflow/gx/gx/uncommitted/data_docs/...
```

**Alert threshold:**

| Criticality | Trigger condition | Alert sent |
|---|---|---|
| `none` | 0 expectations fail | ❌ No |
| `low` | failure rate < 10% | ❌ No |
| `medium` | failure rate 10–50% | ✅ Yes |
| `high` | failure rate > 50% | ✅ Yes |

---

## Branch Protection & Merge Rules

### Why branch protection is required

Without branch protection:
- Developers can merge broken code directly into `develop` or `main`
- The "Merge pull request" button is always active, even during failing checks
- There is no gate preventing bad images from being pushed to Docker Hub

---

### Full branch protection setup

Navigate to: `Repo → Settings → Branches → Add classic branch protection rule`

**For `develop` branch:**

```
Branch name pattern: develop

☑ Require a pull request before merging
  ☑ Require approvals: 1 (recommended)
  ☑ Dismiss stale pull request approvals when new commits are pushed

☑ Require status checks to pass before merging
  ☑ Require branches to be up to date before merging

  Status checks to require:
  → CI / Build Docker Images
  → CI / Notify — Build Result
  → CI / Notify — Build Starting / Post Teams Card
  → PR Lifecycle — Teams Notifications / Notify Teams — PR Event

☑ Do not allow bypassing the above settings
```

Repeat identically for the `main` branch.

---

### Merge button states

| State | Button |
|---|---|
| Checks still running | ⬜ Greyed out — disabled |
| Any check failed | 🔴 Blocked — cannot merge |
| All checks passed, branch up to date | 🟢 "Merge pull request" active |

> **Tip:** After enabling branch protection, status check names must be **exactly** as they appear in the GitHub Actions tab. Copy them from a completed run.

---

*← Back to [README](../README.md)*
