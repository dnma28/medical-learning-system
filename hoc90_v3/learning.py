"""GPT-assisted teaching loop; humans/GPT provide observed answers and rubric decisions."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json

from .store import Store, canonical, id_check, new_id, nonempty, normalize, utc

RUBRICS = {
    1: ("recognition",),
    2: ("own_words", "accurate_description"),
    3: ("mechanism", "causal_chain", "conditions"),
    4: ("novel_variant", "reasoning", "correct_transfer"),
    5: ("delayed_recall", "novel_problem", "independent_solution"),
    6: ("cross_discipline", "mechanism", "limitations"),
    7: ("teach_back", "critique", "new_transfer"),
}
INTERVAL_DAYS = {0: 1, 1: 1, 2: 2, 3: 3, 4: 7, 5: 14, 6: 21, 7: 30}
HANDOFF_SCHEMA = "H90/3"

def as_time(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Expected timezone-aware timestamp.")
    return dt.astimezone(timezone.utc)

def clinical_gate(record, evidence_ids):
    """Check presence and freshness of a manual attestation, not clinical truth."""
    if not isinstance(record, dict):
        raise ValueError("CURRENT_CLINICAL_CHECK: current-validity attestation required.")
    if record.get("evidence_id") not in evidence_ids:
        raise ValueError("CURRENT_CLINICAL_CHECK: link the reviewed current authority.")
    for key in ("authority","claim_scope","reviewer"):
        nonempty(record.get(key), key)
    checked, expires = as_time(record["checked_at"]), as_time(record["expires_at"])
    now = datetime.now(timezone.utc)
    if not checked <= now < expires or expires - checked > timedelta(days=365):
        raise ValueError("CURRENT_CLINICAL_CHECK: missing, future or expired bounded validity.")
    return record

class Learning:
    def __init__(self, store: Store):
        self.s = store

    def session(self, sid):
        row = self.s.one("SELECT * FROM sessions WHERE id=?",(sid,))
        if not row:
            raise ValueError("No such v3 session; CONTINUE never creates one.")
        for key in ("scope","stack"):
            row[key] = json.loads(row[key])
        return row

    def question(self, qid):
        row = self.s.one("SELECT * FROM questions WHERE id=?",(qid,))
        if not row:
            raise ValueError("Unknown question.")
        row["evidence_ids"] = json.loads(row["evidence_ids"])
        row["current_validity"] = json.loads(row["current_validity"]) if row["current_validity"] else None
        return row

    def active(self, sid):
        ses = self.session(sid)
        if ses["status"] != "ACTIVE":
            raise ValueError("Session is not ACTIVE; resume explicitly.")
        return ses

    def event(self, ses, kind, payload):
        self.s.write("INSERT INTO events(id,learner,session_id,kind,payload,at) VALUES(?,?,?,?,?,?)",
            (new_id(),ses["learner"],ses["id"],kind,canonical(payload),utc()))
        self.s.write("UPDATE sessions SET revision=revision+1 WHERE id=?",(ses["id"],))

    def start(self, learner, goal, concept_id, scope):
        learner = id_check(learner,"learner")
        goal = nonempty(goal,"goal",2000)
        if not self.s.one("SELECT id FROM concepts WHERE id=?",(concept_id,)):
            raise ValueError("Create or select a focus concept.")
        if not isinstance(scope,list) or not scope or len(scope)>2000 or len(set(scope))!=len(scope):
            raise ValueError("Select distinct indexed source IDs for this session.")
        with self.s.transaction():
            if any(not self.s.one("SELECT id FROM sources WHERE id=?",(sid,)) for sid in scope):
                raise ValueError("Unknown source in scope.")
            if self.s.one("SELECT id FROM sessions WHERE learner=? AND status IN ('ACTIVE','PAUSED')",(learner,)):
                raise ValueError("Existing active/paused session; continue or finish it first.")
            sid = new_id()
            self.s.write("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?,0)",
                       (sid,learner,goal,concept_id,canonical(scope),"",canonical([]),"ACTIVE"))
            self.event(self.session(sid),"session_start",{"goal":goal,"focus":concept_id})
        return self.session(sid)

    def pause(self, sid):
        with self.s.transaction():
            ses=self.active(sid)
            self.s.write("UPDATE sessions SET status='PAUSED' WHERE id=?",(sid,))
            self.event(ses,"pause",{})
        return self.session(sid)

    def resume(self, sid):
        with self.s.transaction():
            ses=self.session(sid)
            if ses["status"]=="ACTIVE":
                return ses
            if ses["status"]!="PAUSED":
                raise ValueError("Only paused sessions can resume.")
            self.s.write("UPDATE sessions SET status='ACTIVE' WHERE id=?",(sid,))
            self.event(ses,"resume",{})
        return self.session(sid)

    def finish(self, sid):
        with self.s.transaction():
            ses=self.active(sid)
            if ses["checking"] or ses["stack"]:
                raise ValueError("Resolve/defer all pending questions and return from prerequisite branches.")
            self.s.write("UPDATE sessions SET status='FINISHED' WHERE id=?",(sid,))
            self.event(ses,"finish",{})
        return self.session(sid)

    def level(self, learner, concept):
        item = self.s.one("SELECT * FROM mastery WHERE learner=? AND concept_id=?",(learner,concept))
        return item["level"] if item else 0

    def _gate_question(self, ses, question):
        evidence = self.s.require_evidence(question["evidence_ids"],ses["scope"])
        if question["current_validity"] is not None:
            clinical_gate(question["current_validity"], question["evidence_ids"])
        return evidence

    def pending_state(self, ses, qid):
        """Resolve the same private checkpoint for progress and the bounded tutor packet."""
        q=self.question(qid)
        if q["session_id"]!=ses["id"] or q["status"] not in ("OPEN","ANSWERED"):
            raise ValueError("Inconsistent checkpoint. Inspect local records.")
        attempt=self.s.one("SELECT id,answer,answered_at,hint_level FROM attempts WHERE question_id=?",(qid,))
        if bool(attempt)!=(q["status"]=="ANSWERED"):
            raise ValueError("Pending attempt mismatch.")
        try:
            refs=self._gate_question(ses,q)
        except (ValueError,KeyError):
            return q,attempt,[],"DEFER_OR_REVERIFY_PENDING"
        action="RECHECK_THEN_ASSESS_RECORDED_ANSWER" if attempt else "RECHECK_THEN_CONTINUE_EXACT_QUESTION"
        return q,attempt,refs,action

    def open_question(self, sid, text, level, evidence_ids, *, classification, novel=False, validity=None):
        if type(level) is not int or level not in RUBRICS:
            raise ValueError("Question target must be M1-M7.")
        if classification not in ("foundational","current_clinical"):
            raise ValueError("Explicit foundational/current_clinical classification required.")
        if classification == "current_clinical":
            validity = clinical_gate(validity,evidence_ids)
        elif validity is not None:
            raise ValueError("Clinical validity supplied for foundational question.")
        if type(novel) is not bool:
            raise ValueError("Novel must be boolean.")
        text = nonempty(text,"question",4000)
        with self.s.transaction():
            ses = self.active(sid)
            if ses["checking"]:
                raise ValueError("An exact question is pending; answer, assess, defer, or suspend it.")
            self.s.require_evidence(evidence_ids,ses["scope"])
            if novel:
                prior = self.s.all("""SELECT q.text FROM questions q JOIN sessions s
                    ON s.id=q.session_id WHERE s.learner=? AND q.concept_id=?""",(ses["learner"],ses["focus"]))
                if any(normalize(item["text"]) == normalize(text) for item in prior):
                    raise ValueError("Identical prior question cannot be called novel.")
            qid=new_id()
            self.s.write("""INSERT INTO questions(id,session_id,concept_id,text,level,evidence_ids,current_validity,
                novel,status,hint_level,created_at) VALUES(?,?,?,?,?,?,?,?,'OPEN',0,?)""",
                (qid,sid,ses["focus"],text,level,canonical(evidence_ids),canonical(validity) if validity else None,int(novel),utc()))
            self.s.write("UPDATE sessions SET checking=? WHERE id=?",(qid,sid))
            self.event(ses,"question_open",{"question_id":qid,"target":level})
        return self.question(qid)

    def hint(self, sid, qid, text):
        text=nonempty(text,"actual hint",4000)
        with self.s.transaction():
            ses=self.active(sid)
            q=self.question(qid)
            if ses["checking"]!=qid or q["status"]!="OPEN":
                raise ValueError("No matching open question.")
            self._gate_question(ses,q)
            if q["hint_level"]>=3:
                raise ValueError("Three-step hint limit reached. Wait for an answer or defer before a new probe.")
            self.s.write("UPDATE questions SET hint_level=hint_level+1 WHERE id=?",(qid,))
            self.event(ses,"hint",{"question_id":qid,"hint":text})
        return self.question(qid)

    def answer(self, sid, qid, answer):
        answer=nonempty(answer,"actual learner response",12000)
        with self.s.transaction():
            ses=self.active(sid)
            q=self.question(qid)
            if ses["checking"]!=qid or q["status"]!="OPEN":
                raise ValueError("No matching open question; do not fabricate or overwrite responses.")
            self._gate_question(ses,q)
            aid=new_id()
            self.s.write("INSERT INTO attempts VALUES(?,?,?,?,?)",(aid,qid,answer,q["hint_level"],utc()))
            self.s.write("UPDATE questions SET status='ANSWERED' WHERE id=?",(qid,))
            self.event(ses,"learner_answer",{"question_id":qid,"attempt_id":aid})
        return self.s.one("SELECT * FROM attempts WHERE id=?",(aid,))

    def assess(self, sid, attempt_id, *, passed, criteria_met, feedback, observed_error=None, resolves=None):
        if type(passed) is not bool or not isinstance(criteria_met,list) or len(set(criteria_met))!=len(criteria_met):
            raise ValueError("Provide explicit pass/fail and distinct observed rubric criteria.")
        feedback=nonempty(feedback,"assessment feedback",6000)
        with self.s.transaction():
            ses=self.active(sid)
            a=self.s.one("SELECT * FROM attempts WHERE id=?",(attempt_id,))
            if not a:
                raise ValueError("Assessment requires an actual immutable learner answer.")
            if self.s.one("SELECT attempt_id FROM assessments WHERE attempt_id=?",(attempt_id,)):
                raise ValueError("Attempt already assessed; do not overwrite or duplicate.")
            q=self.question(a["question_id"])
            if ses["checking"]!=q["id"] or q["status"]!="ANSWERED":
                raise ValueError("Attempt is not the current unanswered assessment.")
            self._gate_question(ses,q)
            target=q["level"]
            rubric=set(RUBRICS[target])
            if not set(criteria_met)<=rubric or (passed and set(criteria_met)!=rubric):
                raise ValueError("Pass requires every target rubric criterion; no unrecognized criteria.")
            if passed and observed_error:
                raise ValueError("A passing assessment cannot create a contradictory observed error.")
            if observed_error is not None:
                observed_error=nonempty(observed_error,"observed error in learner response",3000)
            current=self.level(ses["learner"],q["concept_id"])
            awarded=current
            independent=a["hint_level"]==0 and passed
            if independent and target==current+1:
                eligible = target<4 or bool(q["novel"])
                if target==5 and eligible:
                    prior=self.s.one("""SELECT a.answered_at FROM assessments z
                        JOIN attempts a ON a.id=z.attempt_id JOIN questions q ON q.id=a.question_id
                        JOIN sessions s ON s.id=q.session_id
                        WHERE s.learner=? AND q.concept_id=? AND z.passed=1 AND a.hint_level=0
                        AND q.level=4 AND z.mastery_awarded>=4
                        ORDER BY a.answered_at LIMIT 1""",(ses["learner"],q["concept_id"]))
                    eligible = bool(prior and as_time(a["answered_at"])-as_time(prior["answered_at"])>=timedelta(hours=24))
                if eligible:
                    awarded=target
            if resolves:
                err=self.s.one("SELECT * FROM errors WHERE id=?",(resolves,))
                if not independent or not q["novel"] or not err or err["resolved_attempt_id"] or (
                    err["learner"],err["concept_id"])!=(ses["learner"],q["concept_id"]) or err["attempt_id"]==attempt_id:
                    raise ValueError("Error closure requires separate independent novel successful probe for same concept.")
                self.s.write("UPDATE errors SET resolved_attempt_id=? WHERE id=?",(attempt_id,resolves))
            if observed_error:
                error_id=new_id()
                self.s.write("INSERT INTO errors VALUES(?,?,?,?,?,NULL)",(error_id,ses["learner"],q["concept_id"],attempt_id,observed_error))
            else:
                error_id=None
            # Review timing is deliberately transparent baseline, not claimed FSRS.
            interval=INTERVAL_DAYS[awarded] if independent and target>=current else 1
            due=(datetime.now(timezone.utc)+timedelta(days=interval)).isoformat(timespec="seconds")
            self.s.write("""INSERT INTO mastery VALUES(?,?,?,?,?) ON CONFLICT(learner,concept_id)
                DO UPDATE SET level=excluded.level,due_at=excluded.due_at,updated_at=excluded.updated_at""",
                (ses["learner"],q["concept_id"],awarded,due,utc()))
            self.s.write("INSERT INTO assessments VALUES(?,?,?,?,?,?)",
                (attempt_id,int(passed),canonical(criteria_met),feedback,utc(),awarded))
            self.s.write("UPDATE questions SET status='ASSESSED' WHERE id=?",(q["id"],))
            self.s.write("UPDATE sessions SET checking='' WHERE id=?",(sid,))
            self.event(ses,"assessment",{"attempt_id":attempt_id,"target":target,"passed":passed,
                "previous_level":current,"level":awarded,"observed_error":error_id,"resolved_error":resolves,"due_at":due})
        return {"attempt_id":attempt_id,"previous_level":current,"level":awarded,"due_at":due,
                "observed_error":error_id,"resolved_error":resolves,"independent":independent,
                "assessment":"TUTOR_RUBRIC_ATTESTATION"}

    def defer(self, sid, reason):
        reason=nonempty(reason,"defer reason",3000)
        with self.s.transaction():
            ses=self.active(sid)
            if not ses["checking"]:
                raise ValueError("No question to defer.")
            q=self.question(ses["checking"])
            self.s.write("UPDATE questions SET status='DEFERRED' WHERE id=?",(q["id"],))
            self.s.write("UPDATE sessions SET checking='' WHERE id=?",(sid,))
            self.event(ses,"question_deferred",{"question_id":q["id"],"reason":reason})
        return self.session(sid)

    def branch(self, sid, prerequisite, reason):
        """Explicit bounded branch; exact pending question preserved for return."""
        reason=nonempty(reason,"why repair is needed",2000)
        with self.s.transaction():
            ses=self.active(sid)
            stack=ses["stack"]
            if len(stack)>=4 or prerequisite in [ses["focus"]]+[n["focus"] for n in stack]:
                raise ValueError("Bounded branch or cycle violation.")
            if not self.s.one("SELECT id FROM edges WHERE kind='prerequisite' AND source=? AND target=?",(prerequisite,ses["focus"])):
                raise ValueError("No proposed prerequisite link; add a reasoned pedagogical edge first.")
            if ses["checking"] and self.question(ses["checking"])["status"]!="OPEN":
                raise ValueError("Assess or defer actual answered question before branching.")
            stack.append({"focus":ses["focus"],"checking":ses["checking"],"reason":reason})
            self.s.write("UPDATE sessions SET focus=?,checking='',stack=? WHERE id=?",(prerequisite,canonical(stack),sid))
            self.event(ses,"prerequisite_open",{"focus":prerequisite,"return":stack[-1]})
        return self.session(sid)

    def revisit_due(self, sid, concept, reason):
        """Select one due review explicitly; fail closed on missing/stale locators."""
        reason=nonempty(reason,"why this due review is selected",2000)
        with self.s.transaction():
            ses=self.active(sid)
            stack=ses["stack"]
            if len(stack)>=4 or concept in [ses["focus"]]+[n["focus"] for n in stack]:
                raise ValueError("Already on that focus or bounded return-stack limit reached.")
            row=self.s.one("""SELECT m.due_at,c.name_vi,c.name_en FROM mastery m
                JOIN concepts c ON c.id=m.concept_id WHERE learner=? AND concept_id=?""",
                (ses["learner"],concept))
            if not row or not row["due_at"] or as_time(row["due_at"])>datetime.now(timezone.utc):
                raise ValueError("No due review for that concept.")
            candidates=self.s.search(f"{row['name_vi']} {row['name_en']}",ses["scope"],limit=8)
            if not any(x["active"] and x["review"]=="LOCATOR_VERIFIED" for x in candidates):
                raise ValueError("SOURCE_GAP: this due concept has no reviewed in-scope locator.")
            if ses["checking"] and self.question(ses["checking"])["status"]!="OPEN":
                raise ValueError("Assess or defer actual answer before review.")
            stack.append({"focus":ses["focus"],"checking":ses["checking"],"reason":reason,
                          "kind":"due_review"})
            self.s.write("UPDATE sessions SET focus=?,checking='',stack=? WHERE id=?",
                        (concept,canonical(stack),sid))
            self.event(ses,"due_review_open",{"focus":concept,"return":stack[-1]})
        return self.session(sid)

    def return_branch(self, sid):
        with self.s.transaction():
            ses=self.active(sid)
            stack=ses["stack"]
            if not stack or ses["checking"]:
                raise ValueError("Finish/defer child question before returning; branch required.")
            parent=stack.pop()
            self.s.write("UPDATE sessions SET focus=?,checking=?,stack=? WHERE id=?",
                        (parent["focus"],parent["checking"],canonical(stack),sid))
            self.event(ses,"prerequisite_return",{"focus":parent["focus"],"checking":parent["checking"]})
        return self.session(sid)

    def packet(self, sid, query=None, limit=8):
        """Bounded retrieval packet; no automatic source/clinical or mastery validation."""
        ses=self.session(sid)
        concept=self.s.one("SELECT * FROM concepts WHERE id=?",(ses["focus"],))
        focus_results=self.s.search(query or f"{concept['name_vi']} {concept['name_en']}",ses["scope"],limit=limit)
        pending=attempt=pending_gate=None
        if ses["status"]=="FINISHED":
            action="SESSION_FINISHED"
        elif ses["checking"]:
            pending,attempt,refs,action=self.pending_state(ses,ses["checking"])
            pending_gate="ELIGIBLE_LOCATORS" if refs else "SOURCE_GAP_OR_CURRENT_CLINICAL_CHECK"
        elif ses["stack"]:
            action="CHECK_BRANCH_OR_RETURN"
        elif any(x["review"]=="LOCATOR_VERIFIED" for x in focus_results):
            action="DIAGNOSE_WITH_VERIFIED_EVIDENCE"
        else:
            action="FIND_OR_VERIFY_SOURCE"
        due=self.s.all("""SELECT m.concept_id,m.level,m.due_at,c.name_vi,c.name_en
            FROM mastery m JOIN concepts c ON c.id=m.concept_id
            WHERE learner=? AND due_at<=? ORDER BY due_at LIMIT 10""",(ses["learner"],utc()))
        for item in due:
            found=self.s.search(f"{item['name_vi']} {item['name_en']}",ses["scope"],limit=3)
            item["locator_candidates"]=[x["id"] for x in found if x["review"]=="LOCATOR_VERIFIED"]
            item["status"]="RECHECK_BEFORE_QUESTION" if item["locator_candidates"] else "SOURCE_GAP"
        prereqs=self.s.all("""SELECT e.source AS concept_id,c.name_vi,c.name_en,e.rationale
            FROM edges e JOIN concepts c ON c.id=e.source
            WHERE kind='prerequisite' AND e.target=? ORDER BY c.name_vi LIMIT 12""",(ses["focus"],))
        for item in prereqs:
            item["level"]=self.level(ses["learner"],item["concept_id"])
        errors=self.s.all("""SELECT id,concept_id,note FROM errors WHERE learner=?
            AND resolved_attempt_id IS NULL ORDER BY rowid DESC LIMIT 10""",(ses["learner"],))
        relations=self.s.all("""SELECT id,source,target,relation,rationale,evidence_ids,status FROM edges
            WHERE kind='medical' AND (source=? OR target=?) LIMIT 12""",(ses["focus"],ses["focus"]))
        for row in relations:
            row["evidence_ids"]=json.loads(row["evidence_ids"])
            try:
                self.s.require_evidence(row["evidence_ids"],ses["scope"])
            except ValueError:
                row["status"]="SOURCE_GAP_NOT_USABLE"
        return {"schema":"H90/3-packet","session":ses,"concept":concept,
                "mastery":self.level(ses["learner"],ses["focus"]),
                "pending_question":pending,"pending_gate":pending_gate,
                "pending_attempt_id":attempt["id"] if attempt else None,
                "resume_required":ses["status"]=="PAUSED","next_action":action,
                "due_review_candidates":due,"prerequisite_proposals":prereqs,"observed_open_errors":errors,
                "medical_relation_candidates":relations,"evidence_candidates":focus_results,
                "limits":"Locator review is a manual attestation, not validation of medical truth. No automatic diagnosis/treatment."}

    def handoff(self,sid):
        ses=self.session(sid)
        q=self.question(ses["checking"]) if ses["checking"] else None
        suspended=[self.question(n["checking"]) for n in ses["stack"] if n["checking"]]
        attempt=(self.s.one("SELECT * FROM attempts WHERE question_id=?",(q["id"],)) if q else None)
        qs=[x for x in [q,*suspended] if x]
        references=[]
        for eid in dict.fromkeys(eid for x in qs for eid in x["evidence_ids"]):
            item=self.s.evidence(eid)
            references.append({k:v for k,v in item.items() if k not in ("text","text_hash")})
        payload={"session":ses,"pending_question":q,"pending_attempt":attempt,"suspended_questions":suspended,
                 "source_refs":references,"mastery":self.s.all("SELECT * FROM mastery WHERE learner=? ORDER BY concept_id",(ses["learner"],)),
                 "open_errors":self.s.all("SELECT * FROM errors WHERE learner=? AND resolved_attempt_id IS NULL",(ses["learner"],)),
                 "event_cursor":self.s.one("SELECT MAX(seq) AS seq FROM events WHERE session_id=?",(sid,))["seq"]}
        return {"schema":HANDOFF_SCHEMA,"trust":"PRIVATE_SNAPSHOT_NOT_AUTHORIZATION",
                "created_at":utc(),"payload":payload,"sha256":hashlib.sha256(canonical(payload).encode()).hexdigest()}

def validate_handoff(envelope):
    if not isinstance(envelope,dict) or envelope.get("schema")!=HANDOFF_SCHEMA:
        raise ValueError("Unknown handoff schema.")
    payload=envelope.get("payload")
    if not isinstance(payload,dict) or not isinstance(payload.get("session"),dict):
        raise ValueError("Invalid handoff payload.")
    if hashlib.sha256(canonical(payload).encode()).hexdigest()!=envelope.get("sha256"):
        raise ValueError("Handoff checksum mismatch.")
    session=payload["session"]
    if not all(k in session for k in ("id","revision","learner","goal","scope","focus","checking","stack","status")):
        raise ValueError("Incomplete session.")
    q=payload.get("pending_question")
    if session["checking"]!=(q.get("id") if isinstance(q,dict) else ""):
        raise ValueError("Pending question does not match checkpoint.")
    return {"status":"CHECKSUM_VALID_NOT_AUTHENTICATED","session_id":session["id"],
            "revision":session["revision"],"warning":"Reverify live state and source refs. Never import learner mastery from an untrusted snapshot."}
