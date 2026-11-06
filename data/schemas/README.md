# Oracle sample schemas

Place extracted sample-schema folders here **only for your own reference**. The application
never executes SQL files from this folder or from uploads.

Install a schema manually (see the *Oracle Sample Schemas* tab in Dataset Management):

```text
sql system@localhost:1521/FREEPDB1
SQL> @human_resources/hr_install.sql
```

Then press **Check installation** in the app (a read-only query on `ALL_TABLES`).
