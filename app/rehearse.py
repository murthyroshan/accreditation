"""The backup for a room with no internet: the app on this laptop, with recorded Hindsight answers.

  python run.py --rehearse          open it, offline
  python app/rehearse.py --record   record again from live Hindsight (about $1 of Hindsight credit)
  python app/rehearse.py --record --letter   record only the "One letter" page again, and keep the rest (about $0.25)
  python app/rehearse.py --record --look     record Second Look on the example rulings in "Teach it" (Gemini only, no Hindsight credit)
  python app/rehearse.py --record --safer    record what Hindsight does with the safer ruling Second Look suggests (about $0.20)
  python app/rehearse.py --record --map      record the Rejection Map's example questions not yet on the tape (about $0.05 each)

Every answer it gives was given by Hindsight when the recording was made, to exactly the same question about exactly
the same rulings. Anything else is refused, never guessed, and the page says throughout that it is a recording. It uses
a temporary database, so nothing done here is kept.
"""
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
TAPE = HERE / "rehearsal.json"
UNFINISHED = HERE / "rehearsal.unfinished.json"   # answers already paid for, if a recording was cut short
ANSWERED = ("recall_rulings", "judge_exception", "judge_applicability", "same_situation", "read_circular", "ask",
            "invalidate_ruling", "letter_covers")
NEEDS_BANK = ("recall_rulings", "ask")   # their answer rests on what the bank holds, not only on what they are given
FACTS = ("id", "decision", "reason", "source_text", "source_explanation", "defect_class")
MISSING = "This was not recorded. The rehearsal knows the sample rulings and the examples only."
NO_CLAIM = "This question was not recorded. With no internet, only the example questions under the box can be answered."
PORT = 8765


def _inside(text: str) -> str:
    """Text as it appears inside a JSON string."""
    return json.dumps(text, ensure_ascii=False)[1:-1]


class Tape:
    """Stands between the app and Hindsight. Ruling numbers differ from one run to the next, so on the tape a ruling
    goes by what it says."""
    def __init__(self, tape: dict | None = None, recording: bool = False):
        self.recording = recording or tape is None
        self.tape = tape or {"recorded": time.strftime("%d %b %Y"), "answers": {}, "rulings": []}
        self.held: dict[str, dict[str, str]] = {}   # bank -> ruling number -> what it says
        self.known: dict[str, str] = {}             # every ruling seen in this run
        self.live: dict = {}
        self.failed = 0

    def _name(self, x) -> str:
        return re.sub(r"R-\d{3}", lambda m: _inside(self.known.get(m.group(0), m.group(0))),
                      json.dumps(x, ensure_ascii=False))

    def _key(self, fn: str, bank: str, args: tuple) -> str:
        def slim(x):
            if isinstance(x, dict) and "decision" in x:
                return {k: x.get(k) or "" for k in FACTS}
            return [slim(y) for y in x] if isinstance(x, (list, tuple)) else x
        held = sorted(self.held.get(bank, {}).values()) if fn in NEEDS_BANK else []
        return self._name([fn, held, slim(args)])

    def retain(self, bank: str, r: dict) -> None:
        said = f"<<{r['decision']}: {r['reason']}>>"
        if self.recording:
            self.live["retain_ruling"](bank, r)
            if said not in self.tape["rulings"]:
                self.tape["rulings"].append(said)
        elif said not in self.tape["rulings"]:
            raise RuntimeError(MISSING)
        self.known[r["id"]] = said
        self.held.setdefault(bank, {})[r["id"]] = said

    def answer(self, fn: str, bank: str, *args):
        # when a ruling is forgotten, which ruling it was matters, not the wording of why
        if fn == "recall_rulings" and not self.recording and not self.held.get(bank):
            return []   # nothing has been taught yet, so there is nothing to recall
        key = self._key(fn, bank, args[:1] if fn == "invalidate_ruling" else args)
        if self.recording and (fn == "invalidate_ruling" or key not in self.tape["answers"]):   # ask, and pay, once
            try:
                out = self.live[fn](bank, *args)
            except Exception:
                self.failed += 1   # the app may show this and carry on; the recording must not count it as done
                raise
            self.tape["answers"][key] = json.loads(self._name(out))
        elif key in self.tape["answers"]:
            number = {said: rid for rid, said in self.known.items()}
            number.update({said: rid for rid, said in self.held.get(bank, {}).items()})   # this bank's own come first
            text = json.dumps(self.tape["answers"][key], ensure_ascii=False)
            for said, rid in number.items():
                text = text.replace(_inside(said), rid)
            out = json.loads(text)
        else:
            raise RuntimeError(MISSING)
        if fn == "invalidate_ruling":
            self.held.get(bank, {}).pop(args[0], None)
        return out

    def plug_in(self, memory, put=setattr) -> None:
        self.live = {n: getattr(memory, n) for n in (*ANSWERED, "retain_ruling")}
        put(memory, "retain_ruling", self.retain)
        for n in ANSWERED:
            put(memory, n, lambda bank, *a, _n=n: self.answer(_n, bank, *a))
        put(memory, "belief_behind", lambda *a: None)
        if self.recording:
            return

        def offline():
            raise memory.MemoryUnavailable(MISSING)
        put(memory, "client", offline)
        put(memory, "configured", lambda: True)
        for n in ("ensure_bank", "note", "retain_application"):
            put(memory, n, lambda *a, **k: None)


