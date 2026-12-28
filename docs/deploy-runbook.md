# Deploy runbook

How to deploy the gateway to FastMCP Cloud (Prefect Horizon), prove what is live, and roll back.

| | |
|---|---|
| Endpoint | `https://biosciences-mcp.fastmcp.app/mcp` |
| Horizon project | `biosciences-mcp`, built from `main` of this repository |
| Entrypoint | `src/biosciences_mcp/servers/gateway.py:mcp` |
| Server secrets, set in Horizon | `BIOGRID_API_KEY`, `NCBI_API_KEY` |

## 1. Check how deployment is set

```bash
python scripts/horizon_deploy.py inspect
```

This needs `HORIZON_API_KEY` (or `FASTMCP_API_KEY`) in the environment. Never put a key in a command, a commit or an issue.

| `auto-deploy on merge` | What a merge does | What to do |
|---|---|---|
| `ON` | Builds and deploys `main` | Treat every merge as a release. Go to step 4 |
| `off` | Nothing | Deploy by hand: steps 2 to 4 |

On 2026-12-27 both auto-deploy and preview builds for each PR were **on**. Check this every time, because it can be changed. The script never changes it.

These settings only work while the Prefect GitHub app is active on the **`open-biosciences` organization**. GitHub installs apps separately for each account, so suspending the app on a personal account does not affect this project. To see what really happens, compare the newest version's time in `inspect` with the last merge: an automatic build starts within seconds.

To stop automatic builds, an owner can suspend the app for the organization, which affects every repository it covers, or turn off tracking and PR builds for this project in Horizon.

## 2. Before deploying

1. The commit is merged to `main`. The script refuses any other commit.
2. These pass on that commit:
   ```bash
   uv run pytest -m unit -q
   uv run pytest -m "contract and unit" -q
   ```
3. You know which commit is live now, from `inspect`. You need it to roll back.

## 3. Deploy

```bash
git fetch origin && git rev-parse origin/main                          # the commit
python scripts/horizon_deploy.py deploy --sha <commit>                 # dry run: check the target
python scripts/horizon_deploy.py deploy --sha <commit> --yes           # builds and deploys
```

- If the build fails, production keeps running the old version.
- If the command fails or returns no version ID, the build may still have started. Run `inspect` before trying again.
- The console's **Redeploy** button restarts the build that is already live. It does not deploy new code.

## 4. Prove it is live

```bash
python scripts/horizon_deploy.py status --version-id <id> --sha <commit>
uv run python scripts/verify_deployment.py
```

`status` exits 0 only when production runs that version, built from that commit. After an automatic deployment, get the version ID from `inspect`. While a build is running, `status` fails; wait and run it again.

`verify_deployment.py` calls the live tools and checks the answers. A failure can also mean that a source is down, so read its message before rolling back.

Record the commit and both results on the release issue.

## 5. Roll back

Deploy the previous good commit. It is already on `main`, so the script accepts it:

```bash
python scripts/horizon_deploy.py deploy --sha <previous-commit> --yes
```

Then repeat step 4. **If auto-deploy is on, also revert the bad change on `main`**, or the next merge will deploy it again.

## Good to know

- **Horizon ignores `uv.lock`.** It installs the newest versions that `pyproject.toml` allows. On 2026-12-27 production ran FastMCP 2.14.7 while the lock file had 2.14.5. A new build of an old commit can therefore get newer packages. `status --build-logs` shows what was installed.
- **The endpoint answered without a key** on 2026-12-27. Check the project's authentication setting in Horizon if that is not intended.
- **If a deployment misbehaves,** `python scripts/horizon_deploy.py logs` shows the runtime log. Read it before sharing any of it.
