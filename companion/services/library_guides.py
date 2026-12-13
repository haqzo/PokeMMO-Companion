"""Portable custom guides. No profile settings, credentials or running timers."""
import json
import re
import uuid
from datetime import datetime

from .guide_extras import GuideExtras, GuideExtrasError, MAX_TEMPLATES, _template
from .library import CustomGuideService, LibraryError, STEP_KINDS, _id, _links
from ..storage import utcnow


def snapshot(db):
    guides = db.query("SELECT id,title,scope,region,location,recurring,description,source,folder FROM custom_guides ORDER BY id")
    extras = GuideExtras(db)
    for guide in guides:
        gid = guide["id"]
        guide["steps"] = db.query("SELECT id,depth,kind,text,links,media_id FROM custom_guide_steps "
                                  "WHERE guide_id=? ORDER BY position", (gid,))
        for step in guide["steps"]:
            step["links"] = json.loads(step["links"])
        guide["cycles"] = db.query("SELECT id,number,started_at,completed_at,note FROM guide_cycles "
                                   "WHERE guide_id=? ORDER BY number", (gid,))
        for cycle in guide["cycles"]:
            cycle["marks"] = db.query("SELECT step_id,done_at FROM guide_cycle_marks WHERE cycle_id=?", (cycle["id"],))
        extra = extras.get("cg:" + gid)
        # A step may have been removed after a timer recipe was saved. Keep
        # detached recipes in the transfer archive for recovery, but never bind
        # them to a different step or make an otherwise valid export impossible.
        step_ids = {step["id"] for step in guide["steps"]}
        attached = {key: value for key, value in extra["step_timers"].items() if key in step_ids}
        detached = {key: value for key, value in extra["step_timers"].items() if key not in step_ids}
        guide.update(timers=extra["timers"], step_timers=attached, linked_team=bool(extra["team_id"]))
        if detached:
            guide["detached_step_timers"] = detached
    return guides


def require(condition):
    if not condition:
        raise LibraryError("Invalid Library ZIP guide, step, progress or timer data")


