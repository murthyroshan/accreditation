"""Judge Lab: teach it, the three-way race, the fairness check and rule-change day.

Run:  python -m pytest tests/test_judge_lab.py -q
"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import judge_lab as lab  # noqa: E402
import main  # noqa: E402
import memory  # noqa: E402
import review  # noqa: E402
import store  # noqa: E402

TEACH, FITS, LOOKALIKE = "cse_digital_literacy_eoffice.pdf", "mech_solar_lamp_eoffice.pdf", "mech_health_survey_promise.pdf"
CSE, MECH = "cse_blood_camp_mixed.pdf", "mech_blood_camp_mixed.pdf"


class Bank:
    """Stands in for Hindsight: remembers which rulings it holds, and answers as each test sets it to."""
    def __init__(self):
        self.held, self.calls, self.same, self.circular = [], [], True, None


@pytest.fixture(autouse=True)
def bank(tmp_path, monkeypatch):
    b = Bank()
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "lab.db")
    store.init()
    store.meta_set("epoch", "labtest")
    monkeypatch.setattr(main, "PASSWORD", "")
    monkeypatch.setattr(memory, "configured", lambda: True)
    monkeypatch.setattr(memory, "ensure_bank", lambda *a: None)
    monkeypatch.setattr(memory, "note", lambda *a: None)
    monkeypatch.setattr(memory, "belief_behind", lambda *a: None)
    monkeypatch.setattr(memory, "retain_ruling", lambda bank, r: (b.calls.append("retain"), b.held.append(r["id"])))

    def forget(bank, rid, why):
        b.calls.append("forget")
        b.held.remove(rid)
        return 1

    def weigh(bank, label, title, said, cands, text=""):
        fits = "will be" not in said and "not needed" not in said
        return {"covered": fits, "ruling_id": cands[0]["id"] if fits else "", "confidence": "high", "why": "weighed"}

    monkeypatch.setattr(memory, "invalidate_ruling", forget)
    monkeypatch.setattr(memory, "recall_rulings", lambda bank, q: [
        {"ruling_id": r, "text": "", "score": 0.9, "type": "world"} for r in b.held])
    monkeypatch.setattr(memory, "judge_exception", weigh)
    monkeypatch.setattr(memory, "same_situation", lambda *a: b.calls.append("compare") or {"same": b.same, "why": "w"})
    monkeypatch.setattr(memory, "read_circular", lambda *a: b.circular)
    return b


def doc(file: str) -> dict:
    return next(d for d in lab.lab_state()["docs"] if d["file"] == file)


def reading(decision="reject", cls="missing_endorsement", **rulings) -> dict:
    return {"changes_rules": True, "defect_class": cls, "decision": decision, "summary": "New rule.", "why": "",
            "rulings": {k.replace("_", "-"): {"verdict": v, "why": "because"} for k, v in rulings.items()}}


def test_teach_settle_refuse_and_undo(bank):
    words = "Accept them when signed and coded, not when promised."
    r = lab.teach(doc(TEACH)["id"], "accept", words, judge_name="A Visitor")
    good, bad = lab.evaluate(doc(FITS)["id"]), lab.evaluate(doc(LOOKALIKE)["id"])
    assert good["settled"] and good["ruling"]["reason"] == words and good["ruling"]["judge_name"] == "A Visitor"
    assert not bad["settled"] and doc(LOOKALIKE)["decision"] == ""
    out = lab.undo_ruling(r["ruling"])
    assert [x["title"] for x in out["reopened"]] == [doc(FITS)["title"]] and out["facts_invalidated"] == 1
    assert doc(FITS)["decision"] == "" and bank.held == []


def test_a_document_is_ruled_on_once():
    lab.teach(doc(TEACH)["id"], "accept", "Yes.")
    with pytest.raises(ValueError, match="already has ruling"):
        lab.teach(doc(TEACH)["id"], "reject", "No.")


def test_nothing_is_decided_or_imitated_without_memory(monkeypatch):
    lab.load_samples([TEACH])
    monkeypatch.setattr(memory, "configured", lambda: False)
    with pytest.raises(ValueError, match="not connected"):
        lab.evaluate(doc(FITS)["id"])
    with pytest.raises(ValueError, match="not connected"):
        lab.analyze_circular("Digital signatures are no longer accepted.")
    got = {x["key"]: x["verdict"] for x in lab.race(lab.RACE_PRESETS[1])["results"]}
    assert got == {"table": "needs_review", "blind": "unavailable", "hindsight": "unavailable"}


def test_a_failed_comparison_is_not_shown_as_a_careful_refusal(monkeypatch):
    lab.load_samples([TEACH])

    def broken(*a):
        raise RuntimeError("timeout")

    monkeypatch.setattr(memory, "judge_exception", broken)
    with pytest.raises(ValueError, match="could not weigh"):
        lab.evaluate(doc(FITS)["id"])
    assert lab.race(lab.RACE_PRESETS[1])["results"][2]["verdict"] == "unavailable"


def test_race_uses_the_same_rulings_and_saves_nothing(bank):
    with pytest.raises(ValueError, match="no ruling on this defect"):
        lab.race(lab.RACE_PRESETS[0])
    lab.load_samples([TEACH])
    before = (store.q("SELECT * FROM items"), store.q("SELECT * FROM rulings"), list(bank.held))
    run = lambda p: {x["key"]: x["verdict"] for x in lab.race(p)["results"]}  # noqa: E731
    assert run(lab.RACE_PRESETS[0]) == {"table": "needs_review", "blind": "accept", "hindsight": "needs_review"}
    assert run(lab.RACE_PRESETS[1]) == {"table": "needs_review", "blind": "accept", "hindsight": "accept"}
    assert (store.q("SELECT * FROM items"), store.q("SELECT * FROM rulings"), bank.held) == before
    with pytest.raises(ValueError, match="outside the assessment period"):
        lab.race({**lab.RACE_PRESETS[1], "activity_date": "2021-03-14"})


def test_blind_memory_never_applies_an_undone_ruling(bank):
    rid = lab.load_samples([TEACH])["made"][0]
    lab.undo_ruling(rid)
    lab.teach(doc(TEACH)["id"], "reject", "No.")
    bank.held.insert(0, rid)   # memory lags behind the record
    assert lab.race(lab.RACE_PRESETS[1])["results"][1]["verdict"] == "reject"


@pytest.mark.parametrize("action,decision", [("accept", "accept"), ("reject", "reject")])
def test_fairness_replaces_both_rulings_everywhere(bank, action, decision):
    lab.load_samples([CSE, MECH])
    assert lab.fairness()["unchecked"] == 1 and "compare" not in bank.calls
    c = lab.check_fairness()["conflicts"][0]
    lab.check_fairness()
    assert bank.calls.count("compare") == 1   # a pair is asked about once
    with pytest.raises(ValueError, match="reason"):
        lab.resolve_fairness(c["returned"]["id"], c["accepted"]["id"], action)
    out = lab.resolve_fairness(c["returned"]["id"], c["accepted"]["id"], action, "Treat both alike.")
    assert bank.held == [out["ruling"]] and out["retained_in_memory"] and len(out["changed"]) == 1
    assert {doc(CSE)["decision"], doc(MECH)["decision"]} == {decision}
    assert not lab.fairness()["conflicts"]


def test_fairness_leaves_different_cases_alone(bank):
    bank.same = False
    lab.load_samples([CSE, MECH])
    out = lab.check_fairness()
    assert not out["conflicts"] and len(out["different"]) == 1
    with pytest.raises(ValueError, match="not in conflict"):
        lab.resolve_fairness(out["different"][0]["returned"]["id"], out["different"][0]["accepted"]["id"], "accept", "x")


def test_fairness_can_keep_both(bank):
    lab.load_samples([CSE, MECH])
    c = lab.check_fairness()["conflicts"][0]
    lab.resolve_fairness(c["returned"]["id"], c["accepted"]["id"], "distinguish", "The halls differed.")
    assert not lab.fairness()["conflicts"] and len(bank.held) == 2


def test_a_circular_about_something_else_changes_nothing(bank):
    lab.load_samples([TEACH])
    bank.circular = {**reading(), "changes_rules": False, "defect_class": "none", "decision": "none"}
    assert lab.analyze_circular("The canteen will be closed on Friday.")["applies"] is False
    assert not store.q("SELECT * FROM circulars") and len(bank.held) == 1


def test_circular_retires_only_what_it_contradicts(bank):
    eoffice, camp = lab.load_samples([TEACH, CSE])["made"]
    lab.evaluate(doc(FITS)["id"])
    # even if memory says a ruling about another defect falls, the record does not allow it
    bank.circular = reading(**{eoffice.replace("-", "_"): "falls", camp.replace("-", "_"): "falls"})
    c = lab.analyze_circular(lab.SAMPLE_CIRCULARS[0]["text"])
    assert [r["id"] for r in c["falls"]] == [eoffice] and [r["id"] for r in c["stands"]] == [camp]
    assert len(c["recheck"]) == 2 and doc(FITS)["decision"] == "accept"   # reading changes nothing
    out = lab.apply_circular(c["circular_id"])
    assert bank.held == [camp, out["ruling"]] and doc(FITS)["decision"] == "" and doc(CSE)["decision"] == "accept"
    with pytest.raises(ValueError, match="Already applied"):
        lab.apply_circular(c["circular_id"])


def test_circular_must_be_read_again_if_rulings_changed(bank):
    rid = lab.load_samples([TEACH])["made"][0]
    bank.circular = reading()
    c = lab.analyze_circular("Digital signatures are not accepted.")
    assert [r["id"] for r in c["unsure"]] == [rid]   # no answer about a ruling is never taken as permission
    lab.load_samples([CSE])
    with pytest.raises(ValueError, match="changed"):
        lab.apply_circular(c["circular_id"])


def test_sample_circulars_say_they_are_fictional():
    assert all("FICTIONAL EXAMPLE" in s["text"] for s in lab.SAMPLE_CIRCULARS)


def test_lab_stays_out_of_the_desk_and_other_colleges(bank):
    before = (review.overview()["runs"], review.cross_checks())
    lab.load_samples([TEACH])
    lab.evaluate(doc(FITS)["id"])
    bank.circular = reading()
    lab.apply_circular(lab.analyze_circular("Digital signatures are not accepted.")["circular_id"])
    o = review.overview()
    assert (o["runs"], review.cross_checks()) == before and not o["recent"] and not o["standing_rulings"]
    assert not TestClient(main.app, client=("127.0.0.1", 1)).get("/api/state").json()["runs"]
    assert not review.shared_rulebook()   # an invented circular is never lent to another college


@pytest.mark.parametrize("path,body", [
    ("samples", {"files": 5}), ("teach", {"item_id": "abc"}), ("evaluate", {"item_id": None}), ("race", {}),
    ("circular/apply", {}), ("circular/analyze", {"text": " "}), ("undo_ruling", {"ruling_id": "R-999"})])
def test_a_malformed_request_is_refused_plainly(path, body):
    r = TestClient(main.app, client=("127.0.0.1", 1)).post("/api/lab/" + path, json=body)
    assert r.status_code == 400 and "invalid literal" not in r.json()["detail"]


def test_a_ruling_has_a_length_limit():
    with pytest.raises(ValueError, match="under 600"):
        lab.teach(doc(TEACH)["id"], "accept", "x" * 601)


def test_start_over_gives_a_new_bank_and_spares_the_rest():
    store.x("INSERT INTO rulings(id,institution,active) VALUES('R-900',?,1)", (review.A,))
    lab.load_samples([TEACH])
    old, other = review.bank_for(lab.LAB), review.bank_for(review.A)
    assert lab.reset()["rulings"] == [] and not doc(TEACH)["decision"]
    assert review.bank_for(lab.LAB) != old and review.bank_for(review.A) == other
    assert store.q("SELECT * FROM rulings WHERE id='R-900'")


def test_reading_is_open_but_every_change_needs_the_key(bank, monkeypatch):
    monkeypatch.setattr(main, "PASSWORD", "k")
    c = TestClient(main.app)
    for path in ("state", "examples", "fairness", "fairness?seed=1"):
        assert c.get("/api/lab/" + path).status_code == 200
    assert not bank.calls and not store.q("SELECT * FROM rulings")
    for path in ("reset", "samples", "teach", "evaluate", "undo_ruling", "race", "fairness/check", "fairness/resolve",
                 "circular/analyze", "circular/apply"):
        assert c.post("/api/lab/" + path, json={}).status_code == 401
    assert c.post("/api/lab/teach", json={}, headers={"x-demo-key": "k"}).status_code == 400


# ---- one letter ----
def test_one_letter_stops_the_same_files_and_forgetting_it_lets_them_pass(bank, monkeypatch):
    def no_call(*a, **k):
        raise AssertionError("a shipped file asked Gemini")
    monkeypatch.setattr(review.engine, "client", no_call)
    monkeypatch.setattr(review.engine, "CACHE_DIR", review.engine.HERE / "no-such-folder")
    monkeypatch.setattr(memory, "letter_covers", lambda b, letters, title, text: bank.calls.append("letter") or {
        "verdict": "still_counts" if "spectacles" in text else "excluded", "ruling_id": letters[0]["id"], "why": "w"})
    web = TestClient(main.app)
    web.headers["X-Lab"] = web.get("/api/lab/state").headers["X-Lab"]

    def check():
        return [web.post("/api/lab/letter/check", json={"file": f}).json() for f in lab.LETTER_FILES]
    before = check()
    assert all(r["checker_passed"] and r["passed"] and not r["compared"] for r in before) and bank.calls == []
    shared = len(review.shared_rulebook())
    made = web.post("/api/lab/letter/teach", json={"text": lab.SAMPLE_LETTER}).json()
    assert made["retained_in_memory"] and made["ruling"] in bank.held
    assert web.post("/api/lab/letter/teach", json={"text": "Another."}).status_code == 400
    after = check()
    assert [r["passed"] for r in after] == [False, False, True] and after[0]["letter"] == made["ruling"]
    assert all(r["checker_passed"] for r in after)          # the checker did not change its mind; memory did
    assert web.post("/api/lab/undo_ruling", json={"ruling_id": made["ruling"]}).status_code == 200
    assert all(r["passed"] and not r["compared"] for r in check())
    assert web.get("/api/lab/letter").json()["letter"] is None
    assert len(review.shared_rulebook()) == shared


def test_the_practice_letter_never_reaches_another_college(bank):
    lab.letter_teach(lab.SAMPLE_LETTER)
    assert review.shared_rulebook() == [] and review.borrow_shared("Real College")["added"] == []


def test_the_letter_page_says_so_when_memory_is_out_of_reach(bank, monkeypatch):
    lab.letter_teach(lab.SAMPLE_LETTER)
    monkeypatch.setattr(memory, "configured", lambda: False)
    with pytest.raises(ValueError, match="not connected"):
        lab.letter_check(lab.LETTER_FILES[0])
    with pytest.raises(ValueError):
        lab.letter_check("../app/.env")


def test_the_sample_letter_is_a_sentence_an_accreditor_published():
    assert lab.SAMPLE_LETTER.rstrip(".") in [f["finding"] if "finding" in f else " ".join(map(str, f.values()))
                                            for f in review.findings()] or any(
        lab.SAMPLE_LETTER.rstrip(".") in str(v) for f in review.findings() for v in f.values())


# ---- every visitor has their own lab ----
class Visitor:
    """One browser: it keeps the token it is given and sends it with every call."""
    def __init__(self, token=""):
        self.web = TestClient(main.app, client=("127.0.0.1", 1))
        self.token = token

    def __call__(self, path, body=None, status=200):
        r = self.web.request("GET" if body is None else "POST", "/api/lab/" + path, json=body,
                             headers={"X-Lab": self.token})
        assert r.status_code == status, r.text
        self.token = r.headers["X-Lab"]
        return r.json()

    def doc(self, file):
        return next(d for d in self("state")["docs"] if d["file"] == file)

    def sees(self):
        s = self("state")
        return [s["docs"], s["rulings"], self("letter")["letter"], self("fairness")]


@pytest.fixture
def banks(monkeypatch):
    """One set of rulings per bank, and a list of every memory call."""
    held, calls = {}, []

    def on(name, fn):
        monkeypatch.setattr(memory, name, lambda b, *a, **k: (calls.append(name), fn(b, *a))[1])

    on("ensure_bank", lambda b, *a: None)
    on("note", lambda b, *a: None)
    on("retain_ruling", lambda b, r: held.setdefault(b, {}).update({r["id"]: r}))
    on("invalidate_ruling", lambda b, rid, why: len([held[b].pop(rid)]))
    on("recall_rulings", lambda b, q: [{"ruling_id": i, "text": "", "score": 0.9} for i in held.get(b, {})])
    held["calls"] = calls
    return held


def test_two_visitors_do_not_see_each_other(banks):
    one, two = Visitor(), Visitor()
    untouched = two.sees()
    one("letter/teach", {"text": "One's letter."})
    one("teach", {"item_id": one.doc(TEACH)["id"], "decision": "accept", "reason": "One accepts."})
    one("samples", {"files": [CSE, MECH]})
    assert one("fairness/check", {})["conflicts"] and one("evaluate", {"item_id": one.doc(FITS)["id"]})["settled"]
    assert two.sees() == untouched and one.token != two.token
    two("letter/teach", {"text": "Two's letter."})
    two("teach", {"item_id": two.doc(TEACH)["id"], "decision": "reject", "reason": "Two returns."})
    assert one("letter")["letter"]["reason"] == "One's letter." and two("letter")["letter"]["reason"] == "Two's letter."
    assert (one.doc(TEACH)["decision"], two.doc(TEACH)["decision"]) == ("accept", "reject")
    race = [{x["key"]: x["verdict"] for x in v("race", lab.RACE_PRESETS[1])["results"]} for v in (one, two)]
    assert [r["hindsight"] for r in race] == ["accept", "reject"]   # each race asked its own visitor's memory
    calls = banks.pop("calls")
    assert calls and sorted(len(b) for b in banks.values()) == [2, 4]
    # one visitor cannot reach the other's records by their numbers
    theirs = one("state")["rulings"][0]["id"]
    assert "not active" in two("undo_ruling", {"ruling_id": theirs}, 400)["detail"]
    assert "not in the Judge Lab" in two("evaluate", {"item_id": one.doc(LOOKALIKE)["id"]}, 400)["detail"]


def test_a_circular_read_by_one_visitor_cannot_be_applied_by_another(bank):
    one, two = Visitor(), Visitor()
    one("samples", {"files": [TEACH]})
    bank.circular = reading()
    c = one("circular/analyze", {"text": "Digital signatures are not accepted."})
    assert "Read the circular first" in two("circular/apply", {"circular_id": c["circular_id"]}, 400)["detail"]
    assert one("circular/apply", {"circular_id": c["circular_id"]})["ruling"]


def test_starting_over_leaves_the_other_visitor_alone(banks):
    one, two = Visitor(), Visitor()
    for v in (one, two):
        v("letter/teach", {"text": "Mine."})
        v("samples", {"files": [TEACH]})
    kept, token, bank_of = two.sees(), one.token, lambda v: review.bank_for(lab.lab_name(v.token))
    before = bank_of(one), bank_of(two)
    one("reset", {})
    assert one.token == token and one("state")["rulings"] == [] and one("letter")["letter"] is None
    assert two.sees() == kept and bank_of(two) == before[1] and bank_of(one) not in before


@pytest.mark.parametrize("made_up", ["", "x", "0" * 48, "A" * 48, "0" * 47, "0" * 48 + "0", "%", "' OR 1=1 --", lab.LAB])
def test_a_made_up_token_gets_a_fresh_lab(banks, made_up):
    one = Visitor()
    one("letter/teach", {"text": "Private."})
    other = Visitor(made_up)
    docs, rulings, letter, _ = other.sees()
    assert other.token not in (made_up, one.token) and len(other.token) == 48
    assert rulings == [] and letter is None and len(docs) == len(lab.SEED_DOCS)
    assert not {d["id"] for d in docs} & {d["id"] for d in one("state")["docs"]}


def test_a_lab_over_a_day_old_is_replaced_and_removed(banks):
    one, two = Visitor(), Visitor()
    for v in (one, two):
        v("letter/teach", {"text": "Mine."})
    old, name = one.token, lab.lab_name(one.token)
    store.x("UPDATE runs SET created=created-90000 WHERE institution=?", (name,))
    assert one("letter")["letter"] is None and one.token != old
    for t in ("runs", "rulings"):
        assert not store.q(f"SELECT 1 FROM {t} WHERE institution=?", (name,))
    assert store.meta_get("round:" + name) is None and name not in str(store.q("SELECT detail FROM audit"))
    assert store.q("SELECT COUNT(*) n FROM items")[0]["n"] == 2 * len(lab.SEED_DOCS)
    assert two("letter")["letter"]["reason"] == "Mine."


def test_opening_the_lab_asks_memory_nothing(banks):
    v = Visitor()
    for path in ("state", "letter", "fairness", "examples"):
        v(path)
    assert not v("evaluate", {"item_id": v.doc(FITS)["id"]})["settled"]   # nothing taught, so there is nothing to ask
    v("letter/check", {"file": lab.LETTER_FILES[0]})
    v("reset", {})
    assert banks["calls"] == []
    v("samples", {"files": [TEACH]})
    assert banks["calls"][0] == "ensure_bank"


def test_what_visitors_do_stays_off_the_desk(banks):
    v = Visitor()
    web, before = v.web, None
    for taught in (False, True):
        if taught:
            v("letter/teach", {"text": "Only mine."})
            v("samples", {"files": [TEACH]})
            v("evaluate", {"item_id": v.doc(FITS)["id"]})
        got = [web.get("/api/" + p).json() for p in ("state", "memory", "audit", "overview", "shared_rulebook")]
        before = before or got
    assert got == before


def test_the_saved_rehearsal_plays_for_two_visitors_at_once(monkeypatch):
    import json

    import rehearse
    rehearse.Tape(json.loads(rehearse.TAPE.read_text(encoding="utf-8"))).plug_in(memory, monkeypatch.setattr)
    visitors = Visitor(), Visitor()
    for v in visitors:
        v("samples", {"files": [TEACH]})
    for v in visitors:
        assert v("evaluate", {"item_id": v.doc(FITS)["id"]})["settled"]
        v("reset", {})   # the letter was recorded in a memory holding nothing else
        assert v("letter/teach", {"text": lab.SAMPLE_LETTER})["retained_in_memory"]
    for v in visitors:
        stopped = [not v("letter/check", {"file": f})["passed"] for f in lab.LETTER_FILES]
        v("undo_ruling", {"ruling_id": v("letter")["letter"]["id"]})
        assert stopped == [True, True, False] and v("letter")["letter"] is None


def test_memory_is_told_the_plain_name_of_the_college():
    r = {"id": "R-001", "department": "CSE", "defect_label": "No seal", "decision": "accept", "reason": "Yes.",
         "source_title": "Camp", "scope": "institution"}
    for origin in ("", "accreditor"):
        a, b = ({**r, "origin": origin, "institution": i} for i in (lab.LAB, lab.lab_name("0" * 48)))
        assert memory.ruling_text(a) == memory.ruling_text(b)


def test_rulings_made_at_the_same_moment_get_different_numbers():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(lambda _: store.next_ruling_id(), range(40)))) == 40


def test_what_one_visitor_asks_hindsight_is_not_shown_to_another():
    web = TestClient(main.app, client=("127.0.0.1", 1))
    a, b = web.get("/api/lab/examples").headers["X-Lab"], web.get("/api/lab/examples").headers["X-Lab"]
    store.lab.set(lab.lab_name(a))
    memory._announce("recall", "only visitor A asked this")
    store.lab.set("")

    def seen(path, **h):
        return "only visitor A asked this" in web.get(path, headers=h).text
    assert seen("/api/hindsight/live", **{"X-Lab": a})
    assert not seen("/api/hindsight/live", **{"X-Lab": b}) and not seen("/api/hindsight/live")


def test_the_desk_cannot_touch_a_visitors_lab_by_guessing_numbers():
    web = TestClient(main.app, client=("127.0.0.1", 1))
    token = web.get("/api/lab/examples").headers["X-Lab"]
    theirs = lab.lab_name(token)
    item = store.q("SELECT i.id FROM items i JOIN runs r ON r.id=i.run_id WHERE r.institution=? LIMIT 1", (theirs,))[0]["id"]
    r = web.post("/api/rule", json={"item_id": item, "decision": "accept", "reason": "x", "standing": True, "scope": "institution"})
    assert r.status_code == 400 and "another visitor" in r.json()["detail"]
    assert not store.q("SELECT 1 FROM rulings WHERE institution=?", (theirs,)) and theirs not in review.institutions()


def test_a_malformed_request_gets_a_plain_answer_and_a_lab_is_not_one_of_the_desks_colleges():
    web = TestClient(main.app, client=("127.0.0.1", 1))
    for path, body in (("/api/rule", {}), ("/api/rule", {"item_id": None}), ("/api/ripple", {}),
                       ("/api/undo", {"item_id": 10 ** 30}), ("/api/lab/evaluate", {"item_id": 10 ** 30})):
        assert web.post(path, json=body).status_code == 400, path
    theirs = lab.lab_name(web.get("/api/lab/examples").headers["X-Lab"])
    for path in ("/api/handbook.md", "/api/history", "/api/memory_map"):
        assert web.get(path, params={"institution": theirs}).status_code == 404


def test_a_visitors_lab_cannot_be_read_or_changed_from_the_desk_by_any_number():
    web = TestClient(main.app, client=("127.0.0.1", 1))
    token = web.get("/api/lab/examples").headers["X-Lab"]
    theirs = lab.lab_name(token)
    web.post("/api/lab/letter/teach", json={"text": lab.SAMPLE_LETTER}, headers={"X-Lab": token})
    run = store.q("SELECT id FROM runs WHERE institution=? LIMIT 1", (theirs,))[0]["id"]
    item = store.q("SELECT id FROM items WHERE run_id=? LIMIT 1", (run,))[0]["id"]
    rid = store.q("SELECT id FROM rulings WHERE institution=?", (theirs,))[0]["id"]
    assert web.get(f"/api/run/{run}").status_code == web.get(f"/api/report/{run}.csv").status_code == 404
    assert web.post("/api/reconfirm", json={"ruling_id": rid}).status_code == 400
    review.apply_query(review.A, "Sign everything.", "missing_endorsement", "reject", review.METRIC_KEY, "", [item])
    assert store.q("SELECT decision FROM items WHERE id=?", (item,))[0]["decision"] is None


def test_opening_labs_never_touches_the_desks_audit_trail_and_does_not_grow_without_end(monkeypatch):
    store.audit("department", "precheck", file="a.pdf")
    monkeypatch.setattr(lab, "MAX_UNTOUCHED", 5)
    mine = lab.open_lab("")
    store.x("INSERT INTO rulings(id,institution,department,defect_class,decision,reason,created) VALUES('R-900',?,'','x','accept','r',1)",
            (lab.lab_name(mine),))
    for _ in range(20):
        last = lab.open_lab("")
    left = {r["institution"] for r in store.q("SELECT DISTINCT institution FROM runs WHERE institution LIKE ?", (lab.LAB + " visit %",))}
    assert len(left) <= 7 and lab.lab_name(last) in left and lab.open_lab(mine) == mine   # a lab in use is kept
    assert store.q("SELECT COUNT(*) n FROM audit WHERE action='precheck'")[0]["n"] == 1


def test_the_new_demo_button_works_and_a_visitor_then_gets_a_fresh_lab():
    web = TestClient(main.app, client=("127.0.0.1", 1))
    token = web.get("/api/lab/examples").headers["X-Lab"]
    assert web.post("/api/reset", json={}).status_code == 200
    again = web.get("/api/lab/state", headers={"X-Lab": token})
    assert again.headers["X-Lab"] != token and len(again.json()["docs"]) == len(lab.SEED_DOCS)
