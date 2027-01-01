"""Readiness and its fix list, the two colleges, and the offline rehearsal.

Run:  python -m pytest tests/test_colleges_readiness.py -q
"""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import colleges  # noqa: E402
import engine  # noqa: E402
import main  # noqa: E402
import memory  # noqa: E402
import readiness  # noqa: E402
import rehearse  # noqa: E402
import review  # noqa: E402
import store  # noqa: E402


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "t.db")
    store.init()
    monkeypatch.setattr(main, "PASSWORD", "")
    return TestClient(main.app, client=("127.0.0.1", 1))


@pytest.fixture
def banks(db, monkeypatch):
    """Stands in for Hindsight: one set of rulings per bank."""
    held: dict[str, dict] = {}
    monkeypatch.setattr(memory, "configured", lambda: True)
    monkeypatch.setattr(memory, "ensure_bank", lambda bank, name, models=True: None)
    monkeypatch.setattr(memory, "note", lambda *a: None)
    monkeypatch.setattr(memory, "belief_behind", lambda *a: None)
    monkeypatch.setattr(memory, "retain_ruling", lambda b, r: held.setdefault(b, {}).update({r["id"]: r}))
    monkeypatch.setattr(memory, "invalidate_ruling", lambda b, rid, why: bool(held[b].pop(rid)) + 0)
    monkeypatch.setattr(memory, "ask", lambda b, q, f: {
        "covered": True, "rulings": list(held[b]), "answer": " ".join(f"{i} says {r['reason']}" for i, r in held[b].items())})
    return held


# ---------------- readiness ----------------
def test_every_file_is_counted_once_and_every_problem_has_a_fix(db):
    store.load_seed()
    r = readiness.report(review.A)
    assert r["total"]["files"] == sum(x["submitted"] for x in review.metric_sheet(review.A)) > 0
    for c in r["cells"]:
        assert c["accepted"] + len(c["fixes"]) == c["files"] and c["returned"] + c["waiting"] == len(c["fixes"])
        assert all(f["why"] and f["todo"] for f in c["fixes"])


def test_the_fix_list_is_a_readable_pdf(db):
    store.load_seed()
    store.x("UPDATE items SET title='<b>Camp & fair</b>', decision='reject', decision_reason='No <seal>' WHERE id="
            "(SELECT MAX(i.id) FROM items i JOIN runs r ON r.id=i.run_id WHERE r.institution=?)", (review.A,))
    got = db.get("/api/readiness.pdf", params={"institution": review.A})
    assert got.headers["content-type"] == "application/pdf"
    with engine.fitz.open(stream=got.content, filetype="pdf") as doc:
        text = " ".join(" ".join(p.get_text() for p in doc).split())
    assert "not an accreditation score" in text and "<b>Camp & fair</b>" in text and "No <seal>" in text
    assert all(c["department"] in text for c in readiness.report(review.A)["cells"])


def test_readiness_of_nothing_and_of_nobody(db):
    assert readiness.report(review.A)["cells"] == []
    assert db.get("/api/readiness", params={"institution": "Nowhere"}).status_code == 404
    assert db.get("/api/readiness.pdf", params={"institution": "Nowhere"}).status_code == 404


# ---------------- two colleges ----------------
def test_changing_one_college_leaves_the_other_alone(banks):
    t = colleges.start()["token"]
    a, b = colleges.ask(t, colleges.QUESTION)["answers"]
    assert (a["ruling"]["decision"], b["ruling"]["decision"]) == ("accept", "reject")
    colleges.teach(t, "a", "reject", "We need the seal now.")
    a2, b2 = colleges.ask(t, colleges.QUESTION)["answers"]
    assert a2["ruling"]["id"] == "R-102" and a2["ruling"]["decision"] == "reject" and b2 == b
    assert sorted(len(x) for x in banks.values()) == [1, 1]   # the replaced ruling was forgotten, in the same bank


def test_an_answer_that_cites_the_wrong_ruling_is_not_shown(banks, monkeypatch):
    t = colleges.start()["token"]
    monkeypatch.setattr(memory, "ask", lambda *a: {"covered": True, "rulings": ["R-201"], "answer": "Theirs"})
    a, b = colleges.ask(t, colleges.QUESTION)["answers"]
    assert not a["answered"] and "Theirs" not in json.dumps(a) and b["answered"]
    monkeypatch.setattr(memory, "ask", lambda *a: {"covered": False, "rulings": [], "answer": "A guess"})
    assert not any(x["answered"] for x in colleges.ask(t, "What about hostels?")["answers"])


