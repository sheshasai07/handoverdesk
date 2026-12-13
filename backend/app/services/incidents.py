"""Deterministic incident lifecycle operations; actor IDs come from trusted callers."""

import base64
import json
import re
import secrets
import hashlib
from uuid import UUID

from .common import actor, active_users, departments, dumps, now, require_text, require_timestamp, row, rows, transaction


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


def _id(connection, number):
    _validate_number(number)
    found = connection.execute("SELECT id FROM incidents WHERE incident_number=?", (number,)).fetchone()
    if found is None:
        raise NotFound("Incident not found")
    return found[0]


def _validate_number(number):
    if not isinstance(number, str) or not re.fullmatch(r"INC-(?:[0-9]{6,}|[0-9A-F]{12})", number):
        raise ValueError("Malformed incident number")


def _access(connection, actor_id, incident_id, *, write=False):
    user = actor(connection, actor_id)
    item = row(connection.execute("SELECT created_by,owner_user_id FROM incidents WHERE id=?", (incident_id,)))
    if item is None:
        raise NotFound("Incident not found")
    if write and user["role"] != "admin" and item["owner_user_id"] != actor_id and not (item["owner_user_id"] is None and item["created_by"] == actor_id):
        raise PermissionError("Only the owner, admin, or submitter of an unassigned incident can change it")
    return user


def _read_projection(*, summary=False):
    """One remote statement, including ordered relationships; never join fan-out."""
    fields = "i.id,i.incident_number,i.headline,i.priority,i.status,i.created_by,i.owner_user_id,i.created_at,i.updated_at,i.assigned_at,i.completed_at,i.version" if summary else "i.*"
    fields += """,u.display_name AS submitted_by_name,i.created_by AS submitted_by_username,
        (SELECT json_group_array(json_object('code',department_code,'name',name)) FROM
          (SELECT x.department_code,d.name FROM incident_departments x JOIN departments d ON d.code=x.department_code
           WHERE x.incident_id=i.id ORDER BY x.department_code)) AS _departments_json,
        (SELECT json_group_array(user_id) FROM
          (SELECT user_id FROM incident_team WHERE incident_id=i.id ORDER BY user_id)) AS _team_json"""
    if not summary:
        fields += """,
        (SELECT json_object('narrative',narrative,'submitted_by',submitted_by,'submitted_at',submitted_at)
          FROM incident_rcas WHERE incident_id=i.id) AS _rca_json,
        (SELECT json_group_array(json_object('user_id',user_id,'external_name',external_name,'organization',organization,'contribution',contribution)) FROM
          (SELECT user_id,external_name,organization,contribution FROM rca_supporters WHERE incident_id=i.id ORDER BY id)) AS _supporters_json"""
    return fields


def _decode_records(items, *, summary=False):
    for item in items:
        depts = json.loads(item.pop("_departments_json"))
        item["department_codes"] = [dept["code"] for dept in depts]
        item["department_names"] = sorted(dept["name"] for dept in depts)
        item["team_user_ids"] = json.loads(item.pop("_team_json"))
        if not summary:
            item["rca"] = json.loads(item.pop("_rca_json") or "null")
            item["supporters"] = json.loads(item.pop("_supporters_json"))
    return items


def _snapshot(connection, incident_id):
    items = rows(connection.execute("SELECT " + _read_projection() + " FROM incidents i JOIN users u ON u.id=i.created_by WHERE i.id=?", (incident_id,)))
    if not items:
        raise NotFound("Incident not found")
    return _decode_records(items)[0]


def get_incident(connection, actor_id, incident_number):
    _validate_number(incident_number)
    actor(connection, actor_id)
    items = rows(connection.execute("SELECT " + _read_projection() + " FROM incidents i JOIN users u ON u.id=i.created_by WHERE i.incident_number=?", (incident_number,)))
    if not items:
        raise NotFound("Incident not found")
    return _decode_records(items)[0]


def _event(connection, incident_id, kind, actor_id, before, after, timestamp, reason=None):
    connection.execute("INSERT INTO incident_events(incident_id,event_type,actor_user_id,reason,before_json,after_json,occurred_at) VALUES(?,?,?,?,?,?,?)", (incident_id, kind, actor_id, reason, dumps(before) if before else None, dumps(after), timestamp))


def _priority(value):
    if isinstance(value, bool) or not isinstance(value, int) or value not in (1,2,3):
        raise ValueError("Priority must be 1 (high), 2 (medium), or 3 (low)")
    return value


