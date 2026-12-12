from datetime import date,timedelta
import pytest
from desktop.finance import FinanceError
from desktop.finance_quant_qualification import return_matrix
from desktop.finance_model_eval import evaluate


def matrix():
    return {"assets":["A","B"],"rows":[{"date":(date(2020,1,1)+timedelta(days=i)).isoformat(),
                                     "returns":{"A":"0.01","B":"-0.02"}} for i in range(60)]}


def test_matrix_alignment():
    names,dates,values=return_matrix(matrix())
    assert len(dates)==60 and names==["A","B"] and values[0]==[.01,-.02]


def test_matrix_rejects_missing_and_duplicate_date():
    data=matrix()
    data["rows"][1]["date"]=data["rows"][0]["date"]
    with pytest.raises(FinanceError):
        return_matrix(data)
    data=matrix()
    del data["rows"][0]["returns"]["B"]
    with pytest.raises(FinanceError):
        return_matrix(data)


def test_model_eval_macro_f1():
    labels=["positive","neutral","negative"]
    rows=[{"id":str(i),"label":labels[i%3],"candidate":labels[i%3],"reference":"neutral"} for i in range(30)]
    r=evaluate({"candidate":"FinGPT candidate","reference":"existing model","rows":rows})
    assert r["scores"]["candidate"]["macro_f1"]==1
    assert r["scores"]["reference"]["macro_f1"]<1
    assert r["inference_performed"] is False and not r["production_qualified"]


def test_model_eval_rejects_raw_text():
    rows=[{"id":str(i),"label":"positive","candidate":"positive","reference":"positive","text":"private"} for i in range(30)]
    with pytest.raises(FinanceError):
        evaluate({"candidate":"A","reference":"B","rows":rows})