def walk_letter() -> None:
    """The "One letter" page: the three files before the letter, after it, and once it is forgotten."""
    import judge_lab as lab
    lab.reset()

    def check(when: str) -> None:
        for f in lab.LETTER_FILES:
            r = lab.letter_check(f)
            if not r["checker_passed"]:
                raise RuntimeError(f"The file checker did not pass {f}: {r['checker_reason']}")
            print(f"  {when}, {f}: {'passes' if r['passed'] else 'sent to a person'}", flush=True)
    check("before the letter")
    made = lab.letter_teach(lab.SAMPLE_LETTER)
    if not made["retained_in_memory"]:
        raise RuntimeError("Hindsight did not store the letter: " + made["memory_error"])
    check("with the letter")
    out = lab.undo_ruling(made["ruling"])
    if out["memory_error"]:
        raise RuntimeError("Hindsight did not forget the letter: " + out["memory_error"])
    check("forgotten")


def walk_safer() -> None:
    """The hurried ruling in "Teach it", corrected by Second Look, then taught and used on the documents that came later."""
    import judge_lab as lab
    import second_look
    first = lab.SEED_DOCS[0]
    second_look.recorded = json.loads(TAPE.read_text(encoding="utf-8")).get("look", {})   # the wording the page will offer
    source, hurried = {"title": first["title"], "text": first["text"]}, lab.LOOK_EXAMPLES[first["defect_class"]]["hurried"]
    found = second_look.check(source, first["defect_class"], "accept", hurried)
    safer = second_look.fix(source, first["defect_class"], "accept", hurried, found["ask"])["reason"]
    lab.reset()
    docs = {d["file"]: d["id"] for d in lab.lab_state()["docs"]}
    made = lab.teach(docs[first["file"]], "accept", safer)
    if not made["retained_in_memory"]:
        raise RuntimeError("Hindsight did not store the ruling: " + made["memory_error"])
    print(f"  taught: {safer}", flush=True)
    for d in lab.SEED_DOCS:
        if d["role"] in ("matching", "lookalike"):
            print(f"  {d['file']}: {lab.evaluate(docs[d['file']])['decision'] or 'sent to a person'}", flush=True)
    out = lab.undo_ruling(made["ruling"])
    if out["memory_error"]:
        raise RuntimeError("Hindsight did not forget the ruling: " + out["memory_error"])


