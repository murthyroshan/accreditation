"""Second Look: a ruling is tried on past files before it is remembered. The AI reader is replaced by a stand-in.

Run:  python -m pytest tests/test_second_look.py -q
"""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import engine  # noqa: E402
import judge_lab as lab  # noqa: E402
import main  # noqa: E402
import memory  # noqa: E402
import second_look as look  # noqa: E402
import store  # noqa: E402

SEAL, SOURCE = "missing_endorsement", {"title": "Camp", "text": "Signed in the e-office. No seal."}


class Reader:
    """Answers as each test sets it to. `words` is what the clerk says of each file, one answer per call."""
    def __init__(self):
        self.words, self.fair, self.quote, self.pick, self.rules = ["yyyny"], "yynny", "The signature box is blank", "C", ["Accept it if signed."]
        self.seen, self.down = [], None

    def __call__(self, ask, schema, **data):
        self.seen.append((ask, data))
        if ask == self.down:
            raise engine.NotChecked("no answer")
        if ask == look.CLERK:
            said = self.words.pop(0) if len(self.words) > 1 else self.words[0]
            return {"conditions": ["from the e-office"], "files": [
                {"id": i, "facts": "", "unmatched": "", "covered": "yes" if v == "y" else "no"} for i, v in zip("ABCDE", said)]}
        if ask == look.AUDITOR:
            other = {"accept": "return", "return": "accept"}[data["decision"]]
            return {"needed": "", "files": [{"id": i, "words": self.quote, "difference": "nobody signed it",
                                             "outcome": data["decision"] if v == "y" else other} for i, v in zip("ABCDE", self.fair)]}
        if ask == look.PICK:
            return {"why": "", "id": self.pick}
        return {"missing": "", "rule": self.rules.pop(0) if len(self.rules) > 1 else self.rules[0]}

    def asked(self, ask):
        return [d for a, d in self.seen if a == ask]


@pytest.fixture
def reader(monkeypatch):
    r = Reader()
    monkeypatch.setattr(look, "_ask", r)
    return r


def check(reason="Accept it, e-office.", decision="accept"):
    return look.check(SOURCE, SEAL, decision, reason)


def fix(file="C"):
    return look.fix(SOURCE, SEAL, "accept", "Accept it, e-office.", file)


def test_it_asks_about_the_file_the_words_would_get_wrong(reader):
    r = check()
    assert r["checked"] and r["ask"] == "C" and r["words"] == reader.quote and not reader.asked(look.PICK)


def test_it_stays_silent_when_both_readings_agree(reader):
    reader.fair = "yyyny"
    r = check()
    assert r["checked"] and r["ask"] == "" and r["doubtful"] == [] and len(reader.seen) == 2


def test_the_second_reading_is_never_told_what_was_typed(reader):
    check("Accept it because of zebra crossings.")
    assert "zebra" in json.dumps(reader.asked(look.CLERK)) and "zebra" not in json.dumps(reader.asked(look.AUDITOR))


def test_words_the_file_does_not_say_are_not_shown_as_its_words(reader):
    reader.quote = "The Principal was away"
    assert check()["ask"] == "C" and check()["words"] == ""


def test_of_several_files_one_is_asked_about_and_never_one_that_was_not_in_doubt(reader):
    reader.fair = "ynnny"
    assert check()["doubtful"] == ["B", "C"] and check()["ask"] == "C"
    reader.pick = "D"
    assert check()["ask"] == ""


def test_a_return_ruling_is_compared_the_same_way(reader):
    assert check("No signature, send back.", "reject")["ask"] == "C"
    assert reader.asked(look.AUDITOR)[0]["decision"] == "return"


@pytest.mark.parametrize("step", ["CLERK", "AUDITOR"])
def test_no_answer_is_never_shown_as_no_gap(reader, step):
    reader.down = getattr(look, step)
    assert check() == {"checked": False, "why_not": "no answer"}


def test_a_reading_that_skips_a_file_does_not_count(reader):
    reader.words = ["yyy"]
    assert not check()["checked"]


def test_private_details_are_hidden_before_the_words_leave(reader):
    check("Accept it, ask 9876543210 or a@b.com")
    assert "9876543210" not in json.dumps(reader.seen) and "a@b.com" not in json.dumps(reader.seen)


def test_a_safer_wording_is_offered_only_after_it_passes_the_same_files(reader):
    reader.words = ["yyyny", "yynny"]
    r = fix()
    assert r["fixed"] and r["changed"] == ["C"] and r["rounds"] == 1
    assert r["marked"] == [["Accept it", False], ["if signed.", True]]