def test_visitors_do_not_share_colleges_and_visits_expire(banks):
    one, two = colleges.start()["token"], colleges.start()["token"]
    colleges.teach(one, "a", "reject", "No.")
    assert len(colleges.read(two)[0]["rulings"]) == 1
    store.x("UPDATE college_rulings SET created=created-90000")
    for t in (one, "made-up"):
        with pytest.raises(ValueError, match="expired"):
            colleges.ask(t, colleges.QUESTION)


def test_no_answer_without_memory(db, monkeypatch):
    monkeypatch.setattr(memory, "configured", lambda: False)
    with pytest.raises(ValueError, match="not connected"):
        colleges.ask(colleges.start()["token"], colleges.QUESTION)


@pytest.mark.parametrize("body", [{}, {"college": "c"}, {"decision": "maybe"}, {"reason": " "}, {"reason": "x" * 401}])
def test_a_bad_change_is_refused(banks, db, body):
    good = {"token": colleges.start()["token"], "college": "a", "decision": "reject", "reason": "No."}
    sent = {**good, **body} if body else {}
    assert db.post("/api/colleges/teach", json=sent).status_code == 400


def test_the_two_colleges_need_the_demo_key(db, monkeypatch):
    monkeypatch.setattr(main, "PASSWORD", "k")
    for p in ("start", "teach", "ask"):
        assert db.post("/api/colleges/" + p, json={}).status_code == 401


# ---------------- the offline rehearsal ----------------
@pytest.fixture
def smart(banks, monkeypatch):
    """The stand-in, able to answer everything the rehearsal walks through."""
    monkeypatch.setattr(memory, "recall_rulings", lambda b, q: [
        {"ruling_id": i, "text": f"{i} says so", "score": 0.9, "type": "world"} for i in banks.get(b, {})])
    monkeypatch.setattr(memory, "judge_exception", lambda b, d, t, said, cands, text="": {
        "covered": "will be" not in said, "ruling_id": cands[0]["id"], "confidence": "high",
        "why": f"Compared with {cands[0]['id']}."})
    monkeypatch.setattr(memory, "judge_applicability", lambda b, d, t, text, cands: {
        "applies": False, "ruling_id": cands[0]["id"], "confidence": "high", "why": "Four people.", "differences": "",
        "reading_holds": True, "reading_issue": ""})
    monkeypatch.setattr(memory, "same_situation", lambda b, d, x, y: {"same": True, "why": f"{x['id']} is {y['id']}."})
    monkeypatch.setattr(memory, "read_circular", lambda b, t, classes, rs: {
        "changes_rules": True, "defect_class": rs[0]["defect_class"], "decision": "reject", "summary": 'No "digital" ones.',
        "why": "", "rulings": {r["id"]: {"verdict": "falls", "why": "It ends."} for r in rs}})
    monkeypatch.setattr(memory, "letter_covers", lambda b, letters, title, text: {
        "verdict": "still_counts" if "spectacles" in text else "excluded", "ruling_id": letters[0]["id"],
        "why": f"Compared with {letters[0]['id']}."})

    def read(name, data, *a):   # what the file checker says is not what the recorder is about
        import pymupdf
        text = pymupdf.open(stream=data)[0].get_text()
        return ({"file": name, "title": name, "text": text, "reason": "", "quote": "", "defect_class": None},
                {"route": "clean", "decision": "accept", "decision_reason": "", "note": ""})
    monkeypatch.setattr(review, "read_document", read)
    return monkeypatch


def test_the_letter_page_can_be_recorded_alone_and_played_back(smart, tmp_path, capsys):
    old = {"recorded": "19 Dec 2026", "answers": {"kept": 1}, "rulings": ["<<accept: kept>>"]}
    tape = rehearse.Tape(json.loads(json.dumps(old)), recording=True)
    with smart.context() as m:
        tape.plug_in(memory, m.setattr)
        rehearse.walk_letter()
    said, saved = capsys.readouterr().out, json.loads(json.dumps(tape.tape))
    assert said.count("passes") == 7 and said.count("sent to a person") == 2 and not tape.failed
    assert saved["answers"]["kept"] == 1 and len(saved["answers"]) == 1 + 3 + 3 + 1   # found, weighed, forgotten
    smart.setattr(store, "DB_PATH", tmp_path / "play.db")
    store.init()
    store.meta_set("ruling_seq", "70")
    rehearse.Tape(saved).plug_in(memory, smart.setattr)
    rehearse.walk_letter()
    assert capsys.readouterr().out == said


