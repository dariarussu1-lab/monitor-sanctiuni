#!/usr/bin/env python3
"""Extrage persoanele din registrul SSOT (Registru_OSINT_2026_SSOT_final.html)
și generează:
  - persons.json      : lista urmărită de monitor.py (nume + variante nominale)
  - data/persons/*.json : câte un fișier per persoană, gata pentru site (fără HTML-ul fișei)
  - data/sources.json : indexul surselor din registru

Utilizare:
    python3 extract_registry.py /cale/Registru_OSINT_2026_SSOT_final.html [--out .]

Variantele nominale se completează din câmpul „Variante nominale” al fișei
și din ALIAS_EXTRA (transliterări folosite de listele UE/OFAC/UK/Canada).
Variantele adăugate manual în persons.json se păstrează la o nouă rulare.
"""
import argparse
import json
import os
import re
import unicodedata

# Transliterări uzuale în listele internaționale de sancțiuni și în presa rusă/engleză.
ALIAS_EXTRA = {
    1: ["Ilan Shor", "Илан Шор", "Ilan Mironovich Shor"],
    2: ["Arina Korshikova", "Арина Коршикова"],
    3: ["Maria Albot", "Мария Албот"],
    4: ["Ilya Uzun", "Илья Узун"],
    5: ["Evgenia Gutsul", "Yevgenia Gutsul", "Evghenia Gutul", "Евгения Гуцул"],
    6: ["Marina Tauber", "Марина Таубер"],
    7: ["Irina Vlah", "Irina Vlakh", "Ирина Влах"],
    8: ["Mikhail Vlakh", "Михаил Влах"],
    9: ["Victoria Furtuna", "Viktoria Furtuna", "Виктория Фуртунэ", "Виктория Фуртуна"],
    10: ["Nelli Parutenko", "Нелли Парутенко"],
    11: ["Dmitri Buimistru", "Dmitry Buimistru", "Дмитрий Буймистру"],
    12: ["Dumitru Chitoroaga", "Dmitri Kitoroage", "Дмитрий Китороагэ"],
    13: ["Yuri Kuznetsov", "Iurii Cuznetov", "Юрий Кузнецов"],
    14: ["Alexei Lungu", "Alexey Lungu", "Алексей Лунгу"],
    15: ["Gheorghe Cavcaliuc", "Georgi Kavkaliuk", "Георгий Кавкалюк"],
    16: ["Alexandr Nesterovschi", "Aleksandr Nesterovsky", "Александр Нестеровский"],
    17: ["Vladimir Plahotniuc", "Vladimir Plakhotniuk", "Владимир Плахотнюк"],
    18: ["Chiril Guzun", "Kirill Guzun", "Кирилл Гузун"],
    19: ["Victor Petrov", "Viktor Petrov", "Виктор Петров"],
    20: ["Grigorii Karamalak", "Григорий Карамалак"],
    21: ["Anatoli Prizenko", "Anatoly Prizenko", "Анатолий Призенко"],
    22: ["Alexandru Beschieru", "Aleksandr Beskieru", "Александр Бескиеру"],
    23: ["Vadim Grozavu", "Вадим Грозаву"],
    24: ["Irina Lozovan", "Ирина Лозован"],
    25: ["Natalia Parasca", "Natalya Paraska", "Наталья Параска"],
    26: ["Iurie Neculiti", "Yuri Nekulitsa", "Юрий Некулицэ"],
    27: ["Ivan Neculiti", "Ivan Nekulitsa", "Иван Некулицэ"],
    28: ["Alina Juc", "Alina Zhuk", "Алина Жук"],
    30: ["Iuri Vitneanski", "Yuri Vitnyansky", "Юрий Витнянский"],
    31: ["Ruslan Garbali", "Ruslan Garbaly", "Руслан Гарбалы"],
    32: ["Veaceslav Valico", "Vyacheslav Valiko", "Вячеслав Валико"],
}

