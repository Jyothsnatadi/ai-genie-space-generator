# Deploy with Databricks Asset Bundles (DABs)

This repo includes a **Databricks App** (Streamlit) and a `databricks.yml` bundle so you can deploy with **Declarative Automation Bundles**.

## Prerequisites

- [Databricks CLI](https://docs.databricks.com/aws/en/dev-tools/cli/install) **≥ 0.250** (bundles + apps).
- Workspace meets [Databricks Apps](https://docs.databricks.com/aws/en/dev-tools/databricks-apps/) requirements.
- Identity with permission to deploy bundles and manage apps (often a **service principal** for CI).

## Local commands

### Authentication (required)

Setting **`DATABRICKS_HOST` alone is not enough.** The CLI needs a credential (token or Azure login). If you see:

`cannot configure default credentials` … `Env: DATABRICKS_HOST`

pick **one** approach:

1. **Personal access token (simplest for scripts)**  
   In the workspace: **User Settings → Developer → Access tokens** → generate a token. Then:

   ```bash
   export DATABRICKS_HOST="https://<your-workspace-host>"
   export DATABRICKS_TOKEN="dapi...."
   ```

2. **Interactive login (stores a profile; good on a laptop)**  

   ```bash
   databricks auth login --host "https://<your-workspace-host>"
   ```

   After this, you can run bundle commands without exporting `DATABRICKS_TOKEN` (the CLI uses the saved profile).

3. **Azure AD service principal** (automation / CI)  
   Set the usual Azure env vars your org uses (`AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `AZURE_TENANT_ID`) plus `DATABRICKS_HOST`, per [Unified authentication](https://docs.databricks.com/en/dev-tools/auth.html#databricks-client-unified-authentication).

If `azure_tenant_id` appears in the error but login still fails, check for a conflicting **`~/.databrickscfg`** profile or stray env vars and align them with the method you chose.

### Terraform / OpenPGP error on deploy

If `databricks bundle deploy` fails with:

`error downloading Terraform: unable to verify checksums signature: openpgp: key expired`

this repo sets **`bundle.engine: direct`** in `databricks.yml` so deployments **do not download Terraform**. You need **Databricks CLI ≥ 0.279** for the direct engine. Upgrade with:

```bash
pip install -U 'databricks-cli>=0.287'
```

Alternatively (one-off):

```bash
DATABRICKS_BUNDLE_ENGINE=direct databricks bundle deploy -t dev
```

### “Maximum limit of 200 apps” (400 BAD_REQUEST)

If deploy fails with:

`Workspace … has reached the maximum limit of 200 apps`

the workspace has hit the **Databricks Apps count cap**. Creating **`genie-space-generator`** needs a free app slot. This is **not** fixed by changing YAML alone.

**Option A — Free capacity (simplest)**  
In the workspace: **Apps** → remove apps you no longer need (you need **CAN MANAGE** or admin help). Then run `databricks bundle deploy -t dev` again.

**Option B — Manage an existing app with this bundle (no new app)**  
Pick an app you can repurpose, then wire the bundle to that workspace app so deploy **updates** it instead of creating one:

1. Note the app’s **`name`** (Apps UI or `databricks apps list`).
2. In **`databricks.yml`**, set `resources.apps.genie_space_app.name` to **that exact name**.
3. Bind and deploy ([bundle generate app](https://docs.databricks.com/aws/en/dev-tools/cli/bundle-commands#generate-app)):

   ```bash
   databricks bundle deployment bind genie_space_app "<EXISTING_APP_NAME>" -t dev --auto-approve
   databricks bundle deploy -t dev
   ```

   If `bind` rejects the argument, get the stable id from `databricks apps get "<EXISTING_APP_NAME>" -o json` and pass the **`id`** (or **`app_id`**) field instead of the name.

   Alternatively, from an empty checkout you can run  
   `databricks bundle generate app --existing-app-name "<EXISTING_APP_NAME>" --key genie_space_app --bind`  
   and merge the generated app block into your `databricks.yml` (avoid overwriting unrelated bundle resources).

**Option C — Other workspace / quota**  
Use a workspace under the limit, or ask **Databricks Support / your account team** whether the **200 apps** cap can be raised for this workspace.

### Deploy

Do **not** put the workspace URL in `databricks.yml` with `${var...}` — **`workspace.host` cannot use bundle variable interpolation**; use `DATABRICKS_HOST` and credentials as above.

```bash
export DATABRICKS_HOST="https://<your-workspace-host>"
export DATABRICKS_TOKEN="dapi...."   # when using PAT; omit if using `databricks auth login`

databricks bundle validate -t dev
databricks bundle deploy -t dev
databricks bundle run genie_space_app -t dev
```

Optional local debugging with the Apps proxy:

```bash
databricks apps run-local --prepare-environment
```

See also: [Manage Databricks apps using bundles](https://docs.databricks.com/aws/en/dev-tools/bundles/apps-tutorial).

### App status shows "Unavailable" while compute is "Active"

This usually means the web process started but did not expose a healthy HTTP service for the app router.
This project sets Streamlit runtime env vars to force app-friendly binding:

- `STREAMLIT_SERVER_ADDRESS=0.0.0.0`
- `STREAMLIT_SERVER_PORT=8000`
- `STREAMLIT_SERVER_HEADLESS=true`

After updating bundle/app config, redeploy:

```bash
databricks bundle deploy -t dev
databricks bundle run genie_space_app -t dev
```

## CI/CD (GitHub Actions)

Workflow: [`.github/workflows/databricks-bundle-deploy.yml`](.github/workflows/databricks-bundle-deploy.yml)

Configure repository **Secrets**:

| Secret           | Description                                      |
|-----------------|---------------------------------------------------|
| `DATABRICKS_HOST`  | Full workspace URL (`https://…`)                  |
| `DATABRICKS_TOKEN` | Token with deploy rights (often SP PAT)           |

Optional **Variables**:

| Variable        | Description                         |
|----------------|-------------------------------------|
| `BUNDLE_TARGET` | `dev` (default) or `prod`          |
| `ACL_ROOT_PATH` | Workspace root path to grant recursively (optional) |
| `ACL_PRINCIPAL_TYPE` | `service_principal` or `user` (optional) |
| `ACL_PRINCIPAL` | Service principal display/app name or user email (optional) |
| `ACL_PERMISSION_LEVEL` | Defaults to `CAN_READ` (optional) |

Pushes to `main` / `master` or manual **workflow_dispatch** run validate → deploy → `bundle run`.

If ACL variables are provided, CI also runs `scripts/grant_workspace_acl.py` to grant recursive read access on notebooks/files/directories under `ACL_ROOT_PATH`.

## ACL helper (local)

Grant recursive workspace ACLs to app service principal:

```bash
python scripts/grant_workspace_acl.py \
  --root-path "/Workspace/Users/jyothsna.tadi@databricks.com/ai-genie-space-generator-main" \
  --principal-type service_principal \
  --principal "app-7hspbl genie-space-generator" \
  --permission-level CAN_READ
```

Or grant to your user instead:

```bash
python scripts/grant_workspace_acl.py \
  --root-path "/Workspace/Users/jyothsna.tadi@databricks.com/ai-genie-space-generator-main" \
  --principal-type user \
  --principal "jyothsna.tadi@databricks.com" \
  --permission-level CAN_READ
```

## Notes

### PySpark vs Databricks Connect

Do **not** install **`pyspark`** and **`databricks-connect`** in the same app environment. Connect bundles a compatible PySpark API. This repo’s **`requirements.txt`** lists **only** `databricks-connect` for Spark. If a dependency pulled in `pyspark`, run in a clean build or `pip uninstall -y pyspark pyspark-connect` then redeploy.

### Spark from the app: serverless or cluster (Databricks Connect)

Databricks Apps do not ship a **local JVM** for classic PySpark. This repo can use **Databricks Connect** so Spark runs on **serverless** or on an **existing cluster** while the UI stays in the app:

| Env | Purpose |
|-----|--------|
| `GENIE_SPARK_BACKEND` | Optional. Unset → **serverless** Spark Connect if `DATABRICKS_HOST` is set or code runs under `/app/python/...`; else **local**. Values: `local` \| `serverless` \| `cluster` \| `connect_env` |
| `DATABRICKS_SERVERLESS_COMPUTE_ID` | Set to `auto` for serverless (with `GENIE_SPARK_BACKEND=serverless`) |
| `GENIE_DATABRICKS_CLUSTER_ID` / `DATABRICKS_CLUSTER_ID` | Required for `GENIE_SPARK_BACKEND=cluster` |
| `databricks-connect` | Declared in `requirements.txt`; align version with your [DBR / Connect matrix](https://docs.databricks.com/aws/en/dev-tools/databricks-connect/requirements) |

The app identity needs permission to use the chosen compute. See [Tutorial: serverless from Python](https://docs.databricks.com/aws/en/dev-tools/databricks-connect/python/tutorial-serverless).

With serverless Connect configured, **`GENIE_EXECUTION_MODE=app`** runs `auto_configure` + `GenieSpaceFramework` **in the app** against remote Spark. Use **`GENIE_EXECUTION_MODE=job`** if you prefer the notebook-on-cluster path instead.

- App source is the **repository root** (`source_code_path: .`), including the `framework/` package and `config.yaml`.
- The Streamlit entry file is **`app.py`** (`streamlit_app.py` holds the UI logic).
- After first deploy, tune **app permissions** and **Unity Catalog / warehouse** access for the app’s **service principal** like any Databricks App.
