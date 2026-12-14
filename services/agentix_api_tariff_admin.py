"""Operator tariff configuration. Preview only unless --apply is provided."""
import argparse
import json
from services.agentix_api_metering import quote, MAX_OUTPUT_TOKENS

PRODUCTS={"flash":("agentix_flash_text","VELIA Flash"),"quantum":("agentix_quantum_text","VELIA Quantum"),"pro":("agentix_pro_text","VELIA PRO")}


def configure(model,*,minimum,input_rate,output_rate,version,activate=False,apply=False):
    if model not in PRODUCTS:
        raise ValueError("invalid_model")
    code,label=PRODUCTS[model]
    meta={"agentix_metering":{"version":version,"input_per_million":input_rate,"output_per_million":output_rate}}
    maximum,snapshot=quote({"enabled":True,"unit_price":minimum,"metadata_json":meta},MAX_OUTPUT_TOKENS)
    result={"product":code,"tariff":snapshot,"maximum_reserve":maximum,"enabled":bool(activate),"applied":False}
    if not apply:
        return result
    from db.database import get_connection
    from services.developer_api_billing_service import ensure_api_billing_tables
    ensure_api_billing_tables()
    conn=get_connection()
    cur=conn.cursor()
    try:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",("agentix:tariff:"+code,))
        cur.execute("SELECT metadata_json FROM api_products WHERE product_code=%s FOR UPDATE",(code,))
        previous=cur.fetchone()
        if previous and previous[0]:
            old=json.loads(previous[0])
            if not isinstance(old,dict):
                raise ValueError("invalid_existing_metadata")
            prior=old.get("agentix_metering")
            if prior and (type(prior.get("version")) is not int or prior["version"]>=version):
                raise ValueError("tariff_version_must_increase")
            meta={**old,**meta}
        cur.execute("""INSERT INTO api_products(product_code,display_name,unit_price,enabled,metadata_json)
            VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT(product_code) DO UPDATE SET display_name=EXCLUDED.display_name,
            unit_price=EXCLUDED.unit_price,enabled=EXCLUDED.enabled,metadata_json=EXCLUDED.metadata_json,
            updated_at=NOW()""",(code,label,minimum,bool(activate),json.dumps(meta)))
        cur.execute("""INSERT INTO api_audit_log(actor,action,target_type,target_id,metadata_json)
            VALUES ('agentix:operator','tariff.configure','api_product',%s,%s)""",
            (code,json.dumps(result)))
        conn.commit()
        return {**result,"applied":True}
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("model",choices=tuple(PRODUCTS))
    for name in ("minimum","input-rate","output-rate","version"):
        p.add_argument("--"+name,type=int,required=True)
    p.add_argument("--activate",action="store_true")
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    print(json.dumps(configure(a.model,minimum=a.minimum,input_rate=a.input_rate,
        output_rate=a.output_rate,version=a.version,activate=a.activate,apply=a.apply)))


if __name__=="__main__":
    main()
