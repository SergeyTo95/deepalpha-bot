"""Build a bounded, versioned read-only USDA SQLite snapshot in a disposable stage."""
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import urllib.request
import urllib.parse
import zipfile

import ijson
from services.velia_nutrition_local import create_schema,index_text

BASE="https://fdc.nal.usda.gov/fdc-datasets/"
# Versioned official download URLs; SHA-256 is recorded from each actual archive.
RELEASES=[
    ("Foundation","2026-10-29","FoodData_Central_foundation_food_json_2026-10-29.zip",("FoundationFoods",),200),
    ("SR Legacy","2018-04","FoodData_Central_sr_legacy_food_json_2018-04.zip",("SRLegacyFoods",),7000),
    ("Survey (FNDDS)","2024-10-31","FoodData_Central_survey_food_json_2024-10-31.zip",("SurveyFoods","SurveyFoods_FNDDS","SurveyFood"),4500),
]
MAX_ZIP=24*1024*1024
MAX_JSON=300*1024*1024

def download(name,path):
    request=urllib.request.Request(BASE+name,headers={"User-Agent":"VELIA-Nutrition-Build/1.0"})
    digest=hashlib.sha256()
    size=0
    with urllib.request.urlopen(request,timeout=25) as response,path.open("wb") as out:
        final=urllib.parse.urlsplit(response.geturl())
        if final.scheme!="https" or final.hostname!="fdc.nal.usda.gov":raise ValueError("unexpected download destination")
        while True:
            chunk=response.read(65536)
            if not chunk:break
            size+=len(chunk)
            if size>MAX_ZIP:raise ValueError("archive too large")
            digest.update(chunk)
            out.write(chunk)
    return digest.hexdigest()

def compact(food):
    fdc=food.get("fdcId");desc=food.get("description")
    if type(fdc) is not int or fdc<=0 or not isinstance(desc,str) or not desc.strip():return None
    result={}
    for item in food.get("foodNutrients",[]):
        nutrient=item.get("nutrient") or {}
        idx=nutrient.get("id",item.get("nutrientId")); amount=item.get("amount",item.get("value"))
        unit=nutrient.get("unitName",item.get("unitName",""))
        if type(idx) is not int or idx<=0 or not isinstance(unit,str) or not unit or len(unit)>16:continue
        if type(amount) not in (int,float) or not math.isfinite(amount) or amount<0:continue
        result[idx]={"nutrientId":idx,"unitName":unit,"value":amount}
    return fdc,desc[:500],json.dumps(list(result.values()),separators=(",",":"),allow_nan=False)

def import_archive(conn,path,dtype,keys):
    with zipfile.ZipFile(path) as z:
        members=[m for m in z.infolist() if m.filename.lower().endswith(".json") and not m.is_dir()]
        if len(members)!=1 or members[0].file_size>MAX_JSON:raise ValueError("unexpected archive layout")
        member=members[0]
        # Peek only the root key; stream records rather than allocating the JSON document.
        with z.open(member) as stream:
            events=ijson.parse(stream,use_float=True)
            first=next(events)
            key=next(events)
            if first[:2]!=("","start_map") or key[:2]!=("","map_key") or key[2] not in keys:
                raise ValueError("unexpected archive root")
            root=key[2]
        count=0
        with z.open(member) as stream:
            for food in ijson.items(stream,root+".item",use_float=True):
                record=compact(food)
                if record is None:continue
                fdc,desc,nutrients=record
                cur=conn.execute("INSERT OR IGNORE INTO foods VALUES(?,?,?,?,?)",
                    (fdc,desc,dtype,index_text(desc),nutrients))
                count+=cur.rowcount
        return count

def build(output):
    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        tmp=Path(tmp);db=tmp/"index.sqlite3";releases=[]
        with sqlite3.connect(db) as conn:
            create_schema(conn)
            for dtype,version,name,keys,minimum in RELEASES:
                archive=tmp/"source.zip"
                sha=download(name,archive)
                count=import_archive(conn,archive,dtype,keys)
                archive.unlink()
                if count<minimum:raise ValueError("incomplete "+dtype+" dataset: "+str(count))
                releases.append({"data_type":dtype,"release":version,"records":count,
                                 "archive_sha256":sha,"url":BASE+name})
                print("VELIA_USDA_IMPORT "+json.dumps(releases[-1],sort_keys=True),flush=True)
            conn.execute("INSERT INTO food_search(food_search) VALUES('rebuild')")
            conn.execute("INSERT INTO metadata VALUES('releases',?)",(json.dumps(releases),))
            conn.commit()
            if conn.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise ValueError("invalid SQLite index")
            conn.execute("INSERT INTO food_search(food_search,rank) VALUES('integrity-check',1)")
            conn.commit()
            conn.execute("VACUUM")
        os.chmod(db,0o444)
        os.replace(db,output)
        print("VELIA_USDA_INDEX_READY records=%d bytes=%d"%(sum(x["records"] for x in releases),output.stat().st_size),flush=True)

if __name__=="__main__":
    build(sys.argv[1])