def test_a_wording_that_disturbs_another_file_is_tried_again_then_given_up(reader):
    reader.words = ["yyyny", "nynny", "yynny"]
    assert fix()["rounds"] == 2 and reader.asked(look.FIX)[1]["already tried"][0]["still wrong for"] == ["A"]
    reader.words = ["yyyny", "yyyny"]
    r = fix()
    assert not r["fixed"] and "2 tries" in r["why_not"] and "reason" not in r


def test_a_comma_that_moved_is_not_marked_as_new():
    assert look._marked("It came from the e-office, so fine.", "It came from the e-office and is signed, so fine.") == [
        ["It came from the e-office", False], ["and is signed,", True], ["so fine.", False]]


def test_offline_only_recorded_answers_are_given(monkeypatch):
    monkeypatch.setattr(look, "recorded", {})
    monkeypatch.setattr(engine, "_ask", lambda *a, **k: pytest.fail("asked Gemini"))
    assert not check()["checked"]


def test_the_recording_covers_every_example_in_teach_it(monkeypatch):
    import rehearse
    monkeypatch.setattr(look, "recorded", json.loads(rehearse.TAPE.read_text(encoding="utf-8")).get("look", {}))
    for d in lab.SEED_DOCS:
        for kind, words in lab.LOOK_EXAMPLES[d["defect_class"]].items() if d["role"] in ("teaching", "fairness") else ():
            source = {"title": d["title"], "text": d["text"]}
            r = look.check(source, d["defect_class"], "accept", words)
            assert r["checked"], (d["title"], kind)
            assert bool(r["ask"]) == (kind == "hurried"), (d["title"], kind)
            assert not r["ask"] or look.fix(source, d["defect_class"], "accept", words, r["ask"])["fixed"]


def test_the_saved_rehearsal_plays_the_whole_story(tmp_path, monkeypatch):
    """Hurried ruling, one question, safer wording, and Hindsight then tells the real match from the two look-alikes."""
    import rehearse
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "story.db")
    store.init()
    tape = json.loads(rehearse.TAPE.read_text(encoding="utf-8"))
    rehearse.Tape(tape).plug_in(memory, monkeypatch.setattr)
    monkeypatch.setattr(look, "recorded", tape["look"])
    lab.reset()
    docs = {d["file"]: d["id"] for d in lab.lab_state()["docs"]}
    first, hurried = docs[lab.SEED_DOCS[0]["file"]], lab.LOOK_EXAMPLES[SEAL]["hurried"]
    found = lab.second_look(first, "accept", hurried)
    safer = lab.second_look_fix(first, "accept", hurried, found["ask"])["reason"]
    assert safer != hurried and lab.teach(first, "accept", safer)["retained_in_memory"]
    got = {d["role"]: [] for d in lab.SEED_DOCS}
    for d in lab.SEED_DOCS:
        if d["role"] in ("matching", "lookalike"):
            got[d["role"]].append(lab.evaluate(docs[d["file"]])["decision"])
    assert got["matching"] == ["accept"] and got["lookalike"] == [None, None]


def test_looking_saves_nothing_and_never_asks_hindsight(reader, tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "look.db")
    store.init()
    monkeypatch.setattr(main, "PASSWORD", "")
    monkeypatch.setattr(memory, "client", lambda: pytest.fail("asked Hindsight"))
    c = TestClient(main.app)
    got = c.get("/api/lab/state")
    head, item = {"X-Lab": got.headers["X-Lab"]}, next(d["id"] for d in got.json()["docs"] if d["role"] == "teaching")
    body = {"item_id": item, "decision": "accept", "reason": "Accept it, e-office."}
    assert c.post("/api/lab/second_look", json=body, headers=head).json()["ask"] == "C"
    reader.words = ["yyyny", "yynny"]
    assert c.post("/api/lab/second_look/fix", json={**body, "file": "C"}, headers=head).json()["fixed"]
    reader.words = ["yyyny"]
    assert c.post("/api/lab/second_look/fix", json={**body, "file": "A"}, headers=head).status_code == 400
    assert c.post("/api/lab/second_look", json={**body, "reason": " "}, headers=head).status_code == 400
    assert c.get("/api/lab/state", headers=head).json()["rulings"] == []


def test_the_past_files_are_five_of_each_kind_and_every_example_has_some():
    assert set(look.PAST) == set(lab.LOOK_EXAMPLES) == {d["defect_class"] for d in lab.SEED_DOCS}
    assert all(len(look.past(k)) == 5 for k in look.PAST) and look.past("missing_date") == []
    assert look.check(SOURCE, "missing_date", "accept", "Fine.") == {"checked": False, "why_not": look.NO_FILES}
