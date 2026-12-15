"""Automated tests for the login, roles and job features.
Run with:  python test_app.py
Uses a temporary database, so your real data is never touched."""
import os
import re
import tempfile

import app as m

# Point the app at a throwaway database and key
tmp = tempfile.mkdtemp()
m.DATABASE = os.path.join(tmp, "test.db")
m.init_db()

failures = []


def check(name, condition):
    print(("PASS  " if condition else "FAIL  ") + name)
    if not condition:
        failures.append(name)


def new_client():
    return m.app.test_client()


def token(c, url):
    html = c.get(url).data.decode()
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def post(c, url, page, **data):
    """POST a form, fetching the CSRF token from `page` first."""
    data["csrf_token"] = token(c, page)
    return c.post(url, data=data, follow_redirects=True)


JOB = dict(customer_name="Party SAV", phone="0803", job_description="500 SAVs",
           quantity="500", price="100000", amount_paid="0",
           deadline="2030-01-01", status="Unstarted")

# ---- first-time setup -------------------------------------------------
c = new_client()
check("no users -> redirected to setup", c.get("/").headers["Location"].endswith("/setup"))
r = post(c, "/setup", "/setup", full_name="Mum", username="mum", password="short")
check("weak password rejected at setup", b"at least 8" in r.data)
r = post(c, "/setup", "/setup", full_name="Mum", username="mum", password="strongpass1")
check("owner account created", b"Owner account created" in r.data)
check("setup page closes after first user", new_client().get("/setup").status_code == 302)

# ---- security basics --------------------------------------------------
check("POST without CSRF token is blocked",
      new_client().post("/login", data={"username": "mum", "password": "strongpass1"}).status_code == 400)
r = post(c, "/login", "/login", username="mum", password="wrong")
check("wrong password rejected", b"Wrong username or password" in r.data)
r = post(c, "/login", "/login", username="MUM", password="strongpass1")
check("owner can sign in (username not case-sensitive)", b"where the shop stands" in r.data)
check("owner sees Staff Accounts and money owed", b"Staff Accounts" in r.data and b"Money owed" in r.data)

# ---- owner manages users ----------------------------------------------
for name, user, role in [("Ada Staff", "ada", "staff"), ("Tunde Printer", "tunde", "production")]:
    r = post(c, "/users/add", "/users", full_name=name, username=user, password="password123", role=role)
    check(f"owner adds a {role} account", b"Account created" in r.data)
r = post(c, "/users/add", "/users", full_name="Dup", username="ada", password="password123", role="staff")
check("duplicate username rejected", b"already taken" in r.data)
r = post(c, "/users/add", "/users", full_name="X", username="x", password="password123", role="superadmin")
check("invalid role rejected", b"Fill in every field" in r.data)

# ---- jobs --------------------------------------------------------------
check("owner creates a job", b"saved" in post(c, "/create-job", "/new-job", **JOB).data)
check("non-numeric quantity handled without crashing",
      b"invalid data" in post(c, "/create-job", "/new-job", **{**JOB, "quantity": "abc"}).data)
check("invalid status rejected",
      b"Invalid status" in post(c, "/create-job", "/new-job", **{**JOB, "status": "Hacked"}).data)
check("overpayment rejected",
      b"cannot be more" in post(c, "/create-job", "/new-job", **{**JOB, "amount_paid": "999999"}).data)

# ---- staff role --------------------------------------------------------
s = new_client()
post(s, "/login", "/login", username="ada", password="password123")
check("staff can open jobs", s.get("/jobs").status_code == 200)
check("staff dashboard hides money owed", b"Money owed" not in s.get("/").data)
check("staff blocked from user management", s.get("/users").status_code == 403)
check("staff menu hides Staff Accounts", b"Staff Accounts" not in s.get("/").data)

# ---- production role ---------------------------------------------------
p = new_client()
r = post(p, "/login", "/login", username="tunde", password="password123")
check("production lands on the queue", b"Production Queue" in r.data and b"where the shop stands" not in r.data)
q = p.get("/queue").data.decode()
check("queue shows the job but no price or phone",
      "500 SAVs" in q and "100,000" not in q and "0803" not in q)
for path in ("/jobs", "/new-job", "/users"):
    check(f"production blocked from {path}", p.get(path).status_code == 403)
check("production marks job In Progress",
      b"marked as In Progress" in post(p, "/update-status/1", "/queue", status="In Progress").data)
check("production cannot mark Delivered",
      b"permission" in post(p, "/update-status/1", "/queue", status="Delivered").data)
r = post(p, "/update-status/1", "/queue", status="Ready")
check("production marks Ready and the job leaves the queue",
      b"marked as Ready" in r.data and b"500 SAVs" not in p.get("/queue").data)
conn = m.get_connection()
check("who changed the job is recorded",
      conn.execute("SELECT updated_by FROM jobs WHERE id=1").fetchone()[0] == "Tunde Printer")
conn.close()

# ---- logged out / deactivation / logout ---------------------------------
check("logged-out visitor is sent to login", new_client().get("/jobs").headers["Location"].endswith("/login"))
check("owner deactivates staff", b"Account updated" in post(c, "/users/2/toggle", "/users").data)
check("deactivated user is signed out at once", s.get("/jobs").status_code == 302)
check("owner cannot deactivate themselves", b"own account" in post(c, "/users/1/toggle", "/users").data)
r = post(c, "/logout", "/users")
check("sign out works", b"signed out" in r.data and c.get("/jobs").status_code == 302)

print(f"\n{'ALL TESTS PASSED' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
raise SystemExit(1 if failures else 0)
