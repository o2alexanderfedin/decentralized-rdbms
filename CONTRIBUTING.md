# Contributing to SliceSQL

Use `develop` for integration and `main` for releases. Open a pull request for every change to either branch.

| Source | Target |
| --- | --- |
| `feature/*`, `bugfix/*`, `fix/*`, `docs/*`, `chore/*`, `test/*`, `perf/*`, `refactor/*`, `experiment/*`, `product/*` | `develop` |
| `release/*` from `develop` or `hotfix/*` from `main` | `main`, then bring the changes back to `develop` |
| `main` | `develop` for a release backmerge |

Only branches in this repository can deliver a release, a hotfix or a backmerge. Forks may propose topic branches into `develop`.

## Initialize a clone

```sh
git fetch origin
sh scripts/init-gitflow.sh
git switch -c feature/my-change origin/develop
```

The script configures Git Flow branch names and prefixes for the clone, including linked worktrees. The local hooks reject direct commits, merge commits and pushes to either shared branch. The script stops if it finds conflicting hooks. You can use plain Git or a Git Flow client.

Before submission, run `sh reference-model/check.sh` for model changes. For a release, validate the release branch, merge the PR into `main`, tag the release and bring its history back to `develop`.

## Repository enforcement

[Validate GitFlow](.github/workflows/gitflow.yml) checks the PR route using GitHub event metadata without checking out code. Local hooks can be bypassed. Blocking direct pushes and merges with a failed route check requires an active GitHub branch ruleset.

The [ruleset definition](.github/gitflow-ruleset.json) covers both shared branches. It requires a PR and the GitHub Actions route check, blocks force pushes and deletion, and permits a single maintainer to merge their own PR. Before initial setup, confirm the workflow runs successfully on a PR. An administrator can install the ruleset once if it is absent and inspect the effective rules with the following commands.

```sh
gh api repos/o2alexanderfedin/slicesql/rulesets
gh api --method POST repos/o2alexanderfedin/slicesql/rulesets --input .github/gitflow-ruleset.json
gh api repos/o2alexanderfedin/slicesql/rules/branches/main
gh api repos/o2alexanderfedin/slicesql/rules/branches/develop
```
