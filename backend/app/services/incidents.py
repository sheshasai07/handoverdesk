"""Deterministic incident lifecycle operations; actor IDs come from trusted callers."""

import base64
import json
import re

from .common import actor, active_users, departments, dumps, now, require_text, require_timestamp, row, rows, transaction


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


def _id(number):
    if not isinstance(number, str) or not re.fullmatch(r"INC-[0-9]{6,}", number):
        raise ValueError("Malformed incident number")
    incident_id = int(number[4:])
    if number != _number(incident_id):
        raise ValueError("Malformed incident number")
    return incident_id


def _number(incident_id):
    return f"INC-{incident_id:06d}"


def _snapshot(connection, incident_id):
    item = row(connection.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)))
    if item is None:
        raise NotFound("Incident not found")
    item["incident_number"] = _number(item["id"])
    item["department_codes"] = [value[0] for value in connection.execute("SELECT department_code FROM incident_departments WHERE incident_id=? ORDER BY department_code", (incident_id,))]
    item["team_user_ids"] = [value[0] for value in connection.execute("SELECT user_id FROM incident_team WHERE incident_id=? ORDER BY user_id", (incident_id,))]
    rca = row(connection.execute("SELECT narrative,submitted_by,submitted_at FROM incident_rcas WHERE incident_id=?", (incident_id,)))
    item["rca"] = rca
    item["supporters"] = rows(connection.execute("SELECT user_id,external_name,organization,contribution FROM rca_supporters WHERE incident_id=? ORDER BY id", (incident_id,)))
    return item


def get_incident(connection, actor_id, incident_number):
    actor(connection, actor_id)
    return _snapshot(connection, _id(incident_number))


def _event(connection, incident_id, kind, actor_id, before, after, timestamp, reason=None):
    connection.execute("INSERT INTO incident_events(incident_id,event_type,actor_user_id,reason,before_json,after_json,occurred_at) VALUES(?,?,?,?,?,?,?)", (incident_id, kind, actor_id, reason, dumps(before) if before else None, dumps(after), timestamp))


def create_incident(connection, actor_id, headline, details, department_codes):
    actor(connection, actor_id)
    headline = require_text(headline, "headline")
    details = require_text(details, "details")
    codes = departments(connection, department_codes)
    timestamp = now()
    with transaction(connection):
        cursor = connection.execute("INSERT INTO incidents(headline,details,created_by,created_at,updated_at) VALUES(?,?,?,?,?)", (headline, details, actor_id, timestamp, timestamp))
        incident_id = cursor.lastrowid
        for code in codes:
            connection.execute("INSERT INTO incident_departments VALUES(?,?)", (incident_id, code))
        result = _snapshot(connection, incident_id)
        _event(connection, incident_id, "created", actor_id, None, result, timestamp)
    return result


def _cas(connection, incident_id, version, assignments, values):
    sql = "UPDATE incidents SET " + ",".join(f"{name}=?" for name in assignments) + ",version=version+1 WHERE id=? AND version=?"
    cursor = connection.execute(sql, tuple(values) + (incident_id, version))
    if cursor.rowcount != 1:
        raise Conflict("Incident changed; reload and retry")


def claim_incident(connection, incident_number, actor_id, owner_user_id, team_user_ids, version):
    actor(connection, actor_id)
    if actor_id != owner_user_id:
        raise PermissionError("A user may only claim an incident for themselves")
    team = active_users(connection, team_user_ids)
    if owner_user_id not in team:
        raise ValueError("Owner must be in the team")
    incident_id = _id(incident_number)
    with transaction(connection):
        before = _snapshot(connection, incident_id)
        if before["status"] != "open" or before["version"] != version:
            raise Conflict("Incident is not open at the supplied version")
        timestamp = now()
        _cas(connection, incident_id, version, ["owner_user_id", "status", "assigned_at", "updated_at"], [owner_user_id, "in_progress", timestamp, timestamp])
        for user_id in team:
            connection.execute("INSERT INTO incident_team VALUES(?,?,?)", (incident_id, user_id, timestamp))
        after = _snapshot(connection, incident_id)
        _event(connection, incident_id, "assigned", actor_id, before, after, timestamp)
    return after