def test_the_rehearsal_plays_back_what_was_recorded(smart, tmp_path, capsys):
    tape = rehearse.Tape()
    tape.plug_in(memory, smart.setattr)
    rehearse.walk()
    said = capsys.readouterr().out
    saved = json.loads(json.dumps(tape.tape))

    smart.setattr(store, "DB_PATH", tmp_path / "play.db")
    store.init()
    store.meta_set("ruling_seq", "40")   # other ruling numbers than when it was recorded
    rehearse.Tape(saved).plug_in(memory, smart.setattr)
    rehearse.walk()
    again = capsys.readouterr().out
    strip = lambda t: __import__("re").sub(r"R-\d{3}", "R", t)  # noqa: E731
    assert strip(again) == strip(said) and "R-04" in again and "<<" not in again
    with pytest.raises(memory.MemoryUnavailable):
        memory.client()


def test_the_rehearsal_never_guesses(banks, monkeypatch):
    import judge_lab as lab
    rehearse.Tape({"recorded": "today", "answers": {}, "rulings": []}).plug_in(memory, monkeypatch.setattr)
    teaching = next(d for d in lab.lab_state()["docs"] if d["role"] == "teaching")
    later = next(d for d in lab.lab_state()["docs"] if d["role"] == "matching")
    assert not lab.evaluate(later["id"])["decision"]   # nothing taught yet: a person decides, and no error
    out = lab.teach(teaching["id"], "accept", "My own words.")
    assert not out["retained_in_memory"] and "not recorded" in out["memory_error"]
    assert "not recorded" in colleges.ask(colleges.start()["token"], "Anything?")["answers"][0]["why"]


def test_an_interrupted_recording_goes_on_without_asking_twice(smart, tmp_path):
    asked = []

    def read(b, t, classes, rs):
        asked.append(t)
        if len(asked) == 3:
            raise memory.MemoryUnavailable("The Hindsight credit has run out.")
        return {"changes_rules": False, "defect_class": "", "decision": "", "summary": "", "why": "", "rulings": {}}

    smart.setattr(memory, "read_circular", read)
    first = rehearse.Tape()
    with smart.context() as m:
        first.plug_in(memory, m.setattr)
        with pytest.raises(ValueError, match="credit has run out"):
            rehearse.walk()
    kept = json.loads(json.dumps(first.tape))
    assert first.failed == 1 and kept["answers"]
    again = rehearse.Tape(kept, recording=True)
    with smart.context() as m:
        again.plug_in(memory, m.setattr)
        rehearse.walk()
    assert not again.failed and len(asked) == 1 + 8   # eight different readings in all; only the failed one was repeated


def test_running_out_of_credit_is_said_plainly():
    from types import SimpleNamespace

    class Refused(Exception):
        status = 402

    def reflect(**k):
        raise Refused("HTTP response body: billing link for account 123")

    with pytest.raises(memory.MemoryUnavailable, match="^The Hindsight credit has run out.$"):
        memory._Announced(SimpleNamespace(reflect=reflect)).reflect(bank_id="b", query="q")


def test_starting_over_twice_quickly_never_reuses_a_memory(db):
    import judge_lab as lab
    names = set()
    for _ in range(5):
        lab.reset()
        names.add(review.bank_for(lab.LAB))
    assert len(names) == 5


def test_the_results_by_set_add_up_to_the_published_totals(db):
    for m in db.get("/api/replay").json()["modes"].values():
        for total, step in (("documents", "documents"), ("reviewer", "reviewer"), ("settled_from_memory", "settled"), ("wrong", "wrong")):
            assert m[total] == sum(s[step] for s in m["steps"])


def test_the_recording_that_ships_still_answers_the_whole_demo(monkeypatch, tmp_path, capsys):
    """Recorded answers are found by the exact question. Any change to what Hindsight is asked shows up here."""
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "shipped.db")
    store.init()
    store.meta_set("epoch", "test")
    rehearse.Tape(json.loads(rehearse.TAPE.read_text(encoding="utf-8"))).plug_in(memory, monkeypatch.setattr)
    rehearse.walk()
    said = capsys.readouterr().out
    assert rehearse.MISSING not in said and "failed" not in said and said.count("forgotten") == 3
