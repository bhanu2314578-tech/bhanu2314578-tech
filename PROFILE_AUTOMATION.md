# Profile automation

> **Overlay package:** Copy these files into your existing `bhanu2314578-tech` profile repository. The new `README.md` is a full README replacement, but keep your existing `assets/bhanu-hero.svg` and `assets/bhanu-footer.svg` files unchanged; this package intentionally does not overwrite them.

This V1 upgrade keeps the existing burgundy animated hero/footer and adds two scheduled GitHub Actions workflows.

## What updates automatically

| Asset | Source | Schedule |
|---|---|---|
| `generated/profile-dashboard.svg` | GitHub public REST API: profile, owned public repositories and repository language byte counts | Daily at 02:23 UTC |
| `generated/recent-activity.svg` | GitHub public events API (up to 30 returned events; GitHub retains a limited recent-event window) | Daily at 02:23 UTC |
| `generated/streak.svg` | DenverCoder1 GitHub Readme Streak Stats action | Daily at 02:23 UTC |
| Contribution snake SVGs | `Platane/snk` using the public contribution graph | Daily at 02:41 UTC |

## First run

1. Merge the profile upgrade branch into `main` when you are happy with the preview.
2. Open **Actions** in this repository.
3. Run **Refresh profile dashboard** and **Generate contribution snake** with **Run workflow**.
4. The dashboard workflow commits changed SVG files to the branch from which it was run. The snake workflow publishes SVGs to the `output` branch.
5. Refresh the profile README. Generated images may take a few minutes to become available after the first run.

## Permissions and secrets

- Both workflows request only `contents: write`.
- No personal access token or additional repository secret is required. The dashboard uses the workflow's `GITHUB_TOKEN` for rate-limit headroom and reads public endpoints. The snake action reads public contribution data and publishes with `GITHUB_TOKEN`.
- In repository **Settings → Actions → General → Workflow permissions**, allow workflows to read and write repository contents. Organization-level policies can override this setting.
- Third-party actions are referenced by maintained major/minor tags (`@v3`, `@v3.1.0`, `@v4`, `@v5`). For stricter supply-chain controls, pin each action to a reviewed full commit SHA and update it deliberately.

## Local validation

The generator uses only Python's standard library:

```bash
python -m py_compile scripts/generate_profile_assets.py
python scripts/generate_profile_assets.py
```

`GITHUB_USERNAME` and `GITHUB_TOKEN` can be set in the environment. Do not put credentials in the script or commit them.

## Notes

- The dashboard reports public repository and language data only. The streak card follows GitHub contribution-graph rules and may differ from local-time expectations; GitHub contribution data can also be delayed. It does not claim to show private contributions.
- Language shares are based on GitHub's `/languages` byte counts aggregated across accessible public repositories.
- Recent activity is limited to public events returned by GitHub; a quiet feed is not proof that no private work occurred.
- SVG images are static snapshots refreshed by Actions, not a continuously running website.
- The contribution snake image is hosted from the `output` branch and will be blank until its workflow has completed successfully at least once.
