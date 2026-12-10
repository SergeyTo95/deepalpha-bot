"""Read-only FoodData Central snapshot. No network or user data persistence."""
import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from functools import lru_cache

LOG = logging.getLogger(__name__)
DEFAULT_DB = "/opt/velia-nutrition/usda.sqlite3"
SCHEMA = 1

def tokens(text):
    words = re.findall(r"[a-z0-9]+", str(text).lower()[:180])
    irregular = {"tomatoes":"tomato","potatoes":"potato","berries":"berry",
                 "leaves":"leaf","fish":"fish","rice":"rice","miso":"miso",
                 "oats":"oat","lentils":"lentil","peas":"pea"}
    out = []
    for w in words:
        if w in irregular: w = irregular[w]
        elif len(w)>4 and w.endswith("ies"): w=w[:-3]+"y"
        elif len(w)>3 and w.endswith("s") and not w.endswith(("ss","us","is")): w=w[:-1]
        out.append(w)
    return out

def index_text(text):
    return " ".join(tokens(text))

def _db_path():
    return Path(os.getenv("VELIA_USDA_LOCAL_DB",DEFAULT_DB))

def _connect(path):
    conn = sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True,timeout=0.5)
    conn.execute("PRAGMA query_only=ON")
    return conn

def create_schema(conn):
    conn.executescript("""
        CREATE TABLE foods(fdc_id INTEGER PRIMARY KEY, description TEXT NOT NULL,
          data_type TEXT NOT NULL, search_text TEXT NOT NULL, nutrients TEXT NOT NULL);
        CREATE VIRTUAL TABLE food_search USING fts5(search_text, content='foods',
          content_rowid='fdc_id', tokenize='unicode61');
        CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        PRAGMA user_version=1;
    """)

def _rank(desc, dtype, query):
    dt=tokens(desc); qs=set(query)
    if not dt or not qs.issubset(dt): return None
    # Reject descriptions where the requested food is only a secondary ingredient.
    # Head token can be preceded by a preparation/adjective (e.g. brown rice).
    if query[0] not in dt[:2]:return None
    extras=set(dt)-qs
    # Do not silently substitute preparations with opposite characteristics.
    conflicts=({"raw","cooked"},{"raw","boiled"},{"raw","fried"},{"raw","roasted"},
               {"raw","dried"},{"raw","canned"},{"fresh","dried"},{"fresh","canned"},
               {"white","brown"},{"sweetened","unsweetened"},{"salted","unsalted"})
    if any(a in qs and b in extras or b in qs and a in extras for a,b in conflicts):return None
    # Prefer literal/simple records over meals containing many other ingredients.
    phrase=" ".join(query) in " ".join(dt)
    preferred={"Foundation":0,"SR Legacy":1,"Survey (FNDDS)":2}
    return (0 if dt==query else 1, len(extras), 0 if phrase else 1, preferred.get(dtype,3),len(dt))

@lru_cache(maxsize=512)
def _query(path_string,query):
    path=Path(path_string)
    if not path.is_file():return ()
    q=tokens(query)
    if not q or len(q)>8:return ()
    expr=" AND ".join('"'+word+'"' for word in dict.fromkeys(q))
    with _connect(path) as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0]!=SCHEMA:return ()
        rows=conn.execute("""SELECT f.fdc_id,f.description,f.data_type,f.nutrients
          FROM food_search JOIN foods f ON f.fdc_id=food_search.rowid
          WHERE food_search MATCH ? ORDER BY bm25(food_search) LIMIT 120""",(expr,)).fetchall()
    ranked=[]
    for fdc,desc,dtype,nutrients in rows:
        rank=_rank(desc,dtype,q)
        if rank is not None:ranked.append((rank,fdc,desc,dtype,nutrients))
    ranked.sort()
    return tuple((fdc,desc,dtype,nutrients) for _,fdc,desc,dtype,nutrients in ranked[:12])

def lookup(query,extract_nutrients):
    if not isinstance(query,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 ,'-]{1,79}",query):return []
    try:
        rows=_query(str(_db_path()),query.lower())
        result=[]
        for fdc,desc,dtype,nutrients in rows:
            values=extract_nutrients({"foodNutrients":json.loads(nutrients)})
            if not all(k in values for k in ("kcal","protein_g","fat_g","carbs_g")):continue
            result.append({"name":desc[:180],"fdc_id":fdc,
                "source":"https://fdc.nal.usda.gov/food-details/"+str(fdc)+"/nutrients",
                "per_100g":values,"data_type":dtype,"retrieval":"local_usda"})
            if len(result)==2:break
        return result
    except (OSError,ValueError,sqlite3.Error,TypeError):
        LOG.info("VELIA_NUTRITION_LOCAL_UNAVAILABLE")
        return []

def snapshot_status():
    try:
        path=_db_path()
        if not path.is_file():return {"available":False}
        with _connect(path) as conn:
            if conn.execute("PRAGMA user_version").fetchone()[0]!=SCHEMA:return {"available":False}
            row=conn.execute("SELECT value FROM metadata WHERE key='releases'").fetchone()
            return {"available":True,"records":conn.execute("SELECT count(*) FROM foods").fetchone()[0],
                    "releases":json.loads(row[0]) if row else []}
    except (OSError,ValueError,sqlite3.Error):return {"available":False}
