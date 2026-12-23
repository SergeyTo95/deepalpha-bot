"""Bounded shared flight-search queue. PostgreSQL is the single coordinator.

No per-process fallback: failures stop outbound requests. A durable lease
survives worker restarts. SQLite is solely for deterministic local tests.
"""
import asyncio
from contextlib import closing
import hashlib
import json
import time
import threading
import uuid
from desktop.guest_store import GuestStore

WAIT_SECONDS=12
LEASE_SECONDS=35
CACHE_SECONDS=90
SPACING_SECONDS=1.1
MAX_PENDING=32
MAX_CACHE=256
MAX_PAYLOAD=128*1024
QUEUE_LOCK=760391027

class FlightQueue(GuestStore):
    def __init__(self,dsn=None,*,sqlite_path=None,clock=time.time,provider="octotrip"):
        super().__init__(dsn,sqlite_path=sqlite_path)
        if provider not in {"octotrip","whentofly","staylist"}:raise ValueError("unsupported provider queue")
        self.provider=provider
        self.lock_id=QUEUE_LOCK+{"octotrip":0,"whentofly":1,"staylist":2}[provider]
        self.clock=clock
        self.inflight={}
        self.initialized=False
        self.init_lock=threading.Lock()

    def _sql(self,sql):
        return sql.replace("velia_flight_queue","velia_"+self.provider+"_queue") if self.provider!="octotrip" else sql

    def _initialize(self):
        with self.init_lock:
            if self.initialized:return
            with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
                if self.sqlite_path is None:cur.execute('SELECT pg_advisory_xact_lock(%s)',(self.lock_id,))
                cur.execute(self._sql('CREATE TABLE IF NOT EXISTS velia_flight_queue_gate (id INTEGER PRIMARY KEY, until_at DOUBLE PRECISION NOT NULL, lease TEXT NOT NULL)'))
                cur.execute(self._sql('CREATE TABLE IF NOT EXISTS velia_flight_queue (key TEXT PRIMARY KEY, created DOUBLE PRECISION NOT NULL, expires DOUBLE PRECISION NOT NULL, state TEXT NOT NULL, lease TEXT NOT NULL, body TEXT NOT NULL)'))
                cur.execute(self._sql("INSERT INTO velia_flight_queue_gate VALUES (1,0,'') ON CONFLICT(id) DO NOTHING"))
                if self.provider=='staylist':cur.execute('CREATE TABLE IF NOT EXISTS velia_staylist_quota (at DOUBLE PRECISION NOT NULL)')
                conn.commit()
            self.initialized=True

    def _transaction(self,fn):
        self._initialize()
        with closing(self.connect()) as conn,closing(conn.cursor()) as cur:
            try:
                if self.sqlite_path is not None:cur.execute('BEGIN IMMEDIATE')
                else:cur.execute('SELECT pg_advisory_xact_lock(%s)',(self.lock_id,))
                if self.sqlite_path is None:
                    cur.execute('SELECT EXTRACT(EPOCH FROM clock_timestamp())');now=float(cur.fetchone()[0])
                else:now=self.clock()
                result=fn(cur,now);conn.commit();return result
            except BaseException:
                conn.rollback();raise

    @staticmethod
    def key(arguments):
        return hashlib.sha256(json.dumps(arguments,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

    def take(self,key,*,enqueue=True):
        def action(cur,now):
            run=lambda sql,args=():self.execute(cur,self._sql(sql),args)
            run('DELETE FROM velia_flight_queue WHERE expires<=?',(now,))
            run('SELECT until_at,lease FROM velia_flight_queue_gate WHERE id=1');until,gate=cur.fetchone()
            run('SELECT state,body FROM velia_flight_queue WHERE key=?',(key,));row=cur.fetchone()
            if row and row[0]=='done':return 'cached',json.loads(row[1])
            if gate in {'blocked','throttled'} and until>now:return 'blocked',None
            if row is None:
                if not enqueue:return 'busy',None
                run("SELECT COUNT(*) FROM velia_flight_queue WHERE state IN ('pending','running')")
                if cur.fetchone()[0]>=MAX_PENDING:return 'busy',None
                run("INSERT INTO velia_flight_queue VALUES (?,?,?,'pending','','')",(key,now,now+WAIT_SECONDS))
            elif row[0]=='running':return 'wait',None
            if until>now:return 'wait',None
            run("SELECT key FROM velia_flight_queue WHERE state='pending' ORDER BY created,key LIMIT 1")
            first=cur.fetchone()
            if not first or first[0]!=key:return 'wait',None
            if self.provider=='staylist':
                self.execute(cur,'DELETE FROM velia_staylist_quota WHERE at<=?',(now-86400,))
                self.execute(cur,'SELECT COUNT(*) FROM velia_staylist_quota')
                if cur.fetchone()[0]>=390:return 'quota',None
                self.execute(cur,'SELECT COUNT(*) FROM velia_staylist_quota WHERE at>?',(now-60,))
                if cur.fetchone()[0]>=28:return 'quota',None
                self.execute(cur,'INSERT INTO velia_staylist_quota VALUES (?)',(now,))
            lease=uuid.uuid4().hex
            run("UPDATE velia_flight_queue SET state='running',expires=?,lease=? WHERE key=?",(now+LEASE_SECONDS,lease,key))
            run('UPDATE velia_flight_queue_gate SET until_at=?,lease=? WHERE id=1',(now+LEASE_SECONDS,lease))
            return 'run',lease
        return self._transaction(action)

    def finish(self,key,lease,result,*,cooldown=0):
        def action(cur,now):
            run=lambda sql,args=():self.execute(cur,self._sql(sql),args)
            run('SELECT lease FROM velia_flight_queue_gate WHERE id=1');gate=cur.fetchone()[0]
            if gate!=lease:return False
            body=json.dumps(result,separators=(',',':'),ensure_ascii=False,allow_nan=False)
            if len(body.encode())>MAX_PAYLOAD:body=''
            # Failures are shared briefly too: don't turn a setback into a retry storm.
            ttl=CACHE_SECONDS if result.get('status')=='ok' else 10
            if body:
                run("UPDATE velia_flight_queue SET state='done',body=?,expires=?,lease='' WHERE key=? AND lease=?",(body,now+ttl,key,lease))
            else:run('DELETE FROM velia_flight_queue WHERE key=? AND lease=?',(key,lease))
            run("UPDATE velia_flight_queue_gate SET until_at=?,lease=? WHERE id=1",(253402300799 if result.get('status')=='provider_blocked' else now+max(2.2 if self.provider=="staylist" else SPACING_SECONDS,cooldown),'blocked' if result.get('status')=='provider_blocked' else 'throttled' if cooldown else ''))
            run("DELETE FROM velia_flight_queue WHERE key IN (SELECT key FROM velia_flight_queue WHERE state='done' ORDER BY expires DESC,key OFFSET ?)" if self.sqlite_path is None else "DELETE FROM velia_flight_queue WHERE key IN (SELECT key FROM velia_flight_queue WHERE state='done' ORDER BY expires DESC,key LIMIT -1 OFFSET ?)",(MAX_CACHE,))
            return True
        return self._transaction(action)

    async def search(self,args,fetch):
        key=self.key(args)
        task=self.inflight.get(key)
        if task is None:
            if len(self.inflight)>=MAX_PENDING:return {'status':'queue_busy'}
            task=asyncio.create_task(self._search(args,fetch))
            self.inflight[key]=task
            task.add_done_callback(lambda done:self.inflight.pop(key,None))
        return await asyncio.shield(task)

    async def _search(self,args,fetch):
        key=self.key(args);deadline=time.monotonic()+WAIT_SECONDS;first=True
        while time.monotonic()<deadline:
            started=time.monotonic()
            try:state,value=await asyncio.to_thread(self.take,key,enqueue=first)
            except Exception:return {'status':'queue_unavailable'}
            first=False
            if state=='cached':return {**value,'cached':True}
            if state=='quota':return {'status':'rate_limited'}
            if state in {'blocked','busy'}:return {'status':'provider_blocked' if state=='blocked' else 'queue_busy'}
            if state=='run':
                if time.monotonic()-started>5:return {'status':'queue_unavailable'}
                # If cancelled before this completes, durable lease remains;
                # never retry immediately or release a possibly active request.
                try:result=await asyncio.wait_for(fetch(args),timeout=18)
                except Exception:result={'status':'provider_unavailable'}
                cooldown=max(60,result.get('retry_after',60)) if result.get('status')=='rate_limited' else 0
                try:
                    if not await asyncio.to_thread(self.finish,key,value,result,cooldown=cooldown):return {'status':'queue_unavailable'}
                except Exception:return {'status':'queue_unavailable'}
                return result
            await asyncio.sleep(.8)
        return {'status':'queue_busy'}
