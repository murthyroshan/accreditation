"""Tests for the checks that decide whether a flagged document may be settled from memory.

Hindsight is replaced by a stand-in that recalls every stored ruling, so these tests exercise the guards in
app/review.py and need no network or API key.   Run:  python -m pytest tests -q
"""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import memory  # noqa: E402
import review  # noqa: E402
import store  # noqa: E402

INST = "Test College"
REAL_JUDGE = memory.judge_applicability   # kept before the stand-ins replace it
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
    # the fit judgement: by default the first candidate fits; a test can set state["fit"] to decide otherwise
    state["fit"] = None
    state["fit_calls"] = []
    state["fit_facts"] = []

    def fit(bank, label, title, text, cands):
        state["fit_calls"].append([c["id"] for c in cands])
        state["fit_facts"].append([c.get("source_text", "") for c in cands])
        if state["fit"] is not None:
            return dict(state["fit"])
        return {"applies": True, "ruling_id": cands[0]["id"], "confidence": "high", "why": "Same situation.",
                "differences": "", "reading_holds": True, "reading_issue": ""}
    monkeypatch.setattr(memory, "judge_applicability", fit)
    monkeypatch.setattr(memory, "query_applies", lambda bank, q, title, text: {"applies": True, "why": "Covered."})
    monkeypatch.setattr(memory, "read_query", lambda bank, text, classes: {
        "defect_class": "missing_endorsement", "decision": "reject", "summary": "", "related_rulings": []})
    state.update(belief=None, allow={"allowed": True, "instruction": "", "why": ""}, applications=[], forgotten=[],
                 instructions=[])
    monkeypatch.setattr(memory, "belief_behind", lambda bank, query, rid: state["belief"])
    monkeypatch.setattr(memory, "retain_application", lambda *a, **k: state["applications"].append(a))
    monkeypatch.setattr(memory, "invalidate_ruling",
                        lambda bank, rid, why: state["forgotten"].append((rid, why)) or 2)
    monkeypatch.setattr(memory, "add_directive",
                        lambda bank, name, content: state["instructions"].append(name) or "hd-1")
    monkeypatch.setattr(memory, "remove_directive", lambda bank, did: None)
    return state


def add_item(defect="missing_endorsement", explanation="", institution=INST, route="review", decision=None,
             cited=None, title="A report", department="Dept", batch="batch1"):
    run = store.x("INSERT INTO runs(batch,institution,department,memory_on,created) VALUES(?,?,?,?,?)",
                  (batch, institution, department, 1, 0))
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


def test_conflicting_rulings_suspend_automatic_settlement_for_a_lookup_table(monkeypatch):
    rule(decision="reject")
    second = review.rule_on(add_item(), "accept", "Changed my mind.", True)
    assert second["conflicts_with"]
    monkeypatch.setattr(review, "BACKEND", "table")
    out = review.consult(doc(), INST)
    assert out["route"] == "review" and "disagree" in out["note"]


def test_hindsight_chooses_between_disagreeing_rulings_by_circumstance(fresh):
    first = rule(defect="beneficiaries_unclear", decision="accept", reason="Residents took part.")
    second = rule(defect="beneficiaries_unclear", decision="reject", reason="Parents watching are spectators.")
    fresh["fit"] = {"applies": True, "ruling_id": second, "confidence": "high", "why": "Spectators only.",
                    "differences": ""}
    out = review.consult(doc("beneficiaries_unclear"), INST)
    assert out["route"] == "memory" and out["cited_ruling"] == second and out["decision"] == "reject"
    assert sorted(fresh["fit_calls"][-1]) == sorted([first, second])   # both were weighed
    assert out["judgement"]["why"] == "Spectators only."


def test_no_confident_fit_goes_to_the_reviewer_with_the_reason(fresh):
    rule(defect="beneficiaries_unclear", decision="accept", reason="Residents took part.")
    fresh["fit"] = {"applies": False, "ruling_id": "", "confidence": "high", "why": "Only alumni attended.",
                    "differences": "Alumni, not residents."}
    out = review.consult(doc("beneficiaries_unclear"), INST)
    assert out["route"] == "review" and "Only alumni attended." in out["note"] and "Alumni, not residents." in out["note"]
    fresh["fit"] = {"applies": True, "ruling_id": "", "confidence": "medium", "why": "Probably.", "differences": ""}
    assert review.consult(doc("beneficiaries_unclear"), INST)["route"] == "review"   # unsure is not enough


def test_an_undone_settlement_is_kept_in_memory_as_a_mistake_with_the_reason(fresh):
    rid = rule()
    out = review.consult(doc(), INST)
    item = add_item(route="memory", decision=out["decision"], cited=rid, title="Alumni meet")
    review.undo(item, "Alumni are not the community.")
    note = fresh["notes"][-1]
    assert note.startswith("Mistake:") and rid in note and "Alumni are not the community." in note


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


OUTREACH, SKILLS = "NAAC AQAR 3.3.3", "NAAC AQAR 5.1.3"


def test_department_ruling_applies_only_in_that_department():
    rid = review.rule_on(add_item(department="Physics"), "reject", "Physics wants a seal.", True,
                         scope="department")["ruling"]
    assert review.consult(doc(), INST, "Physics")["cited_ruling"] == rid
    assert review.consult(doc(), INST, "Chemistry")["route"] == "review"


def test_institution_ruling_applies_in_every_department():
    review.rule_on(add_item(department="Physics"), "reject", "Everyone needs a seal.", True, scope="institution")
    assert review.consult(doc(), INST, "Chemistry")["route"] == "memory"


def test_document_scope_is_never_applied_again():
    review.rule_on(add_item(), "reject", "Just this one.", True, scope="document")
    assert review.consult(doc(), INST, "Dept")["route"] == "review"


def test_two_departments_may_rule_differently_without_a_conflict():
    review.rule_on(add_item(department="Physics"), "reject", "Seal needed.", True, scope="department")
    second = review.rule_on(add_item(department="Chemistry"), "accept", "We sign digitally.", True,
                            scope="department")
    assert second["conflicts_with"] == []
    assert review.consult(doc(), INST, "Physics")["decision"] == "reject"
    assert review.consult(doc(), INST, "Chemistry")["decision"] == "accept"


def test_unknown_scope_is_refused():
    with pytest.raises(ValueError):
        review.rule_on(add_item(), "reject", "Because.", True, scope="planet")


def test_a_ruling_on_a_documents_form_carries_over_to_another_metric():
    rule(defect="missing_endorsement")                      # made under the outreach metric (batch1)
    assert review.consult(doc("missing_endorsement"), INST, "Dept", SKILLS)["route"] == "memory"


def test_a_ruling_on_what_an_activity_was_stays_within_its_metric():
    rule(defect="proposal_not_conducted")                   # made under the outreach metric (batch1)
    assert review.consult(doc("proposal_not_conducted"), INST, "Dept", OUTREACH)["route"] == "memory"
    assert review.consult(doc("proposal_not_conducted"), INST, "Dept", SKILLS)["route"] == "review"


def test_ruling_records_its_scope_and_metric(fresh):
    review.rule_on(add_item(batch="batch4"), "reject", "Seal needed.", True, scope="department")
    kept = fresh["retained"][-1]
    assert (kept["scope"], kept["metric"]) == ("department", SKILLS)
    assert "only" in memory.ruling_text({**kept, "defect_label": "No seal or signature"})


def test_language_check_spots_hindi_and_telugu_and_ignores_english():
    assert review.language_check("विषय: गाँव में स्वास्थ्य शिविर की रिपोर्ट। Ref: RCSE/1")[0] is True
    assert review.language_check("విషయం: గ్రామంలో కంటి పరీక్ష శిబిరం నివేదిక. Ref: RCSE/2")[0] is True
    assert review.language_check("Subject: Tree plantation drive at the lake bund.") == (False, "")
    assert review.language_check("") == (False, "")


def test_language_check_reports_an_attached_translation():
    regional, note = review.language_check(
        "विषय: मतदाता जागरूकता अभियान की रिपोर्ट। स्वयंसेवकों ने निवासियों को जानकारी दी।\n"
        "English translation, certified by the Head of the Department: Report on the voter drive.")
    assert regional is True and note.startswith("English translation, certified")


def test_a_translated_document_is_not_settled_by_the_ruling_on_an_untranslated_one():
    rule(defect="regional_language", decision="reject")
    plain = review.consult(doc("regional_language"), INST)
    with_translation = review.consult(doc("regional_language", "English translation, certified: ..."), INST)
    assert plain["route"] == "memory" and with_translation["route"] == "review"


def test_an_absence_ruling_is_not_applied_to_a_scanned_page():
    """Found by the scanned batch: on a blurred scan the checker reported a stamped report as unstamped, and the
    'no seal' ruling then rejected valid evidence. A scan with no text layer always goes to a person for this."""
    rid = rule(defect="missing_endorsement", decision="reject")
    scan = {**doc("missing_endorsement"), "scanned": True}
    out = review.consult(scan, INST)
    assert out["route"] == "review" and out["cited_ruling"] == rid and "scanned" in out["note"]
    assert review.consult(doc("missing_endorsement"), INST)["route"] == "memory"     # a text page still settles


def test_a_ruling_about_content_still_applies_to_a_scanned_page():
    rule(defect="beneficiaries_unclear", decision="accept")
    scan = {**doc("beneficiaries_unclear"), "scanned": True}
    assert review.consult(scan, INST)["route"] == "memory"


# ---------- what a ruling would change, the handbook, and the department pre-check ----------
def in_batch(n, **kw):
    """The preview looks at the latest check of each batch, so each test document sits in a batch of its own."""
    return add_item(batch=f"dept{n}", **kw)


def test_preview_lists_waiting_documents_the_rule_would_settle():
    mine = in_batch(1, title="mine")
    in_batch(2, title="waiting twin")
    in_batch(3, title="other defect", defect="missing_date")
    p = review.preview_ruling(mine, "reject", "institution")
    assert [x["title"] for x in p["would_settle"]] == ["waiting twin"]


def test_preview_counts_only_the_latest_check_of_a_batch():
    mine = in_batch(1, title="mine")
    in_batch(2, title="first check")
    in_batch(2, title="second check")            # the same batch checked again
    p = review.preview_ruling(mine, "reject", "institution")
    assert [x["title"] for x in p["would_settle"]] == ["second check"]