def update_incident(connection, incident_number, actor_id, version, *, reason, headline=None, details=None, department_codes=None, owner_user_id=None, team_user_ids=None):
    user = actor(connection, actor_id)
    reason = require_text(reason, "reason")
    incident_id = _id(incident_number)
    with transaction(connection):
        before = _snapshot(connection, incident_id)
        if before["status"] == "completed" or before["version"] != version:
            raise Conflict("Incident is completed or changed")
        transfer = owner_user_id is not None and owner_user_id != before["owner_user_id"]
        if transfer:
            if before["status"] != "in_progress":
                raise Conflict("Only assigned incidents can transfer ownership")
            if actor_id != before["owner_user_id"] and user["role"] != "admin":
                raise PermissionError("Only owner or admin can transfer ownership")
            actor(connection, owner_user_id)
        elif owner_user_id is not None and before["status"] == "open":
            raise ValueError("Use claim to assign an open incident")
        new_team = active_users(connection, team_user_ids) if team_user_ids is not None else before["team_user_ids"]
        new_owner = owner_user_id if transfer else before["owner_user_id"]
        if before["status"] == "in_progress" and (not new_team or new_owner not in new_team):
            raise ValueError("Team must contain the owner")
        if before["status"] == "open" and team_user_ids is not None:
            raise ValueError("Use claim to set the team")
        new_codes = departments(connection, department_codes) if department_codes is not None else before["department_codes"]
        new_headline = require_text(headline, "headline") if headline is not None else before["headline"]
        new_details = require_text(details, "details") if details is not None else before["details"]
        timestamp = now()
        _cas(connection, incident_id, version, ["headline", "details", "owner_user_id", "updated_at"], [new_headline, new_details, new_owner, timestamp])
        if department_codes is not None:
            connection.execute("DELETE FROM incident_departments WHERE incident_id=?", (incident_id,))
            for code in new_codes:
                connection.execute("INSERT INTO incident_departments VALUES(?,?)", (incident_id, code))
        if team_user_ids is not None:
            for user_id in set(before["team_user_ids"]) - set(new_team):
                connection.execute("DELETE FROM incident_team WHERE incident_id=? AND user_id=?", (incident_id, user_id))
            for user_id in set(new_team) - set(before["team_user_ids"]):
                connection.execute("INSERT INTO incident_team VALUES(?,?,?)", (incident_id, user_id, timestamp))
        after = _snapshot(connection, incident_id)
        kind = "transferred" if transfer else "updated"
        _event(connection, incident_id, kind, actor_id, before, after, timestamp, reason)
        connection.execute("INSERT INTO incident_updates_log(incident_id,actor_user_id,reason,before_json,after_json,occurred_at) VALUES(?,?,?,?,?,?)", (incident_id, actor_id, reason, dumps(before), dumps(after), timestamp))
    return after


def close_incident(connection, incident_number, actor_id, version, narrative, supporters):
    user = actor(connection, actor_id)
    narrative = require_text(narrative, "narrative")
    if not isinstance(supporters, list) or not supporters:
        raise ValueError("At least one supporter is required")
    validated = []
    for supporter in supporters:
        internal = supporter.get("user_id")
        external = supporter.get("external_name")
        if bool(internal) == bool(external):
            raise ValueError("Each supporter needs either user_id or external_name")
        if internal:
            actor(connection, internal)
        else:
            external = require_text(external, "external_name")
        validated.append((internal, external, supporter.get("organization"), supporter.get("contribution")))
    incident_id = _id(incident_number)
    with transaction(connection):
        before = _snapshot(connection, incident_id)
        if before["status"] != "in_progress" or before["version"] != version:
            raise Conflict("Incident is not assigned at the supplied version")
        if actor_id != before["owner_user_id"] and user["role"] != "admin":
            raise PermissionError("Only owner or admin can close")
        timestamp = now()
        _cas(connection, incident_id, version, ["status", "completed_at", "updated_at"], ["completed", timestamp, timestamp])
        connection.execute("INSERT INTO incident_rcas VALUES(?,?,?,?)", (incident_id, narrative, actor_id, timestamp))
        for internal, external, organization, contribution in validated:
            connection.execute("INSERT INTO rca_supporters(incident_id,user_id,external_name,organization,contribution) VALUES(?,?,?,?,?)", (incident_id, internal, external, organization, contribution))
        after = _snapshot(connection, incident_id)
        _event(connection, incident_id, "closed", actor_id, before, after, timestamp)
    return after


def get_incident_events(connection, actor_id, incident_number):
    actor(connection, actor_id)
    incident_id = _id(incident_number)
    _snapshot(connection, incident_id)
    events = rows(connection.execute("SELECT * FROM incident_events WHERE incident_id=? ORDER BY id", (incident_id,)))
    for event in events:
        before_json = event.pop("before_json")
        event["before"] = json.loads(before_json) if before_json else None
        event["after"] = json.loads(event.pop("after_json"))
    return events


def search_incidents(connection, actor_id, *, created_from=None, created_to=None, status=None, department_code=None, owner_user_id=None, limit=25, cursor=None):
    actor(connection, actor_id)
    if status is not None and status not in ("open", "in_progress", "completed"):
        raise ValueError("Invalid status")
    if department_code is not None:
        departments(connection, [department_code])
    for value in (created_from, created_to):
        if value is not None:
            require_timestamp(value)
    if created_from and created_to and created_from >= created_to:
        raise ValueError("Date range is inverted")
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    clauses, params = [], []
    for sql, value in (("i.created_at>=?", created_from), ("i.created_at<?", created_to), ("i.status=?", status), ("i.owner_user_id=?", owner_user_id)):
        if value is not None:
            clauses.append(sql)
            params.append(value)
    if department_code:
        clauses.append("EXISTS(SELECT 1 FROM incident_departments d WHERE d.incident_id=i.id AND d.department_code=?)")
        params.append(department_code)
    if cursor:
        try:
            created, incident_id = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid cursor") from exc
        clauses.append("(i.created_at,i.id)<(?,?)")
        params.extend((created, incident_id))
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    matches = rows(connection.execute("SELECT i.id,i.created_at FROM incidents i" + where + " ORDER BY i.created_at DESC,i.id DESC LIMIT ?", tuple(params + [limit + 1])))
    items = [_snapshot(connection, match["id"]) for match in matches[:limit]]
    next_cursor = None
    if len(matches) > limit:
        last = matches[limit - 1]
        next_cursor = base64.urlsafe_b64encode(dumps([last["created_at"], last["id"]]).encode()).decode()
    return {"items": items, "next_cursor": next_cursor}
