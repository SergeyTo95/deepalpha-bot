"""Explicit operator recovery command; dry-run by default.

No provider replay. Same global lock as the model pilot. Uncharged jobs only.
Run with --apply only from an approved authority environment.
"""
import argparse
import json


def recover(*, apply=False, limit=50, kind='model'):
    if kind not in ('model','vision','voice','search'):
        raise ValueError('invalid_kind')
    job_type='agentix_'+kind
    lock_name='velia:agentix:'+kind+'-pilot'
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError("invalid_limit")
    from db.database import get_connection
    from services.developer_api_billing_service import complete_api_job_failure
    # Require existing schema; preview must not run migrations.
    conn=get_connection()
    cur=conn.cursor()
    locked=False
    try:
        cur.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0))",(lock_name,))
        locked=bool(cur.fetchone()[0])
        if not locked:
            return {"busy":True,"candidates":0,"refunded":0,"failed":0,"applied":False}
        cur.execute("""SELECT j.job_id FROM api_jobs j
            JOIN api_credit_reservations r ON r.job_id=j.job_id
            WHERE j.job_type=%s AND j.status='queued'
            AND r.status='reserved' AND j.updated_at<NOW()-INTERVAL '30 minutes'
            AND r.updated_at<NOW()-INTERVAL '30 minutes'
            ORDER BY j.updated_at LIMIT %s""",(job_type,limit))
        jobs=[row[0] for row in cur.fetchall()]
        conn.commit()
        result={"busy":False,"candidates":len(jobs),"refunded":0,"failed":0,"applied":bool(apply)}
        if apply:
            for job_id in jobs:
                try:
                    complete_api_job_failure(job_id,"agentix_stale_reservation",reserved_only=True)
                    result["refunded"]+=1
                except Exception:
                    result["failed"]+=1
        return result
    finally:
        try:
            conn.rollback()
            if locked:
                cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))",(lock_name,))
                conn.commit()
        finally:
            cur.close()
            conn.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--limit",type=int,default=50)
    parser.add_argument("--kind",choices=("model","vision","voice","search"),default="model")
    args=parser.parse_args()
    print(json.dumps(recover(apply=args.apply,limit=args.limit,kind=args.kind)))


if __name__=="__main__":
    main()
