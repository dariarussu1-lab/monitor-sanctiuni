"""Test offline pentru sterge_postare.py: un bot fals, fără rețea."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import sterge_postare as sp  # noqa: E402

fail = 0


def check(what, got, want):
    global fail
    ok = got == want
    fail += not ok
    print(("✓ " if ok else "✗ ") + what + ("" if ok else f": am primit {got}, așteptam {want}"))


class FakeBot:
    def __init__(self, msgs):
        self.msgs, self.calls, self.n = dict(msgs), [], 1000

    def api(self, method, p):
        self.calls.append((method, p.get("chat_id"), p.get("message_id")))
        if method == "forwardMessage":
            t = self.msgs.get(p["message_id"])
            if t is None:
                self.last_error = "400: message to forward not found"
                return None
            self.n += 1
            return {"message_id": self.n, "caption": t}
        if method == "deleteMessage":
            if str(p["chat_id"]) == "-1001":
                return self.msgs.pop(p["message_id"], None) is not None
            return True
        return None


cfg = {"telegram_chat_id": -1001, "admin_chat_id": -1002}
check("cerere: fragment și link", sp.parse_request("contine: litigiul dintre două mitropolii\nid: https://t.me/c/4449657286/57"),
      {"contine": "litigiul dintre două mitropolii", "id": 57})
msgs = {i: f"Sancțiuni RM {i}: Ilan Șor, dosar" for i in range(20, 60)}  # primele mesaje (2–19) șterse demult
del msgs[30]  # o postare ștearsă mai demult: gaură
msgs[57] = "Sancțiuni RM: O instanță a pronunțat o hotărâre în litigiul dintre două mitropolii moldovenești"
b = FakeBot(msgs)
ok, msg = sp.run({"contine": "litigiul dintre două mitropolii", "id": None}, cfg, {}, b)
check("fără număr, fără evidență: găsește și șterge doar postarea cu fragmentul", (ok, 57 in b.msgs, 56 in b.msgs, 58 in b.msgs),
      (True, False, True, True))
check("fiecare copie din ciorne e ștearsă", b.n - 1000, sum(1 for c in b.calls if c[0] == "deleteMessage" and str(c[1]) == "-1002"))
b = FakeBot(msgs)
ok, msg = sp.run({"contine": "litigiul dintre două mitropolii", "id": 40}, cfg, {}, b)
check("numărul dat nu conține fragmentul: nu șterge nimic", (ok, 40 in b.msgs), (False, True))
b = FakeBot({**msgs, 57: "text mitropolii"})
ok, _ = sp.run({"contine": "Ilan", "id": None}, cfg, {"postari_canal": [{"id": 55}]}, b)
check("fragment prea scurt: refuză", ok, False)
ok, _ = sp.run({"contine": "Ilan Șor, dosar", "id": None}, cfg, {"postari_canal": [{"id": 55}]}, b)
check("cel mult 3 mesaje șterse pe cerere", sum(1 for c in b.calls if c[0] == "deleteMessage" and str(c[1]) == "-1001"), 3)
print("TOATE TESTELE AU TRECUT" if not fail else f"{fail} TESTE AU EȘUAT")
sys.exit(1 if fail else 0)
