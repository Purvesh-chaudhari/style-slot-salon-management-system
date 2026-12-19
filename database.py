import sqlite3

db = sqlite3.connect("salon.db")

db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, mobile TEXT, password TEXT)")
db.execute("INSERT INTO users (name, mobile, password) VALUES (?, ?, ?)", ("Test", "9876543210", "abc123"))
db.commit()

for row in db.execute("SELECT * FROM users"):
    print(row)

db.close()