def identifier(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{12}", value))
    return value


def timestamp(value):
    require(isinstance(value, str) and len(value) <= 40)
    try:
        require(datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None)
    except ValueError:
        raise LibraryError("Invalid guide history date") from None


def records(rows, limit):
    require(isinstance(rows, list) and len(rows) <= limit and all(isinstance(row, dict) for row in rows))
    return rows


def validate(guides, notes):
    """Same graph checks on export, preview and import. Never bind foreign profile IDs."""
    def unique(row, seen):
        key = identifier(row.get("id"))
        require(key not in seen)
        seen.add(key)
        return key

    guide_ids, step_ids, cycle_ids, images = set(), set(), set(), set()
    for guide in records(guides, 250):
        unique(guide, guide_ids)
    note_ids = {n["source_id"] for n in notes}

    def portable(link):
        kind, ref = link["kind"], link["ref"]
        return (kind == "location" or (kind in ("species", "item") and re.fullmatch("[1-9][0-9]{0,9}", ref))
                or (kind == "note" and ref in note_ids) or (kind == "custom_guide" and ref in guide_ids))

    for note in notes:
        for link in list(note["omitted_links"]):
            if portable(link):
                note["links"].append(link)
                note["omitted_links"].remove(link)

    for g in guides:
        for field, limit in (("title", 120), ("scope", 40), ("description", 4000), ("source", 200),
                             ("region", 40), ("location", 80)):
            value = g.get(field)
            require((field in ("source", "region", "location") and value is None)
                    or (isinstance(value, str) and len(value) <= limit and "\0" not in value))
        require(type(g.get("recurring")) is int and g["recurring"] in (0, 1) and type(g.get("linked_team")) is bool)
        g.update(CustomGuideService._meta(g))
        local = set()
        g["omitted_links"] = []
        for step in records(g.get("steps"), 2000):
            local.add(unique(step, step_ids))
            require(step.get("kind") in STEP_KINDS and type(step.get("depth")) is int and 0 <= step["depth"] <= 3)
            require(isinstance(step.get("text"), str) and len(step["text"]) <= 4000 and "\0" not in step["text"])
            if step.get("media_id") is not None:
                images.add(identifier(step["media_id"]))
            links = _links(step.get("links"))
            step["links"] = [link for link in links if portable(link)]
            g["omitted_links"].extend({**link, "step_id": step["id"], "step_text": step["text"]}
                                      for link in links if not portable(link))
        active = False
        for number, cycle in enumerate(records(g.get("cycles"), 10000), 1):
            unique(cycle, cycle_ids)
            require(not active and type(cycle.get("number")) is int and cycle["number"] == number)
            timestamp(cycle.get("started_at"))
            active = cycle.get("completed_at") is None
            if not active:
                timestamp(cycle["completed_at"])
            note = cycle.get("note")
            require(note is None or (isinstance(note, str) and len(note) <= 500))
            marked = set()
            for mark in records(cycle.get("marks"), len(local)):
                sid = identifier(mark.get("step_id"))
                require(sid in local and sid not in marked)
                marked.add(sid)
                timestamp(mark.get("done_at"))
        timers = list(records(g.get("timers"), MAX_TEMPLATES))
        per_step = g.get("step_timers")
        require(isinstance(per_step, dict) and len(per_step) <= 500 and per_step.keys() <= local)
        detached = g.get("detached_step_timers", {})
        require(isinstance(detached, dict) and len(detached) + len(per_step) <= 500
                and all(isinstance(key, str) and len(key) <= 120 and key not in local for key in detached))
        for group in list(per_step.values()) + list(detached.values()):
            timers.extend(records(group, 10))
        try:
            for timer in timers:
                require(type(timer.get("seconds")) is int and timer == _template(timer))
        except GuideExtrasError as exc:
            raise LibraryError(str(exc)) from exc
        require(len({t["id"] for t in timers}) == len(timers))
    return images


def copy_guides(c, guides, notes, pictures):
    # Preserve stable execution IDs on clean transfer. A collision never reuses
    # local history, detached timer templates or an existing guide.
    def allocate(table, old):
        if c.execute(f"SELECT 1 FROM {table} WHERE id=?", (old,)).fetchone():
            return _id()
        if table == "custom_guides" and c.execute(
                "SELECT 1 FROM documents WHERE kind='guide_extras' AND id=?", ("cg:" + old,)).fetchone():
            return _id()
        return old

    ids = {g["id"]: allocate("custom_guides", g["id"]) for g in guides}
    now = utcnow()
    for g in guides:
        gid = ids[g["id"]]
        c.execute("INSERT INTO custom_guides(id,title,scope,region,location,recurring,description,source,"
                  "created_at,updated_at,revision,folder) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (gid, g["title"], g["scope"], g.get("region"), g.get("location"), g["recurring"],
                   g["description"], g.get("source"), now, now, uuid.uuid4().hex, g["folder"]))
        steps = {}
        for pos, step in enumerate(g["steps"]):
            sid = steps[step["id"]] = allocate("custom_guide_steps", step["id"])
            links = [remap(link, notes, ids) for link in step["links"]]
            c.execute("INSERT INTO custom_guide_steps(id,guide_id,position,depth,kind,text,links,media_id,"
                      "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (sid, gid, pos, step["depth"], step["kind"], step["text"], json.dumps(links),
                       pictures.get(step.get("media_id")), now, now))
        for cycle in g["cycles"]:
            cid = allocate("guide_cycles", cycle["id"])
            c.execute("INSERT INTO guide_cycles(id,guide_id,number,started_at,completed_at,note) VALUES(?,?,?,?,?,?)",
                      (cid, gid, cycle["number"], cycle["started_at"], cycle.get("completed_at"), cycle.get("note")))
            c.executemany("INSERT INTO guide_cycle_marks(cycle_id,step_id,done_at) VALUES(?,?,?)",
                          [(cid, steps[m["step_id"]], m["done_at"]) for m in cycle["marks"]])
        extras = {"timers": g["timers"], "step_timers": {steps[k]: v for k, v in g["step_timers"].items()},
                  "team_id": None, "updated_at": now}
        key = "cg:" + gid
        c.execute("INSERT INTO documents(kind,id,name,data,created_at,updated_at) VALUES('guide_extras',?,?,?,?,?)",
                  (key, key, json.dumps(extras), now, now))
    return ids


def remap(link, notes, guides):
    mapping = {"note": notes, "custom_guide": guides}.get(link["kind"])
    return {**link, "ref": mapping[link["ref"]]} if mapping is not None else link