def _custom_departments(connection, names):
    if not isinstance(names, list) or len(names) > 10:
        raise ValueError("Provide at most 10 custom departments")
    codes = []
    for value in names:
        name = require_text(value, "custom department")
        if len(name) > 80:
            raise ValueError("Department names must be at most 80 characters")
        existing = connection.execute("SELECT code,is_active FROM departments WHERE lower(name)=lower(?) OR lower(code)=lower(?)", (name, name)).fetchone()
        if existing:
            if not existing[1]:
                raise ValueError("Department is inactive")
            codes.append(existing[0])
        else:
            slug = re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")[:25]
            code = "CUSTOM_" + slug + "_" + hashlib.sha256(name.casefold().encode()).hexdigest()[:8].upper()
            connection.execute("INSERT INTO departments(code,name) VALUES(?,?)", (code, name))
            codes.append(code)
    return codes


def create_incident(connection, actor_id, headline, details, department_codes, priority=2, custom_departments=None, request_id=None):
    actor(connection, actor_id)
    headline = require_text(headline, "headline")
    details = require_text(details, "details")
    priority = _priority(priority)
    if request_id is not None:
        try:
            request_id = str(UUID(request_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid incident submission ID") from exc
        previous = connection.execute("SELECT id,created_by FROM incidents WHERE request_id=?", (request_id,)).fetchone()
        if previous:
            if previous[1] != actor_id:
                raise Conflict("Incident submission ID is already in use")
            return _snapshot(connection, previous[0])
    timestamp = now()
    try:
        with transaction(connection):
            codes = sorted(set((departments(connection, department_codes) if department_codes else []) + _custom_departments(connection, custom_departments or [])))
            if not codes:
                raise ValueError("At least one responsible department is required")
            number = "INC-" + secrets.token_hex(6).upper()
            cursor = connection.execute("INSERT INTO incidents(incident_number,request_id,headline,details,priority,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)", (number, request_id, headline, details, priority, actor_id, timestamp, timestamp))
            incident_id = cursor.lastrowid
            for code in codes:
                connection.execute("INSERT INTO incident_departments VALUES(?,?)", (incident_id, code))
            result = _snapshot(connection, incident_id)
            _event(connection, incident_id, "created", actor_id, None, result, timestamp)
    except Exception as exc:
        if request_id is None:
            raise
        # A concurrent submission may have claimed the same key after the first read.
        previous = connection.execute("SELECT id,created_by FROM incidents WHERE request_id=?", (request_id,)).fetchone()
        if previous is None:
            raise
        if previous[1] != actor_id:
            raise Conflict("Incident submission ID is already in use") from exc
        return _snapshot(connection, previous[0])
    return result


def _cas(connection, incident_id, version, assignments, values):
    sql = "UPDATE incidents SET " + ",".join(f"{name}=?" for name in assignments) + ",version=version+1 WHERE id=? AND version=?"
    cursor = connection.execute(sql, tuple(values) + (incident_id, version))
    if cursor.rowcount != 1:
        raise Conflict("Incident changed; reload and retry")


def claim_incident(connection, incident_number, actor_id, owner_user_id, team_user_ids, version):
    actor(connection, actor_id)
    incident_id = _id(connection, incident_number)
    team = active_users(connection, team_user_ids)
    if owner_user_id not in team:
        raise ValueError("Owner must be in the team")
    with transaction(connection):
        before = _snapshot(connection, incident_id)
        if (before["status"] not in ("open", "pending") or before["owner_user_id"] is not None) or before["version"] != version:
            raise Conflict("Incident is not open at the supplied version")
        timestamp = now()
        _cas(connection, incident_id, version, ["owner_user_id", "status", "assigned_at", "updated_at"], [owner_user_id, "assigned", timestamp, timestamp])
        for user_id in team:
            connection.execute("INSERT INTO incident_team VALUES(?,?,?)", (incident_id, user_id, timestamp))
        after = _snapshot(connection, incident_id)
        _event(connection, incident_id, "assigned", actor_id, before, after, timestamp)
    return after


def update_incident(connection, incident_number, actor_id, version, *, reason, headline=None, details=None, department_codes=None, owner_user_id=None, team_user_ids=None, priority=None, status=None):
    user = actor(connection, actor_id)
    reason = require_text(reason, "reason")
    incident_id = _id(connection, incident_number)
    with transaction(connection):
        _access(connection, actor_id, incident_id, write=True)
        before = _snapshot(connection, incident_id)
        if before["status"] == "completed" or before["version"] != version:
            raise Conflict("Incident is completed or changed")
        transfer = owner_user_id is not None and owner_user_id != before["owner_user_id"]
        if transfer:
            if before["owner_user_id"] is None or before["status"] not in ("assigned", "pending"):
                raise Conflict("Only assigned incidents can transfer ownership")
            if actor_id != before["owner_user_id"] and user["role"] != "admin":
                raise PermissionError("Only owner or admin can transfer ownership")
            actor(connection, owner_user_id)
        elif owner_user_id is not None and before["status"] == "open":
            raise ValueError("Use claim to assign an open incident")
        new_team = active_users(connection, team_user_ids) if team_user_ids is not None else before["team_user_ids"]
        new_owner = owner_user_id if transfer else before["owner_user_id"]
        if before["owner_user_id"] is not None and (not new_team or new_owner not in new_team):
            raise ValueError("Team must contain the owner")
        if before["owner_user_id"] is None and team_user_ids is not None:
            raise ValueError("Use claim to set the team")
        new_codes = departments(connection, department_codes) if department_codes is not None else before["department_codes"]
        new_headline = require_text(headline, "headline") if headline is not None else before["headline"]
        new_details = require_text(details, "details") if details is not None else before["details"]
        timestamp = now()
        new_status = before["status"] if status is None else status
        if new_status not in ("open", "assigned", "pending"):
            raise ValueError("Use the RCA closure workflow to complete an incident")
        if status is not None:
            if actor_id != before["owner_user_id"] and user["role"] != "admin" and not (before["owner_user_id"] is None and actor_id == before["created_by"]):
                raise PermissionError("Only the submitter, owner, or admin can change this incident status")
            if new_status == "assigned" and new_owner is None:
                raise ValueError("Claim the incident before setting assigned status")
            if new_status == "open" and new_owner is not None:
                raise ValueError("An owned incident must be assigned or pending")
        new_priority = before["priority"] if priority is None else _priority(priority)
        _cas(connection, incident_id, version, ["headline", "details", "owner_user_id", "updated_at", "priority", "status"], [new_headline, new_details, new_owner, timestamp, new_priority, new_status])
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
    incident_id = _id(connection, incident_number)
    with transaction(connection):
        _access(connection, actor_id, incident_id, write=True)
        before = _snapshot(connection, incident_id)
        if before["status"] == "completed":
            raise Conflict("Incident is already completed")
        if before["status"] not in ("assigned", "pending") or before["owner_user_id"] is None or before["version"] != version:
            raise Conflict("Incident is not assigned at the supplied version")
        if actor_id != before["owner_user_id"] and user["role"] != "admin":
            raise PermissionError("Only owner or admin can close")
        timestamp = now()
        _cas(connection, incident_id, version, ["status", "completed_at", "updated_at"], ["completed", timestamp, timestamp])
        connection.execute("INSERT INTO incident_rcas VALUES(?,?,?,?)", (incident_id, narrative, actor_id, timestamp))
        from .knowledge import publish_rca_document
        publish_rca_document(connection, incident_id)
        for internal, external, organization, contribution in validated:
            connection.execute("INSERT INTO rca_supporters(incident_id,user_id,external_name,organization,contribution) VALUES(?,?,?,?,?)", (incident_id, internal, external, organization, contribution))
        after = _snapshot(connection, incident_id)
        _event(connection, incident_id, "closed", actor_id, before, after, timestamp)
    return after


def get_incident_events(connection, actor_id, incident_number, *, summary=False):
    actor(connection, actor_id)
    incident_id = _id(connection, incident_number)
    if summary:
        return rows(connection.execute("SELECT id,event_type,actor_user_id,reason,occurred_at FROM incident_events WHERE incident_id=? ORDER BY id", (incident_id,)))
    events = rows(connection.execute("SELECT * FROM incident_events WHERE incident_id=? ORDER BY id", (incident_id,)))
    for event in events:
        before_json = event.pop("before_json")
        event["before"] = json.loads(before_json) if before_json else None
        event["after"] = json.loads(event.pop("after_json"))
    return events


def search_incidents(connection, actor_id, *, created_from=None, created_to=None, status=None, department_code=None, owner_user_id=None, limit=25, cursor=None, personal=False, relationship="all", query=None, summary=False):
    actor(connection, actor_id)
    if relationship not in ("all", "created", "assigned"):
        raise ValueError("Invalid personal incident relationship")
    if status is not None and status not in ("open", "assigned", "pending", "completed"):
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
    if personal:
        clauses.append("(i.created_by=? OR i.owner_user_id=?)")
        params.extend((actor_id, actor_id))
    if query is not None:
        query = require_text(query, "short description search")
        if len(query) > 300:
            raise ValueError("Search must be at most 300 characters")
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        clauses.append("i.headline LIKE ? ESCAPE '\\'")
        params.append("%" + escaped + "%")
    if relationship != "all":
        clauses.append("i." + ("created_by" if relationship == "created" else "owner_user_id") + "=?")
        params.append(actor_id)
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
    matches = rows(connection.execute("SELECT " + _read_projection(summary=summary) + " FROM incidents i JOIN users u ON u.id=i.created_by" + where + " ORDER BY i.created_at DESC,i.id DESC LIMIT ?", tuple(params + [limit + 1])))
    items = _decode_records(matches[:limit], summary=summary)
    next_cursor = None
    if len(matches) > limit:
        last = matches[limit - 1]
        next_cursor = base64.urlsafe_b64encode(dumps([last["created_at"], last["id"]]).encode()).decode()
    return {"items": items, "next_cursor": next_cursor}
