"""Journal Supabase : ecriture reelle (faux serveur), isolation des pannes, pas de fuite de cle."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import supabase_log


class _Faux(BaseHTTPRequestHandler):
    recus: list = []
    statut = 201
    refus = None  # (colonne, code, corps) : refuse une fois, puis accepte

    def do_POST(self):  # noqa: N802
        taille = int(self.headers.get("Content-Length", 0))
        _Faux.recus.append({
            "chemin": self.path,
            "cle": self.headers.get("apikey"),
            "auth": self.headers.get("Authorization"),
            "corps": json.loads(self.rfile.read(taille).decode("utf-8")),
        })
        if _Faux.refus:
            colonne, code, corps = _Faux.refus
            _Faux.refus = None
            self.send_response(code)
            self.end_headers()
            self.wfile.write(corps.encode("utf-8"))
            return
        self.send_response(_Faux.statut)
        self.end_headers()
        self.wfile.write(b'{"message":"refuse"}' if _Faux.statut >= 400 else b"")

    def log_message(self, *a):
        pass


@pytest.fixture()
def faux(monkeypatch):
    _Faux.recus, _Faux.statut, _Faux.refus = [], 201, None
    srv = HTTPServer(("127.0.0.1", 0), _Faux)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("SUPABASE_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("SUPABASE_KEY", "CLE-SECRETE-XYZ")
    yield _Faux
    srv.shutdown()


def _attendre(cond, delai=3.0):
    fin = time.time() + delai
    while time.time() < fin:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_inactif_sans_variables(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    assert supabase_log.disponible() is False
    assert supabase_log.enregistrer_echange("s1", "salut", "bonjour") is False


def test_un_echange_arrive_dans_la_table_messages(faux):
    assert supabase_log.enregistrer_echange("212600000000", "Combien un logo ?", "50 €")
    assert _attendre(lambda: faux.recus)
    recu = faux.recus[-1]
    assert recu["chemin"] == "/rest/v1/messages"
    assert recu["corps"] == {"numero": "212600000000", "message": "Combien un logo ?", "reponse_aya": "50 €"}
    assert recu["cle"] == "CLE-SECRETE-XYZ" and recu["auth"] == "Bearer CLE-SECRETE-XYZ"


def test_une_connaissance_va_dans_sa_table(faux):
    assert supabase_log.enregistrer_connaissance("Vous livrez ?", "En ligne partout", "admin-fr")
    assert _attendre(lambda: any(r["chemin"].endswith("/connaissances") for r in faux.recus))


def test_un_refus_est_note_sans_planter(faux):
    faux.statut = 401
    supabase_log.enregistrer_echange("s2", "a", "b")
    assert _attendre(lambda: "HTTP 401" in supabase_log.etat()["derniere_erreur"])


def test_etat_ne_montre_jamais_la_cle(faux):
    supabase_log.enregistrer_echange("s3", "a", "b")
    _attendre(lambda: faux.recus)
    assert "CLE-SECRETE-XYZ" not in json.dumps(supabase_log.etat())


def test_chat_repond_meme_si_supabase_est_en_panne(monkeypatch):
    """Adresse injoignable : le client recoit quand meme sa reponse."""
    from fastapi.testclient import TestClient
    import app as A

    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("SUPABASE_KEY", "x")
    rep = TestClient(A.app).post(
        "/api/chat", json={"message": "Combien coûte un logo ?", "session_id": "panne-sb", "lang": "fr"}
    )
    assert rep.status_code == 200 and "50" in rep.json()["reply"]


def test_health_expose_l_etat_supabase_sans_secret():
    from fastapi.testclient import TestClient
    import app as A

    client = TestClient(A.app)
    assert "supabase" not in client.get("/api/health").json()
    A.ADMIN_PIN = "8642"
    client.post("/api/admin/pin", json={"pin": "8642"})
    etat = client.get("/api/health").json()
    assert "supabase" in etat and "configure" in etat["supabase"]


def test_colonne_absente_la_ligne_passe_quand_meme(faux):
    """PGRST204 : une colonne inconnue ne doit pas perdre l'echange."""
    faux.refus = ("message", 400,
                  '{"code":"PGRST204","message":"Could not find the \'message\' column of \'messages\'"}')
    supabase_log.enregistrer_echange("s4", "a", "b")
    assert _attendre(lambda: len(faux.recus) >= 2, delai=4)
    second = faux.recus[-1]["corps"]
    assert "message" not in second
    assert second.get("numero") == "s4" and second.get("reponse_aya") == "b"


def test_nom_de_colonne_extrait_de_l_erreur():
    corps = '{"code":"PGRST204","message":"Could not find the \'numéro\' column of \'messages\'"}'
    assert supabase_log._colonne_manquante(corps) == "numéro"
    assert supabase_log._colonne_manquante("rien") == ""
