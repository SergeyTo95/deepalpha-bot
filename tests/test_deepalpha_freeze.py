from datetime import datetime, timezone
from hashlib import sha256
import json
import shutil
import subprocess

import pytest

from desktop.deepalpha_freeze import run, verify_receipt
from test_deepalpha_eval_strict import NOW, FREEZE
from test_deepalpha_replay import inputs


def encode(obj):
    return json.dumps(obj, sort_keys=True).encode()


def stamp(raw):
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def archive():
    manifest, rows = inputs(3)
    models = {"current":"baseline-v1", "candidate":"candidate-v1"}
    protocol = "frozen-test-packet-v1"
    cohort = encode({"cohort":manifest, "models":models, "evidence_protocol":protocol})
    outcomes = [{"event_id": row["event_id"], "resolution": row.pop("resolution")} for row in rows]
    batch = {"manifest_sha256": sha256(cohort).hexdigest(),
             "models":models, "evidence_protocol":protocol, "rows":rows}
    return cohort, batch, outcomes


def score(cohort, batch, outcomes, sealed=FREEZE):
    return run(cohort, encode(batch), encode(outcomes),
               registered=stamp("2026-12-14T13:00:00Z"), sealed=stamp(sealed), as_of=NOW)


def test_bound_batch_scores_and_retains_abstentions():
    cohort, batch, outcomes = archive()
    batch["rows"][0]["candidate"] = None
    r = score(cohort, batch, outcomes)
    assert r["all_three_scored"] == 2 and r["market_fallback_scored"] == 3
    assert r["release_decision"] == "manual_only"
    assert r["models"]["current"] == "baseline-v1"


def test_late_and_backdated_seals_rejected():
    cohort, batch, outcomes = archive()
    with pytest.raises(ValueError, match="after a registered deadline"):
        score(cohort, batch, outcomes, "2026-12-15T12:00:01Z")
    with pytest.raises(ValueError, match="outside witnessed collection window"):
        score(cohort, batch, outcomes, "2026-12-15T11:59:59Z")


def test_cannot_swap_manifest_or_put_outcome_in_sealed_packet():
    cohort, batch, outcomes = archive()
    other = json.loads(cohort)
    other["cohort"]["events"][0]["cluster_id"] = "different-cohort"
    with pytest.raises(ValueError, match="different cohort"):
        score(encode(other), batch, outcomes)
    batch["rows"][0]["resolution"] = outcomes[0]["resolution"]
    with pytest.raises(ValueError, match="fields"):
        score(cohort, batch, outcomes)


@pytest.mark.skipif(shutil.which("openssl") is None, reason="OpenSSL not installed")
def test_real_openssl_verify_rejects_tampering_and_untrusted_signer(tmp_path):
    def ssl(*args):
        return subprocess.run(["openssl", *args], cwd=tmp_path, check=True,
                              capture_output=True, timeout=12).stdout
    for name in ("root", "other"):
        ssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
            "-subj", f"/CN={name}", "-keyout", name+".key", "-out", name+".pem")
    ssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=Test TSA",
        "-keyout", "tsa.key", "-out", "tsa.csr")
    (tmp_path / "leaf.cnf").write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=critical,timeStamping\n")
    ssl("x509", "-req", "-in", "tsa.csr", "-CA", "root.pem", "-CAkey", "root.key",
        "-CAcreateserial", "-out", "tsa.pem", "-days", "1", "-extfile", "leaf.cnf")
    (tmp_path / "serial").write_text("01\n")
    (tmp_path / "tsa.cnf").write_text("""[tsa]
default_tsa=server
[server]
serial=serial
crypto_device=builtin
signer_cert=tsa.pem
certs=root.pem
signer_key=tsa.key
signer_digest=sha256
default_policy=1.2.3.4.1
digests=sha256
accuracy=secs:1
clock_precision_digits=0
ordering=yes
tsa_name=yes
ess_cert_id_chain=no
""")
    raw = b"frozen forecast before outcome"
    (tmp_path / "data").write_bytes(raw)
    ssl("ts", "-query", "-data", "data", "-sha256", "-cert", "-out", "query")
    ssl("ts", "-reply", "-config", "tsa.cnf", "-queryfile", "query", "-out", "signed")
    ts = verify_receipt(raw, tmp_path/"signed", tmp_path/"root.pem")
    assert ts.tzinfo is timezone.utc and abs((datetime.now(timezone.utc)-ts).total_seconds()) < 90
    for data, cert in ((raw+b"!", "root.pem"), (raw, "other.pem")):
        with pytest.raises(subprocess.CalledProcessError):
            verify_receipt(data, tmp_path/"signed", tmp_path/cert)


def test_model_revision_cannot_change_after_registration():
    cohort, batch, outcomes = archive()
    batch["models"]["candidate"] = "new-version"
    with pytest.raises(ValueError, match="match preregistration"):
        score(cohort, batch, outcomes)
