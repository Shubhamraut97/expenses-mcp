from fastmcp import FastMCP
import os
import psycopg2
from psycopg2.extras import RealDictCursor
import datetime
import csv
from io import StringIO
from dotenv import load_dotenv

load_dotenv()

DB_CONFIG = {
    "dbname": os.getenv("PG_DB", "expenses"),
    "user": os.getenv("PG_USER", "postgres"),
    "password": os.getenv("PG_PASSWORD", "secret"),
    "host": os.getenv("PG_HOST", "localhost"),
    "port": os.getenv("PG_PORT", "5432"),
}

CATEGORIES_PATH = os.path.join(os.path.dirname(__file__), "categories.json")

mcp = FastMCP("ExpenseTracker")

def get_conn():
    """Get a new database connection."""
    return psycopg2.connect(**DB_CONFIG, cursor_factory=RealDictCursor)


def init_db():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS expenses(
                    id SERIAL PRIMARY KEY,
                    date DATE NOT NULL,
                    amount NUMERIC(10,2) NOT NULL,
                    category TEXT NOT NULL,
                    subcategory TEXT DEFAULT '',
                    note TEXT DEFAULT ''
                )
            """)
        conn.commit()

init_db()



@mcp.tool()
def add_expense(date, amount, category, subcategory="", note=""):
    '''Add a new expense entry to the database.'''
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO expenses(date, amount, category, subcategory, note) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (date, amount, category, subcategory, note)
            )
            new_id = cur.fetchone()["id"]
        conn.commit()
        return {"status": "ok", "id": new_id}

@mcp.tool()
def list_expenses(start_date, end_date):
    '''List expense entries within an inclusive date range.'''
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, date, amount, category, subcategory, note
                FROM expenses
                WHERE date BETWEEN %s AND %s
                ORDER BY id ASC
                """,
                (start_date, end_date)
            )
            return cur.fetchall()

@mcp.tool()
def summarize(start_date, end_date, category=None):
    '''Summarize expenses by category within an inclusive date range.'''
    with get_conn() as conn:
        with conn.cursor() as cur:
            query = """
                SELECT category, SUM(amount)::numeric(10,2) AS total_amount
                FROM expenses
                WHERE date BETWEEN %s AND %s
            """
            params = [start_date, end_date]

            if category:
                query += " AND category = %s"
                params.append(category)

            query += " GROUP BY category ORDER BY category ASC"

            cur.execute(query, params)
            return cur.fetchall()

@mcp.tool()
def monthly_summary(year: int, month: int):
    '''Summarize expenses for a given month.'''
    start_date = datetime.date(year, month, 1)
    # First day of next month
    next_month = datetime.date(year + (month == 12), (month % 12) + 1, 1)
    end_date = next_month - datetime.timedelta(days=1)
    return summarize(start_date.isoformat(), end_date.isoformat())

@mcp.tool()
def get_expense(expense_id: int):
    '''Fetch a single expense by ID.'''
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, date, amount, category, subcategory, note FROM expenses WHERE id = %s",
                (expense_id,)
            )
            row = cur.fetchone()
            return row if row else {"error": "not found"}

@mcp.tool()
def update_expense(expense_id: int, date=None, amount=None, category=None, subcategory=None, note=None):
    '''Update fields of an existing expense entry. Only provided fields will be updated.'''
    updates, params = [], []
    if date:
        updates.append("date = %s")
        params.append(date)
    if amount:
        updates.append("amount = %s")
        params.append(amount)
    if category:
        updates.append("category = %s")
        params.append(category)
    if subcategory:
        updates.append("subcategory = %s")
        params.append(subcategory)
    if note:
        updates.append("note = %s")
        params.append(note)

    if not updates:
        return {"status": "no changes"}

    params.append(expense_id)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"UPDATE expenses SET {', '.join(updates)} WHERE id = %s", params)
        conn.commit()
        return {"status": "ok"}

@mcp.tool()
def delete_expense(expense_id: int):
    '''Delete an expense entry by its ID.'''
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM expenses WHERE id = %s", (expense_id,))
            deleted = cur.rowcount
        conn.commit()
        return {"status": "ok", "deleted": deleted}

@mcp.tool()
def export_expenses(start_date, end_date):
    '''Export expenses in CSV format for a date range.'''
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, date, amount, category, subcategory, note
                FROM expenses
                WHERE date BETWEEN %s AND %s
                ORDER BY date ASC
                """,
                (start_date, end_date)
            )
            rows = cur.fetchall()
            if not rows:
                return {"mime_type": "text/csv", "content": ""}

            output = StringIO()
            writer = csv.DictWriter(output, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
            return {"mime_type": "text/csv", "content": output.getvalue()}


@mcp.resource("expense://categories", mime_type="application/json")
def categories():
    '''Load categories from local JSON file.'''
    with open(CATEGORIES_PATH, "r", encoding="utf-8") as f:
        return f.read()

if __name__ == "__main__":
    mcp.run()
