# Monitor de securitate națională: buletin zilnic de securitate națională → Telegram

Buletin zilnic despre securitatea națională a Republicii Moldova, **doar în Telegram, fără site**. Folosește aceleași instrumente ca monitorul de sancțiuni din acest repository: GitHub Actions, memoria în fișiere JSON salvate în git, canalul privat de ciorne cu butoane, programul Cloudflare pentru butoane, cron-job.org pentru pornire și analiza automată de dimineață.

| | |
|---|---|
| **Canal principal** | `-1004449657286`: doar buletinul aprobat |
| **Canal de ciorne** | `-1005878797474`: ciorna cu ✅ Publică / ❌ Respinge, alertele, sursele noi |
| **Bot** | `9234223161`, același ca la monitor (secretul `TELEGRAM_BOT_TOKEN`) |
| **Ora** | 06:30, ora Chișinăului, în fiecare zi |
| **Claude** | `claude-sonnet-5-5` (secretul `ANTHROPIC_API_KEY`), un apel pe zi, rar două |

## Cum funcționează

1. **Colectare.** Fluxurile din `santinela/feeds.txt` și cele aprobate cu butoanele. Rămân articolele cu dată de publicare în ultimele 24 de ore, care menționează Moldova și un termen de securitate (listele din `config.json`). Articolele fără dată și cele publicate deja în buletin sunt excluse.
2. **Alertă de fluxuri.** Doar când se schimbă ceva: fluxuri care nu mai răspund, apoi „funcționează din nou”.
3. **Surse noi.** Un domeniu necunoscut primește un mesaj cu A1–A5 / Respinge (cel mult 5 pe zi). La aprobare, fluxul RSS al site-ului e căutat automat. Dacă nu e găsit, îl adăugați manual în `feeds.txt`.
4. **Redactare.** Claude primește articolele numerotate, cu nivelul sursei (A1–A5, din `site/continut/niveluri_surse.json`, comun cu monitorul). Returnează JSON: subiecte, afirmații legate de articole, evaluarea RAV.
5. **Verificare.** Cel mult 3 subiecte, doar ID-uri de articole reale, RAV complet, maximum 900 de caractere. Linkurile vin numai din articole, deci nu pot fi inventate. Afirmațiile din surse A4/A5 primesc automat „(neconfirmat)”. Dacă verificarea pică, Claude primește motivul și mai încearcă o dată.
6. **Ciornă.** Buletinul, cu imaginea articolului principal deasupra, ajunge în canalul de ciorne.
7. **Publicare.** ✅ Publică: buletinul apare în canalul principal în aproximativ un minut, o singură dată. Articolele lui nu mai intră în buletinele următoare. O ciornă mai veche de 30 de ore nu se mai poate publica.

## Fișiere

| Fișier | Rol |
|---|---|
| `santinela/santinela.py` | Tot programul (biblioteca standard Python; refolosește funcții din `monitor.py`). |
| `santinela/config.json` | Canalele, modelul, limitele și cuvintele-cheie ale filtrului. |
| `santinela/feeds.txt` | Fluxurile RSS permanente, unul pe rând. |
| `santinela/state/ciorne/` | Câte un fișier pe ciornă (textul exact trimis spre aprobare). |
| `santinela/state/decizii/` | Câte un fișier pe decizie (publicat, respins, expirat, A1–A5). |
| `santinela/state/propuneri/` | Sursele noi propuse. |
| `santinela/tests/test_santinela.py` | Teste fără internet; rulează înainte de fiecare buletin și la fiecare PR. |
| `.github/workflows/santinela.yml` | Rularea zilnică (și manuală). |
| `.github/workflows/santinela-aprobare.yml` | Aplicarea unei apăsări de buton. |

## Pornire (o singură dată): vezi [GHID_MONITOR_SECURITATE.md](../GHID_MONITOR_SECURITATE.md), pas cu pas

1. **Butoanele:** în Cloudflare, programul `aprobari-butoane` → **Edit code**, înlocuiți tot cu noul [cloudflare/aprobari-worker.js](../cloudflare/aprobari-worker.js) → **Deploy**. Secretele rămân aceleași; nu trebuie deschis din nou `/porneste`.
2. **Ora:** în cron-job.org, un cronjob nou pentru 06:30 (GHID_MONITOR_SECURITATE.md, pasul 4).
3. **Verificare:** GitHub → Actions → **monitor-securitate** → Run workflow:
   - `test-telegram`: trebuie să apară un mesaj în canalul de ciorne;
   - `ciorna-de-proba`: arată buletinul de azi în jurnalul rulării, fără să trimită nimic. Bun pentru reglarea cuvintelor-cheie;
   - `buletin`: o ciornă adevărată în canalul de ciorne.

## Bine de știut

- **Botul este comun cu monitorul**, deci butoanele Monitorului de securitate merg doar prin programul Cloudflare. Dacă programul e oprit (`/opreste`), apăsările se pierd. Atunci decizia se dă manual: Actions → **monitor-securitate-aprobare** → Run workflow, cu numărul ciornei (`d…`, din mesajul de jurnal sau din `santinela/state/ciorne/`) și `pub` sau `r`.
- **Cuvintele-cheie** (`termeni_moldova`, `termeni_securitate` din `config.json`) se reglează după câteva `ciorna-de-proba`. „Prut”, „Nistru” și „militar” sunt largi și pot aduce știri nerelevante.
- **Anti-duplicarea** se face după adresa articolului, nu după eveniment. O poveste publicată ieri și actualizată azi poate reapărea.
- **Costul Claude:** un buletin are 20–30 de rezumate scurte, deci câțiva cenți pe zi.
