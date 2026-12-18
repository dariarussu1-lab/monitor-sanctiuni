#!/bin/sh
# Test offline: două rulări pe fișiere locale (v1 = instantaneu, v2 = schimbări).
set -e
D=$(cd "$(dirname "$0")" && pwd); F=$D/fixtures; T=$(mktemp -d)
# testul lucrează doar în folderul temporar: nu atinge dosarele reale (data/) și nici outbox/
export MONITOR_DATA=$T/data MONITOR_OUTBOX=$T/outbox MONITOR_NO_TRANSLATE=1 MONITOR_NO_LINKCHECK=1  # fără rețea: traducerea se testează separat

mk() { sed "s#@V@#$1#g" > $T/config.json <<JSON
{"mode":"digest","footer":"test","sources":[
 {"key":"eu","label":"UE","type":"sanctions_list","parser":"eu_fsf_xml","url":"file://$F/eu_@V@.xml","programme_filter":["MDA"],"expect_min":2},
 {"key":"ofac","label":"OFAC","type":"sanctions_list","parser":"ofac_csv","url":"file://$F/ofac.csv","expect_min":2},
 {"key":"ca","label":"Canada","type":"sanctions_list","parser":"canada_xml","url":"file://$F/canada.xml","programme_filter":["Moldova"]},
 {"key":"news","label":"Știri","type":"rss","url":"file://$T/feed_@V@.xml"},
 {"key":"page","label":"EUR-Lex","type":"page","url":"file://$F/page_@V@.html"},
 {"key":"tg","label":"Telegram","type":"telegram","own_channels":false,"keywords":["sancțiun"],"channels":[{"ch":"canaltest","owner":"05-evghenia-gutul","url":"file://$T/tg_@V@.html"}]}]}
JSON
}
# postările Telegram au ora de acum (altfel ar fi prea vechi și ar fi ignorate)
sed -e "s/@T1@/$(date -u -d '-2 hours' +%Y-%m-%dT%H:%M:%S+00:00)/" -e "s/@T2@/$(date -u -d '-1 hours' +%Y-%m-%dT%H:%M:%S+00:00)/" $F/tg_v2.html > $T/tg_v2.html
cp $F/tg_v1.html $T/tg_v1.html
# știrile din flux au și ele ora de acum (în canal intră doar știrile din ultimele 24 de ore)
sed "s/<pubDate>[^<]*</<pubDate>$(date -u -R -d '-1 hours')</g" $F/feed_v2.xml > $T/feed_v2.xml; cp $F/feed_v1.xml $T/feed_v1.xml
mk v1; python3 -I $D/../monitor.py --config $T/config.json --state $T/state.json --dry-run
echo "=== a doua rulare ==="
mk v2; python3 -I $D/../monitor.py --config $T/config.json --state $T/state.json --dry-run
echo "=== reguli: nume, propuneri, ciornă ==="
python3 -I $D/test_reguli.py
echo "=== buletin lunar: verificarea automată ==="
python3 -I $D/test_buletin.py
echo "=== ștergerea unei postări greșite ==="
python3 -I $D/test_sterge.py
echo "=== căutarea zilnică de sancționați noi ==="
sh $D/test_noi.sh
echo "=== datele lipsă din fișe ==="
sh $D/test_date_lipsa.sh
echo "=== răspunsurile ei din ciorne (poză / link / text) ==="
sh $D/test_raspuns.sh
echo "=== cronologiile: greșeli de logică ==="
python3 -I $D/test_cronologii.py
echo "=== verificarea zilnică fără AI ==="
python3 -I $D/test_verificare.py
rm -rf $T
