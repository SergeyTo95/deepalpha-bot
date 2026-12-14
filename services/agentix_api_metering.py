"""Integer API credit metering. No default prices and no provider calls."""
import json

MILLION=1_000_000
MAX_CREDITS=1_000_000
MAX_PROMPT_TOKENS=32_768
MAX_OUTPUT_TOKENS=1024


class TariffError(ValueError):
    pass


def integer(value,minimum,maximum):
    if type(value) is not int or not minimum<=value<=maximum:
        raise TariffError("invalid_tariff_integer")
    return value


def read_tariff(product):
    """unit_price is the minimum charge; metadata is operator-approved."""
    if product.get("enabled") is not True:
        raise TariffError("tariff_disabled")
    raw=product.get("metadata_json")
    try:
        meta=json.loads(raw) if isinstance(raw,str) else raw
    except (TypeError,ValueError) as exc:
        raise TariffError("tariff_not_approved") from exc
    tariff=meta.get("agentix_metering") if isinstance(meta,dict) else None
    if not isinstance(tariff,dict) or set(tariff)!={"version","input_per_million","output_per_million"}:
        raise TariffError("tariff_not_approved")
    return {"version":integer(tariff["version"],1,2**31-1),
            "input_per_million":integer(tariff["input_per_million"],1,10**9),
            "output_per_million":integer(tariff["output_per_million"],1,10**9),
            "minimum":integer(product.get("unit_price"),1,MAX_CREDITS)}


def credits(tariff,prompt,completion):
    prompt=integer(prompt,0,MAX_PROMPT_TOKENS)
    completion=integer(completion,0,MAX_OUTPUT_TOKENS)
    numerator=prompt*tariff["input_per_million"]+completion*tariff["output_per_million"]
    charge=max(tariff["minimum"],(numerator+MILLION-1)//MILLION)
    return integer(charge,1,MAX_CREDITS)


def quote(product,output_cap):
    tariff=read_tariff(product)
    cap=integer(output_cap,1,MAX_OUTPUT_TOKENS)
    # Conservative maximum, not an assertion about the provider tokenizer.
    return credits(tariff,MAX_PROMPT_TOKENS,cap),{**tariff,"prompt_cap":MAX_PROMPT_TOKENS,"output_cap":cap}


def settle(snapshot,usage,reserved):
    if not isinstance(snapshot,dict) or set(snapshot)!={"version","input_per_million","output_per_million","minimum","prompt_cap","output_cap"}:
        raise TariffError("invalid_tariff_snapshot")
    integer(snapshot["version"],1,2**31-1)
    integer(snapshot["input_per_million"],1,10**9)
    integer(snapshot["output_per_million"],1,10**9)
    integer(snapshot["minimum"],1,MAX_CREDITS)
    integer(snapshot["prompt_cap"],1,MAX_PROMPT_TOKENS)
    integer(snapshot["output_cap"],1,MAX_OUTPUT_TOKENS)
    if not isinstance(usage,dict):
        raise TariffError("invalid_usage")
    prompt=integer(usage.get("prompt_tokens"),0,snapshot["prompt_cap"])
    completion=integer(usage.get("completion_tokens"),0,snapshot["output_cap"])
    total=integer(usage.get("total_tokens"),1,MAX_PROMPT_TOKENS+MAX_OUTPUT_TOKENS)
    if total!=prompt+completion:
        raise TariffError("invalid_usage")
    reserved=integer(reserved,1,MAX_CREDITS)
    expected=credits(snapshot,snapshot["prompt_cap"],snapshot["output_cap"])
    if reserved!=expected:
        raise TariffError("invalid_reservation")
    charged=credits(snapshot,prompt,completion)
    if charged>reserved:
        raise TariffError("reservation_exceeded")
    return charged,reserved-charged
