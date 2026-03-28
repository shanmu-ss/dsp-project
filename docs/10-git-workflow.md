# Git Workflow & Cheatsheet

## Recommended Branching Strategy

```
main          ← production-ready, protected
  └── develop ← integration branch, protected
        └── feature/my-feature   ← your work branch
        └── fix/bug-name
        └── chore/update-deps
```

**Rules:**
- Never commit directly to `main` or `develop`
- All work goes through Pull Requests
- PRs require all CI checks to pass before merge is allowed (see [Branch Protection](./06-teams-notifications.md))

---

## Daily Workflow

```bash
# Start new work
git checkout develop
git pull origin develop
git checkout -b feature/my-feature

# Work, then commit
git add api/app/routes/predict.py          # Stage specific files (never git add -A blindly)
git commit -m "feat: add confidence score to predictions"

# Push and open PR
git push --set-upstream origin feature/my-feature
# → Open PR on GitHub: feature/my-feature → develop
# → CI pipeline runs automatically
# → All 4 checks must pass before merge is allowed
```

---

## Commit Message Convention

Use [Conventional Commits](https://www.conventionalcommits.org/) format:

| Prefix | When to use |
|---|---|
| `feat:` | New feature |
| `fix:` | Bug fix |
| `chore:` | Maintenance, dependency updates |
| `docs:` | Documentation changes |
| `refactor:` | Code restructuring without behaviour change |
| `test:` | Adding or updating tests |
| `ci:` | Changes to GitHub Actions workflows |

**Examples:**
```
feat: add confidence score to batch prediction response
fix: resolve batch predict event loop blocking with sync handler
chore: update airflow to 3.x connection env var format
docs: add Phase 2 deployment guide
ci: add branch protection required status check names
```

---

## Common Git Commands

```bash
# Check status of working tree
git status

# View changes before staging
git diff

# View staged changes
git diff --cached

# View recent commits (one line each)
git log --oneline -10

# Switch to an existing branch
git checkout develop

# Pull latest from remote
git pull origin develop

# View all branches (local + remote)
git branch -a

# Delete a local branch after merge
git branch -d feature/my-feature

# Undo the last commit (keep changes staged)
git reset --soft HEAD~1

# Discard changes to a specific file (not committed)
git checkout -- api/app/routes/predict.py

# Stash work in progress
git stash
git stash pop
```

---

## After a Merge — Sync Your Local Environment

```bash
# After merging into develop, pull the latest
git checkout develop
git pull origin develop

# Pull and restart Hub images if CD ran
docker compose -f docker-compose-hub.yml pull
docker compose -f docker-compose-hub.yml up -d

# Or rebuild dev images
docker compose -f docker-compose-dev.yml up --build -d
```

---

## Checking CI Status

After pushing a branch and opening a PR:

1. Go to the PR page on GitHub
2. Scroll to the **Checks** section
3. Wait for all 4 checks to complete:
   - `CI / Notify — Build Starting`
   - `CI / Build Docker Images`
   - `CI / Notify — Build Result`
   - `PR Lifecycle — Teams Notifications`
4. If any check fails, click on it to see the build logs

---

*← Back to [README](../README.md)*
