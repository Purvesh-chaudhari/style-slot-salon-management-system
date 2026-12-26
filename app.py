import sqlite3
import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "change-this-later"

app.secret_key = os.environ.get("SECRET_KEY", "dev-only-key")
SERVICES = {"Haircut": 100, "Shaving": 60, "Massage": 150, "Haircut + Shaving": 150}
SLOTS = ["10:00", "11:00", "12:00", "16:00", "17:00", "18:00", "19:00"]
SEATS = ["1", "2", "3"]

def get_db():
    return sqlite3.connect("salon.db")

def create_tables():
    db = get_db()
    db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, mobile TEXT, password TEXT)")
    columns = [c[1] for c in db.execute("PRAGMA table_info(users)")]
    if "role" not in columns:
        db.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'customer'")
    db.execute("""CREATE TABLE IF NOT EXISTS bookings (
                  id INTEGER PRIMARY KEY, user_id INTEGER, service TEXT, day TEXT,
                  slot TEXT, seat TEXT, token INTEGER, status TEXT DEFAULT 'Waiting')""")
    booking_columns = [c[1] for c in db.execute("PRAGMA table_info(bookings)")]
    if "payment" not in booking_columns:
        db.execute("ALTER TABLE bookings ADD COLUMN payment TEXT DEFAULT 'Pay at salon'")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_seat
                  ON bookings (day, slot, seat) WHERE status != 'Cancelled'""")
    owner = db.execute("SELECT id FROM users WHERE role = 'owner'").fetchone()
    if not owner:
        db.execute("INSERT INTO users (name, mobile, password, role) VALUES (?, ?, ?, 'owner')",
                   ("Monty", "9999999999", generate_password_hash(os.environ.get("OWNER_PASSWORD", "owner123"))))
    db.commit()
    db.close()

@app.route("/", methods=["GET", "POST"])
def home():
    message = ""
    if request.method == "POST":
        mobile = request.form["mobile"].strip()
        password = request.form["password"]

        db = get_db()
        user = db.execute("SELECT id, name, password, role FROM users WHERE mobile = ?", (mobile,)).fetchone()
        db.close()

        if user and check_password_hash(user[2], password):
            session["user_id"] = user[0]
            session["name"] = user[1]
            session["role"] = user[3]
            if user[3] == "owner":
                return redirect(url_for("dashboard"))
            return redirect(url_for("waiting"))
        message = "Wrong mobile number or password."

    return render_template("login.html", message=message)

@app.route("/register", methods=["GET", "POST"])
def register():
    message = ""
    if request.method == "POST":
        name = request.form["name"].strip()
        mobile = request.form["mobile"].strip()
        password = request.form["password"]

        if name == "" or not mobile.isdigit() or len(mobile) != 10 or len(password) < 6:
            message = "Enter your name, a 10-digit mobile number and a password of 6+ characters."
        else:
            db = get_db()
            old = db.execute("SELECT id FROM users WHERE mobile = ?", (mobile,)).fetchone()
            if old:
                message = "This mobile number is already registered."
            else:
                db.execute("INSERT INTO users (name, mobile, password) VALUES (?, ?, ?)",
                           (name, mobile, generate_password_hash(password)))
                db.commit()
                db.close()
                return redirect(url_for("home"))
            db.close()

    return render_template("register.html", message=message)

@app.route("/waiting")
def waiting():
    if "user_id" not in session:
        return redirect(url_for("home"))

    day = datetime.now().strftime("%Y-%m-%d")
    db = get_db()
    rows = db.execute("""SELECT token, service, status, user_id FROM bookings
                         WHERE day = ? AND status IN ('Waiting', 'In service')
                         ORDER BY slot, token""", (day,)).fetchall()
    db.close()

    total = 0
    for row in rows:
        if row[2] == "Waiting":
            total = total + 1

    return render_template("waiting.html", rows=rows, total=total, my_id=session["user_id"])

@app.route("/book", methods=["GET", "POST"])
def book():
    if "user_id" not in session:
        return redirect(url_for("home"))

    message = ""
    if request.method == "POST":
        service = request.form["service"]
        slot = request.form["slot"]
        seat = request.form["seat"]

        if service not in SERVICES or slot not in SLOTS or seat not in SEATS:
            message = "Please choose a valid service, time and seat."
        else:
            db = get_db()
            user = db.execute("SELECT name, mobile FROM users WHERE id = ?", (session["user_id"],)).fetchone()
            db.close()
            return render_template("payment.html", service=service, price=SERVICES[service],
                                   slot=slot, seat=seat, name=user[0], mobile=user[1], message="")

    return render_template("book.html", message=message, services=SERVICES, slots=SLOTS, seats=SEATS)

@app.route("/payment", methods=["POST"])
def payment():
    if "user_id" not in session:
        return redirect(url_for("home"))

    service = request.form["service"]
    slot = request.form["slot"]
    seat = request.form["seat"]
    pay = request.form["pay"]

    if service not in SERVICES or slot not in SLOTS or seat not in SEATS:
        return redirect(url_for("book"))

    if pay != "Pay at salon":
        db = get_db()
        user = db.execute("SELECT name, mobile FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        db.close()
        return render_template("payment.html", service=service, price=SERVICES[service], slot=slot,
                               seat=seat, name=user[0], mobile=user[1],
                               message="Online payment is not ready yet. Please choose Pay at salon.")

    day = datetime.now().strftime("%Y-%m-%d")
    db = get_db()
    try:
        last = db.execute("SELECT MAX(token) FROM bookings WHERE day = ?", (day,)).fetchone()[0]
        token = (last or 0) + 1
        db.execute("INSERT INTO bookings (user_id, service, day, slot, seat, token, payment) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (session["user_id"], service, day, slot, seat, token, pay))
        db.commit()
        db.close()
        return redirect(url_for("waiting"))
    except sqlite3.IntegrityError:
        db.close()
        return render_template("book.html", message="That seat is already booked at this time. Choose another.",
                               services=SERVICES, slots=SLOTS, seats=SEATS)

@app.route("/dashboard")
def dashboard():
    if session.get("role") != "owner":
        return redirect(url_for("home"))

    day = datetime.now().strftime("%Y-%m-%d")
    db = get_db()
    rows = db.execute("SELECT status, service FROM bookings WHERE day = ?", (day,)).fetchall()
    current = db.execute("""SELECT token, service FROM bookings
                            WHERE day = ? AND status = 'In service'
                            ORDER BY slot, token LIMIT 1""", (day,)).fetchone()
    nxt = db.execute("""SELECT token, service FROM bookings
                        WHERE day = ? AND status = 'Waiting'
                        ORDER BY slot, token LIMIT 1""", (day,)).fetchone()
    db.close()

    waiting_count = 0
    completed = 0
    cancelled = 0
    earnings = 0
    for status, service in rows:
        if status == "Waiting":
            waiting_count = waiting_count + 1
        elif status == "Completed":
            completed = completed + 1
            earnings = earnings + SERVICES[service]
        elif status == "Cancelled":
            cancelled = cancelled + 1

    return render_template("dashboard.html", came=len(rows), waiting=waiting_count,
                           completed=completed, cancelled=cancelled, earnings=earnings,
                           current=current, nxt=nxt)

@app.route("/dashboard/<action>", methods=["POST"])
def dashboard_action(action):
    if session.get("role") != "owner":
        return redirect(url_for("home"))

    day = datetime.now().strftime("%Y-%m-%d")
    db = get_db()
    current = db.execute("""SELECT id FROM bookings WHERE day = ? AND status = 'In service'
                            ORDER BY slot, token LIMIT 1""", (day,)).fetchone()
    nxt = db.execute("""SELECT id FROM bookings WHERE day = ? AND status = 'Waiting'
                        ORDER BY slot, token LIMIT 1""", (day,)).fetchone()

    if action == "next":
        if nxt and not current:
            db.execute("UPDATE bookings SET status = 'In service' WHERE id = ?", (nxt[0],))
    elif action == "complete":
        if current:
            db.execute("UPDATE bookings SET status = 'Completed' WHERE id = ?", (current[0],))
    elif action == "cancel":
        target = current or nxt
        if target:
            db.execute("UPDATE bookings SET status = 'Cancelled' WHERE id = ?", (target[0],))

    db.commit()
    db.close()
    return redirect(url_for("dashboard"))

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

create_tables()

if __name__ == "__main__":
    app.run(port=5001, debug=os.environ.get("DEBUG") == "1")
