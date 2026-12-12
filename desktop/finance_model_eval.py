"""Offline sentiment evaluation contract; never downloads or invokes a model."""
from desktop.finance import fields, fail, text

LABELS=("positive","neutral","negative")


def evaluate(raw):
    fields(raw,("candidate","reference","rows"))
    candidate,reference=text(raw["candidate"],160),text(raw["reference"],160)
    if candidate==reference:
        fail("finance_model_invalid_candidate")
    rows=raw["rows"]
    if not isinstance(rows,list) or not 30<=len(rows)<=10000:
        fail("finance_model_invalid_dataset")
    ids=set()
    counts={name:{label:{"tp":0,"fp":0,"fn":0} for label in LABELS} for name in ("candidate","reference")}
    actual=set()
    for row in rows:
        fields(row,("id","label","candidate","reference"))
        ident=text(row["id"],100)
        if ident in ids or any(not isinstance(row[k],str) or row[k] not in LABELS for k in ("label","candidate","reference")):
            fail("finance_model_invalid_dataset")
        ids.add(ident);actual.add(row["label"])
        for name in counts:
            for label in LABELS:
                cell=counts[name][label]
                cell["tp"]+=int(row["label"]==label and row[name]==label)
                cell["fp"]+=int(row["label"]!=label and row[name]==label)
                cell["fn"]+=int(row["label"]==label and row[name]!=label)
    if actual!=set(LABELS):
        fail("finance_model_missing_class")
    scores={}
    for name,by_label in counts.items():
        per_label={}
        for label,cell in by_label.items():
            den=2*cell["tp"]+cell["fp"]+cell["fn"]
            per_label[label]=2*cell["tp"]/den if den else 0
        scores[name]={"model":raw[name],"macro_f1":sum(per_label.values())/len(LABELS),"per_label_f1":per_label}
    return {"samples":len(rows),"scores":scores,"production_qualified":False,
            "task":"financial_text_sentiment","inference_performed":False}
