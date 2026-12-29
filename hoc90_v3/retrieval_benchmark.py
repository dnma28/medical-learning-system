"""Reproducible synthetic retrieval challenge; no user material or medical claims.

Each passage is a fabricated keyword fixture, each target is hand-labelled by
construction. Separate development and holdout query IDs (no random split).
Run `python -m hoc90_v3.retrieval_benchmark`.
"""
from __future__ import annotations

import json
from time import perf_counter

from .store import Store
from .evaluation import compare
from .retrieval import load_terms

# Text is authored for this test. The labels are only retrieval targets, not facts.
FIXTURES={
    "renal-flow":["Synthetic physiology exercise: glomerular filtration, GFR, filtrate, hydrostatic pressure and Bowman space.",
                  "Second synthetic exercise: proximal tubule, tubular secretion and reabsorption.",
                  "Another synthetic glomerular filtration problem, using a different scenario with GFR."],
    "renal-structure":["Synthetic structure glossary: glomerular basement membrane, podocytes, slit diaphragm and glomerular filtration barrier."],
    "renal-distractor":["Synthetic unrelated glomerular vocabulary index: glomerular outline, glomerular forms, glomerular geometry."],
    "fluid-physics":["Synthetic physics index: hydrostatic pressure, pressure gradient, laminar flow, viscosity, Hagen Poiseuille.",
                     "Synthetic mechanics problem: torque, moment of force, acceleration and force balance."],
    "pressure-index":["Pressure pressure pressure: synthetic title-matching exercise about generic vocabulary."],
    "cell-chemistry":["Synthetic chemistry index: hydrogen bonding, covalent bond, ionic bond and Gibbs free energy."],
    "cell-energy":["Synthetic pathway labels: glycolysis, citric acid cycle, electron transport chain, oxidative phosphorylation, ATP."],
    "nerve":["Synthetic quiz terms: resting membrane potential, action potential, depolarization, hyperpolarization, synapse."],
    "membrane-distractor":["Synthetic index: membrane, potential, membrane, unrelated potential diagrams and mechanical potential energy."],
    "heart":["Synthetic cardiology labels: cardiac output, stroke volume, heart rate, preload and afterload.",
             "Synthetic heart diagram labels: ventricular chambers, mitral valve, pulmonary valve and cardiac cycle."],
    "heart-vi":["Synthetic quiz keywords: cung lượng tim, thể tích nhát bóp, nhịp tim, tiền gánh, hậu gánh."],
    "circulation":["Synthetic circulatory glossary: arterial blood pressure, coronary artery, aorta, pulmonary circulation."],
    "blood-distractor":["Synthetic Vietnamese vocabulary exercise: huyết áp, máu, động mạch, lượng dung dịch."],
    "lung":["Synthetic respiratory labels: alveolar ventilation, dead space, gas exchange, partial pressure."],
    "lung-tables":["Synthetic mechanics labels: pulmonary compliance, airway resistance, tidal volume and vital capacity."],
    "drug-a":["Synthetic pharmacology glossary: pharmacokinetics, volume of distribution, half life, bioavailability."],
    "drug-b":["Synthetic pharmacology labels: competitive inhibition, agonist, antagonist, dose response curve, therapeutic index."],
    "immunity":["Synthetic immune glossary: innate immunity, adaptive immunity, macrophage and neutrophils."],
    "histology":["Synthetic tissue labels: connective tissue, epithelium, basement membrane, cell nucleus, mitochondria."],
    "inflammation":["Synthetic pathology vocabulary: apoptosis, necrosis, inflammation and carcinoma."],
    "stats":["Synthetic statistics quiz: confidence interval, standard deviation, conditional probability and regression."],
    "research":["Synthetic evidence-appraisal labels: cohort study, randomized controlled trial, relative risk, odds ratio."],
    "orthopedics":["Synthetic anatomy labels: femur, tibia, meniscus, anterior cruciate ligament, knee joint."],
    "biomechanics":["Synthetic mechanics labels: torque, muscle length, range of motion and muscle contraction."],
    "word-noise":["Synthetic word list only: dòng, dài, máu, tế, bào, thận, màng, áp, năng, lượng, hấp, thu, chuyển."],
    "stale":["Synthetic outdated draft label: imaginary vertebral detector."],
    "outside":["Synthetic restricted exercise: glomerular filtration barrier and secret token unscopedvocabulary."],
}