# Nume foarte frecvente: în știri se cer și cuvinte de context, ca să reducem alarmele false.
CONTEXT_REQUIRED = {
    19: ["gagauz", "găgăuz", "гагауз", "renaștere", "renastere", "возрождение", "comrat", "комрат"],
    13: ["gagauz", "găgăuz", "гагауз", "sanc", "санкц", "șor", "шор"],
}


def grab(src, name):
    marker = "const " + name + "="
    i = src.find(marker)
    if i < 0:
        raise SystemExit(f"Nu găsesc {name} în registru")
    return json.JSONDecoder().raw_decode(src[i + len(marker):])[0]


def field(search, label, stop_labels):
    """Extrage textul dintre o etichetă și următoarea etichetă din tabelul de identificare."""
    i = search.find(label)
    if i < 0:
        return None
    rest = search[i + len(label):]
    end = len(rest)
    for s in stop_labels:
        j = rest.find(s)
        if 0 <= j < end:
            end = j
    val = rest[:end].strip(" :·")
    return val[:200] or None


STOP = ["Data nașterii", "Locul nașterii", "Cetățeni", "Activitate", "Domeniul", "Entități",
        "Surse:", "OpenSanctions", "OFAC", "Canada Gazette", "Reuters", "Decizia", "Regulamentul",
        "Nume în limba", "Alias", "UE 20", "1.2.", "2.2.", "Funcți", "Ocupați"]


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("registry")
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
    a = ap.parse_args()

    src = open(a.registry, encoding="utf-8").read()
    meta = grab(src, "META")
    sources = grab(src, "SOURCES")

    persons_path = os.path.join(a.out, "persons.json")
    old = {}
    if os.path.exists(persons_path):
        for p in json.load(open(persons_path, encoding="utf-8")):
            old[p["n"]] = p

    persons, site_dir = [], os.path.join(a.out, "data", "persons")
    os.makedirs(site_dir, exist_ok=True)
    for m in meta:
        n, name, s = m["n"], m["name"], m.get("search", "")
        variants = [name]
        raw = field(s, "Variante nominale", STOP)
        if raw:
            variants += [v.strip() for v in re.split(r"[,;]", raw) if 2 < len(v.strip()) < 60]
        variants += ALIAS_EXTRA.get(n, [])
        variants += old.get(n, {}).get("variants", [])
        seen, uniq = set(), []
        for v in variants:
            k = v.lower()
            if k not in seen:
                seen.add(k)
                uniq.append(v)
        rec = {
            "n": n,
            "id": f"{n:02d}-{slug(name)}",
            "name": name,
            "variants": uniq,
            "context_required": old.get(n, {}).get("context_required", CONTEXT_REQUIRED.get(n, [])),
        }
        persons.append(rec)

        site = {
            "n": n,
            "id": rec["id"],
            "name": name,
            "variants": uniq,
            "category": m.get("cat"),
            "summary": m.get("summary"),
            "birth_date": field(s, "Data nașterii", STOP),
            "citizenship": field(s, "Cetățenie", STOP) or field(s, "Cetățenia", STOP),
            "stats": {"links": m.get("links"), "sections": m.get("sections"), "images": m.get("images")},
            "sources": [x["url"] for x in sources if str(n) in [str(d) for d in x.get("docs", [])]],
            "registry_edition": "30.11.2026",
        }
        with open(os.path.join(site_dir, rec["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(site, f, ensure_ascii=False, indent=2)

    with open(persons_path, "w", encoding="utf-8") as f:
        json.dump(persons, f, ensure_ascii=False, indent=2)
    with open(os.path.join(a.out, "data", "sources.json"), "w", encoding="utf-8") as f:
        json.dump(sources, f, ensure_ascii=False, indent=1)
    print(f"{len(persons)} persoane → {persons_path}; fișiere site → {site_dir}; {len(sources)} surse")


if __name__ == "__main__":
    main()
