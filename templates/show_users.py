import sqlite3

db = sqlite3.connect("salon.db")
for row in db.execute("SELECT id, name, mobile, role FROM users"):
    print(row)
db.close()