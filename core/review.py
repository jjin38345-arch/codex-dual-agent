"""One disclosure boundary for independent review, including historical tool replies.

The user can always inspect the original. We guard structured results and literal
copies in plugin responses. Content already seen by a native model is outside this
boundary, as are conclusions inferred from the original material.
"""
import json

from .base import PANEL, dumps, rows

HIDDEN = "〔请先独立复核原始证据，提交 assess 后对照结论〕"


def blind(t, actor):
    if actor == PANEL or t["owner"] == actor:
        return False
    spec = json.loads(t["spec"])
    stage = spec.get("previous") if t["stage"] == "manual" else t["stage"]
    return bool(spec.get("auto") and (stage == "review" or
                (t.get("round") and stage in ("running", "assigned", "checking", "blocked"))))


class Visibility:
    def __init__(self, db, actor):
        self.actor = actor
        self.tasks = {}
        self.results = set()
        if actor == PANEL:
            return
        candidates = rows(db, "SELECT id,stage,owner,spec,round,result FROM tasks WHERE owner!=? AND "
                          "(stage IN ('review','manual') OR (round>0 AND stage IN ('assigned','running',"
                          "'checking','blocked')))", actor)
        for t in candidates:
            if blind(t, actor):
                self.tasks[t["id"]] = t["owner"]
                if t["result"]:
                    self.results.add(t["result"])
        if self.tasks:
            for (value,) in db.execute("SELECT text FROM events WHERE kind='result' AND task IN "
                                      "(SELECT value FROM json_each(?))",(dumps(list(self.tasks)),)):
                if value:
                    self.results.add(value)

    def protected(self, task, kind, source, text):
        if task in self.tasks and kind in ("result", "final"):
            return True
        # Keep primary sources, including the user's actual prompt, available.
        if kind in ("user", "request", "assignment", "evidence", "decision"):
            return False
        return bool(source != PANEL and any(text == value or (len(value) >= 4 and value in text)
                                            for value in self.results))

    def sql(self, db):
        if not self.tasks:
            return "0"
        # Always check complete text, before slicing, pagination, or FTS output.
        db.create_function("review_hidden", 4, self.protected)
        db.create_function("review_text", 1, self.mask)
        return "review_hidden(task,kind,source,text)"

    def mask(self, text):
        if isinstance(text, str):
            for value in self.results:
                if value == text:
                    return HIDDEN
                if len(value) >= 4:
                    text = text.replace(value, HIDDEN)
        return text

    def output(self, value):
        if not self.tasks:
            return value
        if isinstance(value, list):
            return [self.output(x) for x in value]
        if not isinstance(value, dict):
            return self.mask(value)
        # Re-evaluate replayed task objects against the live stage, not the old response.
        result = {}
        for key, item in value.items():
            if key == "result" and value.get("id") in self.tasks:
                result[key] = HIDDEN
            elif key == "spec" and isinstance(item, str):
                result[key] = dumps(self.output(json.loads(item)))
            elif key in ("id","ref","room","epoch","task","parent","nextPage","notice","hash","base","path",
                         "origin","action","key","source","owner","target","side","state","stage","lead","kind"):
                result[key] = item
            else:
                result[key] = self.output(item)
        return result
