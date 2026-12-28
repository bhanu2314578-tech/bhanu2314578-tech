# Profile automation

This repository keeps the existing burgundy hero and footer, and refreshes the profile's statistics, project cards, activity timeline and contribution graphics with GitHub Actions.

## Architecture

| File | Purpose |
|---|---|
| `README.md` | Profile layout and links to the generated images |
| `assets/bhanu-hero.svg` | Existing animated SVG hero |
| `assets/bhanu-footer.svg` | Existing animated SVG footer |
| `config/featured-projects.json` | Editable list of featured repositories |
| `scripts/generate_profile_assets.py` | Standard-library Python generator for GitHub API data and SVGs |
| `generated/profile-dashboard.svg` | Public repository, star, follower and fork totals |
| `generated/language-stats.svg` | Language shares from GitHub-reported code byte counts |
| `generated/project-cards.svg` | Live descriptions, language/topic labels, stars, forks and update dates |
| `generated/recent-activity.svg` | Recent public events and separately labeled repository metadata updates |
| `generated/streak.svg` | GitHub contribution-calendar totals and streaks, or an explicit unavailable state |
| `generated/github-contribution-grid-snake*.svg` | Snake workflow output; static, clearly labeled fallback until first run |
| `.github/workflows/profile-dashboard.yml` | Daily and manually triggered data refresh |
| `.github/workflows/contribution-snake.yml` | Daily and manually triggered light/dark snake generation |

The generator uses only Python's standard library. The dashboard reads GitHub's public REST API. When one optional endpoint fails, only its affected section is marked unavailable; incomplete language totals are not presented as percentages. A failure to retrieve the core profile leaves the previous generated files untouched and fails the run.

## Data and calculation rules

- Public repository count and follower count come from `/users/{username}`.
- Stars and forks are summed from repository metadata returned by the public repository list, with pagination. They are totals of the listed public repositories, not personal rankings.
- Language shares sum `/languages` byte counts across public, non-fork repositories. The SVG shows the top eight as shares of all successfully returned bytes. If any language request fails, it preserves the last complete chart with its original timestamp; if no complete chart exists yet, it shows an unavailable state rather than partial percentages.
- Featured cards use the GitHub repository description, language byte counts, topics, `stargazers_count`, `forks_count`, and `updated_at`. When GitHub has no description, the card marks that and falls back to the short README summary in the config. The technology labels are a verified, editable list in that config, supplemented by live languages/topics; they are not a dependency audit.
- Recent public events come from `/users/{username}/events/public` (up to 30 events). The timeline may be limited by GitHub's public event retention.
- `updated_at` entries are explicitly labeled repository metadata updates; they are not described as code contributions.
- Contribution totals and streaks use GitHub GraphQL's contribution calendar for the most recent 365 days. If GraphQL is unavailable or the optional token is missing, those numeric fields are omitted and the streak image explains why.
- The README's ghchart image is a live public contribution-graph fallback. It links to GitHub's profile page, where the native graph can also be viewed.
- No third-party GitHub statistics cards, language rankings, fabricated counts, or demo deployment links are used.

## Featured repositories

Edit `config/featured-projects.json` to change the cards. Each entry must use an `owner/repository` belonging to `bhanu2314578-tech`. `label`, `summary` and `technologies` are editorial fields; keep summaries and stack values grounded in each repository's README or manifests. Descriptions, live languages/topics and counts continue to come from GitHub.

## Actions, permissions and secrets

Both workflows run daily at **02:23 UTC** (dashboard) and **02:41 UTC** (snake), and support `workflow_dispatch`. Scheduled workflows run from the default branch. Manual runs can target a branch that contains the workflow.

The workflows request only:

```yaml
permissions:
  contents: write
```

`contents: write` is needed because each workflow commits only its generated SVG files to the branch on which it ran. No `push` trigger is configured, so generated commits do not start another run. Third-party actions are pinned to full commit SHAs; comments identify the tags those SHAs were verified against.

The SVGs stay under `generated/` on the same branch as the README. This keeps all image paths local and working before the first workflow run; publishing to a separate asset branch would leave the README images missing until that branch was initialized. Workflow commits are restricted to the generated SVG paths.

### Optional `PROFILE_GH_TOKEN`

REST-powered public repository and activity data does not require this secret. To show GraphQL contribution totals and streaks:

1. Create a classic personal access token with only the `read:user` scope. Do not grant repository write access or other scopes.
2. In GitHub, open **Settings → Secrets and variables → Actions → New repository secret**.
3. Name it `PROFILE_GH_TOKEN` and paste the token as the secret value.

The token is read from the Actions environment only. The generator does not print it or include it in generated assets. Without it, the contribution calendar and ghchart fallback remain available, while GraphQL-only numeric metrics are clearly omitted.

The built-in `GITHUB_TOKEN` is scoped to this repository and is used by Actions to read public endpoints and commit generated SVGs. Its write access is limited to the repository contents permission above.

### Third-party action pins

- `actions/checkout` v4.2.2 — `11bd71901bbe5b1630ceea73d27597364c9af683`
- `actions/setup-python` v5.6.0 — `a26af69be951a213d495a4c3e4e4022e16d87065`
- `Platane/snk` v3.3.0 — `a69d1dbca7a94c2ef0edf10dcd9e19982d74dd39`

Review the upstream action source and release notes before deliberately changing a pinned SHA.

## Run locally

From the repository root:

```powershell
python -m unittest discover -s tests
python scripts/generate_profile_assets.py
```

Set `GITHUB_USERNAME` to change the REST profile being queried. An authenticated environment can use `GITHUB_TOKEN` for REST rate-limit headroom and `PROFILE_GH_TOKEN` for contribution GraphQL. Keep credentials in environment variables or a local secret manager; never write them to source, config, SVGs or logs.

The generated files are written only after the required profile response is available. The generator compares output before writing, so repeated identical snapshots do not create changes.

## Run in GitHub

After merging the reviewed upgrade into the profile repository:

1. Open the repository's **Actions** tab.
2. Select **Refresh profile dashboard** or **Generate contribution snake**.
3. Choose **Run workflow** and the branch to refresh.
4. Inspect the generated-only commit on that branch. The first successful snake run replaces the static fallback SVGs with the generated animation.

Daily schedules begin when the workflows are on the default branch. The profile images can lag behind GitHub's API or event-retention window.

## Troubleshooting

- **Workflow cannot push:** In **Settings → Actions → General → Workflow permissions**, allow read and write access to repository contents. An organization policy can override this.
- **Contribution metrics say unavailable:** Check that `PROFILE_GH_TOKEN` exists and has the `read:user` scope. REST data and the public contribution heatmap do not depend on it.
- **Language chart has no percentages:** The generator deliberately omits partial totals when any repository language request fails; rerun after API limits or service errors clear.
- **A project has no description:** Add a description in that repository's GitHub settings; the card does not invent one.
- **Snake still shows the setup card:** Run **Generate contribution snake** successfully. The checked-in SVGs are labeled placeholders until then.
- **Activity looks quiet:** The public events API has limited retention and does not include private activity.
- **Generated timestamp advanced but data looks stale:** GitHub's public API can lag; timestamps describe generation time, not the age of every upstream contribution record.
