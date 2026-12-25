---
description: Test, version, tag and push an LTBridge release. GitHub then builds it and waits for the owner's approval
argument-hint: "[major|minor|patch, optional]"
allowed-tools: Read, Edit, Bash(git:*), Bash(python:*), Bash(PYTHONHASHSEED=0 graphify update:*), Bash(wsl:*), Bash(npx:*), Bash(gh:*)
---

You make a release of LTBridge from `master`. Run the steps in order, from the repository root, in Git Bash
on Windows. Stop at the first fault and report it. Do not repair a fault inside this command.
Never use `git push --force`, `git stash`, `git add -A` or `--no-verify`. No attribution lines in the commit or the tag.
Never approve the GitHub job yourself. The owner does that in the browser.

## 1. Guard

- `git rev-parse --abbrev-ref HEAD` says `master`.
- `git status --porcelain` says nothing.
- `git fetch origin master`, then `git rev-list --left-right --count origin/master...master` says `0 0`.
- `gh api "repos/{owner}/{repo}/environments/release" --jq '[.protection_rules[].type] | index("required_reviewers") != null'`
  says `true`. If not, a tag would publish with no approval.

## 2. Tests

- `python scripts/run_suite.py` ends with `SUITE PASSED`. It runs in WSL and can take longer than 10 minutes:
  run it in the background and wait for the end. A skipped test is a fault, because the comparison with the
  Rust program skips when that program is missing.
- `MSYS_NO_PATHCONV=1 wsl -d Ubuntu-20.04 -- bash -lc 'uv run ruff check . && uv run mypy backend'`
- `npx --yes pnpm@12.28.0 --dir frontend/web install --frozen-lockfile --ignore-scripts`, then `npx --yes pnpm@12.28.0 --dir frontend/web lint`,
  then `npx --yes pnpm@12.28.0 --dir frontend/web test`.
- `npx --yes pnpm@12.28.0 --dir frontend/web exec playwright install chromium`, then `npx --yes pnpm@12.28.0 --dir frontend/web e2e`.
  `pnpm e2e` does not run `e2e/real`, because it needs a real server (`pnpm e2e:real`, never in CI).
  The skips that it shows are normal: some tests are for the phone size or the desktop size only.
  A skip in `long.spec.ts` ("The second click came ... ms late.") means that the machine was too busy,
  so run it again.

## 3. The page

`npx --yes pnpm@12.28.0 --dir frontend/web run build:release --check` says that the committed files are equal. Docker Desktop must run.

## 4. The version

- `python scripts/release_version.py next` proposes a version. With an argument add `--level $ARGUMENTS`.
- Show the owner the version, the reason, and `git log --oneline <last v tag>..master`.
- **Ask for a yes, another level, or a stop. Wait for the answer.**

## 5. The graph

Run this step only after the yes of step 4, so that a stop leaves no new commit on `master`.
The graph in `graphify-out/` helps a reader to find code. It never stops a release: report a fault of
this step and go on with step 6.

- `PYTHONHASHSEED=0 graphify update . --force` in Git Bash. It takes about 30 seconds, uses no model and
  reads all code files again. If graphify is not installed, report it and go on with step 6.
- `python scripts/check_graph.py`
- Commit only when the check passed and `git status --porcelain` shows only files of `graphify-out/`.
  Commit exactly those files, with explicit paths:
  `git add <paths>`, then `git commit -m "chore(graphify): the graph of <short commit>" -- <paths>`.
  `<short commit>` is what `git rev-parse --short HEAD` says before this commit.
- After a fault, run `git restore graphify-out`, so that the files of the graph do not stay changed.

## 6. The release commit and the tag

- `python scripts/release_version.py set X.Y.Z`
- `MSYS_NO_PATHCONV=1 wsl -d Ubuntu-20.04 -- bash -lc 'uv lock'`
- `python scripts/changelog.py add X.Y.Z`. Read the new section. Make unclear lines clear. Remove names of
  hosts, people and private projects: the repository is public. Keep the line `## X.Y.Z - YYYY-MM-DD` as it is,
  and keep at least one line of text below it. Show the section to the owner.
- `python scripts/release_version.py check --tag vX.Y.Z`
- `python scripts/changelog.py show --tag vX.Y.Z` prints the section and ends with exit code 0. The `verify` job
  runs this check only for a tag. If it fails there, the version number is used up.
- `MSYS_NO_PATHCONV=1 wsl -d Ubuntu-20.04 -- bash -lc 'uv run pytest -q tests/unit/test_banner.py tests/unit/test_release_version.py tests/unit/test_changelog.py'`
- `git status --porcelain` shows only `backend/pyproject.toml`, `frontend/pyproject.toml`, `uv.lock`, `CHANGELOG.md`.
  If it says nothing (a second start with the same version and no new change log line), make no commit and put
  the tag on `HEAD`. If it shows a part of the four files, add and commit only those.
- `git add backend/pyproject.toml frontend/pyproject.toml uv.lock CHANGELOG.md`
- `git commit -m "chore(release): vX.Y.Z"`
- `git tag -a vX.Y.Z -m "vX.Y.Z - see CHANGELOG.md"`

## 7. The push

**Ask the owner one time for both pushes, and show both commands. Wait for the answer.**

1. `git push origin master`
2. Wait for the CI run of this commit: `gh run list --workflow ci.yml --commit $(git rev-parse HEAD) --json databaseId,status`,
   then `gh run watch <id> --exit-status`.
3. Only if it is green: `git push origin refs/tags/vX.Y.Z`. Never `--tags`. Never push a tag on a red commit:
   a `v*` tag cannot be deleted on GitHub.

If CI is red: `git tag -d vX.Y.Z` (the tag is only on this computer), report, stop. After the repair, start
`/release` again and choose the same version. The scripts replace the version and the change log section.

## 8. The approval

- Give the owner the link of the run: `gh run list --workflow release.yml --limit 1 --json url,status`.
- The jobs `verify`, `build` and `page-browser` run. Then `publish` waits. **Only the owner approves it, in GitHub.**
- After it: `gh release view vX.Y.Z --json isDraft,assets` shows `isDraft: false` and three files.

## 9. Report

Version, commit, tag, the links of the run and of the release. Say that no worker changed: each worker uses
the tag that it names.

## If the release run fails

- A fault of the network or of GitHub: `gh run rerun <id> --failed`.
- `publish` says that a draft exists: show the draft to the owner. With the owner's yes, delete only the draft
  (`gh release delete vX.Y.Z --yes`, never with `--cleanup-tag`), and run the job again.
- The code is wrong: repair it on `master` and make the next patch version. The old tag stays with no release.
