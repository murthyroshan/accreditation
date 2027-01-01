"""The Rejection Map: it names no college, warns without ever returning a file, and shows only what is on record."""
import json
import re
import sys
import threading
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "eval")]
import build_map  # noqa: E402
import engine  # noqa: E402
import main  # noqa: E402
import memory  # noqa: E402
import rejections  # noqa: E402
import review  # noqa: E402
import store  # noqa: E402

HERE, REAL_SECOND = review.A, rejections.second_reader
CAMP = {"title": "Yoga Day", "text": "Two hundred of our students did yoga on the college ground on 21 June. " * 3, "quote": "", "reason": ""}


@pytest.fixture(autouse=True)
def desk(tmp_path, monkeypatch):
    held = {}
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "map.db")
    store.init()
    store.meta_set("epoch", "maptest")
    monkeypatch.setattr(main, "PASSWORD", "")
    for name, fn in {"configured": lambda: True, "ensure_bank": lambda *a: None, "note": lambda *a: None, "belief_behind": lambda *a: None,
                     "retain_ruling": lambda b, r: held.update({r["id"]: memory.ruling_text(r)}),
                     "invalidate_ruling": lambda b, i, w: len([held.pop(i)]),
                     "recall_rulings": lambda b, q: [{"ruling_id": i, "text": "", "score": .9} for i in held]}.items():
        monkeypatch.setattr(memory, name, fn)
    return held


@pytest.fixture
def web():
    return TestClient(main.app)


def test_the_public_map_names_no_college_and_holds_no_private_detail():
    raw = rejections.MAP.read_text("utf-8")
    assert not re.search(r"https?:|www\.|\.ac\.in|\.edu|\.org", raw) and engine.hide_private(raw) == raw
    m = json.loads(raw)
    for p in m["patterns"]:
        assert p["quotes"] and len(set(p["colleges"])) == len(p["colleges"]) >= 2
        assert all(1 <= c <= m["colleges"] for c in p["colleges"]) and p["sentences"] >= len(p["colleges"])
        assert not re.search(r"(?i)\b(dr|prof|shri|smt|mrs?)\b\.? [A-Z]", " ".join(p["quotes"]))
    assert len(m["by_college"]) == m["colleges"] and sum(c["refusals"] for c in m["by_college"]) == m["refusals"]
    assert sum(c["repeated"] for c in m["by_college"]) == m["repeated"] and m["sorting_checked_by_people"] is False


def test_building_the_map_counts_colleges_not_sentences_and_refuses_an_invented_quote(monkeypatch):
    monkeypatch.setattr(build_map, "PATTERNS", {"days": ("Outreach", "Days", "Not counted.", "", ["Exclude Yoga Day"])})
    f = [{"kind": "not_counted", "quote": q, "college": c} for q, c in
         (("Exclude Yoga Day", "a.in"), ("Please exclude yoga day.", "a.in"), ("EXCLUDE yoga day!", "b.in"), ("Something else", "b.in"))]
    m = build_map.build(f, {build_map.key(x["quote"]): ["days"] for x in f[:3]})
    assert (m["patterns"][0]["colleges"], m["patterns"][0]["sentences"], m["repeated"], m["refusals"]) == ([1, 2], 3, 3, 4)
    monkeypatch.setitem(build_map.PATTERNS, "days", ("Outreach", "Days", "Not counted.", "", ["Exclude Sports Day"]))
    with pytest.raises(SystemExit, match="word for word"):
        build_map.build(f, {})


def test_a_warning_sends_a_matching_file_to_a_person_and_withdrawing_it_stops_that(desk, web, monkeypatch):
    r = web.post("/api/rejections/protect", json={"institution": HERE, "refusal": "days"}).json()
    assert r["retained_in_memory"] and web.get("/api/rejections", params={"institution": HERE}).json()["protected"] == {"days": r["ruling"]}
    assert "has not said it" in desk[r["ruling"]] and "from a query the accreditor sent" not in desk[r["ruling"]]
    monkeypatch.setattr(memory, "letter_covers", lambda b, ls, t, x: {"verdict": "excluded", "ruling_id": ls[0]["id"], "why": "A day."})
    out = review.against_letters(dict(CAMP), {"route": "clean"}, HERE)
    assert out["route"] == "review" and "met at other colleges" in out["note"] and "accreditor's letter" not in out["note"]
    assert "decision" not in out
    assert web.post("/api/ripple", json={"ruling_id": r["ruling"]}).status_code == 200
    assert review.against_letters(dict(CAMP), {"route": "clean"}, HERE) == {"route": "clean"}
    assert web.get("/api/rejections", params={"institution": HERE}).json()["protected"] == {}


