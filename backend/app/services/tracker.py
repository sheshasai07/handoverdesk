"""Predefined, parameterized tracker reports with distinct incident counts."""

from datetime import datetime, timezone

from .common import actor, departments, require_range, rows


def _department(connection, department_code):
    if department_code is None:
        return "", []
    departments(connection, [department_code])
    return " AND EXISTS(SELECT 1 FROM incident_departments d WHERE d.incident_id=i.id AND d.department_code=?)", [department_code]


def incident_summary(connection, actor_id, start, end, department_code=None):
    actor(connection, actor_id, admin=True)
    require_range(start, end)
    clause, extra = _department(connection, department_code)
    created = connection.execute("SELECT count(*) FROM incidents i WHERE i.created_at>=? AND i.created_at<?" + clause, (start, end, *extra)).fetchone()[0]
    completed = connection.execute("SELECT count(*) FROM incidents i WHERE i.completed_at>=? AND i.completed_at<?" + clause, (start, end, *extra)).fetchone()[0]
    by_status = {status: 0 for status in ("open", "in_progress", "completed")}
    for status, count in connection.execute("SELECT i.status,count(*) FROM incidents i WHERE i.created_at>=? AND i.created_at<?" + clause + " GROUP BY i.status", (start, end, *extra)):
        by_status[status] = count
    return {"created": created, "completed": completed, "by_status": by_status}


def incident_timeseries(connection, actor_id, start, end, bucket="day", department_code=None):
    actor(connection, actor_id, admin=True)
    require_range(start, end)
    if bucket not in ("day", "month"):
        raise ValueError("bucket must be day or month")
    clause, extra = _department(connection, department_code)
    expression = "substr(i.{field},1," + ("10" if bucket == "day" else "7") + ")"
    series = {}
    for label, field in (("created", "created_at"), ("completed", "completed_at")):
        sql = "SELECT " + expression.format(field=field) + " AS bucket,count(*) AS total FROM incidents i WHERE i." + field + ">=? AND i." + field + "<?" + clause + " GROUP BY bucket ORDER BY bucket"
        for item in rows(connection.execute(sql, (start, end, *extra))):
            series.setdefault(item["bucket"], {"bucket": item["bucket"], "created": 0, "completed": 0})[label] = item["total"]
    return [series[key] for key in sorted(series)]


def person_activity(connection, actor_id, user_id, start=None, end=None):
    user = actor(connection, actor_id)
    if actor_id != user_id and user["role"] != "admin":
        raise PermissionError("Only self or admin can read person activity")
    if end is None:
        end = datetime.now(timezone.utc).strftime("%Y-%m-01T00:00:00.000Z")
        year, month = map(int, end[:7].split("-"))
        month += 1
        if month == 13:
            year, month = year + 1, 1
        end = f"{year:04d}-{month:02d}-01T00:00:00.000Z"
    if start is None:
        year, month = map(int, end[:7].split("-"))
        month -= 6
        while month <= 0:
            year, month = year - 1, month + 12
        start = f"{year:04d}-{month:02d}-01T00:00:00.000Z"
    require_range(start, end)
    assigned = connection.execute("SELECT count(DISTINCT i.id) FROM incidents i WHERE i.owner_user_id=? AND i.assigned_at>=? AND i.assigned_at<?", (user_id, start, end)).fetchone()[0]
    helped = connection.execute("SELECT count(DISTINCT i.id) FROM incidents i JOIN incident_team t ON t.incident_id=i.id WHERE t.user_id=? AND t.added_at>=? AND t.added_at<?", (user_id, start, end)).fetchone()[0]
    resolved = connection.execute("SELECT count(DISTINCT i.id) FROM incidents i WHERE i.owner_user_id=? AND i.completed_at>=? AND i.completed_at<?", (user_id, start, end)).fetchone()[0]
    return {"user_id": user_id, "from": start, "to": end, "assigned": assigned, "helped": helped, "resolved": resolved}
