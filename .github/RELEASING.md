# Releasing

A release is one PR, opened by a workflow. Once it's merged into `develop`, you run the
[Release workflow](workflows/release.yml), which publishes it on GitHub. Neither
workflow runs on its own, so ordinary merges never release anything.

| Step | Who |
| --- | --- |
| Add a line under `#### Unreleased` in the Release Notes of `README.md` in each PR | The PR's author (the Release Notes Check enforces it, except for Dependabot) |
| Choose the version and start the release | You: run the Prepare release workflow |
| Check the notes and add the Dependabot updates in the release PR | You, or whoever you ask, then you merge it |
| Build the app and run AppInspect | The build workflow (`on_main.yml`), as on every push to `develop` |
| Start the Release workflow | You: run it on `develop` after merging the release PR |
| Tag `vX.Y.Z`, publish the GitHub release with its notes and the app `.tgz` | Release workflow, once that build passes |
| Upload the new version to Splunkbase | You: no workflow uploads to Splunkbase |


## In every PR

Add a line about the change to the Release Notes section of `README.md`, under a
`#### Unreleased` heading above the newest version. Add that heading if it isn't there
yet (the release turns it into the version's heading, so it's gone after each release).
These lines become the release notes, on GitHub and on Splunkbase, which shows the README.

```
## Release Notes

#### Unreleased
* Fixed: ...

#### Version 1.3.0 (July 2026)
```

The Release Notes Check runs on PRs that change `bin/`, `default/`, `lib/`, `metadata/`
or `static/`, and fails if `README.md` isn't changed too.


## Releasing a version

1. Pick the version, following [Semantic Versioning](https://semver.org/):
    * patch (`1.3.1`): fixes only,
    * minor (`1.4.0`): new features that existing searches keep working with,
    * major (`2.0.0`): changes that need users to change their searches or setup.

2. In the Actions tab, open Prepare release, click Run workflow on `develop`, and enter
   the version without the `v` (e.g. `1.3.1`). It opens the PR "Release v1.3.1", which
   sets `version = 1.3.1` in `default/app.conf` (under `[launcher]` and `[id]`) and turns
   `#### Unreleased` into `#### Version 1.3.1 (Mon YYYY)`. Its description lists the
   Dependabot PRs merged since the last release.

3. In that PR, check the notes, and add a line for each Dependabot update worth
   mentioning (Dependabot PRs skip the Release Notes Check).

4. Merge it. The build workflow builds the app and runs AppInspect on the merge commit.

5. In the Actions tab, open Release and click Run workflow on `develop`. It waits for
   that build, stops if the build failed, and otherwise:
    * creates the tag `v1.3.1` on that commit,
    * publishes the GitHub release `v1.3.1`, marked Latest, with that version's notes from
      `README.md`, the list of commits since the previous release, and the app build
      (`green_alerts_app_1_3_1_1.tgz`) attached.

6. Upload that `.tgz` from the
   [Releases page](https://github.com/VatsalJagani/Splunk-Green-Alerts-App/releases) to
   [Splunkbase](https://splunkbase.splunk.com/app/7016) as the new version.

The version lives in `default/app.conf`. You can also prepare a release by hand on a
branch with `python3 .github/scripts/release.py prepare 1.3.1` and open the PR yourself.


## Things to know

* The Prepare release workflow needs the repository setting "Allow GitHub Actions to
  create and approve pull requests" (Settings, Actions, General, Workflow permissions).
* GitHub doesn't run the PR checks on a PR opened by a workflow, so the Prepare release
  workflow starts the PR build (`on_pr.yml`) on the release branch itself. Its result
  shows on the PR.
* If something merges into `develop` while the release PR is open, run Prepare release
  again with the same version. It rebuilds the release PR from the new `develop`, so
  add any changes you made in the PR again.
* The Release workflow releases the version in `default/app.conf` on `develop`'s newest
  commit. When that version is already released, it says so and does nothing.


## If a release fails

If the build on the merge commit fails, the Release workflow stops and nothing is
released. Fix it in a PR (put its note under the new version's heading, since that
version isn't out yet), merge it, and run Release again. It releases the version from
that newer commit.

Nothing is pushed until the build is checked and the notes are written, so a failure
there leaves nothing to clean up. Each step runs only if it isn't done yet, so if it
fails later (e.g. after pushing the tag), run Release again (or click Re-run jobs on the
failed run) to finish the remaining steps on the tagged commit.

The workflow also stops with an error if `default/app.conf` names a version older than
the newest release, instead of publishing it as Latest.
