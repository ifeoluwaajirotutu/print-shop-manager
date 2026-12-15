from functools import wraps
import os
import secrets
import sqlite3
from datetime import date

from flask import (Flask, render_template, request, redirect, url_for,
                   flash, session, abort, g)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

DATABASE = "printing_business.db"
STATUSES = ["Unstarted", "In Progress", "Ready", "Delivered"]

# ---------------------------------------------------------------------------
# ROLES: who is allowed to do what
#   owner      - everything, including adding/removing users
#   staff      - jobs (create, view, update status)
#   production - only the production queue (no prices, no phone numbers)
# ---------------------------------------------------------------------------
ROLES = ["owner", "staff", "production"]


def load_secret_key():
    """The secret key signs login cookies. It must be private and permanent.
    Use the SECRET_KEY environment variable if set, otherwise create a random
    key once and keep it in a file (which .gitignore keeps out of GitHub)."""
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    if not os.path.exists("secret_key.txt"):
        with open("secret_key.txt", "w") as f:
            f.write(secrets.token_hex(32))
    with open("secret_key.txt") as f:
        return f.read().strip()


app.secret_key = load_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_connection():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    connection = get_connection()
    connection.execute("""
        CREATE TABLE IF NOT EXISTS jobs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            job_description TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            price REAL NOT NULL,
            amount_paid REAL NOT NULL,
            deadline TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_by TEXT
        )
    """)
    # Older databases made before login existed lack the updated_by column.
    columns = [r["name"] for r in connection.execute("PRAGMA table_info(jobs)")]
    if "updated_by" not in columns:
        connection.execute("ALTER TABLE jobs ADD COLUMN updated_by TEXT")

    connection.execute("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.commit()
    connection.close()


def user_count():
    connection = get_connection()
    n = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    connection.close()
    return n


# ---------------------------------------------------------------------------
# Login, roles and CSRF protection
# ---------------------------------------------------------------------------
@app.before_request
def load_user_and_check_csrf():
    """Runs before every request."""
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        connection = get_connection()
        g.user = connection.execute(
            "SELECT * FROM users WHERE id = ? AND active = 1", (user_id,)
        ).fetchone()
        connection.close()
        if g.user is None:          # account was deactivated or deleted
            session.clear()

    # CSRF: every form submission must carry the secret token we gave the page.
    # This stops other websites from submitting forms on a logged-in user's behalf.
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, "Form expired. Go back, refresh the page and try again.")


@app.template_filter("naira")
def naira(value):
    """Format money as ₦1,234 (kobo shown only when there are any)."""
    value = float(value or 0)
    return "₦{:,.0f}".format(value) if value == int(value) else "₦{:,.2f}".format(value)


@app.context_processor
def inject_globals():
    """Makes `user` and `csrf_token` available inside every template."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return {"user": g.get("user"), "csrf_token": session["csrf_token"],
            "today": date.today().isoformat(),
            "page": request.endpoint}


def login_required(*allowed_roles):
    """Decorator: only signed-in users with one of the allowed roles get in."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                if user_count() == 0:
                    return redirect(url_for("setup"))
                return redirect(url_for("login"))
            if allowed_roles and g.user["role"] not in allowed_roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def home_for(role):
    """Where each role lands after login."""
    return url_for("queue") if role == "production" else url_for("home")


@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403,
                           message="You don't have permission to open this page."), 403


@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html", code=400,
                           message=getattr(e, "description", "Bad request.")), 400


