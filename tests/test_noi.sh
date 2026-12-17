#!/bin/sh
# Căutarea zilnică de sancționați noi (noi_sanctionati.py): pe o copie temporară a registrului, fără rețea.
set -e
D=$(cd "$(dirname "$0")" && pwd); R=$(dirname "$D"); T=$(mktemp -d)
mkdir -p $T/site $T/state; cp -r $R/site/continut $T/site/; cp $R/persons.json $T/; cp -r $R/data $T/data
export NOI_SITE=$T/site NOI_ROOT=$T MONITOR_OUTBOX=$T/out ANTHROPIC_API_KEY=
python3 -I $R/noi_sanctionati.py --config $R/config.json --sursa $D/fixtures/noi_ftm.json --dry-run > $T/log.txt
python3 -I $R/noi_sanctionati.py --config $R/config.json --aplica p900002 a test >> $T/log.txt
python3 -I $R/noi_sanctionati.py --config $R/config.json --aplica p900001 r test >> $T/log.txt
python3 -I $R/noi_sanctionati.py --config $R/config.json --sursa $D/fixtures/noi_ftm.json --dry-run >> $T/log.txt
python3 -I - "$T" "$R" <<'PY'
import json, os, sys
T = sys.argv[1]
log = open(os.path.join(T, "log.txt"), encoding="utf-8").read()
st = json.load(open(os.path.join(T, "state", "noi_sanctionati.json"), encoding="utf-8"))
meta = json.load(open(os.path.join(T, "site", "continut", "meta.json"), encoding="utf-8"))
pers = json.load(open(os.path.join(T, "persons.json"), encoding="utf-8"))
fail = 0
def check(what, ok):
    global fail
    fail += not ok
    print(("✓ " if ok else "✗ ") + what)
check("propune cetățeanul RM nou și firma RM (2 propuneri)", len(st["propuneri"]) == 2)
check("Alina Samson (deja în registru) nu e propusă", "Samson" not in json.dumps([p["rec"]["nume"] for p in st["propuneri"].values()]))
check("născutul în RSS Moldovenească cu cetățenie rusă nu e propus", "Ivanov" not in log)
check("contra-sancțiunile Rusiei (Maia Sandu) nu sunt propuse", "Sandu" not in log)
check("textul propunerii: cetățean RM, născut, sancționat de, conectat cu", all(x in log for x in
      ("A fost identificat cetățeanul RM", "născut la 02.03.1971", "sancționat de <b>Uniunea Europeană</b>", "Este conectat cu următoarele")))
check("butoanele Aprob / Resping", "[✅ Aprob] [❌ Resping]" in log)
rid = st["aprobate"].get("NK-ion", "")
urm = max(c["n"] for c in json.load(open(os.path.join(sys.argv[2], "site", "continut", "meta.json"), encoding="utf-8"))) + 1
check("aprobat → fișa următoare (%d) în registrul principal" % urm, rid.startswith("%02d-" % urm) and any(c["id"] == rid for c in meta))
check("aprobat → fișa HTML + biografie + monitorizare", os.path.exists(os.path.join(T, "site", "continut", "fise", rid + ".html"))
      and rid in json.load(open(os.path.join(T, "site", "continut", "biografii.json"), encoding="utf-8"))
      and any(p["id"] == rid for p in pers))
check("sancționat ISTORIC (sancțiune încheiată) nu e propus, doar activii", "Vechiul" not in log and "VECHIUL" not in log and len(st["vazute"]) >= 1)
check("respins → nu mai e propus", "NK-firma" in st["respinse"] and log.count("<b>Alfa Trans SRL</b>") == 1)
check("după aprobare nu se mai propune nimic", st["ramase"] == 0)
sys.exit(1 if fail else 0)
PY
rm -rf $T
