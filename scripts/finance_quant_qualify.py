"""Manual offline qualification; private datasets stay outside the repository."""
import argparse
import json
from pathlib import Path
from desktop.finance_quant_qualification import qualify


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dataset",required=True,type=Path)
    a=p.parse_args()
    try:
        with a.dataset.open("rb") as f:
            raw=f.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:
            raise ValueError("input_limit")
        result=qualify(json.loads(raw))
        print(json.dumps(result,allow_nan=False,sort_keys=True))
        return 0
    except Exception:
        print(json.dumps({"status":"not_qualified"}))
        return 2


if __name__=="__main__":
    raise SystemExit(main())
