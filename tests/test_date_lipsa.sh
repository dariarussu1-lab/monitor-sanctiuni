#!/bin/sh
# Datele lipsă din fișe (date_lipsa.py): pe o copie temporară a registrului, fără rețea.
set -e
D=$(cd "$(dirname "$0")" && pwd); R=$(dirname "$D"); T=$(mktemp -d)
mkdir -p $T/site $T/state $T/data; cp -r $R/site/continut $T/site/; cp $R/site/entitati.json $T/site/; cp $R/persons.json $T/; cp -r $R/data/persons $R/data/persoane_auto.json $T/data/
# fixtura e despre Guzun: golurile lui se refac în copie (în registrul real pot fi deja completate)
python3 -c "import json,sys;f=sys.argv[1];d=json.load(open(f));[d.pop(k,None) for k in ('birth_date','birth_place','regimuri_extra')];json.dump(d,open(f,'w'),ensure_ascii=False)" $T/data/persons/18-chiril-guzun.json
export NOI_SITE=$T/site NOI_ROOT=$T MONITOR_OUTBOX=$T/out ANTHROPIC_API_KEY=
python3 -I $R/date_lipsa.py --config $R/config.json --ftm $D/fixtures/date_lipsa_ftm.json --fara-retea --dry-run > $T/log.txt
python3 -I - "$T" <<'PY'
import json, os, sys
T = sys.argv[1]
st = json.load(open(os.path.join(T, "state", "date_lipsa.json"), encoding="utf-8"))
toks = {p["rec"]["camp"]: t for t, p in st["propuneri"].items() if p["rec"]["id"] == "18-chiril-guzun"}
json.dump(toks, open(os.path.join(T, "toks.json"), "w"))
PY
TOK_D=$(python3 -c "import json;print(json.load(open('$T/toks.json')).get('data_nasterii',''))")
TOK_R=$(python3 -c "import json;print(json.load(open('$T/toks.json')).get('regim',''))")
TOK_L=$(python3 -c "import json;print(json.load(open('$T/toks.json')).get('loc_nasterii',''))")
python3 -I $R/date_lipsa.py --config $R/config.json --aplica "$TOK_D" a test >> $T/log.txt
python3 -I $R/date_lipsa.py --config $R/config.json --aplica "$TOK_R" a test >> $T/log.txt
python3 -I $R/date_lipsa.py --config $R/config.json --aplica "$TOK_L" r test >> $T/log.txt
python3 -I $R/date_lipsa.py --config $R/config.json --ftm $D/fixtures/date_lipsa_ftm.json --fara-retea --dry-run >> $T/log.txt
python3 -I - "$T" <<'PY'
import json, os, sys
T = sys.argv[1]
log = open(os.path.join(T, "log.txt"), encoding="utf-8").read()
st = json.load(open(os.path.join(T, "state", "date_lipsa.json"), encoding="utf-8"))
p = json.load(open(os.path.join(T, "data", "persons", "18-chiril-guzun.json"), encoding="utf-8"))
bio = json.load(open(os.path.join(T, "site", "continut", "biografii.json"), encoding="utf-8"))["18-chiril-guzun"]
camps = sorted(x["rec"]["camp"] for x in st["propuneri"].values())
fail = 0
def check(what, ok):
    global fail
    fail += not ok
    print(("✓ " if ok else "✗ ") + what)
check("propune data nașterii, locul nașterii și regimul Ucrainei pentru Guzun (OpenSanctions)", {"data_nasterii", "loc_nasterii", "regim"} <= set(camps))
check("nu propune regimul UE (deja pe profil)", not any(x["rec"].get("valoare") == "UE" for x in st["propuneri"].values()))
check("persoana din afara registrului nu e atinsă", "Popescu" not in log)
check("butoanele Aprob / Resping", "[✅ Aprob] [❌ Resping]" in log)
check("aprobat → data nașterii pe profil", p.get("birth_date") == "14.03.1979")
check("aprobat → regimul Ucrainei ca insignă + eveniment în biografie", "Ucraina (CNSA)" in p.get("regimuri_extra", [])
      and any("Ucraina" in b["text"] for b in bio))
check("respins → locul nașterii nu e scris și nu mai e propus", not p.get("birth_place") and log.count("Chișinău</b>") == 1)
check("fără adrese/telefoane în propuneri", "str." not in log and "+373" not in log)
sys.exit(1 if fail else 0)
PY
rm -rf $T
