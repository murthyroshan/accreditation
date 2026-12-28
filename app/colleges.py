"""Two colleges, one question. Each has its own memory bank and its own ruling, so the same question gets each
college's own answer, and changing one college's ruling leaves the other's answer alone.

Every visitor gets a private pair of fictional colleges for a day. An answer is shown only if the one ruling it
cites is that college's ruling in force."""
import hashlib
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

import memory
import store

NAMES = {"a": "Aster College (fictional)", "b": "Birch College (fictional)"}
QUESTION = "Can we submit a report that is digitally signed but has no physical seal?"
POLICY = {"accept": "Accept it. A verified digital signature can stand in for the physical seal.",
          "reject": "Return it. A physical seal is needed even when the report is digitally signed."}
DAY, MAX_RULINGS = 86400, 20
ADD = ("INSERT OR IGNORE INTO college_rulings(session,college,revision,decision,reason,in_memory,created) "
       "VALUES(?,?,?,?,?,0,?)")   # the key on (session, college, revision) refuses two changes at once


def _sid(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:24]


def _rid(r: dict) -> str:
    return f"R-{(100 if r['college'] == 'a' else 200) + r['revision']}"


def start() -> dict:
    token, now = secrets.token_hex(24), time.time()
    store.x("DELETE FROM college_rulings WHERE created<?", (now - 2 * DAY,))   # visits that ended long ago
    for college, decision in zip(NAMES, ("accept", "reject")):
        store.x(ADD, (_sid(token), college, 1, decision, POLICY[decision], now))
    return {"token": token, "colleges": read(token)}


def read(token: str) -> list[dict]:
    rows = store.q("SELECT * FROM college_rulings WHERE session=? ORDER BY college, revision", (_sid(token),))
    if not rows or min(r["created"] for r in rows) < time.time() - DAY:
        raise ValueError("This pair of colleges has expired. Press Start again.")
    return [{"college": c, "name": name, "rulings": [
        {"id": _rid(r), "decision": r["decision"], "reason": r["reason"]} for r in rows if r["college"] == c]}
        for c, name in NAMES.items()]


def teach(token: str, college: str, decision: str, reason: str) -> dict:
    """One college changes its mind. The new ruling replaces its old one, here and in its own memory."""
    now = read(token)
    if college not in NAMES or decision not in POLICY:
        raise ValueError("Choose a college and a decision.")
    if not reason.strip() or len(reason) > 400:
        raise ValueError("Give a reason of up to 400 characters.")
    n = len(next(c for c in now if c["college"] == college)["rulings"])
    if n >= MAX_RULINGS:
        raise ValueError("That is enough changes for one visit. Press Start again.")
    store.x(ADD, (_sid(token), college, n + 1, decision, reason.strip(), time.time()))
    return {"colleges": read(token)}


def _in_step(bank: str, college: str, sid: str) -> None:
    """Make the college's memory hold its ruling in force and no other."""
    rows = store.q("SELECT * FROM college_rulings WHERE session=? AND college=? ORDER BY revision", (sid, college))
    new = rows[-1]
    if new["in_memory"]:
        return
    memory.ensure_bank(bank, NAMES[college], models=False)
    mark = "UPDATE college_rulings SET in_memory=? WHERE session=? AND college=? AND revision=?"
    for r in rows[:-1]:
        if r["in_memory"]:
            memory.invalidate_ruling(bank, _rid(r), f"Replaced by {_rid(new)}.")
            store.x(mark, (0, sid, college, r["revision"]))
    memory.retain_ruling(bank, {
        "id": _rid(new), "institution": NAMES[college], "department": "the quality cell", "decision": new["decision"],
        "reason": new["reason"], "defect_class": "missing_endorsement", "standing": True,
        "source_title": "Activity report", "defect_label": "Digitally signed, with no physical seal"})
    store.x(mark, (1, sid, college, new["revision"]))


def ask(token: str, question: str) -> dict:
    question = question.strip()[:400]
    if not question:
        raise ValueError("Type a question first.")
    if not memory.configured():
        raise ValueError("Hindsight is not connected, so there is no memory to ask.")
    before, sid = read(token), _sid(token)

    def one(c: dict) -> dict:
        now, bank = c["rulings"][-1], f"accreditation-pair-{sid}-{c['college']}"
        try:
            _in_step(bank, c["college"], sid)
            got = memory.ask(bank, question, [])
        except Exception as e:  # noqa: BLE001
            return {"college": c["college"], "answered": False, "why": "Hindsight could not answer: " + str(e)[:120]}
        if not got["covered"] or set(got["rulings"]) != {now["id"]}:
            return {"college": c["college"], "answered": False,
                    "why": "No ruling in this college's memory answers that, so it goes to a person."}
        return {"college": c["college"], "answered": True, "answer": got["answer"], "ruling": now}

    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(one, before))
    if read(token) != before:
        raise ValueError("A ruling changed while this was being answered. Ask again.")
    return {"answers": answers}
