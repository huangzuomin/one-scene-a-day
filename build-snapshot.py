#!/usr/bin/env python3
"""Build the yi-ri-yi-mu-zong-lan saveSnapshot payload from disk sources."""
import json, os, re
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

BASE = os.path.expanduser("~/workspace/one-scene-a-day")

with open(f"{BASE}/topics/topics.json", encoding="utf-8") as f:
    topics_doc = json.load(f)
with open(f"{BASE}/state/budget-ledger.json", encoding="utf-8") as f:
    ledger = json.load(f)

topics = topics_doc["topics"]
source_updated = topics_doc["updated"]

def load_eval(proj):
    p = f"{BASE}/projects/{proj}/evaluation.json"
    if proj and os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None

def load_status(proj):
    p = f"{BASE}/projects/{proj}/status.json"
    if proj and os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None

def ai_score(ev):
    if not ev:
        return None
    if ev.get("average_score") is not None:
        return float(ev["average_score"])
    scores = ev.get("scores") or {}
    if scores.get("average") is not None:
        return float(scores["average"])
    ai = ev.get("ai_scores") or {}
    dims = [v for k, v in ai.items() if k != "average" and isinstance(v, (int, float))]
    if not dims:
        return None
    mean = Fraction(sum(Fraction(Decimal(str(v))) for v in dims), len(dims))
    return float(Decimal(mean.numerator) / Decimal(mean.denominator)) if False else float(
        (Decimal(mean.numerator) / Decimal(mean.denominator)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP))

def human_fields(ev, topic):
    rating, result = None, None
    hr = (ev or {}).get("human_rating")
    if isinstance(hr, dict):
        rating, result = hr.get("rating"), hr.get("result")
    elif isinstance(hr, str):
        rating = hr
    if result is None:
        rt = topic.get("result") or ""
        if "精选" in rt or "喜欢" in rt:
            result = "selected"
        elif "失败" in rt:
            result = "rejected"
    return rating, result

def film_status(topic, proj):
    """Derive from project files: video presence + status.json failure record."""
    has_video = bool(proj) and os.path.exists(f"{BASE}/projects/{proj}/video.mp4")
    if has_video:
        return "film"
    st = load_status(proj) or {}
    blob = json.dumps(st, ensure_ascii=False)
    if st.get("status") == "failed" and ("12023" in blob or "版权" in blob):
        return "rejected"
    if "错误码 5" in blob or "积分不足" in blob:
        return "no_film"
    if st.get("status") == "generating" and ("问卷" in blob or "questionnaire" in blob):
        return "pending_retrieval"
    return "film" if has_video else "no_film"

films = []
pool = []
for t in topics:
    status = t["status"]
    if status == "used":
        proj = t.get("project") or t.get("project_folder")
        ev = load_eval(proj)
        rating, result = human_fields(ev, t)
        films.append({
            "topicId": t["id"],
            "title": t["title"],
            "event": t["event"],
            "year": t["year"],
            "tag": t["tag"],
            "usedDate": t.get("used_date"),
            "project": proj,
            "aiScore": ai_score(ev),
            "humanRating": rating,
            "humanResult": result,
            "filmStatus": film_status(t, proj),
            "resultText": t.get("result"),
        })
    elif status in ("approved", "candidate", "blocked"):
        pool.append({
            "topicId": t["id"],
            "title": t["title"],
            "event": t["event"],
            "year": t["year"],
            "tag": t["tag"],
            "potential": t.get("potential"),
            "status": status,
            "recommend": t.get("recommend"),
            "pitch": t.get("pitch"),
            "proposedDate": t.get("proposed_date"),
            "reason": t.get("reason") or t.get("blocked_reason"),
        })

films.sort(key=lambda x: x["usedDate"] or "", reverse=True)
pool.sort(key=lambda x: x["topicId"])

credit_days = []
for date in sorted(ledger["days"], reverse=True):
    d = ledger["days"][date]
    est = d.get("credit_estimate", d.get("credits_spent_estimate"))
    credit_days.append({
        "date": date,
        "generations": d["generations"],
        "creditEstimate": est if est is not None else None,
        "note": (d.get("note") or "")[:220],
    })

# newest weekly report
insights = sorted(f for f in os.listdir(f"{BASE}/insights") if re.match(r"\d{4}-W\d+\.md$", f))
latest_stem = insights[-1][:-3]  # e.g. 2026-W47
with open(f"{BASE}/insights/{insights[-1]}", encoding="utf-8") as f:
    w47 = f.read()
week_spent = int(re.search(r"积分消耗 \*\*(\d+) 分\*\*", w47).group(1))

# newest months entry
month_key = sorted(ledger["months"])[-1]
month = ledger["months"][month_key]
cp = ledger["policy"]["credit_policy"]
# balanceActual: last confirmed actual balance. W45 confirmed the old cycle's
# actual balance was 0 (user-confirmed, ledger estimate voided); W47 confirms
# no newer actual balance (2320 only "应已到账", exact balance pending check).
balance_actual = 0

payload = {
    "films": films,
    "pool": pool,
    "creditDays": credit_days,
    "credits": {
        "monthlyGrant": cp["monthly_grant"],
        "dailyGift": cp["daily_gift"],
        "priceSd20": cp["per_video"]["sd20_15s"],
        "priceSd25": cp["per_video"]["sd25_15s"],
        "cycleLabel": month["cycle"],
        "cycleSubmissions": month["generations_so_far"],
        "cycleSpentEstimate": month["credits_spent_estimate"],
        "weekLabel": latest_stem,
        "weekSpent": week_spent,
        "balanceActual": balance_actual,
        "quotaUsed": month["upgrades_used"],
        "quotaTotal": month["upgrades_quota"],
    },
    "sourceUpdated": source_updated,
    "latestInsight": latest_stem,
}
out = os.path.expanduser("~/workspace/one-scene-a-day/snapshot-payload.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(payload, f, ensure_ascii=False, indent=1)
print(f"films={len(films)} pool={len(pool)} creditDays={len(credit_days)}")
print("special:", [(x['topicId'], x['filmStatus']) for x in films if x['filmStatus'] != 'film'])
print("credits:", json.dumps(payload["credits"], ensure_ascii=False))
print("sourceUpdated:", source_updated, "latestInsight:", latest_stem)
print("wrote", out)