# ---------------------------------------------------------------------------
# First-time setup, login, logout
# ---------------------------------------------------------------------------
@app.route("/setup", methods=["GET", "POST"])
def setup():
    """Only works while there are NO users. Creates the first owner account."""
    if user_count() > 0:
        return redirect(url_for("login"))

    if request.method == "POST":
        username = request.form["username"].strip().lower()
        full_name = request.form["full_name"].strip()
        password = request.form["password"]
        if not username or not full_name or len(password) < 8:
            flash("Fill in every field. Password must be at least 8 characters.", "error")
            return redirect(url_for("setup"))
        connection = get_connection()
        try:
            connection.execute(
                "INSERT INTO users (username, full_name, password_hash, role) VALUES (?,?,?,?)",
                (username, full_name, generate_password_hash(password), "owner"),
            )
            connection.commit()
        finally:
            connection.close()
        flash("Owner account created. Please sign in.", "success")
        return redirect(url_for("login"))

    return render_template("setup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if user_count() == 0:
        return redirect(url_for("setup"))

    if request.method == "POST":
        username = request.form["username"].strip().lower()
        password = request.form["password"]

        connection = get_connection()
        found = connection.execute(
            "SELECT * FROM users WHERE username = ? AND active = 1", (username,)
        ).fetchone()
        connection.close()

        # Same message for "no such user" and "wrong password" on purpose.
        if found is None or not check_password_hash(found["password_hash"], password):
            flash("Wrong username or password.", "error")
            return redirect(url_for("login"))

        session.clear()                     # fresh session on login
        session["user_id"] = found["id"]
        session["csrf_token"] = secrets.token_hex(16)
        return redirect(home_for(found["role"]))

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Dashboard and jobs (owner + staff)
# ---------------------------------------------------------------------------
@app.route("/")
@login_required("owner", "staff", "production")
def home():
    if g.user["role"] == "production":
        return redirect(url_for("queue"))

    connection = get_connection()
    active_jobs = connection.execute(
        "SELECT COUNT(*) FROM jobs WHERE status IN ('Unstarted', 'In Progress')"
    ).fetchone()[0]
    ready_jobs = connection.execute(
        "SELECT COUNT(*) FROM jobs WHERE status = 'Ready'"
    ).fetchone()[0]
    overdue_jobs = connection.execute(
        """SELECT COUNT(*) FROM jobs
           WHERE status IN ('Unstarted', 'In Progress') AND deadline < date('now')"""
    ).fetchone()[0]
    owed = None
    if g.user["role"] == "owner":       # money figures are for the owner only
        owed = connection.execute(
            "SELECT COALESCE(SUM(price - amount_paid), 0) FROM jobs"
        ).fetchone()[0]
    connection.close()

    return render_template("index.html", active_jobs=active_jobs,
                           ready_jobs=ready_jobs, overdue_jobs=overdue_jobs,
                           owed=owed)


@app.route("/new-job")
@login_required("owner", "staff")
def new_job():
    return render_template("new_job.html", statuses=STATUSES)


@app.route("/create-job", methods=["POST"])
@login_required("owner", "staff")
def create_job():
    try:
        customer_name = request.form["customer_name"].strip()
        phone = request.form["phone"].strip()
        job_description = request.form["job_description"].strip()
        quantity = int(request.form["quantity"])
        price = float(request.form["price"])
        amount_paid = float(request.form["amount_paid"])
        deadline = request.form["deadline"]
        status = request.form["status"]
    except (KeyError, ValueError):
        flash("Please check the form: a number field has invalid data.", "error")
        return redirect(url_for("new_job"))

    if quantity < 1 or price < 0 or amount_paid < 0:
        flash("Quantity must be at least 1 and money cannot be negative.", "error")
        return redirect(url_for("new_job"))
    if amount_paid > price:
        flash("Amount paid cannot be more than the price.", "error")
        return redirect(url_for("new_job"))
    if status not in STATUSES:
        flash("Invalid status.", "error")
        return redirect(url_for("new_job"))

    connection = get_connection()
    connection.execute(
        """INSERT INTO jobs
           (customer_name, phone, job_description, quantity,
            price, amount_paid, deadline, status, updated_by)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (customer_name, phone, job_description, quantity,
         price, amount_paid, deadline, status, g.user["full_name"]),
    )
    connection.commit()
    connection.close()

    flash(f"Job for {customer_name} saved.", "success")
    return redirect(url_for("view_jobs"))


@app.route("/jobs")
@login_required("owner", "staff")
def view_jobs():
    status_filter = request.args.get("status")
    connection = get_connection()
    if status_filter in STATUSES:
        jobs = connection.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY deadline",
            (status_filter,)).fetchall()
    else:
        status_filter = None
        jobs = connection.execute("SELECT * FROM jobs ORDER BY deadline").fetchall()
    connection.close()
    return render_template("jobs.html", jobs=jobs, statuses=STATUSES,
                           status_filter=status_filter)


@app.route("/update-status/<int:job_id>", methods=["POST"])
@login_required("owner", "staff", "production")
def update_status(job_id):
    new_status = request.form["status"]
    if new_status not in STATUSES:
        flash("Invalid status.", "error")
        return redirect(url_for("view_jobs"))

    # Production staff can move a job along the production line but
    # cannot mark it Delivered (that is a customer hand-over, done by staff).
    if g.user["role"] == "production" and new_status == "Delivered":
        abort(403)

    connection = get_connection()
    connection.execute(
        """UPDATE jobs SET status = ?, updated_at = CURRENT_TIMESTAMP,
           updated_by = ? WHERE id = ?""",
        (new_status, g.user["full_name"], job_id),
    )
    connection.commit()
    connection.close()

    flash(f"Job #{job_id} marked as {new_status}.", "success")
    return redirect(request.referrer or home_for(g.user["role"]))


# ---------------------------------------------------------------------------
# Production queue: what has to be printed. No prices, no phone numbers.
# ---------------------------------------------------------------------------
@app.route("/queue")
@login_required("owner", "staff", "production")
def queue():
    connection = get_connection()
    jobs = connection.execute(
        """SELECT id, customer_name, job_description, quantity, deadline,
                  status, updated_by, updated_at
           FROM jobs WHERE status IN ('Unstarted', 'In Progress')
           ORDER BY deadline"""
    ).fetchall()
    connection.close()
    return render_template("queue.html", jobs=jobs, statuses=STATUSES[:3])


# ---------------------------------------------------------------------------
# User management (owner only)
# ---------------------------------------------------------------------------
@app.route("/users")
@login_required("owner")
def users():
    connection = get_connection()
    all_users = connection.execute(
        "SELECT * FROM users ORDER BY role, full_name").fetchall()
    connection.close()
    return render_template("users.html", users=all_users, roles=ROLES)


@app.route("/users/add", methods=["POST"])
@login_required("owner")
def add_user():
    username = request.form["username"].strip().lower()
    full_name = request.form["full_name"].strip()
    password = request.form["password"]
    role = request.form["role"]

    if not username or not full_name or role not in ROLES or len(password) < 8:
        flash("Fill in every field. Password must be at least 8 characters.", "error")
        return redirect(url_for("users"))
    connection = get_connection()
    try:
        connection.execute(
            "INSERT INTO users (username, full_name, password_hash, role) VALUES (?,?,?,?)",
            (username, full_name, generate_password_hash(password), role))
        connection.commit()
    except sqlite3.IntegrityError:
        flash("That username is already taken.", "error")
        return redirect(url_for("users"))
    finally:
        connection.close()     # always runs, even after an error

    flash(f"Account created for {full_name}.", "success")
    return redirect(url_for("users"))


@app.route("/users/<int:user_id>/toggle", methods=["POST"])
@login_required("owner")
def toggle_user(user_id):
    if user_id == g.user["id"]:
        flash("You can't deactivate your own account.", "error")
        return redirect(url_for("users"))
    connection = get_connection()
    connection.execute(
        "UPDATE users SET active = 1 - active WHERE id = ?", (user_id,))
    connection.commit()
    connection.close()
    flash("Account updated.", "success")
    return redirect(url_for("users"))


@app.route("/users/<int:user_id>/password", methods=["POST"])
@login_required("owner")
def reset_password(user_id):
    password = request.form["password"]
    if len(password) < 8:
        flash("Password must be at least 8 characters.", "error")
        return redirect(url_for("users"))
    connection = get_connection()
    connection.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                       (generate_password_hash(password), user_id))
    connection.commit()
    connection.close()
    flash("Password changed.", "success")
    return redirect(url_for("users"))


if __name__ == "__main__":
    init_db()
    # debug is OFF by default: debug mode on a network exposes a remote
    # code-execution console. Turn on only while developing: FLASK_DEBUG=1
    app.run(host="0.0.0.0", port=5000,
            debug=os.environ.get("FLASK_DEBUG") == "1")
