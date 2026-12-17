"""Tests for the checks that decide whether a flagged document may be settled from memory.

Hindsight is replaced by a stand-in that recalls every stored ruling, so these tests exercise the guards in
app/review.py and need no network or API key.   Run:  python -m pytest tests -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import memory  # noqa: E402
import review  # noqa: E402
import store  # noqa: E402

INST = "Test College"
OTHER = "Another College"
DIGITAL = "This report is digitally signed through e-office. Verification code: X-1."
EXCUSE = "The office was closed, so the seal will be added later."


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "test.db")
    store.init()
    store.meta_set("epoch", "test")
    state = {"judge": {"covered": True, "ruling_id": "", "confidence": "high", "why": "Same situation."},
             "recall_fails": False, "retained": [], "notes": []}

    def recall(bank, query):
        if state["recall_fails"]:
            raise RuntimeError("network down")
        return [{"ruling_id": r["id"], "text": "", "score": 0.8, "type": "world"}
                for r in store.q("SELECT id FROM rulings ORDER BY created DESC")]

    monkeypatch.setattr(memory, "recall_rulings", recall)
    monkeypatch.setattr(memory, "ensure_bank", lambda bank, name: None)
    monkeypatch.setattr(memory, "retain_ruling", lambda bank, r: state["retained"].append(r))
    monkeypatch.setattr(memory, "note", lambda bank, text, doc_id, tags: state["notes"].append(text))
    monkeypatch.setattr(memory, "judge_exception", lambda *a, **k: dict(state["judge"]))
    return state


def add_item(defect="missing_endorsement", explanation="", institution=INST, route="review", decision=None,
             cited=None, title="A report"):
    run = store.x("INSERT INTO runs(batch,institution,department,memory_on,created) VALUES(?,?,?,?,?)",
                  ("batch1", institution, "Dept", 1, 0))
    return store.x("INSERT INTO items(run_id,file,sha,title,engine_verdict,defect_class,reason,quote,page,"
                   "explanation,route,decision,cited_ruling) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (run, f"{title}.pdf", "sha", title, "needs_review", defect, "flagged", "", 1, explanation,
                    route, decision, cited))


def rule(defect="missing_endorsement", decision="reject", standing=True, explanation="", institution=INST,
         reason="Because."):
    return review.rule_on(add_item(defect, explanation, institution), decision, reason, standing)["ruling"]


def doc(defect="missing_endorsement", explanation=""):
    return {"defect_class": defect, "reason": "flagged", "title": "New report", "explanation": explanation,
            "text": explanation}


def test_nothing_recalled_goes_to_reviewer():
    assert review.consult(doc(), INST)["route"] == "review"


def test_repeat_of_a_standing_ruling_is_settled_and_cited():
    rid = rule(decision="reject")
    out = review.consult(doc(), INST)
    assert (out["route"], out["decision"], out["cited_ruling"]) == ("memory", "reject", rid)


def test_an_accept_ruling_is_applied_as_an_accept():
    rule(defect="beneficiaries_unclear", decision="accept")
    assert review.consult(doc("beneficiaries_unclear"), INST)["decision"] == "accept"


def test_ruling_on_a_different_defect_is_not_applied():
    rule(defect="missing_date")
    assert review.consult(doc("missing_endorsement"), INST)["route"] == "review"


def test_ruling_for_one_document_only_is_not_applied():
    rule(standing=False)
    assert review.consult(doc(), INST)["route"] == "review"


def test_escalation_never_becomes_a_standing_rule():
    rule(decision="escalate", standing=True)
    assert review.consult(doc(), INST)["route"] == "review"


def test_ruling_from_another_institution_is_not_applied():
    rule(institution=OTHER)
    assert review.consult(doc(), INST)["route"] == "review"


def test_conflicting_rulings_suspend_automatic_settlement():
    rule(decision="reject")
    second = review.rule_on(add_item(), "accept", "Changed my mind.", True)
    assert second["conflicts_with"]
    out = review.consult(doc(), INST)
    assert out["route"] == "review" and "disagree" in out["note"]


def test_withdrawing_one_side_of_a_conflict_restores_settlement():
    first = rule(decision="reject")
    rule(decision="accept")
    review.withdraw(first)
    out = review.consult(doc(), INST)
    assert (out["route"], out["decision"]) == ("memory", "accept")


def test_document_that_explains_itself_is_never_settled_by_a_plain_ruling():
    rid = rule(decision="reject")
    out = review.consult(doc(explanation=DIGITAL), INST)
    assert out["route"] == "review" and out["cited_ruling"] == rid


def test_exception_is_applied_when_the_judge_says_it_is_covered(fresh):
    rule(decision="reject")
    exc = rule(decision="accept", explanation=DIGITAL)
    fresh["judge"]["ruling_id"] = exc
    out = review.consult(doc(explanation=DIGITAL), INST)
    assert (out["route"], out["decision"], out["cited_ruling"]) == ("memory", "accept", exc)


def test_exception_is_not_applied_to_a_different_excuse(fresh):
    exc = rule(decision="accept", explanation=DIGITAL)
    fresh["judge"].update(covered=False, ruling_id="")
    assert review.consult(doc(explanation=EXCUSE), INST)["route"] == "review"
    fresh["judge"].update(covered=False, ruling_id=exc)      # an inconsistent answer must not slip through
    assert review.consult(doc(explanation=EXCUSE), INST)["route"] == "review"


def test_exception_needs_high_confidence(fresh):
    exc = rule(decision="accept", explanation=DIGITAL)
    fresh["judge"].update(covered=True, ruling_id=exc, confidence="medium")
    assert review.consult(doc(explanation=DIGITAL), INST)["route"] == "review"


def test_judge_cannot_cite_a_ruling_that_is_not_an_exception(fresh):
    plain = rule(decision="reject")
    rule(decision="accept", explanation=DIGITAL)
    fresh["judge"].update(covered=True, ruling_id=plain)
    assert review.consult(doc(explanation=DIGITAL), INST)["route"] == "review"


def test_exception_does_not_cover_a_document_with_no_explanation():
    rule(decision="accept", explanation=DIGITAL)
    assert review.consult(doc(), INST)["route"] == "review"


def test_plain_and_exception_rulings_do_not_count_as_a_conflict():
    plain = rule(decision="reject")
    second = review.rule_on(add_item(explanation=DIGITAL), "accept", "Digitally signed is fine.", True)
    assert second["conflicts_with"] == []
    assert review.consult(doc(), INST)["cited_ruling"] == plain


def test_undo_stops_a_ruling_until_it_is_reconfirmed(fresh):
    rid = rule(decision="reject")
    settled = add_item(route="memory", decision="reject", cited=rid)
    review.undo(settled)
    out = review.consult(doc(), INST)
    assert out["route"] == "review" and "reconfirmed" in out["note"]
    assert fresh["notes"], "the overturn should also be retained in memory"
    review.reconfirm(rid)
    assert review.consult(doc(), INST)["route"] == "memory"


def test_only_an_automatic_settlement_can_be_undone():
    with pytest.raises(ValueError):
        review.undo(add_item(route="review"))


def test_a_ruling_needs_a_reason_and_a_valid_decision():
    with pytest.raises(ValueError):
        review.rule_on(add_item(), "reject", "   ", True)
    with pytest.raises(ValueError):
        review.rule_on(add_item(), "maybe", "Because.", True)


def test_ruling_is_retained_with_the_documents_own_explanation(fresh):
    rule(decision="accept", explanation=DIGITAL, reason="Digitally signed is fine.")
    kept = fresh["retained"][-1]
    assert kept["source_explanation"] == DIGITAL and kept["reason"] == "Digitally signed is fine."
    assert DIGITAL in memory.ruling_text({**kept, "defect_label": "No seal or signature"})


def test_memory_failure_sends_the_document_to_the_reviewer(fresh):
    rule()
    fresh["recall_fails"] = True
    out = review.consult(doc(), INST)
    assert out["route"] == "review" and "could not be reached" in out["note"]


def test_an_empty_bank_is_not_reported_as_a_failure(monkeypatch):
    def missing(bank, query):
        raise RuntimeError("(404) Reason: Not Found")
    monkeypatch.setattr(memory, "recall_rulings", missing)
    out = review.consult(doc(), INST)
    assert out["route"] == "review" and "Nothing in memory yet" in out["note"]


def test_a_ruling_is_kept_locally_even_if_memory_cannot_store_it(monkeypatch):
    def boom(bank, r):
        raise RuntimeError("no network")
    monkeypatch.setattr(memory, "retain_ruling", boom)
    res = review.rule_on(add_item(), "reject", "Because.", True)
    assert res["retained_in_memory"] is False and res["memory_error"]
    assert store.q("SELECT in_memory FROM rulings WHERE id=?", (res["ruling"],))[0]["in_memory"] == 0


def test_notes_are_cut_at_a_sentence_end():
    text = "First sentence. " + "word " * 100
    assert review._clip(text, 40) == "First sentence."
    assert review._clip("short", 40) == "short"


def test_rechecking_a_ruled_document_is_not_counted_as_a_wrong_settlement(monkeypatch):
    """The answer sheet says a look-alike must not be settled. Once the reviewer has ruled on that very
    document, settling it again from that ruling is the reviewer's own decision, not an error."""
    sheet = {"lookalike.pdf": {"expected_decision": "accept", "may_auto_settle": "no"},
             "other.pdf": {"expected_decision": "accept", "may_auto_settle": "no"}}
    monkeypatch.setattr(review, "truth", lambda batch: sheet)
    first = add_item(explanation=DIGITAL, title="lookalike")
    rid = review.rule_on(first, "accept", "Digitally signed is fine.", True)["ruling"]
    run = store.q("SELECT run_id FROM items WHERE id=?", (first,))[0]["run_id"]
    store.x("UPDATE items SET route='memory', decision='accept', cited_ruling=? WHERE id=?", (rid, first))
    assert review.summary(run)["wrong_settles"] == 0
    # the same ruling applied to a DIFFERENT document the sheet says must not be settled is still an error
    store.x("UPDATE items SET file='other.pdf' WHERE id=?", (first,))
    assert review.summary(run)["wrong_settles"] == 1