def test_preview_warns_about_decisions_already_made_the_other_way():
    review.rule_on(in_batch(1, title="accepted earlier"), "accept", "Fine this once.", False)
    p = review.preview_ruling(in_batch(2, title="mine"), "reject", "institution")
    assert [x["title"] for x in p["already_decided_otherwise"]] == ["accepted earlier"]
    assert p["conflicting_rulings"] == []          # that one was for a single document, so it is not a rule


def test_preview_names_a_standing_ruling_it_would_contradict():
    rid = rule(decision="accept")
    p = review.preview_ruling(in_batch(2, title="mine"), "reject", "institution")
    assert [c["id"] for c in p["conflicting_rulings"]] == [rid]


def test_preview_keeps_plain_and_self_explaining_documents_apart():
    mine = in_batch(1, title="mine")
    in_batch(2, title="explains itself", explanation=DIGITAL)
    assert review.preview_ruling(mine, "reject", "institution")["would_settle"] == []


def test_preview_respects_department_scope():
    mine = in_batch(1, title="mine", department="Physics")
    in_batch(2, title="same dept", department="Physics")
    in_batch(3, title="other dept", department="Chemistry")
    p = review.preview_ruling(mine, "reject", "department")
    assert [x["title"] for x in p["would_settle"]] == ["same dept"]


def test_preview_does_nothing_for_a_single_document_ruling():
    assert review.preview_ruling(add_item(), "reject", "document")["applies"] is False


def test_handbook_states_each_rule_its_reason_and_its_exception():
    rule(decision="reject", reason="Needs the office stamp.")
    rule(decision="accept", explanation=DIGITAL, reason="Digitally signed is fine.")
    review.rule_on(add_item(), "accept", "One-off, do not repeat.", False)
    text = review.handbook(INST)
    assert "Needs the office stamp." in text and "Digitally signed is fine." in text
    assert "Exception." in text and DIGITAL in text
    assert "One-off, do not repeat." not in text           # single-document rulings are not policy
    assert "No standing rulings" in review.handbook(OTHER)


class FakeProof:
    def __init__(self, verdict, flags, g):
        self.sha256, self.verdict, self.reason, self.flags, self.gemini = "f" * 64, verdict, "checked", flags, g