def walk() -> None:
    """Everything the rehearsal can show, done once."""
    import colleges
    import judge_lab as lab

    def item(file: str) -> int:
        return next(d["id"] for d in lab.lab_state()["docs"] if d["file"] == file)

    later = [d["file"] for d in lab.SEED_DOCS if d["role"] in ("matching", "lookalike")]
    signed, camp, other = lab.SAMPLES
    for first in ([signed], [signed, camp], [camp, other], [signed, camp, other]):   # however a visitor loads them
        lab.reset()
        made = lab.load_samples(first)["made"]
        if signed in first:
            for f in later:
                print(f"  {f}: {lab.evaluate(item(f))['decision'] or 'sent to a person'}")
        for p in lab.RACE_PRESETS:
            if any(r["defect_class"] == p["defect_class"] for r in lab._active()):
                print(f"  race, {p['label']}: {[x['verdict'] for x in lab.race(p)['results']]}")
        for s in lab.SAMPLE_CIRCULARS:
            c = lab.analyze_circular(s["text"])
            print(f"  {s['ref']}: {[r['id'] for r in c['falls']]} fall" if c["applies"] else "  changes nothing")
        lab.check_fairness()
        for rid in made:
            lab.undo_ruling(rid)
        for s in lab.SAMPLE_CIRCULARS:   # and what follows when each circular is applied
            lab.reset()
            lab.load_samples(first)
            c = lab.analyze_circular(s["text"])
            if c["applies"]:
                lab.apply_circular(c["circular_id"])
                if len(first) == len(lab.SAMPLES) and s is lab.SAMPLE_CIRCULARS[0]:
                    for f in later:
                        print(f"  after {s['ref']}, {f}: {lab.evaluate(item(f))['decision'] or 'sent to a person'}")
    walk_letter()
    walk_safer()
    pair = colleges.start()["token"]
    for change in (None, ("a", "reject"), ("b", "accept"), ("a", "accept"), ("b", "reject")):
        if change:
            colleges.teach(pair, *change, colleges.POLICY[change[1]])
        got = colleges.ask(pair, colleges.QUESTION)["answers"]
        print(f"  two colleges: {[x['ruling']['decision'] if x['answered'] else x['why'] for x in got]}")


def record_claims(tape: dict, claims: list[str], ask, ready=lambda claim: True) -> list[str]:
    """Ask each example question once and keep the first answer, whatever it is. Returns the ones with no full answer.
    `ready` gets the free answers first, so that Hindsight is not paid for a question Gemini will not answer."""
    import rejections
    if tape.get("claims", {}).get("map") != rejections._bank():   # answers about another version of the map are no use
        tape["claims"] = {"map": rejections._bank(), "answers": {}}
    missed = []
    for claim in claims:
        if claim in tape["claims"]["answers"]:
            continue
        if not ready(claim):
            missed.append(claim)
            continue
        out = ask(claim)
        if out["readers"]["gemini"] is None or not out["facts_checked"]:   # a reader or the facts check is missing, so this is not what the page promises
            missed.append(claim)
            continue
        tape["claims"]["answers"][claim] = {**out, "refusal": (out["refusal"] or {}).get("id")}
        print(f"  {claim[:60]}: {out['verdict']}", flush=True)
    return missed


def recorded_claim(tape: dict):
    """Answers the recorded questions, and no others. The refusal itself is read from the map, not from the tape."""
    import rejections

    def would_refuse(claim: str) -> dict:
        held = tape.get("claims", {})
        out = held.get("answers", {}).get(" ".join(claim.split())) if held.get("map") == rejections._bank() else None
        if out is None:
            raise RuntimeError(NO_CLAIM)
        return {**out, "refusal": rejections.known().get(out["refusal"])}
    return would_refuse