@pytest.mark.parametrize("backend", ["hindsight", "table"])
def test_a_refusal_from_elsewhere_never_returns_a_file_by_itself(desk, monkeypatch, backend):
    rejections.protect(HERE, "days")
    monkeypatch.setattr(memory, "judge_applicability", lambda b, l, t, x, c: {
        "applies": True, "ruling_id": c[0]["id"], "confidence": "high", "why": "", "differences": "", "reading_holds": True})
    item = {**CAMP, "defect_class": "not_valid_evidence", "explanation": ""}
    out = review.consult(item, HERE, "Physics", review.METRIC_KEY, backend)
    assert out["route"] == "review" and not out.get("decision")


def test_a_warning_is_not_passed_on_as_an_accreditors_ruling(desk):
    rejections.protect(HERE, "days")
    assert review.shared_rulebook() == []


def test_only_sensible_warnings_are_taken(web):
    say = lambda **b: web.post("/api/rejections/protect", json=b).status_code  # noqa: E731
    assert say(institution=HERE, refusal="days") == 200 and say(institution=HERE, refusal="days") == 400
    assert [say(institution=HERE, refusal="isbn"), say(institution=HERE, refusal="made-up"), say(institution="Nowhere", refusal="days"),
            say(institution=main.judge_lab.lab_name("x"), refusal="days"), say()] == [400] * 5
    assert store.q("SELECT COUNT(*) n FROM rulings")[0]["n"] == 1


@pytest.fixture(autouse=True)
def _no_real_gemini(monkeypatch):
    monkeypatch.setattr(rejections, "second_reader", lambda claim: None)


@pytest.mark.parametrize("hindsight,gemini,shown", [
    ("refused", "refused", "refused"), ("refused", "fine", "disagree"), ("refused", "depends", "disagree"),
    ("cannot_tell", "depends", "cannot_tell"), ("cannot_tell", "refused", "disagree"),
    ("not_refused", "fine", "not_refused"), ("not_refused", "refused", "disagree"), ("refused", None, "refused")])
def test_the_app_answers_only_when_its_two_readers_agree(web, monkeypatch, hindsight, gemini, shown):
    _answers(monkeypatch, hindsight, "days", ask="Who came?", words="Yoga Day")
    monkeypatch.setattr(rejections, "second_reader", lambda claim: gemini and {"verdict": gemini, "why": "its own reason"})
    r = web.post("/api/rejections/ask", json={"claim": "Yoga Day on campus with our students"}).json()
    assert r["verdict"] == shown and r["readers"]["hindsight"]["why"] == "w"
    assert (r["readers"]["gemini"] or {}).get("why") == ("its own reason" if gemini else None)
    assert not (shown == "disagree" and r["ask"])


def test_a_silent_gemini_holds_back_neither_an_answer_nor_an_error(web, monkeypatch):
    import time
    free = threading.Event()
    monkeypatch.setattr(rejections, "second_reader", lambda claim: free.wait(15) and None)
    monkeypatch.setattr(rejections, "SECOND_WAIT_S", 0.3)
    _answers(monkeypatch, "refused", "days")
    claim, t0 = {"claim": "Yoga Day on campus with our students"}, time.monotonic()
    r = web.post("/api/rejections/ask", json=claim).json()
    assert r["verdict"] == "refused" and r["readers"]["gemini"] is None

    def down(*a):
        raise RuntimeError("Hindsight gave no clear answer. Please try again.")
    monkeypatch.setattr(memory, "compare_refusals", down)
    assert web.post("/api/rejections/ask", json=claim).status_code == 502
    assert time.monotonic() - t0 < 5
    free.set()


def test_the_readers_are_compared_even_when_memory_finds_nothing(monkeypatch):
    _answers(monkeypatch, "refused", "days", found=())
    monkeypatch.setattr(rejections, "second_reader", lambda claim: {"verdict": "refused", "why": "r"})
    assert rejections.would_refuse("Yoga Day on campus with our students")["verdict"] == "disagree"


