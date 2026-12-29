# Azure SQL setup (Phase 0)

Goal: one small Azure SQL database that costs €0 and only the n8n server can reach.

> Azure's free offer terms change over time. Check the current limits on the Azure SQL Database
> "free offer" docs page before you start. At the time of writing it gives a serverless General Purpose
> database with a monthly allowance of compute and storage, per subscription.

## 1. Cost protection first
1. Azure portal → **Cost Management → Budgets** → create a monthly budget (e.g. €5) on the subscription,
   with e-mail alerts at 50% and 100%.
2. That's an alert, not a hard cap. The real protection is step 2.4 below.

## 2. Create the database
1. **Create SQL Database** → apply the **free offer** banner ("Apply offer").
2. Database name: `meals`. Create a new logical server; region close to you (e.g. Poland Central or
   West Europe).
3. Authentication: **Microsoft Entra-only** for admins is the safest choice. If the n8n node needs SQL
   authentication, use "Entra + SQL authentication" and keep the server admin password in your password
   manager. n8n gets the separate `meals_app` user (step 4), never the admin.
4. **Behavior when free offer limit is reached: "Auto-pause the database until next month"**.
   This is what makes it impossible to be billed for the database.
5. Backup storage redundancy: locally-redundant (cheapest, enough here).

## 3. Network
1. Server → **Networking**: public access **Selected networks**.
2. Add a firewall rule for the **n8n server's public IP only**. Add your home IP only temporarily, when you
   run migrations, and remove it afterwards.
3. Leave **"Allow Azure services and resources to access this server" OFF** (it opens the server to every
   Azure customer's resources).
4. Minimum TLS version: 1.2.

## 4. Schema and app user
Run as admin (Query editor in the portal, or `sqlcmd`/Azure Data Studio):
1. `db/migrations/001_init.sql`
2. `db/migrations/002_app_user.sql` (password from your password manager, see the comment in the file).

## 5. Connect n8n
n8n → Credentials → **Microsoft SQL**:
- Server: `<server>.database.windows.net`, Database: `meals`, User: `meals_app`, Port 1433
- TLS/encrypt: on.

Serverless databases pause when idle, and the first query after a pause can take up to about a minute or
fail. On the SQL nodes, turn on **Retry On Fail** (3 tries, 30 s wait).

## Never commit
Server name, IPs, passwords, connection strings. They go into n8n credentials or `.env` (gitignored).