def record_map() -> None:
    import engine
    import rejections
    import store

    def ready(claim: str) -> bool:   # both answers are saved, and the app then reads them from there
        return rejections.second_reader(claim, tries=4) is not None and rejections.missing_facts(claim, tries=4) is not None
    tape = json.loads(TAPE.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store.DB_PATH = Path(folder) / "record.db"
        engine.load_env()
        store.init()
        store.meta_set("map:" + rejections._bank(), "stored")   # if this account lacks it, the first question stores it
        try:
            missed, error = record_claims(tape, rejections.EXAMPLES, rejections.would_refuse, ready), ""
        except Exception as e:  # noqa: BLE001
            missed, error = [], str(e)[:200] or type(e).__name__
        today = time.strftime("%d %b %Y")
        if today not in tape["recorded"] and tape["claims"]["answers"]:
            tape["recorded"] += " and " + today
        TAPE.write_text(json.dumps(tape, ensure_ascii=False, indent=1), encoding="utf-8")   # what was paid for is kept
        print(f"{len(tape['claims']['answers'])} of {len(rejections.EXAMPLES)} questions are recorded."
              + (f" Stopped: {error}" if error else "") + (f" Gemini did not answer {len(missed)}." if missed else "")
              + (" Run this again." if error or missed else ""), flush=True)
    os._exit(1 if error or missed else 0)


def record_look() -> None:
    """Second Look on each example ruling, and the safer wording where it asks. Only Gemini is used."""
    import engine
    import judge_lab as lab
    import second_look
    tape, asked = json.loads(TAPE.read_text(encoding="utf-8")), {}
    engine.load_env()
    live = engine._ask

    def keep(*a, **k):
        out = live(*a, **k)
        asked[a[6].name] = {x: y for x, y in out.items() if x not in ("cached", "latency_s", "tokens_in", "tokens_out")}
        return out
    engine._ask = keep
    for d in lab.SEED_DOCS:
        if d["role"] not in ("teaching", "fairness"):
            continue
        for kind, words in lab.LOOK_EXAMPLES[d["defect_class"]].items():
            source = {"title": d["title"], "text": d["text"]}
            r = second_look.check(source, d["defect_class"], "accept", words)
            if not r["checked"]:
                sys.exit("Stopped: " + r["why_not"] + " Nothing was changed. Run this again.")
            out = second_look.fix(source, d["defect_class"], "accept", words, r["ask"]) if r["ask"] else {}
            print(f"  {d['title']}, {kind}: asks about {r['ask'] or 'none'}. {out.get('reason') or out.get('why_not') or ''}", flush=True)
    tape["look"] = asked
    TAPE.write_text(json.dumps(tape, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Recorded {len(asked)} answers.", flush=True)
    os._exit(0)


def record(only=None) -> None:
    """`only` records one part again and keeps the rest of the tape."""
    import engine
    import memory
    import store
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store.DB_PATH = Path(folder) / "record.db"
        engine.load_env()
        store.init()
        store.meta_set("epoch", "tape" + time.strftime("%m%d%H%M%S"))
        start = UNFINISHED if UNFINISHED.exists() else TAPE if only else None
        tape = Tape(json.loads(start.read_text(encoding="utf-8")) if start else None, recording=True)
        today = time.strftime("%d %b %Y")
        if today not in tape.tape["recorded"]:
            tape.tape["recorded"] += " and " + today
        tape.plug_in(memory)
        try:
            (only or walk)()
        except Exception as e:  # noqa: BLE001
            UNFINISHED.write_text(json.dumps(tape.tape, ensure_ascii=False), encoding="utf-8")
            print(f"Stopped: {str(e)[:200]}\n{len(tape.tape['answers'])} answers are kept. Run this again to go on "
                  "from here.", flush=True)
            os._exit(1)
        if tape.failed:
            UNFINISHED.write_text(json.dumps(tape.tape, ensure_ascii=False), encoding="utf-8")
            print(f"{tape.failed} answers failed. The rest are kept. Run this again.", flush=True)
            os._exit(1)
        if TAPE.exists():   # the Rejection Map's questions and Second Look are recorded on their own, so they are carried over
            for part in ("claims", "look"):
                tape.tape.setdefault(part, json.loads(TAPE.read_text(encoding="utf-8")).get(part, {}))
        UNFINISHED.unlink(missing_ok=True)
        TAPE.write_text(json.dumps(tape.tape, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Recorded {len(tape.tape['answers'])} answers.", flush=True)
    os._exit(0)   # the memory client leaves its own thread running


def offline_app():
    """The app as it is, reading from the tape."""
    from fastapi.responses import JSONResponse

    import main as desk
    import memory
    import rejections
    import second_look
    tape = json.loads(TAPE.read_text(encoding="utf-8"))
    Tape(tape).plug_in(memory)
    second_look.recorded = tape.get("look", {})
    desk.app.state.rehearsal = tape["recorded"]
    rejections.would_refuse = recorded_claim(tape)

    @desk.app.middleware("http")
    async def lab_only(request, call_next):
        if request.method != "GET" and not request.url.path.startswith(("/api/lab/", "/api/colleges/", "/api/rejections/ask")):
            return JSONResponse({"detail": "This is the offline rehearsal. Only the Judge Lab and the Rejection Map's "
                                           "example questions can be used."}, 403)
        return await call_next(request)
    return desk.app


def play() -> None:
    if not TAPE.exists():
        sys.exit("Nothing has been recorded yet. Run: python app/rehearse.py --record")
    os.environ.update(HINDSIGHT_API_KEY="", GEMINI_API_KEY="", APP_PASSWORD="", DEMO_SEED="1")
    import uvicorn

    import store
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store.DB_PATH = Path(folder) / "rehearsal.db"
        uvicorn.run(offline_app(), host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    if "--record" not in sys.argv:
        play()
    elif "--map" in sys.argv:
        record_map()
    elif "--look" in sys.argv:
        record_look()
    else:
        record(walk_letter if "--letter" in sys.argv else walk_safer if "--safer" in sys.argv else None)
