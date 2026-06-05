import io
import os
import re
from typing import Optional, List, Dict
from datetime import datetime, date
from collections import defaultdict
from flask import Flask, jsonify, render_template
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
import openpyxl

app = Flask(__name__)

# File IDs
FILE_MASTER     = "1dKiSTZiWgQjg5lH7C-xPHK6c32QwGoLt"   # Master data.xlsx
FILE_ORDER_ITEMS = "13mNr8HU99sVErMcR-tJ26gkJDZmPSY_s"  # Order items.xlsx
FILE_ORDERS     = "1WDgGmcQDW2DJmxZA8CTlg49SdTWEjQTI"   # Orders.xlsx

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
CREDENTIALS_PATH = os.path.join(os.path.dirname(__file__), "credentials", "service-account.json")


# ── Google Drive helpers ────────────────────────────────────────────────────

def get_drive_service():
    if not os.path.exists(CREDENTIALS_PATH):
        raise FileNotFoundError(
            f"Service account key not found at: {CREDENTIALS_PATH}\n"
            "Please place your service-account.json file in the credentials/ folder."
        )
    creds = service_account.Credentials.from_service_account_file(CREDENTIALS_PATH, scopes=SCOPES)
    return build("drive", "v3", credentials=creds)


def download_file_bytes(drive, file_id: str) -> bytes:
    meta = drive.files().get(fileId=file_id, fields="mimeType").execute()
    mime = meta.get("mimeType", "")
    if mime == "application/vnd.google-apps.spreadsheet":
        request = drive.files().export_media(
            fileId=file_id,
            mimeType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    else:
        request = drive.files().get_media(fileId=file_id)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue()


def read_sheet(file_bytes: bytes, sheet_name: str) -> List[Dict]:
    """Read a named worksheet and return list of dicts keyed by header."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    # Find sheet by name (case-insensitive partial match)
    target = None
    for name in wb.sheetnames:
        if sheet_name.lower() in name.lower():
            target = name
            break
    if target is None and wb.sheetnames:
        target = wb.sheetnames[0]

    ws = wb[target]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()

    if len(rows) < 2:
        return []

    headers = [str(c).strip() if c is not None else f"col_{i}" for i, c in enumerate(rows[0])]
    records = []
    for row in rows[1:]:
        if not any(c is not None and str(c).strip() != "" for c in row):
            continue
        row = list(row) + [None] * max(0, len(headers) - len(row))
        records.append({headers[i]: row[i] for i in range(len(headers))})
    return records


def str_val(v) -> str:
    return str(v).strip() if v is not None else ""


def num_val(v) -> float:
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    cleaned = re.sub(r"[^\d.\-]", "", str(v))
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def date_val(v) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d",
                "%Y-%m-%dT%H:%M:%S", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


# ── Data loading & joining ──────────────────────────────────────────────────

def load_all_data():
    drive = get_drive_service()

    master_bytes      = download_file_bytes(drive, FILE_MASTER)
    order_items_bytes = download_file_bytes(drive, FILE_ORDER_ITEMS)
    orders_bytes      = download_file_bytes(drive, FILE_ORDERS)

    # --- Lookup tables ---
    customers_raw = read_sheet(master_bytes, "Customer")
    staff_raw     = read_sheet(master_bytes, "Sales staff")
    products_raw  = read_sheet(master_bytes, "Product")

    # customer_id → display name (prefer Restaurant_Name, fall back to FirstName+LastName)
    customer_map: Dict[str, str] = {}
    customer_type: Dict[str, str] = {}
    for row in customers_raw:
        cid = str_val(row.get("Customer_ID"))
        if not cid:
            continue
        name = str_val(row.get("Restaurant_Name")) or (
            str_val(row.get("FirstName")) + " " + str_val(row.get("LastName"))
        ).strip()
        customer_map[cid] = name or cid
        customer_type[cid] = str_val(row.get("RestaurantType"))

    # staff_id → staff name
    staff_map: Dict[str, str] = {}
    staff_position: Dict[str, str] = {}
    for row in staff_raw:
        sid = str_val(row.get("Staff_ID"))
        if not sid:
            continue
        staff_map[sid] = str_val(row.get("Staff_Name")) or sid
        staff_position[sid] = str_val(row.get("Position"))

    # product_id → name, type
    product_name_map: Dict[str, str] = {}
    product_type_map: Dict[str, str] = {}
    product_price_map: Dict[str, float] = {}
    for row in products_raw:
        pid = str_val(row.get("Product_ID"))
        if not pid:
            continue
        product_name_map[pid] = str_val(row.get("Product_Name")) or pid
        product_type_map[pid] = str_val(row.get("Product_Type"))
        product_price_map[pid] = num_val(row.get("Unit_Price"))

    # --- Orders (header) ---
    orders_raw = read_sheet(orders_bytes, "Order")
    order_map: Dict[str, Dict] = {}
    for row in orders_raw:
        oid = str_val(row.get("Order_ID"))
        if not oid:
            continue
        order_map[oid] = {
            "order_date":   date_val(row.get("Order_Date")),
            "customer_id":  str_val(row.get("Customer_ID")),
            "staff_id":     str_val(row.get("Staff_ID")),
            "total_amount": num_val(row.get("Total_Amount")),
        }

    # --- Order items (fact table) ---
    items_raw = read_sheet(order_items_bytes, "Sheet1")
    records: List[Dict] = []
    for row in items_raw:
        order_id  = str_val(row.get("Order_ID"))
        product_id = str_val(row.get("Product_ID"))
        qty        = num_val(row.get("Quantity")) or 1
        item_total = num_val(row.get("Item_Total"))
        unit_price = num_val(row.get("Unit_Price"))
        discount   = num_val(row.get("Discount_Amount"))

        order_info = order_map.get(order_id, {})
        customer_id = order_info.get("customer_id", "")
        staff_id    = order_info.get("staff_id", "")

        records.append({
            "order_id":    order_id,
            "date":        order_info.get("order_date"),
            "customer_id": customer_id,
            "customer":    customer_map.get(customer_id, customer_id) if customer_id else None,
            "restaurant_type": customer_type.get(customer_id, ""),
            "staff_id":    staff_id,
            "staff":       staff_map.get(staff_id, staff_id) if staff_id else None,
            "staff_position": staff_position.get(staff_id, ""),
            "product_id":  product_id,
            "product":     product_name_map.get(product_id, product_id) if product_id else None,
            "category":    product_type_map.get(product_id, ""),
            "quantity":    qty,
            "unit_price":  unit_price,
            "discount":    discount,
            "revenue":     item_total,
        })

    return records


# ── Metrics computation ─────────────────────────────────────────────────────

def compute_metrics(records: List[Dict]) -> Dict:
    customer_revenue  = defaultdict(float)
    product_revenue   = defaultdict(float)
    product_qty       = defaultdict(float)
    staff_revenue     = defaultdict(float)
    staff_orders      = defaultdict(int)
    monthly_revenue   = defaultdict(float)
    category_revenue  = defaultdict(float)
    restaurant_revenue = defaultdict(float)
    channel_data      = defaultdict(float)

    total_revenue = 0.0
    total_orders_set = set()

    for r in records:
        rev = r["revenue"]
        total_revenue += rev
        if r["order_id"]:
            total_orders_set.add(r["order_id"])

        if r["customer"]:
            customer_revenue[r["customer"]] += rev
        if r["product"]:
            product_revenue[r["product"]] += rev
            product_qty[r["product"]] += r["quantity"]
        if r["staff"]:
            staff_revenue[r["staff"]] += rev
            staff_orders[r["staff"]] += 1
        if r["date"]:
            monthly_revenue[r["date"].strftime("%Y-%m")] += rev
        if r["category"]:
            category_revenue[r["category"]] += rev
        if r["restaurant_type"]:
            restaurant_revenue[r["restaurant_type"]] += rev

    total_orders = len(total_orders_set)

    def top_n(d, n=10):
        return sorted(d.items(), key=lambda x: x[1], reverse=True)[:n]

    monthly_sorted = sorted(monthly_revenue.items())
    monthly_labels = [m for m, _ in monthly_sorted]
    monthly_values = [round(v, 2) for _, v in monthly_sorted]

    mom_growth = []
    for i, (_, v) in enumerate(monthly_sorted):
        if i == 0 or monthly_sorted[i - 1][1] == 0:
            mom_growth.append(None)
        else:
            g = round((v - monthly_sorted[i - 1][1]) / monthly_sorted[i - 1][1] * 100, 1)
            mom_growth.append(g)

    top_staff = []
    for name, rev in top_n(staff_revenue, 10):
        top_staff.append({
            "name": name,
            "revenue": round(rev, 2),
            "orders": staff_orders[name],
            "avg_order": round(rev / staff_orders[name], 2) if staff_orders[name] else 0,
        })

    top_products = []
    for name, rev in top_n(product_revenue, 10):
        top_products.append({
            "name": name,
            "revenue": round(rev, 2),
            "quantity": round(product_qty.get(name, 0), 2),
        })

    return {
        "summary": {
            "total_revenue": round(total_revenue, 2),
            "total_orders": total_orders,
            "unique_customers": len(customer_revenue),
            "unique_products": len(product_revenue),
            "unique_staff": len(staff_revenue),
            "avg_order_value": round(total_revenue / total_orders, 2) if total_orders else 0,
        },
        "top_customers":  [{"name": n, "revenue": round(v, 2)} for n, v in top_n(customer_revenue, 10)],
        "top_products":   top_products,
        "top_staff":      top_staff,
        "monthly_trend":  {"labels": monthly_labels, "revenue": monthly_values, "mom_growth": mom_growth},
        "category_breakdown": [{"name": n, "revenue": round(v, 2)} for n, v in top_n(category_revenue, 8)],
        "restaurant_type_breakdown": [{"name": n, "revenue": round(v, 2)} for n, v in top_n(restaurant_revenue, 8)],
    }


# ── Flask routes ────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("dashboard.html")


@app.route("/api/dashboard")
def api_dashboard():
    try:
        records = load_all_data()
        metrics = compute_metrics(records)
        metrics["record_count"] = len(records)
        return jsonify({"status": "ok", "data": metrics})
    except FileNotFoundError as e:
        return jsonify({"status": "error", "message": str(e)}), 503
    except Exception as e:
        import traceback
        return jsonify({"status": "error", "message": str(e), "trace": traceback.format_exc()}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
