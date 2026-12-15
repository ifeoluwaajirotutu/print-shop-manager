# Dunamis Favour Global Prints: Print Shop Manager

A job-tracking and management system for a small branding and printing business, built for my mum's shop. It handles banners, printed merchandise and souvenirs, and large bulk orders such as election and party materials.

## The problem

Staff kept having to ask around to find out whether a customer's job was started, in progress or ready for pickup. Payments and deadlines were also hard to keep track of. This app puts everything in one place that anyone on the shop's network can open in a browser.

## Screenshots

Demo data only.

![Login](docs/login.png)
![Dashboard](docs/dashboard.png)
![Jobs page](docs/jobs.png)
![Production queue](docs/queue.png)

## Features so far

- **Login with roles** (owner, staff, production). Passwords are hashed, and forms are protected against CSRF
- **Role-based access:** only the owner sees money totals and manages accounts; production staff see only the print queue, with no prices or phone numbers
- **Production queue:** jobs waiting to be printed, most urgent first
- **Branded, mobile-friendly interface** in the shop's magenta and yellow, with overdue jobs flagged in red
- **Audit trail:** every job records who last changed it

- Create jobs with customer details, quantity, price, amount paid and deadline
- Track each job through **Unstarted → In Progress → Ready → Delivered**
- Staff update a job's status straight from the jobs table with one click
- Filter jobs by status; most urgent deadlines appear first
- See the balance owed on every job
- Dashboard showing active jobs, jobs ready for collection, overdue jobs and total money owed
- Basic validation (for example, payment cannot exceed the price)

## Tech stack

- Python 3
- Flask
- SQLite
- Werkzeug password hashing
- HTML and CSS (Jinja2 templates)

## Run it locally

1. Clone the repo:
   ```
   git clone https://github.com/ifeoluwaajirotutu/print-shop-manager.git
   cd print-shop-manager
   ```
2. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
3. Start the app:
   ```
   python app.py
   ```
4. Open `http://127.0.0.1:5000` in your browser. The first time, you'll be asked to create the **owner account**. Then add staff and production accounts from **Staff Accounts**.

The database and secret key are created automatically on first run.

Run the tests with `python test_app.py` (they use a temporary database).

To use it from other devices on the same Wi-Fi, open `http://<the-host-computer's-local-IP>:5000`.

## Project structure

```
app.py              Flask routes, login, roles and database logic
test_app.py         Automated tests (34 checks)
templates/          HTML pages (layout, dashboard, jobs, queue, login, users)
static/style.css    Styling
docs/               Screenshots
requirements.txt    Python dependencies
```

## Roles

| Role | Can do |
|---|---|
| Owner | Everything, including money totals and managing accounts |
| Staff | Create and view jobs, update status, view the queue |
| Production | View the queue and mark jobs In Progress or Ready |

## Roadmap

- [x] Job tracking and status updates
- [x] Staff login and role-based access
- [x] Production queue for authorised staff
- [ ] Artwork file uploads on the production queue
- [ ] Inventory: materials, stock in and out, low-stock alerts
- [ ] Accounting: invoices, receipts, expenses and reports
- [ ] Automatic database backups
- [ ] Customer notifications when a job is ready

## Notes

Customer data is never stored in this repository. The database file is excluded through `.gitignore`.
