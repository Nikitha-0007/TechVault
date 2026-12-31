import main

with main.transaction() as connection:
    exists = connection.execute("SELECT 1 FROM users LIMIT 1").fetchone()
raise SystemExit(0 if exists else 3)
