"""Shared, transaction-safe trip storage. Secrets stay on the Streamlit server."""
import copy
import hashlib
import json
import uuid
from pathlib import Path

SEED = json.loads((Path(__file__).parent / "seed.json").read_text(encoding="utf-8"))

def uid():
    return uuid.uuid4().hex

def initial():
    return {
        "trip": {}, "packing": {k: [{"id": uid(), "t": t, "done": False} for t in items] for k, items in SEED["groups"]["packing"].items()},
        "shopping": {k: [{"id": uid(), "t": t, "done": False} for t in items] for k, items in SEED["groups"]["shopping"].items()},
        "saved": [], "plan": [], "expenses": [], "budget": 0.0, "currency": "EUR", "notes": ""
    }

def plan_key(token):
    return hashlib.sha256(token.encode()).hexdigest()

class SheetsStore:
    """Compare-and-swap updates through a locked, private Apps Script endpoint."""
    def __init__(self, url, api_key):
        import re
        if not re.fullmatch(r"https://script.google.com/macros/s/[A-Za-z0-9_-]+/exec", url):
            raise ValueError("Invalid Apps Script deployment URL")
        if not isinstance(api_key, str) or len(api_key) < 32 or api_key.startswith("REPLACE"):
            raise ValueError("Invalid API key")
        self.url = url
        self.api_key = api_key

    def request(self, action, **payload):
        import requests
        response = requests.post(self.url, json={"api_key": self.api_key, "action": action, **payload}, timeout=(10, 40))
        response.raise_for_status()
        result = response.json()
        if result.get("status") not in ("ok", "conflict"):
            raise RuntimeError("Storage request failed")
        if not isinstance(result.get("data"), dict) or not isinstance(result.get("revision"), int):
            raise RuntimeError("Invalid storage response")
        return result

    def read(self):
        result = self.request("read", initial=initial())
        return result["data"], result["revision"]

    def change(self, update):
        data, revision = self.read()
        # If someone else committed before our write, rerun only our mutation
        # on the freshest data rather than replacing their changes.
        for _ in range(5):
            proposed = update(copy.deepcopy(data))
            result = self.request("cas", expected=revision, data=proposed)
            if result["status"] == "ok":
                return result["data"], result["revision"]
            data, revision = result["data"], result["revision"]
        raise RuntimeError("Too many concurrent changes. Refresh and retry.")

class DemoStore:
    def __init__(self, session):
        self.session = session
        if "demo_data" not in session:
            session["demo_data"] = initial()
            session["demo_revision"] = 0

    def read(self):
        return copy.deepcopy(self.session["demo_data"]), self.session["demo_revision"]

    def change(self, update):
        data = update(copy.deepcopy(self.session["demo_data"]))
        self.session["demo_data"] = data
        self.session["demo_revision"] += 1
        return self.read()

def update_fields(data, values, previous):
    """Merge fields changed in the form, preserving edits by other participants."""
    for key, value in values.items():
        if value != previous.get(key, ""):
            data["trip"][key] = value
    return data

def set_item(data, kind, category, item_id, done):
    for item in data[kind][category]:
        if item["id"] == item_id:
            item["done"] = done
            break
    return data

def add_item(data, kind, category, text):
    data[kind][category].append({"id": uid(), "t": text, "done": False})
    return data

def remove_item(data, kind, category, item_id):
    data[kind][category] = [x for x in data[kind][category] if x["id"] != item_id]
    return data

def set_favorite(data, name, selected):
    if selected and name not in data["saved"]:
        data["saved"].append(name)
    elif not selected:
        data["saved"] = [x for x in data["saved"] if x != name]
    return data

def append_record(data, group, record):
    data[group].append({"id": uid(), **record})
    return data

def delete_record(data, group, record_id):
    data[group] = [x for x in data[group] if x["id"] != record_id]
    return data

def replace_record(data, group, record_id, record, previous):
    for row in data[group]:
        if row["id"] == record_id:
            for field, value in record.items():
                if value != previous.get(field):
                    row[field] = value
            break
    return data

def set_top(data, **values):
    data.update(values)
    return data

def import_plan(obj):
    """Validate backup data from the earlier app or this Streamlit app."""
    if not isinstance(obj, dict):
        raise ValueError("Invalid backup")
    out = initial()
    trip = obj.get("trip", {})
    if not isinstance(trip, dict):
        raise ValueError("Invalid trip")
    out["trip"] = {str(k): str(v)[:1000] for k, v in trip.items() if isinstance(v, (str, int, float))}
    for kind in ("packing", "shopping"):
        groups = obj.get(kind)
        if not isinstance(groups, dict) or len(groups) > 40:
            raise ValueError("Invalid checklist")
        out[kind] = {}
        for category, items in groups.items():
            if not isinstance(items, list) or len(items) > 500:
                raise ValueError("Invalid checklist")
            out[kind][str(category)[:100]] = [{"id": uid(), "t": str(x["t"])[:200], "done": bool(x.get("done"))} for x in items if isinstance(x, dict) and "t" in x]
    known = {x[0] for x in SEED["places"]}
    out["saved"] = [x for x in obj.get("saved", []) if isinstance(x, str) and x in known]
    out["plan"] = [{"id": uid(), "date": str(x.get("date", ""))[:10], "title": str(x.get("title", ""))[:200], "detail": str(x.get("detail", ""))[:3000]} for x in obj.get("plan", []) if isinstance(x, dict)][:500]
    import math
    for x in obj.get("expenses", [])[:500]:
        amount = float(x.get("amount", 0))
        if not math.isfinite(amount) or not 0 <= amount <= 1e12:
            raise ValueError("Invalid amount")
        out["expenses"].append({"id": uid(), "title": str(x.get("title", ""))[:200], "cat": str(x.get("cat", ""))[:100], "amount": amount})
    amount = float(obj.get("budget", 0))
    if not math.isfinite(amount) or not 0 <= amount <= 1e12:
        raise ValueError("Invalid budget")
    out["budget"] = amount
    out["currency"] = obj.get("currency") if obj.get("currency") in ("EUR", "RUB", "USD", "VND") else "EUR"
    out["notes"] = str(obj.get("notes", ""))[:20000]
    return out
