-- Least-privilege database user for n8n. Run as database admin, once, with sqlcmd variables so the
-- password never appears in this file or in shell history files:
--
--   sqlcmd -S <server>.database.windows.net -d meals -G \
--          -v APP_PASSWORD="<from your password manager>" -i db/migrations/002_app_user.sql
--
-- (Or paste into the Azure portal Query editor and replace $(APP_PASSWORD) there, without saving.)

CREATE USER meals_app WITH PASSWORD = '$(APP_PASSWORD)';
GO

-- Only what the workflow needs: no DELETE, no ALTER/CREATE, nothing outside schema meals.
GRANT SELECT, INSERT, UPDATE ON SCHEMA::meals TO meals_app;
GO
