import pytest
from desktop.company_tron import TRON_USDT
from desktop.company_tron_receipt import parse_solidity_receipt, _evm_address, TRANSFER_TOPIC
from test_velia_company_tron import CORP, PERSONAL

ID="3"*64

def log(amount=1_740_001):
    return {"address":_evm_address(TRON_USDT),
       "topics":[TRANSFER_TOPIC,"0"*24+_evm_address(PERSONAL),"0"*24+_evm_address(CORP)],
       "data":format(amount,"064x")}

def receipt(logs):
    return {"id":ID,"blockNumber":100,"blockTimeStamp":1_800_000_000_999,
            "receipt":{"result":"SUCCESS"},"log":logs}

def parse(value, tx=ID): return parse_solidity_receipt(value,expected_txid=tx,receiver=CORP)

def test_exact_transfer_log_positions_not_a_derived_hash():
    unrelated={**log(),"address":_evm_address(PERSONAL)}
    rows=parse(receipt([unrelated,log(),log()]))
    assert [r.transfer_index for r in rows]==[1,2]
    assert all(r.amount_atomic==1_740_001 and r.tx_hash==ID and r.block_timestamp==1_800_000_000 for r in rows)

def test_refuses_wrong_hash_failed_receipt_or_oversized_logs():
    r=receipt([log()])
    for v, tx in ((r,"1"*64),({**r,"result":"FAILED"},ID),({**r,"receipt":{}},ID),
                   ({**r,"receipt":{"result":"REVERT"}},ID),({**r,"blockNumber":False},ID),
                   (receipt([log()]*257),ID)):
        with pytest.raises(ValueError):
            parse(v,tx)

def test_spoofed_log_same_fields_wrong_contract_or_topic_not_a_transfer():
    for bad in ({**log(),"address":_evm_address(PERSONAL)},
                {**log(),"topics":["4"*64,*log()["topics"][1:]]},
                {**log(),"topics":[TRANSFER_TOPIC,"0"*24+_evm_address(CORP),"0"*24+_evm_address(PERSONAL)]}):
        assert parse(receipt([bad]))==()

def test_canonical_transfer_malformed_log_never_partially_accepted():
    good=log()
    for bad in ({**good,"data":"12"}, {**good,"topics":good["topics"][:2]},
                {**good,"topics":[TRANSFER_TOPIC,"f"*64,good["topics"][2]]}):
        with pytest.raises(ValueError):
            parse(receipt([good,bad]))

