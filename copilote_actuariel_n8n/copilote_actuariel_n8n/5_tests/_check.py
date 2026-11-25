import sqlite3, os, json, urllib.request

db = os.path.join(os.environ["USERPROFILE"], ".n8n", "database.sqlite")
con = sqlite3.connect(db)

print("=== Workflows ===")
for wid, name, active in con.execute("SELECT id, name, active FROM workflow_entity ORDER BY rowid").fetchall():
    print(f"  {'✅ ACTIF  ' if active else '⬜ inactif'} | {name}")

print("\n=== Webhooks enregistres ===")
for row in con.execute("SELECT workflowId, webhookPath, method FROM webhook_entity").fetchall():
    print(f"  workflowId={row[0]}  path={row[1]}  method={row[2]}")

con.close()
