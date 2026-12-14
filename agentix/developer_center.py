"""Developer Center draft. No publication, billing activation or money movement.

Registration must come from the trusted moderation/catalogue adapter. Price
proposals are not execution prices until an independent approved rollout.
All account identities come from the account authority, not request payloads.
"""
import re
import time
import uuid

from agentix.economy_draft import EconomyError, USDT_MAINNET, address_payload, units
from agentix.tron_topup import KEY, MAX_BALANCE, user_id


class CenterError(EconomyError):
    pass


def identifier(value):
    if not isinstance(value,str) or not KEY.fullmatch(value):
        raise CenterError("invalid_identifier")
    return value


class DeveloperCenter:
    def __init__(self, store, *, enabled=False, payout_requests=False, clock=time.time):
        self.store, self.clock = store, clock
        self.enabled = enabled is True
        self.payout_requests = payout_requests is True

    def now(self):
        return int(self.clock()*1000)

    def require_enabled(self):
        if not self.enabled:
            raise CenterError("developer_center_disabled")

    def initialize(self):
        with self.store.transaction() as cur:
            if not self.store.sqlite:
                cur.execute("SELECT pg_advisory_xact_lock(1450731745)")
            cur.execute("""CREATE TABLE IF NOT EXISTS agentix_center_agents (
                agent_id TEXT PRIMARY KEY, developer_id BIGINT NOT NULL,
                title TEXT NOT NULL, proposed_price BIGINT,
                review_state TEXT NOT NULL DEFAULT 'none'
                  CHECK(review_state IN ('none','pending','reviewed','rejected')),
                revision BIGINT NOT NULL DEFAULT 0, updated_ms BIGINT NOT NULL
            )""")
            cur.execute("""CREATE INDEX IF NOT EXISTS agentix_center_owner
                ON agentix_center_agents(developer_id)""")
            cur.execute("""CREATE TABLE IF NOT EXISTS agentix_center_ratings (
                run_id TEXT PRIMARY KEY REFERENCES agentix_usage_settlements(run_id),
                stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5), created_ms BIGINT NOT NULL
            )""")
            cur.execute("""CREATE TABLE IF NOT EXISTS agentix_center_payout_intents (
                id TEXT PRIMARY KEY, developer_id BIGINT NOT NULL, attempt TEXT NOT NULL,
                credits BIGINT NOT NULL CHECK(credits>0), recipient TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('pending','reviewed','rejected','cancelled')),
                created_ms BIGINT NOT NULL, updated_ms BIGINT NOT NULL,
                UNIQUE(developer_id,attempt)
            )""")
            cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS agentix_center_one_open_intent
                ON agentix_center_payout_intents(developer_id) WHERE state IN ('pending','reviewed')""")
            cur.execute("""CREATE TABLE IF NOT EXISTS agentix_center_audit (
                event_id TEXT PRIMARY KEY, operator_id TEXT NOT NULL,
                target_id TEXT NOT NULL, action TEXT NOT NULL, created_ms BIGINT NOT NULL
            )""")

    def register_agent(self, agent_id, developer_id, title):
        """Trusted catalogue adapter only. Never callable by a public route."""
        identifier(agent_id)
        user_id(developer_id)
        if not isinstance(title,str) or not 1<=len(title.strip())<=120:
            raise CenterError("invalid_title")
        with self.store.transaction() as cur:
            self.store.execute(cur,"""INSERT INTO agentix_center_agents(agent_id,developer_id,title,updated_ms)
                VALUES (?,?,?,?) ON CONFLICT DO NOTHING""",(agent_id,developer_id,title.strip(),self.now()))
            self.store.execute(cur,"SELECT developer_id FROM agentix_center_agents WHERE agent_id=?",(agent_id,))
            if cur.fetchone()[0]!=developer_id:
                raise CenterError("agent_owner_conflict")

    def propose_price(self, developer_id, agent_id, price, revision):
        self.require_enabled()
        user_id(developer_id)
        identifier(agent_id)
        units(price)
        if price>MAX_BALANCE or type(revision) is not int or revision<0:
            raise CenterError("invalid_price_or_revision")
        with self.store.transaction() as cur:
            self.store.execute(cur,"""UPDATE agentix_center_agents SET proposed_price=?,review_state='pending',
                revision=revision+1,updated_ms=? WHERE agent_id=? AND developer_id=? AND revision=?""",
                (price,self.now(),agent_id,developer_id,revision))
            if cur.rowcount!=1:
                raise CenterError("agent_or_revision_conflict")
            return {"state":"pending","revision":revision+1,"effective":False}

    def _gross(self, cur, developer_id):
        self.store.execute(cur,"""SELECT COUNT(*),COALESCE(SUM(s.developer),0)
            FROM agentix_usage_settlements s JOIN agentix_usage_reservations r ON r.run_id=s.run_id
            WHERE r.developer_id=? AND s.charged>0""",(developer_id,))
        return cur.fetchone()

    def dashboard(self, developer_id):
        self.require_enabled()
        user_id(developer_id)
        with self.store.transaction() as cur:
            count,gross=self._gross(cur,developer_id)
            self.store.execute(cur,"""SELECT a.agent_id,a.title,a.proposed_price,a.review_state,a.revision,
                COUNT(CASE WHEN s.charged>0 THEN 1 END),COALESCE(SUM(s.developer),0),
                COUNT(v.run_id),AVG(v.stars)
                FROM agentix_center_agents a LEFT JOIN agentix_usage_reservations r
                ON r.agent_id=a.agent_id AND r.developer_id=a.developer_id
                LEFT JOIN agentix_usage_settlements s ON s.run_id=r.run_id
                LEFT JOIN agentix_center_ratings v ON v.run_id=s.run_id
                WHERE a.developer_id=? GROUP BY a.agent_id,a.title,a.proposed_price,a.review_state,a.revision
                ORDER BY a.agent_id LIMIT 100""",(developer_id,))
            agents=[{"id":r[0],"title":r[1],"proposed_price":r[2],"review_state":r[3],
                     "revision":r[4],"paid_runs":r[5],"gross_credits":str(r[6]),
                     "rating_count":r[7],"rating":round(float(r[8]),2) if r[8] is not None else None}
                    for r in cur.fetchall()]
            return {"paid_runs":count,"gross_credits":str(gross),"agents":agents,
                    "payout_requests_enabled":self.payout_requests,"withdrawals_enabled":False}

    def earnings(self, developer_id):
        self.require_enabled()
        with self.store.transaction() as cur:
            self.store.execute(cur,"""SELECT r.run_id,r.agent_id,s.charged,s.platform,s.developer,s.settled_ms
                FROM agentix_usage_settlements s JOIN agentix_usage_reservations r ON r.run_id=s.run_id
                WHERE r.developer_id=? AND s.charged>0 ORDER BY s.settled_ms DESC,r.run_id LIMIT 100""",
                (user_id(developer_id),))
            return [dict(zip(("run_id","agent_id","charged","platform","developer","settled_ms"),r)) for r in cur.fetchall()]

    def rate(self, account, run_id, stars):
        """One rating per paid run by the actual paying account."""
        self.require_enabled()
        identifier(run_id)
        if type(stars) is not int or not 1<=stars<=5:
            raise CenterError("invalid_stars")
        with self.store.transaction() as cur:
            self.store.execute(cur,"""SELECT 1 FROM agentix_usage_reservations r
                JOIN agentix_usage_settlements s ON s.run_id=r.run_id
                WHERE r.run_id=? AND r.user_id=? AND s.charged>0 AND r.user_id<>r.developer_id""",
                (run_id,user_id(account)))
            if not cur.fetchone():
                raise CenterError("rating_not_eligible")
            self.store.execute(cur,"INSERT INTO agentix_center_ratings VALUES (?,?,?) ON CONFLICT DO NOTHING",
                (run_id,stars,self.now()))
            if cur.rowcount!=1:
                raise CenterError("rating_already_exists")

    def request_payout_review(self, developer_id, attempt, credits, recipient):
        """Non-binding intent only: no conversion, reservation or payout authorization."""
        self.require_enabled()
        if not self.payout_requests:
            raise CenterError("payout_requests_disabled")
        user_id(developer_id)
        identifier(attempt)
        units(credits)
        address_payload(recipient)
        if recipient==USDT_MAINNET:
            raise CenterError("invalid_payout_destination")
        with self.store.transaction() as cur:
            self.store._lock_user(cur,developer_id)
            self.store.execute(cur,"""SELECT id,credits,recipient,state FROM agentix_center_payout_intents
                WHERE developer_id=? AND attempt=?""",(developer_id,attempt))
            old=cur.fetchone()
            if old:
                if (old[1],old[2])!=(credits,recipient):
                    raise CenterError("attempt_conflict")
                return {"id":old[0],"state":old[3],"transfer":False}
            _,gross=self._gross(cur,developer_id)
            if credits>gross:
                raise CenterError("exceeds_recorded_accrual")
            self.store.execute(cur,"""SELECT 1 FROM agentix_center_payout_intents
                WHERE developer_id=? AND state IN ('pending','reviewed')""",(developer_id,))
            if cur.fetchone():
                raise CenterError("open_request_exists")
            now=self.now()
            key=uuid.uuid4().hex
            self.store.execute(cur,"INSERT INTO agentix_center_payout_intents VALUES (?,?,?,?,?,?,?,?)",
                (key,developer_id,attempt,credits,recipient,"pending",now,now))
            return {"id":key,"state":"pending","transfer":False}

    def payout_history(self, developer_id):
        self.require_enabled()
        with self.store.transaction() as cur:
            self.store.execute(cur,"""SELECT id,credits,recipient,state,created_ms
                FROM agentix_center_payout_intents WHERE developer_id=? ORDER BY created_ms DESC,id LIMIT 50""",
                (user_id(developer_id),))
            return [{"id":r[0],"credits":str(r[1]),"recipient":r[2],"state":r[3],"created_ms":r[4]} for r in cur.fetchall()]

    def cancel_request(self, developer_id, request_id):
        self.require_enabled()
        with self.store.transaction() as cur:
            self.store.execute(cur,"""UPDATE agentix_center_payout_intents SET state='cancelled',updated_ms=?
                WHERE id=? AND developer_id=? AND state='pending'""",(self.now(),identifier(request_id),user_id(developer_id)))
            if cur.rowcount!=1:
                raise CenterError("request_not_pending")

    def review_request(self, operator_id, request_id, decision):
        """Trusted operator only. Reviewed does not mean approved for payment."""
        self.require_enabled()
        if not isinstance(operator_id,str) or not 1<=len(operator_id)<=128 or decision not in ("reviewed","rejected"):
            raise CenterError("invalid_review")
        with self.store.transaction() as cur:
            self.store.execute(cur,"""UPDATE agentix_center_payout_intents SET state=?,updated_ms=?
                WHERE id=? AND state='pending'""",(decision,self.now(),identifier(request_id)))
            if cur.rowcount!=1:
                raise CenterError("request_not_pending")
            self.store.execute(cur,"INSERT INTO agentix_center_audit VALUES (?,?,?,?,?)",
                (uuid.uuid4().hex,operator_id,request_id,decision,self.now()))

    def review_price(self, operator_id, agent_id, revision, decision):
        """Records review only. No published price or execution entitlement."""
        self.require_enabled()
        if not isinstance(operator_id,str) or not 1<=len(operator_id)<=128 or decision not in ("reviewed","rejected") or type(revision) is not int:
            raise CenterError("invalid_review")
        with self.store.transaction() as cur:
            self.store.execute(cur,"""UPDATE agentix_center_agents SET review_state=?,revision=revision+1,updated_ms=?
                WHERE agent_id=? AND revision=? AND review_state='pending'""",
                (decision,self.now(),identifier(agent_id),revision))
            if cur.rowcount!=1:
                raise CenterError("agent_or_revision_conflict")
            self.store.execute(cur,"INSERT INTO agentix_center_audit VALUES (?,?,?,?,?)",
                (uuid.uuid4().hex,operator_id,agent_id,"price_"+decision,self.now()))

    def operator_review_queue(self):
        """Trusted operator only; never exposed through the user relay."""
        self.require_enabled()
        with self.store.transaction() as cur:
            cur.execute("""SELECT id,developer_id,credits,recipient,created_ms
                FROM agentix_center_payout_intents WHERE state='pending' ORDER BY created_ms,id LIMIT 100""")
            payouts=[{"id":r[0],"developer_id":r[1],"credits":str(r[2]),"recipient":r[3],"created_ms":r[4]} for r in cur.fetchall()]
            cur.execute("""SELECT agent_id,developer_id,proposed_price,revision FROM agentix_center_agents
                WHERE review_state='pending' ORDER BY updated_ms,agent_id LIMIT 100""")
            prices=[dict(zip(("agent_id","developer_id","proposed_price","revision"),r)) for r in cur.fetchall()]
            return {"payout_intents":payouts,"price_proposals":prices}