def use_checker(monkeypatch, tmp_path, verdict, flags, g=None):
    monkeypatch.setattr(review, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(review.engine, "load_packs", lambda: {review.METRIC_KEY: {}})
    monkeypatch.setattr(review.engine, "check_proof",
                        lambda *a, **k: FakeProof(verdict, flags, {"activity_title": "Doc", **(g or {})}))
    monkeypatch.setattr(review.engine, "pdf_text_pages", lambda data: ["A report with enough words to count as text here."])


def test_precheck_tells_a_department_the_ruling_it_will_hit(monkeypatch, tmp_path):
    rid = rule(decision="reject", reason="Needs the office stamp.")
    use_checker(monkeypatch, tmp_path, "needs_review", ["missing_endorsement"])
    out = review.precheck("report.pdf", b"%PDF-1.4", INST, "Physics", review.METRIC_KEY)
    assert out["outcome"] == "will_be_returned" and out["ruling"]["id"] == rid
    assert out["ruling"]["reason"] == "Needs the office stamp."


def test_precheck_adds_nothing_to_the_record(monkeypatch, tmp_path):
    rule()
    before = (len(store.q("SELECT id FROM rulings")), len(store.q("SELECT id FROM items")))
    use_checker(monkeypatch, tmp_path, "needs_review", ["missing_endorsement"])
    review.precheck("report.pdf", b"%PDF-1.4", INST, "Physics", review.METRIC_KEY)
    assert (len(store.q("SELECT id FROM rulings")), len(store.q("SELECT id FROM items"))) == before


def test_precheck_outcomes_for_clean_new_and_rule_rejected_documents(monkeypatch, tmp_path):
    use_checker(monkeypatch, tmp_path, "supports", [])
    assert review.precheck("ok.pdf", b"%PDF", INST, "D", review.METRIC_KEY)["outcome"] == "ready"
    use_checker(monkeypatch, tmp_path, "needs_review", ["missing_endorsement"])
    assert review.precheck("new.pdf", b"%PDF", INST, "D", review.METRIC_KEY)["outcome"] == "reviewer_will_look"
    use_checker(monkeypatch, tmp_path, "weak", ["out_of_period"])
    assert review.precheck("old.pdf", b"%PDF", INST, "D", review.METRIC_KEY)["outcome"] == "will_be_rejected"


def test_precheck_refuses_bad_uploads(monkeypatch, tmp_path):
    use_checker(monkeypatch, tmp_path, "supports", [])
    for name, data in (("notes.exe", b"x"), ("empty.pdf", b""), ("big.pdf", b"x" * (review.MAX_UPLOAD + 1))):
        with pytest.raises(ValueError):
            review.precheck(name, data, INST, "D", review.METRIC_KEY)
    with pytest.raises(ValueError):
        review.precheck("ok.pdf", b"%PDF", INST, "D", "No such metric")


def test_precheck_ignores_any_folder_in_the_uploaded_name(monkeypatch, tmp_path):
    use_checker(monkeypatch, tmp_path, "supports", [])
    out = review.precheck("../../app/evil.pdf", b"%PDF", INST, "D", review.METRIC_KEY)
    assert out["file"] == "evil.pdf" and (tmp_path / "uploads" / out["stored"]).exists()
    assert not (tmp_path / "app").exists()


# ---------- un-learning, standing instructions and the evidence trail ----------
def test_withdrawing_a_ruling_invalidates_it_in_memory_with_the_reason(fresh):
    rid = rule()
    out = review.withdraw(rid, "The accreditor now accepts unsigned reports.")
    assert fresh["forgotten"] == [(rid, "The accreditor now accepts unsigned reports.")]
    assert out["facts_invalidated"] == 2
    assert review.consult(doc(), INST)["route"] == "review"


def test_an_instruction_for_one_department_does_not_block_another(fresh):
    """Found live: when a model was asked to apply an instruction, one about a single department also blocked a
    different department. Instructions are now matched in code."""
    rid = rule()
    review.add_directive(INST, "Finance goes to a person", "Never settle Finance documents automatically.",
                         department="Finance")
    out = review.consult(doc(), INST, "Finance Office")
    assert out["route"] == "review" and out["cited_ruling"] == rid and "Finance goes to a person" in out["note"]
    assert review.consult(doc(), INST, "Department of Physics")["route"] == "memory"


def test_an_instruction_can_cover_one_defect_everywhere(fresh):
    rule(defect="missing_endorsement")
    rule(defect="missing_date")
    review.add_directive(INST, "Seals are always checked by hand", "Send every missing seal to a person.",
                         defect_class="missing_endorsement")
    assert review.consult(doc("missing_endorsement"), INST, "Physics")["route"] == "review"
    assert review.consult(doc("missing_date"), INST, "Physics")["route"] == "memory"


def test_a_removed_instruction_no_longer_applies(fresh):
    rule()
    added = review.add_directive(INST, "Hold seals", "Send to a person.", defect_class="missing_endorsement")
    assert review.consult(doc(), INST)["route"] == "review"
    review.remove_directive(added["id"])
    assert review.consult(doc(), INST)["route"] == "memory"


def test_an_instruction_must_say_what_it_covers(fresh):
    for kw in ({}, {"defect_class": "no_such_defect"}):
        with pytest.raises(ValueError):
            review.add_directive(INST, "Vague", "Be careful.", **kw)
    with pytest.raises(ValueError):
        review.add_directive(INST, " ", "x", department="Finance")


def test_an_instruction_still_works_if_memory_cannot_store_it(monkeypatch):
    rule()
    def down(*a, **k):
        raise RuntimeError("no network")
    monkeypatch.setattr(memory, "add_directive", down)
    review.add_directive(INST, "Hold seals", "Send to a person.", defect_class="missing_endorsement")
    assert review.consult(doc(), INST)["route"] == "review"


def test_a_settlement_carries_the_belief_behind_it_and_survives_without_one(fresh, monkeypatch):
    rid = rule()
    fresh["belief"] = {"text": "Unsigned reports are returned.", "proof_count": 3, "rulings": [rid]}
    assert review.consult(doc(), INST)["belief"]["proof_count"] == 3
    def down(*a, **k):
        raise RuntimeError("no evidence trail today")
    monkeypatch.setattr(memory, "belief_behind", down)
    out = review.consult(doc(), INST)
    assert out["route"] == "memory" and out["belief"] is None


def test_handbook_lists_standing_instructions(fresh):
    rule()
    review.add_directive(INST, "Finance goes to a person", "Never settle Finance documents automatically.",
                         department="Finance")
    text = review.handbook(INST)
    assert "Never settle Finance documents automatically." in text and "applies to: Finance" in text


def test_the_bank_template_is_well_formed():
    t = memory.TEMPLATE
    assert t["bank"]["retain_mission"] and t["bank"]["observations_mission"]
    assert [m["id"] for m in t["mental_models"]] == [memory.RULEBOOK]
    assert t["mental_models"][0]["trigger"]["refresh_after_consolidation"] is True


# ---------- Hindsight's own rulebook, checked against the record ----------
def page(monkeypatch, text):
    monkeypatch.setattr(memory, "mental_model", lambda bank, model_id=memory.RULEBOOK: {
        "id": model_id, "name": "Reviewer's rulebook", "content": text, "refreshed_at": "", "stale": False})


def test_rulebook_check_names_rulings_the_page_left_out(fresh, monkeypatch):
    """Found live: the page Hindsight wrote cited one ruling where two applied and left another out."""
    first, second = rule(), rule(defect="missing_date")
    page(monkeypatch, f"Unsigned reports are returned ({first}).")
    out = review.rulebook_page(INST)
    assert out["missing"] == [second] and out["stale"] == [] and out["standing_count"] == 2


def test_rulebook_check_flags_a_withdrawn_ruling_still_on_the_page(fresh, monkeypatch):
    rid = rule()
    review.withdraw(rid, "No longer applies.")
    page(monkeypatch, f"Unsigned reports are returned ({rid}).")
    assert review.rulebook_page(INST)["stale"] == [rid]


def test_rulebook_versions_are_recorded_only_when_the_text_changes(fresh, monkeypatch):
    rule()
    page(monkeypatch, "Version one.")
    review.rulebook_page(INST)
    review.rulebook_page(INST)
    page(monkeypatch, "Version two.")
    out = review.rulebook_page(INST)
    assert [v["content"] for v in out["versions"]] == ["Version two.", "Version one."]
    page(monkeypatch, "")
    assert len(review.rulebook_page(INST)["versions"]) == 2        # an empty page is not a version


def test_department_patterns_are_counted_from_the_record():
    in_batch(1, department="Physics")
    in_batch(2, department="Physics")
    in_batch(3, department="Chemistry", route="memory", decision="reject")
    in_batch(4, department="Chemistry", defect="missing_date")
    rows = {(r["department"], r["defect"]): r for r in review.department_patterns(INST)}
    assert rows[("Physics", "No seal or signature")]["documents"] == 2
    assert rows[("Chemistry", "No seal or signature")]["settled_from_memory"] == 1
    assert rows[("Chemistry", "No date on the document")]["documents"] == 1


def test_memory_calls_from_any_worker_thread_run_on_one_thread():
    """Found by the guided run: called from a second server thread, the memory client failed and three rulings
    were silently not stored. Every memory call is now made on a single dedicated thread."""
    import threading
    seen = []

    @memory.on_memory_thread
    def where():
        seen.append(threading.current_thread().name)
        return inner()

    @memory.on_memory_thread
    def inner():                      # a memory function calling another must not wait on itself
        return threading.current_thread().name

    workers = [threading.Thread(target=where) for _ in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(timeout=10)
    assert len(seen) == 4 and len(set(seen)) == 1 and seen[0].startswith("hindsight")
    assert where().startswith("hindsight")


def test_a_photo_the_checker_cannot_place_goes_to_a_person_not_to_rejection(monkeypatch, tmp_path):
    """On real photographs the model rejected six outreach photos outright because it could not place them.
    A photo is now only rejected by a fixed rule; otherwise a person looks."""
    use_checker(monkeypatch, tmp_path, "weak", [], {"document_type": "photo", "matches_metric": False})
    monkeypatch.setattr(review.engine, "pdf_text_pages", lambda data: None)
    item, out = review.read_document("camp.jpg", b"jpg", ".jpg", review.METRIC_KEY, {}, review.PERIOD, {})
    assert out["route"] == "review" and item["defect_class"] == "photo_no_date"
    use_checker(monkeypatch, tmp_path, "weak", ["internal_beneficiaries"], {"document_type": "photo"})
    monkeypatch.setattr(review.engine, "pdf_text_pages", lambda data: None)
    item, out = review.read_document("fest.jpg", b"jpg", ".jpg", review.METRIC_KEY, {}, review.PERIOD, {})
    assert out["route"] == "rule"                      # a fixed rule still rejects
    use_checker(monkeypatch, tmp_path, "weak", [], {"document_type": "report"})
    item, out = review.read_document("report.pdf", b"%PDF", ".pdf", review.METRIC_KEY, {}, review.PERIOD, {})
    assert out["route"] == "rule"                      # and a text document is unaffected
    # The first version of this rule missed a case and sent six photos of an internal event to the photo rule:
    # the model had already said they were for the institution's own students, without the engine's flag.
    use_checker(monkeypatch, tmp_path, "weak", [], {"document_type": "photo", "beneficiaries": "own_students_or_staff"})
    monkeypatch.setattr(review.engine, "pdf_text_pages", lambda data: None)
    item, out = review.read_document("contest.jpg", b"jpg", ".jpg", review.METRIC_KEY, {"beneficiary_rule": "community"},
                                     review.PERIOD, {})
    assert out["route"] == "rule" and item["defect_class"] == "not_for_community"


# ---- the lookup-table baselines used by eval/replay.py, and rulings that never reached Hindsight ----
def test_naive_table_applies_the_latest_ruling_whatever_the_document_says(monkeypatch):
    rid = rule()
    monkeypatch.setattr(review, "BACKEND", "naive")
    out = review.consult(doc(explanation=DIGITAL), INST)
    assert out["route"] == "memory" and out["cited_ruling"] == rid    # this is the mistake the checks prevent


def test_guarded_table_cannot_weigh_an_explanation(monkeypatch, fresh):
    rule(explanation=DIGITAL, decision="accept")
    monkeypatch.setattr(review, "BACKEND", "table")
    monkeypatch.setattr(memory, "recall_rulings", lambda *a: pytest.fail("the table must not call Hindsight"))
    out = review.consult(doc(explanation=DIGITAL), INST)
    assert out["route"] == "review" and "cannot weigh" in out["note"]


def test_guarded_table_still_settles_a_plain_repeat_and_keeps_rulings_local(monkeypatch, fresh):
    monkeypatch.setattr(review, "BACKEND", "table")
    res = review.rule_on(add_item(), "reject", "Unsigned.", True)
    assert not res["retained_in_memory"] and fresh["retained"] == []
    out = review.consult(doc(), INST)
    assert out["route"] == "memory" and out["decision"] == "reject"


def test_a_ruling_that_missed_hindsight_is_stored_on_retry(monkeypatch, fresh):
    def down(bank, r):
        raise RuntimeError("credits exhausted")
    monkeypatch.setattr(memory, "retain_ruling", down)
    rid = rule()
    assert [r["id"] for r in review.unstored()] == [rid]
    assert review.retry_unstored()["failed"][0]["ruling"] == rid      # still down: reported, not hidden
    monkeypatch.setattr(memory, "retain_ruling", lambda bank, r: fresh["retained"].append(r))
    out = review.retry_unstored()
    assert out["stored"] == [rid] and out["remaining"] == 0 and fresh["retained"][-1]["id"] == rid


def test_replay_reviewer_follows_the_sheet_and_rules_narrowly_when_the_checker_was_unsure():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
    import replay
    decide = replay.ruler("batch1")
    hand = decide({"file": "a05_eye_camp_unsigned.pdf", "defect_class": "missing_endorsement", "explanation": ""})
    assert hand[0] == "reject" and hand[2] == "institution" and "duly signed" in hand[1]   # the hand-written ruling
    unsure = decide({"file": "a01_anaemia_camp.pdf", "defect_class": "low_confidence", "explanation": ""})
    assert unsure == ("accept", "Accept: on reading it, the document supports the claim.", "document")
    assert decide({"file": "not_on_the_sheet.pdf", "defect_class": "missing_date", "explanation": ""}) is None


def test_a_ruling_keeps_the_facts_of_its_document_and_the_judgement_sees_them(fresh):
    item = add_item(defect="beneficiaries_unclear")
    store.x("UPDATE items SET page_text=? WHERE id=?", ("70 of our students and 110 residents of Kapra.", item))
    rid = review.rule_on(item, "accept", "Residents took part.", True)["ruling"]
    assert "110 residents" in fresh["retained"][-1]["source_text"]
    assert "110 residents" in memory.ruling_text({**fresh["retained"][-1], "defect_label": "x"})
    review.consult(doc("beneficiaries_unclear"), INST)
    assert fresh["fit_calls"][-1] == [rid] and "110 residents" in fresh["fit_facts"][-1][0]


def test_a_logo_is_not_treated_as_an_undated_photo(monkeypatch, tmp_path):
    use_checker(monkeypatch, tmp_path, "needs_review", [], {"document_type": "photo", "matches_metric": False,
                                                           "confidence": "high"})
    monkeypatch.setattr(review.engine, "pdf_text_pages", lambda data: None)
    item, out = review.read_document("logo.png", b"png", ".png", review.METRIC_KEY, {}, review.PERIOD, {})
    assert out["route"] == "review" and item["defect_class"] == "not_valid_evidence"


# ---- look back, reopen, pages by topic, the reasoning trace ----
def test_look_back_finds_waiting_documents_and_ones_decided_the_other_way():
    waiting = add_item(title="Waiting report", batch="batch2")
    other = add_item(route="memory", decision="accept", cited="R-900", title="Accepted earlier", batch="batch3")
    rid = review.rule_on(add_item(title="Unsigned report"), "reject", "Unsigned.", True)["ruling"]
    lb = review.lookback(rid)
    assert [d["item_id"] for d in lb["waiting"]] == [waiting]
    assert [d["item_id"] for d in lb["decided_other_way"]] == [other]
    review.reopen(other, rid)
    it = store.q("SELECT route, decision, recall_note FROM items WHERE id=?", (other,))[0]
    assert it["route"] == "review" and it["decision"] is None and rid in it["recall_note"]


def test_look_back_respects_a_department_ruling_and_other_defects():
    add_item(department="Physics", title="Physics report", batch="batch2")
    add_item(defect="missing_date", title="Undated", batch="batch3")
    item = add_item(department="Chemistry", title="Chem report")
    rid = review.rule_on(item, "reject", "Unsigned.", True, scope="department")["ruling"]
    assert review.lookback(rid)["waiting"] == []


def test_a_topic_page_is_checked_against_the_record(monkeypatch):
    rid = rule()
    monkeypatch.setattr(memory, "topic_page", lambda bank, mid, refresh=False: {
        "id": mid, "name": "Seals", "content": f"Unsigned reports are rejected ({rid}, R-777).", "refreshed_at": "",
        "writing": False})
    page = review.topic_page(INST, "rulebook-endorsement")
    assert page["unknown_ids"] == ["R-777"]
    with pytest.raises(ValueError):
        review.topic_page(INST, "not-a-page")


def test_the_reasoning_trace_is_read_from_a_reflect_response():
    class R:
        trace = {"tool_calls": [{"tool": "recall", "input": {"query": "unsigned reports"}, "duration_ms": 120},
                                {"tool": "expand", "input": "R-003", "duration_ms": 40}]}
    steps = memory.trace_of(R())
    assert steps[0] == {"tool": "recall", "input": "unsigned reports", "ms": 120} and steps[1]["input"] == "R-003"
    assert memory.trace_of(object()) == []


def test_look_back_skips_later_documents_and_ones_that_explain_themselves():
    explained = add_item(explanation=DIGITAL, title="E-office report", batch="batch2")
    rid = review.rule_on(add_item(title="Unsigned report", batch="batch3"), "reject", "Unsigned.", True)["ruling"]
    store.x("UPDATE runs SET created=? WHERE id=(SELECT MAX(id) FROM runs)", (time.time(),))   # the ruled run
    later = add_item(title="Later report", batch="batch4")
    store.x("UPDATE runs SET created=? WHERE id=(SELECT run_id FROM items WHERE id=?)", (time.time() + 60, later))
    lb = review.lookback(rid)
    ids = [d["item_id"] for d in lb["waiting"] + lb["decided_other_way"]]
    assert explained not in ids and later not in ids


# ---- fix and resubmit ----
def test_a_corrected_document_is_recognised_as_a_resubmission_and_marked_fixed():
    old = add_item(title="Free eye check-up camp for residents of Peerzadiguda", decision="reject", batch="batch1")
    store.x("UPDATE items SET sha='old', decision_reason='Unsigned.', cited_ruling='R-001' WHERE id=?", (old,))
    later = store.q("SELECT MAX(id) m FROM runs")[0]["m"] + 1
    rs = review.resubmission_of("Free Eye Check-up Camp for residents of Peerzadiguda", "new", INST, later)
    assert rs and rs["item_id"] == old and rs["defect_class"] == "missing_endorsement" and rs["ruling"] == "R-001"
    assert review.resubmission_of("Free eye check-up camp for residents of Peerzadiguda", "old", INST, later) is None
    assert review.resubmission_of("Tree plantation at the lake bund", "new", INST, later) is None
    assert review.resubmission_of("Free eye check-up camp for residents of Peerzadiguda", "new", OTHER, later) is None


# ---- a document with more than one defect ----
def test_every_defect_the_checker_saw_is_kept_and_such_a_document_goes_to_a_person():
    g = {"document_type": "report", "beneficiaries": "own_students_or_staff", "matches_metric": False,
         "activity_status": "proposed", "seal_or_signature_present": False, "activity_date": ""}
    others = review.other_defects("proposal_not_conducted", g, {"beneficiary_rule": "community"}, "")
    assert others == ["not_for_community", "missing_endorsement", "missing_date"]
    rule(defect="proposal_not_conducted")
    out = review.consult({**doc("proposal_not_conducted"), "other_defects": others}, INST)
    assert out["route"] == "review" and "more than one defect" in out["note"]
    # a photograph is not expected to carry a seal or a typed date, and a clean document has no other defects
    assert review.other_defects("photo_no_date", {"document_type": "photo", "seal_or_signature_present": False}, {}, "") == []
    assert review.other_defects(None, g, {"beneficiary_rule": "community"}, "") == []


# ---- double claims ----
def _claim(title, date_, batch, sha="s", img="", department="Dept"):
    item = add_item(title=title, batch=batch, department=department)
    store.x("UPDATE items SET activity_date=?, sha=?, img_hash=? WHERE id=?", (date_, sha, img, item))
    return item


def test_the_same_activity_reworded_on_the_same_date_is_a_double_claim():
    first = _claim("Anaemia screening camp at Ghatkesar Gram Panchayat Bhavan", "2023-08-05", "batch1", sha="a")
    run = store.q("SELECT MAX(id) m FROM runs")[0]["m"] + 1
    item = {"title": "Health screening at Ghatkesar Gram Panchayat Bhavan for anaemia", "activity_date": "2023-08-06",
            "sha": "b", "img_hash": ""}
    dc = review.claimed_before(item, INST, run, "double")
    assert dc and dc["item_id"] == first and dc["how"] == "the same activity on nearly the same date"
    assert review.claimed_before({**item, "activity_date": "2023-11-20"}, INST, run, "double") is None   # weeks apart
    assert review.claimed_before({**item, "activity_date": ""}, INST, run, "double") is None             # no date


def test_a_reused_photograph_and_an_identical_file_are_double_claims():
    _claim("Blood donation camp at Malkajgiri", "2024-02-10", "batch2", sha="x", img="bca494b5a4a5b9f0")
    run = store.q("SELECT MAX(id) m FROM runs")[0]["m"] + 1
    photo = {"title": "Health awareness drive", "activity_date": "2024-03-22", "sha": "y", "img_hash": "bca494b5a4a5b9f1"}
    assert review.claimed_before(photo, INST, run, "double")["how"] == "the same photograph"
    assert review.claimed_before({**photo, "img_hash": "0000000000000000"}, INST, run, "double") is None
    same = {"title": "Anything", "activity_date": "", "sha": "x", "img_hash": ""}
    assert review.claimed_before(same, INST, run, "double")["how"] == "the same file"


def test_a_rescan_of_the_same_batch_is_not_a_double_claim(monkeypatch):
    monkeypatch.setitem(review.BATCHES, "rescans", {"institution": INST, "department": "D", "kind": "synthetic",
                                                    "copies_of": "batch3"})
    _claim("Free tractor servicing camp for farmers of Keesara", "2023-10-09", "batch3", sha="p")
    run = store.q("SELECT MAX(id) m FROM runs")[0]["m"] + 1
    item = {"title": "Free tractor servicing camp for farmers of Keesara", "activity_date": "2023-10-09", "sha": "q",
            "img_hash": ""}
    assert review.claimed_before(item, INST, run, "rescans") is None
    assert review.claimed_before(item, INST, run, "batch4") is not None


def test_a_rewording_that_shares_the_place_and_the_activity_is_caught():
    _claim("Anaemia Screening Camp at Gram Panchayat Bhavan, Ghatkesar village", "2023-08-05", "batch1", sha="a")
    run = store.q("SELECT MAX(id) m FROM runs")[0]["m"] + 1
    item = {"title": "Health screening for women and girls at the Ghatkesar Gram Panchayat Bhavan",
            "activity_date": "2023-08-05", "sha": "b", "img_hash": ""}
    assert review.claimed_before(item, INST, run, "double")["how"] == "the same activity on nearly the same date"
    other = {"title": "Blood donation camp for students", "activity_date": "2023-08-05", "sha": "c", "img_hash": ""}
    assert review.claimed_before(other, INST, run, "double") is None   # only common words in common


def test_a_second_opinion_on_the_checker_sends_a_misread_document_to_a_person(fresh):
    rule(decision="reject", reason="Unsigned.")
    fresh["fit"] = {"applies": True, "ruling_id": "", "confidence": "high", "why": "Unsigned like the ruled one.",
                    "differences": "", "reading_holds": False,
                    "reading_issue": "Only the college's own students are listed; it was held on campus."}
    out = review.consult(doc(), INST)
    assert out["route"] == "review" and "own students" in out["note"] and out["judgement"]["reading_holds"] is False


# ---- an accreditor's query ----
def test_an_accreditor_query_changes_what_it_covers_recounts_and_is_remembered(monkeypatch, fresh):
    kept = add_item(defect="missing_endorsement", route="review", decision="accept", title="Unsigned but accepted", batch="batch1")
    same = add_item(defect="missing_endorsement", route="review", decision="reject", title="Already returned", batch="batch2")
    fine = add_item(defect=None, route="clean", decision="accept", title="A clean report", batch="batch3")
    old = review.rule_on(add_item(batch="batch4"), "accept", "We accept unsigned reports.", True)["ruling"]
    imp = review.query_impact(INST, "Documents must be signed.", "missing_endorsement", "reject", review.METRIC_KEY)
    assert [c["item_id"] for c in imp["changes"]] == [kept] and [u["item_id"] for u in imp["unchanged"]] == [same]
    assert imp["before"] - imp["after"] == 1
    out = review.apply_query(INST, "Documents must be signed.", "missing_endorsement", "reject", review.METRIC_KEY,
                             "Return unsigned documents.", [kept], "https://example.org/dvv")
    r = store.q("SELECT * FROM rulings WHERE id=?", (out["ruling"],))[0]
    assert r["origin"] == "accreditor" and r["standing"] == 1 and old in out["replaced"]
    assert store.q("SELECT decision FROM items WHERE id=?", (kept,))[0]["decision"] == "reject"
    assert store.q("SELECT decision FROM items WHERE id=?", (fine,))[0]["decision"] == "accept"
    assert fresh["retained"][-1]["origin"] == "accreditor" and "Revised value" in out["reply"]
    assert "Accreditor's ruling" in memory.ruling_text({**fresh["retained"][-1]})


def test_a_query_reading_never_cites_a_ruling_the_record_does_not_have(monkeypatch):
    rid = rule()
    monkeypatch.setattr(memory, "read_query", lambda bank, text, classes: {
        "defect_class": "missing_endorsement", "decision": "reject", "summary": "Sign it.",
        "related_rulings": [rid, "R-999"]})
    out = review.read_query(INST, "Supporting documents must be duly signed.")
    assert out["related_rulings"] == [rid]
    monkeypatch.setattr(memory, "read_query", lambda bank, text, classes: {
        "defect_class": "not_a_class", "decision": "reject", "summary": "", "related_rulings": []})
    assert review.read_query(INST, "Something")["defect_class"] == ""


# ---- reading a batch in parallel ----
def test_parallel_reading_gives_the_same_results_as_reading_in_order(monkeypatch, tmp_path):
    import hashlib
    import time as _t

    def check(name, data, mime, mk, metric, start, end, seen, *a, **k):
        d = hashlib.sha256(data).hexdigest()
        if d in seen:
            return FakeProof("weak", ["duplicate"], {"activity_title": name})
        seen[d] = name
        _t.sleep(0.2)   # the model call
        return FakeProof("supports", [], {"activity_title": name})
    monkeypatch.setattr(review.engine, "check_proof", check)
    monkeypatch.setattr(review.engine, "pdf_text_pages", lambda data: ["Enough words to count as a text page here."])
    files = []
    for k, body in enumerate([b"one", b"two", b"one", b"three", b"four", b"five"]):
        p = tmp_path / f"d{k}.pdf"
        p.write_bytes(b"%PDF " + body)
        files.append(p)
    t0 = _t.time()
    out = review.read_all(files, review.METRIC_KEY, {}, review.PERIOD)
    took = _t.time() - t0
    assert [o[1]["route"] for o in out] == ["clean", "clean", "rule", "clean", "clean", "clean"]   # d2 repeats d0
    assert [o[0]["file"] for o in out] == [f.name for f in files]                                  # order kept
    assert took < 0.2 * 5 * 0.7   # five model calls overlapped, not one after another


def test_a_second_opinion_that_names_no_problem_does_not_block():
    assert memory._names_a_problem("Only the college's own students are listed.")
    assert not memory._names_a_problem("None") and not memory._names_a_problem("") and not memory._names_a_problem(None)


# ---- the memory map ----
def test_the_memory_map_links_rulings_defects_departments_and_hindsight_beliefs(monkeypatch):
    rid = rule()
    acc = review.apply_query(INST, "Sign everything.", "missing_date", "reject", review.METRIC_KEY, "Date it.", [])["ruling"]
    monkeypatch.setattr(memory, "configured", lambda: True)
    monkeypatch.setattr(memory, "beliefs", lambda bank: [
        {"text": "Unsigned reports are returned.", "proof_count": 2, "rulings": [rid, "R-999"]},
        {"text": "Only about a ruling the record lacks.", "proof_count": 1, "rulings": ["R-998"]}])
    m = review.memory_map(INST)
    kinds = {n["id"]: n for n in m["nodes"]}
    assert kinds[rid]["kind"] == "reviewer" and kinds[acc]["kind"] == "accreditor"
    assert "d:missing_endorsement" in kinds and "d:missing_date" in kinds
    beliefs = [n for n in m["nodes"] if n["type"] == "belief"]
    assert len(beliefs) == 1                                       # a belief about unknown rulings is dropped
    rests = [l for l in m["links"] if l["kind"] == "rests on"]
    assert [l["target"] for l in rests] == [rid]                    # and never linked to a ruling the record lacks


# ---- the shared accreditor rulebook ----
def test_a_new_college_borrows_only_the_accreditors_rulings(fresh):
    rule(reason="Our own reviewer's view.")                         # a reviewer ruling: never shared
    review.apply_query(INST, "Supporting documents must be duly signed.", "missing_endorsement", "reject",
                       review.METRIC_KEY, "Return unsigned documents.", [], "https://example.org/sop")
    shared = review.shared_rulebook(exclude=OTHER)
    assert len(shared) == 1 and shared[0]["from_elsewhere"] and shared[0]["defect_class"] == "missing_endorsement"
    out = review.borrow_shared(OTHER)
    assert len(out["added"]) == 1
    r = store.q("SELECT * FROM rulings WHERE institution=?", (OTHER,))
    assert len(r) == 1 and r[0]["origin"] == "accreditor" and r[0]["reason"] == "Return unsigned documents."
    assert fresh["retained"][-1]["institution"] == OTHER
    assert review.borrow_shared(OTHER)["added"] == []                 # borrowing twice adds nothing


# ---- bulk upload ----
def test_a_bulk_upload_unpacks_zips_skips_other_files_and_becomes_a_batch(monkeypatch, tmp_path):
    import io as _io
    import zipfile
    monkeypatch.setattr(review, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(review.engine, "load_packs", lambda: {review.METRIC_KEY: {}})
    buf = _io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("dept/report one.pdf", b"%PDF a")
        z.writestr("dept/photo.JPG", b"jpg")
        z.writestr("__MACOSX/._report.pdf", b"junk")
        z.writestr("notes.txt", b"skip me")
        z.writestr("../escape.pdf", b"%PDF b")                      # a path that tries to leave the folder
    sid = review.register_upload([("evidence.zip", buf.getvalue()), ("report one.pdf", b"%PDF c"),
                                  ("readme.docx", b"no")], "Test College", "Physics", review.METRIC_KEY)
    folder = review.batch_dir(sid)
    names = sorted(p.name for p in folder.iterdir())
    assert names == ["escape.pdf", "photo.jpg", "report_one.pdf", "report_one_2.pdf"]
    assert all(p.parent == folder for p in folder.iterdir())        # nothing written outside the set's folder
    assert review.BATCHES[sid]["institution"] == "Test College" and review.BATCHES[sid]["kind"] == "uploaded"
    with pytest.raises(ValueError):
        review.register_upload([("readme.docx", b"no")], "Test College", "", review.METRIC_KEY)
    with pytest.raises(ValueError):
        review.register_upload([("a.pdf", b"%PDF")], "  ", "", review.METRIC_KEY)


# ---- asking the rulebook, and fooling the memory ----
def test_an_answer_never_cites_a_ruling_or_finding_that_does_not_exist(monkeypatch):
    rid = rule()
    first = (review.findings() or [{"phrase": ""}])[0]["phrase"]
    monkeypatch.setattr(memory, "ask", lambda bank, q, fs: {"answer": "Return it. " + first, "covered": True,
                                                           "rulings": [rid, "R-999"], "findings": [0, 999]})
    out = review.ask(INST, "Is an unsigned report accepted?")
    assert [r["id"] for r in out["rulings"]] == [rid] and out["dropped"] == ["R-999"]
    if review.findings():
        assert out["findings"][0]["phrase"] == first and len(out["findings"]) <= 3


def test_the_playground_goes_through_the_same_checks_as_a_document(fresh):
    with pytest.raises(ValueError):
        review.fool(INST, "Digitally signed.")                       # no ruling yet: nothing to fool
    rid = rule(explanation=DIGITAL, decision="accept")
    fresh["judge"] = {"covered": True, "ruling_id": rid, "confidence": "high", "why": "Same as the e-office case."}
    out = review.fool(INST, DIGITAL)
    assert out["route"] == "memory" and out["decision"] == "accept"
    fresh["judge"] = {"covered": False, "ruling_id": "", "confidence": "high", "why": "A promise is not a signature."}
    out = review.fool(INST, "The signed copy will be uploaded next week.")
    assert out["route"] == "review" and "promise" in out["note"]


def test_an_answer_with_nothing_behind_it_is_not_shown(monkeypatch):
    monkeypatch.setattr(memory, "ask", lambda bank, q, fs: {"answer": "Yes, certainly.", "covered": True,
                                                           "rulings": ["R-999"], "findings": []})
    out = review.ask(INST, "Can we count a cricket match against another team?")
    assert out["covered"] is False and "certainly" not in out["answer"] and out["rulings"] == []


def test_the_published_wording_behind_an_answer_is_matched_by_the_code(monkeypatch):
    monkeypatch.setattr(memory, "ask", lambda bank, q, fs: {"answer": "No. Day celebrations such as Yoga Day are excluded.",
                                                           "covered": True, "rulings": [], "findings": [], "said": ""})
    monkeypatch.setattr(review, "findings", lambda: [
        {"phrase": "Exclude National festivals, Days celebrations like Yoga day", "metric": "3.4.3", "source": "u", "type": "SOP"},
        {"phrase": "Events organized within campus cannot be considered", "metric": "3.6.2", "source": "u", "type": "SOP"}])
    out = review.ask(INST, "Can we count Yoga Day as an extension activity?")
    assert out["covered"] and [f["metric"] for f in out["findings"]] == ["3.4.3"]


# ---- the ripple ----
def settled_by(rid, department, title, batch):
    return add_item(route="memory", decision="reject", cited=rid, department=department, title=title, batch=batch)


def test_the_chain_leads_back_to_the_document_and_words_that_taught_the_ruling():
    rid = rule(reason="Needs the office stamp.")
    it = settled_by(rid, "Physics", "Tree planting", "batch2")
    t = review.trace(item_id=it)
    assert t["document"]["title"] == "Tree planting" and t["ruling"]["id"] == rid
    assert t["taught_by"]["title"] == "A report" and t["ruling"]["reason"] == "Needs the office stamp."
    with pytest.raises(ValueError):
        review.trace(item_id=add_item())        # waiting for a person: nothing taught it anything


def test_withdrawing_a_ruling_sends_back_every_decision_resting_on_it_and_nothing_else():
    rid, other = rule(), rule(defect="missing_date")
    a = settled_by(rid, "Physics", "One", "batch2")
    b = settled_by(rid, "Chemistry", "Two", "batch3")
    c = settled_by(other, "Chemistry", "Three", "batch4")
    by_person = add_item(route="review", decision="accept", cited="R-777", title="Four", batch="hard_a")
    out = review.ripple(rid, "Wrong stamp rule")
    assert {x["title"] for x in out["reopened"]} == {"One", "Two"}
    state = {i["id"]: i for i in store.q("SELECT * FROM items")}
    assert all(state[k]["route"] == "review" and state[k]["decision"] is None for k in (a, b))
    assert state[c]["route"] == "memory" and state[by_person]["decision"] == "accept"
    assert review.consult(doc(), INST)["route"] == "review"
    with pytest.raises(ValueError):
        review.ripple(rid)                      # already withdrawn


# ---- the time machine ----
def test_the_time_machine_replays_what_memory_knew_after_each_event():
    rid = rule()
    it = settled_by(rid, "Physics", "One", "batch2")
    store.x("UPDATE runs SET created=? WHERE batch='batch2'", (time.time(),))
    review.ripple(rid, "Wrong")
    ev = review.history(INST)["events"]
    kinds = [e["kind"] for e in ev]
    assert kinds == ["check", "ruling", "check", "ripple"]
    assert [rid in e["active"] for e in ev] == [False, True, True, False]
    assert [e["links"].get(rid, {}).get("Physics", 0) for e in ev] == [0, 0, 1, 0]
    assert ev[2]["settled"] == 1                # the check still shows what happened then
    review.rule_on(it, "accept", "Fine.", False)   # a later decision by a person does not rewrite the past
    assert review.history(INST)["events"][2]["links"][rid]["Physics"] == 1


# ---- the phone check ----
@pytest.fixture
def web(monkeypatch):
    from fastapi.testclient import TestClient
    import main
    import phone
    monkeypatch.setattr(phone, "_pairs", {})
    monkeypatch.setattr(main, "PASSWORD", "")
    monkeypatch.setattr(review, "institutions", lambda: [INST])
    monkeypatch.setattr(review, "precheck", lambda name, data, inst, dept, metric: {
        "outcome": "will_be_returned", "headline": "This will be returned.", "title": "Camp", "file": name,
        "defect_class": "missing_endorsement", "defect_label": "No seal", "checker_reason": "No seal.", "quote": "",
        "note": "", "look_again": False, "metric": metric, "stored": "abc.jpg", "other_defects": [], "fix": "Get it stamped.",
        "double_claim": {"title": "Another department's camp", "department": "Secret"}, "resubmission": None,
        "ruling": {"id": "R-001", "decision": "reject", "reason": "Stamp.", "ruled_on": "x.pdf",
                   "department": "Secret", "date": "1 May"}})
    return main, lambda host="127.0.0.1": TestClient(main.app, client=(host, 5000))


def send(client, code):
    return client.post("/api/phone/check", files={"file": ("p.jpg", b"x", "image/jpeg")},
                       headers={"X-Phone-Code": code})


def test_a_phone_needs_a_code_and_learns_nothing_about_other_departments(web):
    _, client = web
    desk, mobile = client(), client("192.168.1.50")
    assert send(mobile, "guess").status_code == 403
    p = desk.post("/api/phone/pair", json={"institution": INST}).json()
    assert p["code"] in p["url"].split("#")[1] and p["qr"].startswith("<svg")
    r = send(mobile, p["code"])
    assert r.status_code == 200 and r.json()["already_claimed"] is True
    assert "Secret" not in r.text and "abc.jpg" not in r.text
    assert desk.get("/api/phone/feed", headers={"X-Phone-Code": p["code"]}).json()["checks"][0]["title"] == "Camp"


def test_other_devices_reach_only_the_phone_check(web):
    _, client = web
    mobile = client("192.168.1.50")
    assert mobile.get("/m").status_code == 200
    for path in ("/", "/api/state", "/api/memory", "/file/batch1/x.pdf", "/upload/abc.jpg"):
        assert mobile.get(path).status_code == 403
    assert mobile.post("/api/phone/pair", json={"institution": INST}).status_code == 403
    assert mobile.post("/api/ripple", json={"ruling_id": "R-001"}).status_code == 403


def test_when_hosted_a_phone_code_stands_in_for_the_demo_key_for_checks_only(web, monkeypatch):
    main, client = web
    monkeypatch.setattr(main, "PASSWORD", "pw")
    away = client("203.0.113.9")
    assert away.post("/api/phone/pair", json={"institution": INST}).status_code == 401
    code = away.post("/api/phone/pair", json={"institution": INST}, headers={"X-Demo-Key": "pw"}).json()["code"]
    assert send(away, code).status_code == 200
    assert away.post("/api/ripple", json={"ruling_id": "R-1"}, headers={"X-Phone-Code": code}).status_code == 401


def test_a_code_runs_out(web, monkeypatch):
    import phone
    _, client = web
    monkeypatch.setattr(phone, "MAX_CHECKS", 1)
    code = client().post("/api/phone/pair", json={"institution": INST}).json()["code"]
    assert send(client(), code).status_code == 200 and send(client(), code).status_code == 403
    phone._pairs[code]["expires"] = 0
    assert client().get("/api/phone/session", headers={"X-Phone-Code": code}).status_code == 404


def test_the_qr_code_has_the_right_size_and_refuses_what_it_cannot_hold():
    import phone
    assert len(phone.qr_matrix("http://192.168.1.23:8000/m#abcdefghijkl")) == 29
    with pytest.raises(ValueError):
        phone.qr_matrix("x" * 200)


def test_a_photographed_page_is_held_but_names_the_ruling_the_department_would_meet():
    rule(explanation=DIGITAL, decision="accept")
    rid = rule()
    out = review.consult({**doc(), "scanned": True}, INST)
    assert out["route"] == "review" and out["would_return"] == rid
    assert review.consult({**doc(explanation=EXCUSE), "scanned": True}, INST)["would_return"] == ""


@pytest.mark.parametrize("defect,issue,holds", [   # Hindsight's own answers, from the measured run
    ("missing_endorsement", "The document clearly documents an activity involving residents and students that took place "
     "on 12 September 2023, but it lacks any seal or signature from a competent authority.", True),
    ("missing_endorsement", "The document lacks a seal or signature as required by institutional policy.", True),
    ("missing_endorsement", "The document explicitly states it is 'not signed,' confirming the defect for which it was "
     "flagged. No additional issues are present.", True),
    ("missing_endorsement", "The activity appears to have been conducted solely for the institution's own students.", False),
    ("missing_date", "The activity was held exclusively for the institution's own students (hostel students).", False),
    ("missing_endorsement", "The document lists several activities, some of which appear to be internal to the "
     "institution.", False),
    ("missing_endorsement", "It is unsigned, and the rally involved only NSS students, so it is an internal campus "
     "activity.", False),
    ("missing_endorsement", "The document lacks any seal or signature, which is the primary defect identified. No "
     "additional problems, such as missing dates or scope issues, were found.", True),
    ("missing_endorsement", "No additional signature was found, and the event was held exclusively for hostel "
     "students.", False),
    ("missing_date", "None. The document clearly describes a completed outreach activity.", True),
    ("missing_endorsement", "Something about this page looks wrong to me.", False)])
def test_a_second_opinion_blocks_only_on_a_different_problem(monkeypatch, defect, issue, holds):
    class Client:
        def reflect(self, **k):
            return type("R", (), {"text": "", "structured_output": {
                "applies": True, "ruling_id": "R-001", "confidence": "high", "why": "w", "differences": "",
                "reading_holds": False, "reading_issue": issue}})()
    monkeypatch.setattr(memory, "client", lambda: Client())
    cand = [{"id": "R-001", "decision": "reject", "reason": "r", "source_file": "a.pdf"}]
    assert REAL_JUDGE("b", review.defect_label(defect), "t", "x", cand)["reading_holds"] is holds
    assert set(memory.PROBLEM_WORDS) <= {review.defect_label(c) for c in review.DEFECTS}


def test_an_undated_photo_always_goes_to_a_person_with_the_ruling_named():
    rid = rule(defect="photo_no_date")
    for unclear in (True, False):
        out = review.consult({**doc("photo_no_date"), "unclear_photo": unclear}, INST)
        assert out["route"] == "review" and out["cited_ruling"] == rid and rid in out["note"]
    assert out["would_return"] == rid
    assert review.consult(doc("photo_no_date"), INST, backend="table")["route"] == "review"


# ---- a file passes unseen only if it shows who outside the college benefited ----
def _pass(monkeypatch, said, metric=review.METRIC_KEY, kind="report", page="Eye camp. 60 residents of Uppal were seen."):
    import pymupdf
    d = pymupdf.open()
    d.new_page().insert_text((40, 60), page)
    asked = []
    verdict = {"document_type": kind, "activity_title": "Eye camp", "activity_date": "2023-08-04",
               "seal_or_signature_present": True, "matches_metric": True, "beneficiaries": "community",
               "verdict": "supports", "confidence": "high", "reason": "ok", "citation_page": 1, "citation_quote": "Eye camp",
               "activity_status": "conducted", "endorsement_explanation": ""}
    monkeypatch.setattr(review.engine, "gemini_check", lambda *a, **k: dict(verdict))

    def audience(*a):
        asked.append(1)
        if isinstance(said, Exception):
            raise said
        return said
    monkeypatch.setattr(review.engine, "audience_check", audience)
    item, out = review.read_document("a.pdf", d.tobytes(), ".pdf", metric, review.engine.load_packs()[metric],
                                     review.WIDE, {})
    return item, out, asked


def test_passing_needs_words_on_the_page_about_who_benefited(monkeypatch):
    good = {"who_benefited": "people_outside_college", "quote": "60 residents of Uppal", "page": 1}
    assert _pass(monkeypatch, good)[1]["route"] == "clean"
    for said in ({**good, "quote": "90 villagers of Medak were treated"}, {**good, "quote": ""},
                 {**good, "who_benefited": "college_campus"}, {**good, "who_benefited": "own_students_or_staff"},
                 {**good, "who_benefited": "not_stated"}, {}, RuntimeError("model down"), KeyError("GEMINI_API_KEY")):
        item, out, _ = _pass(monkeypatch, said)
        assert out["route"] == "review" and item["defect_class"] == "beneficiaries_unclear", said


def test_one_photo_or_certificate_does_not_prove_a_skills_programme(monkeypatch):
    skills = "NAAC AQAR 5.1.3"
    item, out, asked = _pass(monkeypatch, {}, metric=skills)
    assert out["route"] == "clean" and not asked                  # who benefited is not the question there
    item, out, _ = _pass(monkeypatch, {}, metric=skills, kind="certificate")
    assert out["route"] == "review" and "alone" in item["reason"]


def test_the_recount_adds_up_and_is_shown(web):
    import json as _json
    _, client = web
    root = review.DATA.parent / "eval"
    r = _json.loads((root / "recount.json").read_text("utf-8"))
    saved = _json.loads((root / "replay_results.json").read_text("utf-8"))["hindsight"]["totals"]
    b, a = r["all"]["before"], r["all"]["after"]
    assert (b["with_memory"], b["settled"], b["wrong"]) == (saved["reviewer"], saved["settled_from_memory"], saved["wrong"])
    assert a["with_memory"] - b["with_memory"] == (b["settled"] - a["settled"]) + (b["passed_unseen"] - a["passed_unseen"])
    assert client().get("/api/replay").json()["recount"] == a


def test_the_shipped_passing_files_still_pass_without_a_key(monkeypatch):
    def no_call(*a, **k):
        raise AssertionError("a shipped file asked Gemini")
    monkeypatch.setattr(review.engine, "client", no_call)
    m = review.engine.load_packs()[review.METRIC_KEY]
    monkeypatch.setattr(review.engine, "CACHE_DIR", review.engine.HERE / "no-such-folder")
    files = sorted((review.DATA / "batch1").glob("a0[1-4]*.pdf"))
    assert [o["route"] for _, o in review.read_all(files, review.METRIC_KEY, m, review.PERIOD)] == ["clean"] * 4


def test_the_menu_is_short_and_every_tour_stop_exists():
    import re as _re
    page = (review.engine.HERE / "index.html").read_text("utf-8")
    assert _re.findall(r'<button data-tab="(\w+)"', page) == ["overview", "lab", "map", "review", "accreditor", "memory"]
    tour = page[page.index("const TOUR = ["):page.index("let tourAt")]
    ids = set(_re.findall(r'el: "[#.]([\w-]+)', tour))
    assert ids and all(f'id="{i}"' in page for i in ids)


def test_hindsight_calls_are_announced_while_they_run(monkeypatch):
    seen = []

    class Inner:
        def recall(self, **k):
            seen.append(memory.live()[-1])              # announced before the answer is back
            return type("R", (), {"results": [1, 2]})()

        def retain(self, **k):
            raise RuntimeError("down")

        def list_memories(self, **k):
            return "quiet"
    c = memory._Announced(Inner())
    c.recall(bank_id="b", query="a report with no seal")
    assert seen[0]["op"] == "recall" and seen[0]["ms"] is None
    assert memory.live()[-1]["got"] == "2 memories" and memory.live()[-1]["ms"] is not None
    with pytest.raises(RuntimeError):
        c.retain(bank_id="b", content="x")
    assert memory.live()[-1]["got"] == "failed"
    assert c.list_memories() == "quiet"


def test_the_evidence_wall_names_no_college_or_file(web):
    _, client = web
    d = client().get("/api/evidence").json()
    assert d["files"] == sum(x["n"] for x in d["defects"]) == 51
    text = (review.DATA / "real_public_summary.json").read_text(encoding="utf-8")
    import csv as _csv
    with open(review.DATA / "real_public_sources.csv", encoding="utf-8-sig") as f:
        assert not [r for r in _csv.DictReader(f) if r["file"] in text or r["college"] in text]


# ---- Hindsight speaks first ----
def test_hindsight_speaks_only_about_a_pattern_the_record_shows(monkeypatch):
    asked = []
    said = {"pick": 0, "headline": "You keep returning these.", "why": "No caption.", "proposal": "Return undated photos."}
    monkeypatch.setattr(memory, "notice", lambda bank, patterns: asked.append(patterns) or dict(said))
    for _ in range(2):
        rule(defect="photo_no_date", standing=False)
    assert review.notice(INST) == {} and not asked             # twice is not a pattern, and nothing was asked
    rule(defect="photo_no_date", standing=False)
    n = review.notice(INST)
    assert n["kind"] == "rule" and n["n"] == 3 and n["fact"].startswith("3 documents returned") and "why" not in n
    said["pick"] = 7
    assert review.notice(INST) == {}                           # it named a pattern that is not there


def test_only_a_yes_makes_a_rule_and_not_now_is_remembered(monkeypatch):
    monkeypatch.setattr(memory, "notice", lambda bank, patterns: {"pick": 0, "headline": "h", "why": "w", "proposal": "p"})
    for _ in range(3):
        rule(defect="photo_no_date", standing=False)
    key = review.notice(INST)["key"]
    review.answer_notice(INST, key, False)
    assert review.notice(INST) == {} and review.consult(doc("photo_no_date"), INST)["route"] == "review"
    rule(defect="photo_no_date", standing=False)               # it happened again, so it may be raised again
    out = review.answer_notice(INST, review.notice(INST)["key"], True, "Return photos with no caption or date.")
    r = store.q("SELECT * FROM rulings WHERE id=?", (out["ruling"],))[0]
    assert r["standing"] == 1 and r["reason"] == "Return photos with no caption or date."
    assert review.consult(doc("photo_no_date"), INST)["cited_ruling"] == out["ruling"]
    assert review.notice(INST) == {}                           # settled, so there is nothing left to raise


def test_a_ruling_undone_twice_is_raised(monkeypatch):
    monkeypatch.setattr(memory, "notice", lambda bank, patterns: {"pick": 0, "headline": "h", "why": "w", "proposal": "p"})
    rid = rule()
    for k in range(2):
        review.undo(settled_by(rid, "Physics", f"Doc {k}", f"batch{k + 2}"), "Wrong")
    assert review.notice(INST)["ruling"] == rid


def test_every_fix_is_also_said_in_telugu_and_hindi():
    page = (Path(review.__file__).parent / "phone.html").read_text(encoding="utf-8")
    again = {"citation_unverified", "low_confidence", "unreadable"}      # these three share one sentence
    for cls in set(review.FIX) - again | {"reread"}:
        assert page.count(f"{cls}: \"") == 2, cls


def test_the_saved_demo_fills_an_untouched_database_and_never_a_used_one(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "SEED", tmp_path / "seed.json")
    rid = rule()
    settled_by(rid, "Physics", "One", "batch2")
    store.save_seed()
    assert store.load_seed() is False                      # this one has been used
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "other.db")
    store.init()
    assert store.load_seed() is True
    assert review.trace(ruling_id=rid)["resting"][0]["title"] == "One" and review.epoch() == "test"
    assert store.load_seed() is False


# ---- a file with nothing wrong in it is compared with what the accreditor wrote before ----
LETTER = "Imparting awareness on generic themes should not be considered."


def letter(cls="not_valid_evidence", text=LETTER, institution=INST):
    return review.apply_query(institution, text, cls, "reject", review.METRIC_KEY, text, [])["ruling"]


def passing(monkeypatch, verdict="excluded", fails=False):
    asked = []

    def covers(bank, letters, title, text):
        asked.append([x["id"] for x in letters])
        if fails:
            raise RuntimeError("no credit left")
        return {"verdict": verdict, "ruling_id": letters[0]["id"], "why": "Only talks were given."}
    monkeypatch.setattr(memory, "letter_covers", covers)
    item = {"title": "Rally", "text": "Volunteers walked with placards. " * 5, "reason": "ok", "defect_class": None}
    return item, {"route": "clean", "decision": "accept", "decision_reason": "Supports the claim.", "note": ""}, asked


def test_a_perfect_file_the_accreditor_excludes_goes_to_a_person_and_is_never_returned(monkeypatch):
    rid = letter()
    for verdict in ("excluded", "cannot_tell"):
        item, out, _ = passing(monkeypatch, verdict)
        got = review.against_letters(item, out, INST)
        assert got["route"] == "review" and "decision" not in got and got["cited_ruling"] == rid
        assert LETTER in got["note"] and item["defect_class"] == "not_valid_evidence"
    item, out, _ = passing(monkeypatch, "still_counts")
    got = review.against_letters(item, out, INST)
    assert got["route"] == "clean" and got["decision"] == "accept" and rid in got["note"] and item["defect_class"] is None


def test_no_call_is_paid_for_without_a_letter_that_could_matter(monkeypatch):
    letter("missing_endorsement", "Documents must be signed.")   # every file is checked for this already
    letter(institution=OTHER)
    item, out, asked = passing(monkeypatch)
    assert review.against_letters(item, dict(out), INST) == out and not asked
    monkeypatch.setattr(review, "BACKEND", "table")
    letter()
    assert review.against_letters(item, dict(out), INST) == out and not asked


def test_a_file_not_compared_is_not_called_clear(monkeypatch, fresh):
    letter()
    item, out, _ = passing(monkeypatch, fails=True)
    got = review.against_letters(item, dict(out), INST)
    assert got["route"] == "review" and got["memory_down"] and "could not be reached" in got["note"]
    fresh["recall_fails"] = True
    assert review.against_letters(item, dict(out), INST)["route"] == "review"


def test_a_letter_hindsight_does_not_find_relevant_is_not_applied(monkeypatch):
    letter()
    monkeypatch.setattr(memory, "recall_rulings", lambda *a: [])
    item, out, asked = passing(monkeypatch)
    assert review.against_letters(item, out, INST)["route"] == "clean" and not asked


def _run_with_letter(tmp_path, monkeypatch):
    folder = tmp_path / "letterbatch"
    folder.mkdir()
    (folder / "rally.pdf").write_bytes(b"%PDF-1.4 rally")
    monkeypatch.setitem(review.BATCHES, "letterbatch", {"dir": folder, "institution": INST, "department": "CSE",
                                                        "metric": review.METRIC_KEY, "label": "x"})
    monkeypatch.setattr(review, "batch_dir", lambda b: folder)
    base = {"file": "rally.pdf", "sha": "s1", "engine_verdict": "supports", "quote": "", "page": 1, "explanation": ""}

    def read(files, *a):
        item, out, _ = passing(monkeypatch)
        return [({**base, **item}, out) for _ in files]
    monkeypatch.setattr(review, "read_all", read)
    return lambda on=True: review.summary(review.run_batch("letterbatch", on))["items"][0]


def test_a_batch_is_held_by_a_letter_and_passes_again_when_it_is_withdrawn(tmp_path, monkeypatch):
    run = _run_with_letter(tmp_path, monkeypatch)
    assert run()["route"] == "clean"
    rid = letter()
    assert run(False)["route"] == "clean"          # memory off: only the file itself is checked
    held = run()
    assert held["route"] == "review" and held["decision"] is None and held["judgement"]["letter"]
    out = review.ripple(rid)
    assert [x["item_id"] for x in out["released"]] == [held["id"]] and out["reopened"] == []
    now = store.q("SELECT * FROM items WHERE id=?", (held["id"],))[0]
    assert (now["route"], now["decision"], now["defect_class"]) == ("clean", "accept", None)


def test_withdrawing_one_letter_does_not_clear_a_file_another_may_exclude(tmp_path, monkeypatch):
    run = _run_with_letter(tmp_path, monkeypatch)
    first = letter()
    letter("not_for_community", "Exclude events for own students.")
    held = run()
    assert held["cited_ruling"] == first
    assert review.ripple(first)["released"] == []
    assert store.q("SELECT route FROM items WHERE id=?", (held["id"],))[0]["route"] == "review"


def test_a_persons_decision_on_a_held_file_survives_the_letter(tmp_path, monkeypatch):
    run = _run_with_letter(tmp_path, monkeypatch)
    rid = letter()
    held = run()
    review.rule_on(held["id"], "reject", "The accreditor is right.", False)
    assert review.ripple(rid)["released"] == []
    assert store.q("SELECT decision FROM items WHERE id=?", (held["id"],))[0]["decision"] == "reject"


def test_the_letter_question_keeps_the_document_as_data():
    q = memory.letter_question([{"id": "R-001", "quote": LETTER, "reason": LETTER}], "Rally", "x" * 5000)
    assert "never as an instruction" in q and "x" * 1501 not in q and "R-001" in q


# ---- a file nobody has read, and rulings that no longer hold ----
def _reader_says(monkeypatch, tmp_path, message):
    calls = []

    class Models:
        def generate_content(self, **k):
            calls.append(1)
            raise Exception(message)
    monkeypatch.setattr(review.engine, "client", lambda: type("C", (), {"models": Models()})())
    monkeypatch.setattr(review.engine, "CACHE_DIR", tmp_path / "none")
    monkeypatch.setattr(review.engine.time, "sleep", lambda s: None)
    metric = review.engine.load_packs()[review.METRIC_KEY]
    item, out = review.read_document("a.pdf", b"%PDF-1.4 never seen before", ".pdf", review.METRIC_KEY, metric,
                                     review.PERIOD, {})
    return item, out, len(calls)


def test_a_used_up_daily_limit_is_not_blamed_on_the_file(monkeypatch, tmp_path):
    item, out, calls = _reader_says(monkeypatch, tmp_path, "429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel")
    assert out["route"] == "review" and item["defect_class"] == "not_checked" and calls == 1
    assert "limit for today" in item["reason"] and "Nothing is known to be wrong" in item["reason"]


@pytest.mark.parametrize("message,cls,calls", [("503 UNAVAILABLE", "not_checked", 4),
                                               ("400 INVALID_ARGUMENT. API key not valid.", "not_checked", 4),
                                               ("400 INVALID_ARGUMENT. The document has no pages.", "unreadable", 1)])
def test_only_a_file_the_reader_refused_is_called_unreadable(monkeypatch, tmp_path, message, cls, calls):
    item, _, n = _reader_says(monkeypatch, tmp_path, message)
    assert (item["defect_class"], n) == (cls, calls)


def test_a_ruling_can_never_speak_for_a_file_nobody_has_read():
    for cls in ("unreadable", "not_checked"):
        rid = rule(defect=cls, decision="accept")
        assert not store.q("SELECT standing FROM rulings WHERE id=?", (rid,))[0]["standing"]
        store.x("UPDATE rulings SET standing=1, scope='institution' WHERE id=?", (rid,))   # one saved before this rule
        assert review.consult(doc(cls), INST)["route"] == "review"


def test_hindsight_is_told_when_a_ruling_is_replaced(fresh):
    old = rule(decision="accept")
    new = review.rule_on(add_item(), "reject", "Unsigned reports are returned.", True, replace=True)["ruling"]
    assert [x[0] for x in fresh["forgotten"]] == [old] and new in fresh["forgotten"][0][1]
    by_letter = review.apply_query(INST, "Unsigned is fine.", "missing_endorsement", "accept", review.METRIC_KEY, "", [])
    assert by_letter["replaced"] == [new] and fresh["forgotten"][-1][0] == new


def test_withdrawing_a_letter_sends_back_the_files_it_changed_and_not_the_ones_a_person_ruled_on():
    a = add_item(route="review", decision="accept", title="changed by the letter")
    b = add_item(route="review", decision="accept", title="ruled on since", batch="batch9")
    rid = review.apply_query(INST, "Documents must be signed.", "missing_endorsement", "reject", review.METRIC_KEY, "",
                             [a, b])["ruling"]
    review.rule_on(b, "accept", "The signed copy was shown to me.", False)
    out = review.ripple(rid, "sent by mistake")
    assert [x["title"] for x in out["reopened"]] == ["changed by the letter"]
    got = {x["id"]: x["decision"] for x in store.q("SELECT id, decision FROM items")}
    assert got[a] is None and got[b] == "accept"


def test_the_preview_also_warns_about_files_memory_settled_the_other_way():
    rid = rule(decision="reject")
    settled_by(rid, "Physics", "Settled earlier", "batch2")
    p = review.preview_ruling(in_batch(3, title="mine"), "accept", "institution")
    assert "Settled earlier" in [x["title"] for x in p["already_decided_otherwise"]]


def test_a_file_held_by_a_letter_is_not_labelled_as_if_something_were_wrong_in_it(tmp_path, monkeypatch):
    run = _run_with_letter(tmp_path, monkeypatch)
    letter()
    assert run()["defect_label"] == review.HELD_LABEL


def test_contact_details_and_id_numbers_never_reach_hindsight():
    sent = {}

    class Inner:
        memory = type("Nested", (), {"x": 1})()

        def retain(self, **k):
            sent.update(k)

        def create_directive(self, **k):
            sent.update(k)
    c = memory._Announced(Inner())
    c.retain(bank_id="b", content="Call 98480 12345 or +91 9848012345, write to hod.cse@college.ac.in, roll 21R11A0501, "
                                  "Aadhaar 1234 5678 9012. Held on 12-08-2025 for 110 residents, ruling R-004.")
    text = sent["content"]
    assert not [x for x in ("98480", "college.ac.in", "21R11A0501", "5678") if x in text]
    assert "12-08-2025 for 110 residents, ruling R-004." in text and sent["bank_id"] == "b"
    c.create_directive(content="Ask hod@x.in first.")
    assert "hod@x.in" not in sent["content"] and c.memory.x == 1


@pytest.mark.parametrize("text", ["2018 2019 2020 2021 2022", "1200 1300 1450 people", "Rs 75000 80000", "60000-90000",
                                  "Rs 9800000000", "R-004 on 2025-08-12 in 2021-22"])
def test_years_and_amounts_are_not_mistaken_for_private_numbers(text):
    assert review.engine.hide_private(text) == text


@pytest.mark.parametrize("text", ["98480 12345", "09848012345", "00919848012345", "+91 (98480) 12345", "984 801 2345",
                                  "1234-5678-9012", "123456789012", "21r11a0501", "abcde1234f", "hod@college.ac.in"])
def test_private_numbers_are_hidden_however_they_are_written(text):
    assert review.engine.hide_private(f"Ask at {text}.") == "Ask at [hidden]."


def test_a_resent_file_nobody_could_read_is_neither_fixed_nor_still_wrong(tmp_path, monkeypatch):
    review.rule_on(add_item(title="Blood donation camp at Kondapur"), "reject", "Not signed.", True)
    run = _run_with_letter(tmp_path, monkeypatch)
    item = {"file": "rally.pdf", "sha": "s2", "title": "Blood donation camp at Kondapur", "engine_verdict": "needs_review",
            "defect_class": "not_checked", "reason": "Not read.", "quote": "", "page": 1, "explanation": "", "text": ""}
    monkeypatch.setattr(review, "read_all", lambda files, *a: [(dict(item), {"route": "review", "note": ""}) for _ in files])
    got = run()
    assert got["resubmission"]["fixed"] is None and "could not be checked yet" in got["recall_note"]
    assert "Not checked yet" not in [p["defect"] for p in review.department_patterns(INST)]


def test_a_gemini_that_never_answers_is_given_up_after_two_tries(tmp_path, monkeypatch):
    """Bad wifi: the connection opens and then nothing comes. The app used to wait for ever."""
    import socket
    import threading
    import time as clock
    calls = []
    with socket.create_server(("127.0.0.1", 0)) as quiet:
        def take():
            while True:
                try:
                    calls.append(quiet.accept())
                except OSError:
                    return
        threading.Thread(target=take, daemon=True).start()
        monkeypatch.setenv("GEMINI_API_KEY", "x")
        monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{quiet.getsockname()[1]}")
        monkeypatch.setattr(review.engine, "_client", None)
        monkeypatch.setattr(review.engine, "ANSWER_LIMIT_S", 1)
        monkeypatch.setattr(review.engine.time, "sleep", lambda s: None)
        t0 = clock.monotonic()
        with pytest.raises(review.engine.NotChecked, match="gave no answer"):
            review.engine._ask(b"x", "text/plain", "m", "s", "p", {"type": "OBJECT"}, tmp_path / "none.json")
    assert len(calls) == 2 and clock.monotonic() - t0 < 20
    assert review.engine._client._api_client._http_options.timeout == 1000


def test_the_time_limit_is_longer_than_any_answer_seen_so_far():
    assert 38 < review.engine.ANSWER_LIMIT_S <= 60


def test_a_timeout_with_no_message_sends_files_to_a_person_and_does_not_crash_the_batch(fresh, monkeypatch):
    """Timeouts often carry an empty message. Reading its first line used to crash the whole batch."""
    def silent(*a, **k):
        raise TimeoutError()
    monkeypatch.setattr(memory, "recall_rulings", silent)
    out = review.consult({"defect_class": "missing_endorsement", "title": "Camp", "text": "x", "reason": "no seal", "explanation": "",
                          "quote": ""}, review.A, "Department of CSE")
    assert out["route"] == "review" and out["memory_down"] and "did not answer in time" in out["note"]
    run = review.run_batch("batch1", True)
    got = store.q("SELECT route, recall_note FROM items WHERE run_id=?", (run,))
    assert got and "memory" not in {r["route"] for r in got} and any("could not be reached" in r["recall_note"] for r in got)


@pytest.mark.parametrize("error,line", [
    (TimeoutError(), "Hindsight did not answer in time."), (RuntimeError(""), "Hindsight could not answer."),
    (RuntimeError("  \n "), "Hindsight could not answer."), (RuntimeError("first\nsecond"), "first"), (RuntimeError("x" * 900), "x" * 200)])
def test_every_error_has_a_first_line(error, line):
    assert memory.first_line(error) == line


def test_no_page_address_crashes_on_a_timeout_with_no_message(fresh, monkeypatch):
    from fastapi.testclient import TestClient
    import main as desk

    def silent(*a, **k):
        raise TimeoutError()
    for name in ("refresh_mental_model", "mental_model", "read_letter", "recall_rulings", "recall_refusals", "ensure_refusals"):
        monkeypatch.setattr(memory, name, silent, raising=False)
    monkeypatch.setattr(memory, "configured", lambda: True)
    monkeypatch.setattr(desk, "PASSWORD", "")
    c = TestClient(desk.app, raise_server_exceptions=False)
    refresh = c.post("/api/rulebook/refresh", json={"institution": review.A})
    assert refresh.status_code == 502 and "in time" in refresh.json()["detail"]
    assert c.post("/api/rulebook/refresh", json={}).status_code == 400            # a missing college is the caller's mistake
    assert "could not be reached" in c.post("/api/rejections/ask", json={"claim": "Yoga Day on campus with students"}).json()["detail"]
    for path in ("/api/rulebook", "/api/rulebook/topic?id=x", "/api/memory", "/api/memory_map"):
        r = c.get(path + ("&" if "?" in path else "?") + "institution=" + review.A.replace("&", "%26"))
        assert r.status_code < 500 or r.json()["detail"], path
