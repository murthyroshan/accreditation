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
    lab.undo_ruling(made["ruling"])
    assert all(r["passed"] and not r["compared"] for r in check()) and lab.letter_state()["letter"] is None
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
