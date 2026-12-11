#!/bin/sh
# Răspunsurile ei din canalul de ciorne (date_lipsa.py --raspuns): pe o copie temporară a registrului, fără rețea și fără Claude.
set -e
D=$(cd "$(dirname "$0")" && pwd); R=$(dirname "$D"); T=$(mktemp -d)
mkdir -p $T/site $T/state $T/data; cp -r $R/site/continut $T/site/; cp $R/site/entitati.json $T/site/; cp $R/persons.json $T/; cp -r $R/data/persons $R/data/persoane_auto.json $T/data/
# Guzun fără data și locul nașterii, fără portret (în copie)
python3 -c "import json,sys;f=sys.argv[1];d=json.load(open(f));[d.pop(k,None) for k in ('birth_date','birth_place')];json.dump(d,open(f,'w'),ensure_ascii=False)" $T/data/persons/18-chiril-guzun.json
rm -f $T/site/continut/portrete/18-chiril-guzun.jpg
export NOI_SITE=$T/site NOI_ROOT=$T MONITOR_OUTBOX=$T/out ANTHROPIC_API_KEY=
C="--config $R/config.json --dry-run"
# 1. cererile „Ajută la fișă” (fără rețea)
python3 -I $R/date_lipsa.py $C --fara-retea > $T/log.txt
LA=$(python3 -c "import json;c=json.load(open('$T/state/date_lipsa.json'))['cereri'];print(next(iter(c)))")
CID=$(python3 -c "import json;c=json.load(open('$T/state/date_lipsa.json'))['cereri'];print(next(iter(c.values()))['id'])")
# 2. fotografie ca răspuns la cerere (subiectul cererii primește portretul / sigla)
RASPUNS_MSG=501 RASPUNS_LA=$LA RASPUNS_TEXT="poza oficială https://exemplu.md/foto" RASPUNS_FOTO=file://$R/site/continut/portrete/01-ilan-sor.jpg \
  python3 -I $R/date_lipsa.py $C --raspuns >> $T/log.txt
# 3. text fără „Reply”, cu numărul fișei: data nașterii + canal Telegram
RASPUNS_MSG=502 RASPUNS_LA= RASPUNS_TEXT="18 data nașterii: 7.4.1970, canalul lui https://t.me/guzun_test" \
  python3 -I $R/date_lipsa.py $C --raspuns >> $T/log.txt
# 4. același mesaj încă o dată (Telegram îl poate trimite de două ori): nimic nou
RASPUNS_MSG=502 RASPUNS_LA= RASPUNS_TEXT="18 data nașterii: 7.4.1970" python3 -I $R/date_lipsa.py $C --raspuns >> $T/log.txt
# 5. nu se știe despre cine e
RASPUNS_MSG=503 RASPUNS_LA=99999 RASPUNS_TEXT="ceva fără subiect" python3 -I $R/date_lipsa.py $C --raspuns >> $T/log.txt
# 6. aprobările
python3 -I $R/date_lipsa.py $C --aplica p70005010 a test >> $T/log.txt
python3 -I $R/date_lipsa.py $C --aplica p70005020 a test >> $T/log.txt
python3 -I $R/date_lipsa.py $C --aplica p70005021 a test >> $T/log.txt
# 7. îmbinarea cu o stare mai nouă păstrează propunerile p7…
cp $T/state/date_lipsa.json $T/nou.json
python3 -c "import json,sys;f=sys.argv[1];d=json.load(open(f));d['propuneri']={k:v for k,v in d['propuneri'].items() if not k.startswith('p7')};d['raspunsuri']=[];json.dump(d,open(f,'w'))" $T/state/date_lipsa.json
python3 -I $R/date_lipsa.py $C --imbina $T/nou.json
python3 -I - "$T" "$CID" <<'PY'
import json, os, sys
T, cid = sys.argv[1], sys.argv[2]
log = open(os.path.join(T, "log.txt"), encoding="utf-8").read()
st = json.load(open(os.path.join(T, "state", "date_lipsa.json"), encoding="utf-8"))
p = json.load(open(os.path.join(T, "data", "persons", "18-chiril-guzun.json"), encoding="utf-8"))
ct = json.load(open(os.path.join(T, "site", "continut", "conturi.json"), encoding="utf-8")).get("18-chiril-guzun", {})
pr = st["propuneri"]
fail = 0
def check(what, ok):
    global fail
    fail += not ok
    print(("✓ " if ok else "✗ ") + what)
check("mesajele „Ajută la fișă” cu îndemnul de a răspunde", "Ajută la fișă" in log and "Răspunde (Reply) la acest mesaj" in log)
check("fotografia → propunere de portret/siglă pentru subiectul cererii, sub mesajul ei",
      pr.get("p70005010", {}).get("rec", {}).get("camp") in ("portret", "sigla") and pr["p70005010"]["rec"]["id"] == cid
      and "[răspuns la mesajul 501]" in log)
check("linkul din descrierea fotografiei devine sursa ei", pr["p70005010"]["rec"]["url"] == "https://exemplu.md/foto")
check("aprobat → fotografia e pe site", os.path.exists(os.path.join(T, "site", "continut", "portrete", cid + ".jpg")))
check("„18 …” fără Reply → fișa 18; data nașterii aprobată", p.get("birth_date") == "07.04.1970")
check("linkul t.me → cont public, aprobat", any(c.get("url") == "https://t.me/guzun_test" for c in ct.get("conturi", [])))
check("același mesaj de două ori → o singură serie de propuneri", log.count("[răspuns la mesajul 502]") == 2)
check("subiect necunoscut → îi spune cum să răspundă", "Nu știu despre ce fișă" in log)
check("butoanele Aprob / Resping", "[✅ Aprob] [❌ Resping]" in log)
check("îmbinarea păstrează propunerile din răspunsuri", {"p70005010", "p70005020", "p70005021"} <= set(st["propuneri"]) and "502" in st["raspunsuri"])
sys.exit(1 if fail else 0)
PY
rm -rf $T
