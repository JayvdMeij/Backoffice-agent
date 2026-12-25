# Operations

> **Not deployed.** Draftline runs locally with `docker compose up`. The steps for Azure were prepared but never tried, so expect to fix things on the way. [Finding out what went wrong](#find-out-what-went-wrong) works locally too, from the log line onwards.

How to put Draftline live, how to go back, and how to find out what went wrong. The choices are in [ADR 0013](adr/0013-hosting.md) and [ADR 0014](adr/0014-daily-job.md).

## Connect HubSpot

Works locally. Without a key, an approved lead becomes a file.

1. **Choose an account without real customers.** A free account or a developer test account.
2. **Make a service key** as super admin: Development, Keys, Service keys, Create service key. A personal access key (for the HubSpot command line) and a developer API key are refused with status 401.
3. **Give it these scopes:**

   | Scope | What for |
   |---|---|
   | `crm.objects.companies.read`, `crm.objects.companies.write` | find and create companies |
   | `crm.objects.deals.read`, `crm.objects.deals.write` | find and create deals, and read their stage |
   | `crm.schemas.companies.read`, `crm.schemas.companies.write`, `crm.schemas.deals.read`, `crm.schemas.deals.write` | only for the setup in step 5 |

4. **Put it in `.env`** as `DRAFTLINE_HUBSPOT_TOKEN`, and run `docker compose up --detach --wait` again so the backend gets it.
5. **Prepare the account**, from `backend/`: `uv run --env-file ../.env python scripts/setup_hubspot.py`. It adds two properties and is safe to repeat.

A draft keeps the destination it was made with. One from before the key still becomes a file, so run the signal again. Also pass `--env-file ../.env` to `draftline run leads` and `draftline follow-up leads`.

## Connect Claude Desktop

Works locally. For Claude Code, see the [README](../README.md#use-it-from-claude). Start Draftline first.

Go to Settings, Developer, Edit Config, and add this with your own paths. `where uv` (Windows) or `which uv` (macOS) gives the first one. Then quit Claude completely and start it again.

```json
{
  "mcpServers": {
    "draftline": {
      "command": "C:\\Users\\you\\.local\\bin\\uv.exe",
      "args": ["run", "--directory", "C:\\path\\to\\Backoffice-agent\\backend", "draftline", "mcp"]
    }
  }
}
```

On macOS the paths look like `/Users/you/Backoffice-agent/backend`. For the skill, make a zip of the folder `skills/draftline` and upload it under Customize, Skills. That needs code execution to be on.

## What runs where

| | Demo | Private |
|---|---|---|
| Dashboard | public, with a "View demo" button | public address, needs a password |
| Backend | only reachable by the dashboards | same |
| Daily job | none | 06:00 UTC, at most 5 new tenders |
| Secrets | database passwords | database passwords and the API key |

## First time

You need an Azure subscription. Set a budget alert on it, and a spending limit on a separate API key in the Anthropic Console.

1. **Build the images.** On GitHub: Actions, Deploy, "Run workflow" on `main`. The job "azure" is skipped.
2. **Make both packages public.** On GitHub: your profile, Packages, `backoffice-agent-backend` and `backoffice-agent-dashboard`, Package settings, Change visibility. They hold the same as this repository.
3. **Create everything.** Open [Azure Cloud Shell](https://shell.azure.com) (Bash). It asks for the passwords and the key without showing them. Use long random passwords and keep them in a password manager.

   ```bash
   git clone https://github.com/JayvdMeij/Backoffice-agent.git && cd Backoffice-agent
   az group create --name draftline --location westeurope
   for name in Microsoft.App Microsoft.OperationalInsights Microsoft.DBforPostgreSQL Microsoft.Insights Microsoft.Storage Microsoft.ManagedIdentity; do
     az provider register --namespace $name --wait
   done
   az deployment group create --resource-group draftline --template-file infra/main.bicep \
     --parameters commit=$(git rev-parse HEAD) alertEmail=<your email address>
   az deployment group show --resource-group draftline --name main --query properties.outputs
   ```

4. **Tell GitHub where it is.** Settings, Environments: make `production` and allow only the branch `main`. Settings, Secrets and variables, Actions, Variables:

   | Variable | Value |
   |---|---|
   | `AZURE_RESOURCE_GROUP` | `draftline` |
   | `AZURE_CLIENT_ID` | output `githubClientId` |
   | `AZURE_TENANT_ID` | output `tenantId` |
   | `AZURE_SUBSCRIPTION_ID` | output `subscriptionId` |
   | `DEPLOY_ENABLED` | `true` |

5. **Deploy.** Run the workflow again. It creates the tables, fills the demo and checks both versions. From now on every merge to `main` does this.
6. **Make your account.** Open the private address first, so the backend is awake. Then, in Cloud Shell:

   ```bash
   az containerapp exec --name private-backend --resource-group draftline --command sh
   # Inside the container. The owner password must be URL-encoded if it has special characters.
   export DRAFTLINE_DATABASE_URL='postgresql+psycopg://draftline_owner:<owner password>@<databaseHost>:5432/private?sslmode=require'
   /app/.venv/bin/draftline user add <your name> --role reviewer
   exit
   ```

7. **Try the daily job once.** This costs a few cents: `az containerapp job start --name private-daily --resource-group draftline`.

Until the first round finishes, you get an email that the daily job did not run. That shows the alert works.

## Go back to an earlier version

Run the Deploy workflow with the full hash of an earlier commit. The images go back, the database does not. So a migration must always leave the tables usable for the version before it: add a column first, remove the old one in a later release.

## Change a secret or a setting

Apply `infra/main.bicep` again with the commit that is live. It asks for all secrets again. After a change of a database password, also start `demo-migrate` and `private-migrate`: they set the password in the database.

## Find out what went wrong

You get an email in these cases:

| `event` | Meaning | First place to look |
|---|---|---|
| `run_failed` | one input failed, the others continued | the run in the dashboard |
| `batch_failed` | the round stopped, for example because TED did not answer | the logs of that round |
| `budget_reached` | the limit for the day or month is reached | Runs in the dashboard, for the cost |
| nothing at all | no round finished in 26 hours | the job itself in the Azure portal |

From the email to the cause:

1. **The log line.** In the Azure portal: `draftline-logs`, Logs. Take the `run_id` or `batch_id` from it.

   ```kusto
   ContainerAppConsoleLogs_CL
   | extend line = parse_json(Log_s)
   | where isnotempty(line.event) or line.level == "ERROR"
   | project TimeGenerated, line.event, line.message, line.run_id, line.batch_id
   | order by TimeGenerated desc
   ```

   Filter on one `batch_id` to see everything the round did, including the tenders it skipped and why.
2. **The run.** Open `/runs/<run_id>` in the private dashboard: the error, the cost and every call to the model.
3. **The step.** It shows the prompt version, the tokens and the redacted answer. That tells apart the kinds of problems:
   - *No step:* it failed before the model, for example because the notice could not be read.
   - *A failed step:* the error says whether the API refused, the answer was cut off or did not fit the output model.
   - *A good step, but a wrong draft:* reject it and make an eval case, so it stays fixed.
4. **Reproduce it.** `draftline run tenders --input <file>` with the same notice and `--as-of` the date of the run.

Logs hold no source text and no contact details, so they say where to look and not what was in the tender.