def test_a_dead_network_is_tried_once_per_run_not_once_per_document(monkeypatch, tmp_path):
    """If memory cannot be reached, the rest of the batch must not wait for a timeout on every document."""
    calls = {"n": 0}

    def down(bank, query):
        calls["n"] += 1
        raise RuntimeError("Cannot connect to host")

    class Fake:
        def __init__(self, name):
            self.sha256, self.verdict, self.reason = name, "needs_review", "No seal."
            self.flags = ["missing_endorsement"]
            self.gemini = {"activity_title": name, "seal_or_signature_present": False}

    folder = tmp_path / "netbatch"
    folder.mkdir()
    for n in ("a.pdf", "b.pdf", "c.pdf"):
        (folder / n).write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(review, "DATA", tmp_path)
    monkeypatch.setitem(review.BATCHES, "netbatch", {"institution": INST, "department": "D", "kind": "synthetic"})
    monkeypatch.setattr(review.engine, "load_packs", lambda: {review.METRIC_KEY: {}})
    monkeypatch.setattr(review.engine, "check_proof", lambda name, *a, **k: Fake(name))
    monkeypatch.setattr(memory, "recall_rulings", down)
    s = review.summary(review.run_batch("netbatch", True))
    assert s["counts"]["review"] == 3 and calls["n"] == 1