def make_store():
    store=Store(":memory:")
    eids={}
    for sid,passages in FIXTURES.items():
        packet={"source_id":sid,"origin":"connector","original_id":"synthetic-"+sid,
                "title":"Synthetic "+sid,"version":"fixture-v1","fingerprint":None,
                "fingerprint_kind":"not_available","parser":"synthetic-hoc90-v3",
                "blocks":[{"kind":"text","locator":{"type":"doc_section","section":"Invented glossary","paragraph":i+1},
                           "text":p} for i,p in enumerate(passages)]}
        store.ingest(packet)
        rows=store.all("""SELECT e.id,e.locator FROM evidence e JOIN revisions r ON r.id=e.revision_id
                     WHERE r.source_id=?""",(sid,))
        for r in rows:
            eids[(sid,json.loads(r["locator"])["paragraph"])]=r["id"]
    # Replace one source to test stale and out-of-scope cases. Preserve immutable history.
    store.ingest({"source_id":"stale","origin":"connector","original_id":"synthetic-stale",
        "title":"Synthetic stale","version":"fixture-v2","fingerprint":None,"fingerprint_kind":"not_available",
        "parser":"synthetic-hoc90-v3","blocks":[{"kind":"text","locator":{"type":"doc_section","section":"Invented glossary","paragraph":1},
        "text":"Synthetic current draft with no detector term."}]},replace=True)
    return store,eids


def cases(eids):
    scope=[s for s in FIXTURES if s!="outside"]
    def case(cid,query,ids,**kw):
        return {"id":cid,"query":query,"scope":scope,"expected_ids":ids,**kw}
    def gap(cid,query):
        return {"id":cid,"query":query,"scope":scope,"expect_gap":True}
    development=[
        case("dev-renal","lọc cầu thận",["renal-flow"]),
        case("dev-pressure","áp suất thủy tĩnh",["renal-flow","fluid-physics"]),
        case("dev-cell","glycolysis",["cell-energy"]),
        case("dev-nerve","điện thế màng",["nerve"]),
        case("dev-glomerular-block","tái hấp thu",[eids[("renal-flow",2)]],target="id"),
        gap("dev-gap","unscopedvocabulary"),
    ]
    # Fixed distinct queries, including unrelated and restricted cases. Targets
    # correspond to passage labels by construction, not a grader model's opinion.
    holdout=[
        case("h-renal-boundary","màng đáy cầu thận",["renal-structure"]),
        case("h-renal-slits","khe lọc và tế bào có chân",["renal-structure"]),
        case("h-mechanics","định luật Poiseuille dòng chảy tầng",["fluid-physics"]),
        case("h-bioenergy","phosphoryl hóa oxy hóa",["cell-energy"]),
        case("h-bioenergy-en","electron transport chain",["cell-energy"]),
        case("h-membrane","điện thế hoạt động khử cực",["nerve"]),
        case("h-heart","cung lượng tim",["heart","heart-vi"]),
        case("h-heart-load","tiền gánh hậu gánh",["heart","heart-vi"]),
        case("h-lung","áp suất riêng phần",["lung"]),
        case("h-lung-table","độ giãn nở phổi",["lung-tables"]),
        case("h-drug","sinh khả dụng",["drug-a"]),
        case("h-drug-inhibitor","chất ức chế cạnh tranh",["drug-b"]),
        case("h-immune","miễn dịch bẩm sinh",["immunity"]),
        case("h-tissue","mô liên kết",["histology"]),
        case("h-pathology","chết tế bào theo chương trình",["inflammation"]),
        case("h-stats","khoảng tin cậy",["stats"]),
        case("h-research","nguy cơ tương đối",["research"]),
        case("h-knee","dây chằng chéo trước",["orthopedics"]),
        case("h-mech-anat","mô men lực",["fluid-physics","biomechanics"]),
        case("h-renal-evidence","ống lượn gần",[eids[("renal-flow",2)]],target="id"),
        gap("h-gap-protected","unscopedvocabulary"),
        gap("h-gap-revision","imaginary vertebral detector"),
        gap("h-gap-heart","phân suất tống máu"),
        gap("h-gap-artifact","zzzinventednonsense"),
    ]
    return development,holdout


def run(k=3):
    store,eids=make_store()
    try:
        development,holdout=cases(eids)
        start=perf_counter()
        result={"qualification":"Fixed synthetic regression; NOT real Drive relevance, medical truth, or independently annotated clinical gold.",
                "fixture_sources":len(FIXTURES),"k":k,"development":compare(store,development,k),
                "holdout":compare(store,holdout,k),
                "holdout_shared_lexicon":compare(store,holdout,k,shared_terms=load_terms())}
        result["elapsed_seconds"]=round(perf_counter()-start,4)
        return result
    finally:
        store.close()


if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