def test_the_second_reader_sees_no_phone_number_and_its_absence_or_nonsense_is_no_opinion(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(engine, "_ask", lambda data, *a, **k: sent.append(data.decode()) or {"why": "w", "verdict": "fine"})
    assert REAL_SECOND("Yoga Day, call 9876543210", tmp_path) == {"verdict": "fine", "why": "w"} and "9876543210" not in sent[0]
    monkeypatch.setattr(engine, "_ask", lambda *a, **k: {"why": "w", "verdict": "maybe"})
    assert REAL_SECOND("Yoga Day on campus", tmp_path) is None

    def down(*a, **k):
        raise engine.NotChecked("busy")
    monkeypatch.setattr(engine, "_ask", down)
    assert REAL_SECOND("Yoga Day on campus", tmp_path) is None


def _answers(monkeypatch, verdict, pid, found=("days", "own_students", "other_metric"), ask="", words=""):
    calls = []
    monkeypatch.setattr(memory, "ensure_refusals", lambda b, ps: calls.append(len(ps)))
    monkeypatch.setattr(memory, "recall_refusals", lambda b, c: list(found))
    monkeypatch.setattr(memory, "compare_refusals", lambda b, c, ps: {"verdict": verdict, "pattern_id": pid, "why": "w", "ask": ask, "words": words})
    return calls


def test_asking_shows_the_refusal_on_record_and_fills_memory_once(web, monkeypatch):
    calls = _answers(monkeypatch, "refused", "days")
    for _ in range(2):
        r = web.post("/api/rejections/ask", json={"claim": "Yoga Day on campus with our students"}).json()
    assert r["verdict"] == "refused" and r["refusal"]["quotes"] and r["compared"] == 3 and calls == [len(rejections.patterns())]


@pytest.mark.parametrize("named", ["isbn", "invented", ""])   # not among what was recalled, not on the map, nothing at all
def test_a_refusal_that_was_not_recalled_is_never_shown(monkeypatch, named):
    _answers(monkeypatch, "refused", named)
    r = rejections.would_refuse("Yoga Day on campus with our students")
    assert r["verdict"] == "cannot_tell" and r["refusal"] is None


def test_a_doubt_no_accreditor_is_on_record_as_having_is_not_passed_on(monkeypatch):
    _answers(monkeypatch, "cannot_tell", "", ask="Were the doctors on your staff?")   # seen on live Hindsight
    r = rejections.would_refuse("Two doctors tested 130 villagers")
    assert (r["verdict"], r["ask"], r["refusal"]) == ("unknown", "", None)
    for pid, words in (("own_students", ""), ("own_students", "our students"), ("own_students", "cal"), ("other_metric", "medical camp")):
        _answers(monkeypatch, "cannot_tell", pid, ask="Is it?", words=words)   # no words, not its words, part of one, other records
        assert rejections.would_refuse("We held a medical camp")["verdict"] == "unknown"
    _answers(monkeypatch, "cannot_tell", "own_students", ask="Who came?", words="Medical camp.")
    r = rejections.would_refuse("We held a medical camp")
    assert (r["verdict"], r["ask"], r["refusal"]["id"]) == ("cannot_tell", "Who came?", "own_students")


def test_a_doubt_about_a_claim_in_another_script_is_kept(monkeypatch):
    claim = "\u0939\u092e\u0928\u0947 \u0915\u0949\u0932\u0947\u091c \u092e\u0947\u0902 \u0936\u093f\u0935\u093f\u0930 \u0932\u0917\u093e\u092f\u093e"
    _answers(monkeypatch, "cannot_tell", "own_students", ask="Who came?", words=" ".join(claim.split()[1:3]))
    assert rejections.would_refuse(claim)["verdict"] == "cannot_tell"


def test_no_internet_is_said_in_plain_words(web, monkeypatch):
    def cut(*a):
        raise OSError("Cannot connect to host api.hindsight.ai:443 ssl:default [getaddrinfo failed]")
    _answers(monkeypatch, "refused", "days")
    monkeypatch.setattr(memory, "recall_refusals", cut)
    r = web.post("/api/rejections/ask", json={"claim": "Yoga Day on campus with our students"})
    assert r.status_code == 502 and "could not be reached" in r.json()["detail"] and "ssl" not in r.text


def test_what_is_unknown_is_said_plainly(monkeypatch):
    _answers(monkeypatch, "not_refused", "days", ask="Who came?")
    r = rejections.would_refuse("Doctors treated 130 villagers")
    assert r["refusal"] is None and r["ask"] == ""
    _answers(monkeypatch, "refused", "days", found=("gone",))
    assert rejections.would_refuse("Doctors treated 130 villagers")["verdict"] == "unknown"


def test_a_claim_that_says_nothing_or_too_much_is_turned_away_before_any_call(web, monkeypatch):
    calls = _answers(monkeypatch, "refused", "days")
    assert [web.post("/api/rejections/ask", json=b).status_code for b in ({}, {"claim": " hi "}, {"claim": "x" * 700}, {"claim": None})] == [400] * 4
    assert not calls


def test_memory_out_of_reach_is_said_and_the_next_ask_stores_the_map_again(web, monkeypatch):
    def down(*a):
        raise memory.MemoryUnavailable("The Hindsight credit has run out.")
    _answers(monkeypatch, "refused", "days")
    monkeypatch.setattr(memory, "ensure_refusals", down)
    r = web.post("/api/rejections/ask", json={"claim": "Yoga Day on campus with our students"})
    assert r.status_code == 502 and "credit" in r.json()["detail"]
    calls = _answers(monkeypatch, "refused", "days")
    assert web.post("/api/rejections/ask", json={"claim": "Yoga Day on campus with our students"}).status_code == 200 and calls


def test_what_hindsight_is_sent_and_how_its_answer_is_read(monkeypatch):
    sent = {}
    ns = types.SimpleNamespace
    monkeypatch.setattr(memory, "_client", memory._Announced(ns(
        create_bank=lambda **k: None, retain_batch=lambda **k: sent.update(items=k["items"]),
        recall=lambda **k: ns(results=[ns(metadata={"pattern_id": "days"}, document_id=""), ns(metadata=None, document_id="refusal-isbn"),
                                       ns(metadata={"pattern_id": "days"}, document_id="")]),
        reflect=lambda **k: (sent.update(query=k["query"]), ns(structured_output={"verdict": "refused", "pattern_id": " days ", "why": "a  b", "ask": "", "words": "Yoga Day"}))[1])))
    ps = rejections.patterns()
    memory.ensure_refusals("b", list(ps.values()))
    assert len(sent["items"]) == len(ps) and len({i["document_id"] for i in sent["items"]}) == len(ps)
    assert memory.recall_refusals("b", "Yoga Day") == ["days", "isbn"]
    out = memory.compare_refusals("b", "Yoga Day, call 9876543210", [ps["days"]])
    assert out == {"verdict": "refused", "pattern_id": "days", "why": "a b", "ask": "", "words": "Yoga Day"} and "9876543210" not in sent["query"]
    assert ps["days"]["quotes"][0] in sent["query"]   # the accreditor's words, not only our summary of them


def test_another_hindsight_account_gets_the_map_stored_again(web, monkeypatch):
    for how in ("empty", "404"):
        store.meta_set("map:" + rejections._bank(), "stored")      # true of the account used before
        full = []
        _answers(monkeypatch, "refused", "days")
        monkeypatch.setattr(memory, "ensure_refusals", lambda b, ps: full.append(len(ps)))

        def recall(b, c):
            if not full and how == "404":
                raise RuntimeError("(404) Reason: Not Found")
            return ["days"] if full else []
        monkeypatch.setattr(memory, "recall_refusals", recall)
        assert web.post("/api/rejections/ask", json={"claim": "Yoga Day on campus"}).json()["verdict"] == "refused"
        assert full == [len(rejections.patterns())]


def test_a_warning_is_never_described_as_this_colleges_accreditor_or_reviewer(web):
    rid = rejections.protect(HERE, "days")["ruling"]
    said = next(e["text"] for e in review.history(HERE)["events"] if e["ruling"] == rid)
    assert said.startswith("Warned from other colleges") and "ruled" not in said
    t = web.get("/api/trace", params={"ruling_id": rid}).json()["ruling"]
    assert (t["origin"], t["source"]) == ("elsewhere", "")


def test_a_warning_does_not_stand_in_the_way_of_the_reviewers_own_ruling(web):
    rejections.protect(HERE, "own_students")
    run = store.x("INSERT INTO runs(batch,institution,department,memory_on,created) VALUES('batch1',?,'Physics',1,1)", (HERE,))
    item = store.x("INSERT INTO items(run_id,file,sha,title,engine_verdict,defect_class,reason,quote,page,explanation,route) "
                   "VALUES(?,'f.pdf','s','T','needs_review','not_for_community','','',1,'','review')", (run,))
    r = web.post("/api/rule", json={"item_id": item, "decision": "accept", "reason": "Residents came too.", "standing": True}).json()
    assert r["conflicts_with"] == [] and "own_students" in rejections.the_map(HERE)["protected"]


def test_pressing_twice_warns_once(web):
    got, gate = [], threading.Barrier(8)

    def press():
        gate.wait()
        got.append(web.post("/api/rejections/protect", json={"institution": HERE, "refusal": "days"}).status_code)
    ts = [threading.Thread(target=press) for _ in range(8)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert sorted(got) == [200] + [400] * 7 and store.q("SELECT COUNT(*) n FROM rulings")[0]["n"] == 1
