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
                "differences": ""}
    monkeypatch.setattr(memory, "judge_applicability", fit)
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
