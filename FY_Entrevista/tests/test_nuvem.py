"""Sincronização com o dashboard do RH (sync_nuvem): privacidade, só o que mudou, presença e falhas."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402

import sistema  # noqa: E402
import sync_nuvem as sn  # noqa: E402

CFG = {"ddd_padrao": "81", "aparelhos": [{"nome": "Aparelho 1", "limite_dia": 30}],
       "nuvem_url": "https://exemplo.supabase.co", "nuvem_chave": "pub", "nuvem_senha": "s" * 32,
       "nuvem_segredo": "segredo-de-teste"}


_ORIGINAL = {}


def setUpModule():  # testes não mexem nos arquivos reais (candidatos/..., config)
    _ORIGINAL.update(PASTA=config.PASTA, ARQUIVO=config.ARQUIVO)
    config.PASTA = Path(tempfile.mkdtemp())
    config.ARQUIVO = config.PASTA / "config_entrevista.json"


def tearDownModule():
    config.PASTA, config.ARQUIVO = _ORIGINAL["PASTA"], _ORIGINAL["ARQUIVO"]


def linha(nome="maria da silva", tel="(81) 98765-4321", status="ENVIADO", origem="InfoJobs",
          env="09/12/2026 10:15", ent="10/12/2026", ap="Aparelho 1", n=2):
    return {"NOME": nome, "TELEFONE": tel, "ORIGEM": origem, "STATUS": status, "ENVIADO_EM": env,
            "ULTIMA_RESPOSTA": "oi, tudo bem? meu cpf é 123", "OBS": "obs pessoal", "DATA_ENTREVISTA": ent,
            "APARELHO": ap, "_linha": n}


class TestRegistro(unittest.TestCase):
    def test_nao_sobe_telefone_nem_conversa(self):
        r = sn.registro(linha(), CFG, "x")
        texto = json.dumps(r)
        self.assertNotIn("98765", texto)
        self.assertNotIn("cpf", texto)
        self.assertNotIn("obs pessoal", texto)
        self.assertEqual(r["fone_final"], "4321")
        self.assertEqual(r["primeiro_nome"], "Maria")
        self.assertRegex(r["id"], r"^[0-9a-f]{32}$")

    def test_id_estavel_e_depende_do_segredo(self):
        a = sn.registro(linha(tel="81987654321"), CFG, "x")["id"]
        b = sn.registro(linha(tel="(81) 98765-4321"), CFG, "x")["id"]
        c = sn.registro(linha(), CFG, "outro")["id"]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_fila_e_removidos_nao_sobem(self):
        for st in ("", "NOVO", "REMOVIDO", "REPETIDO"):
            self.assertIsNone(sn.registro(linha(status=st), CFG, "x"))
        self.assertIsNone(sn.registro(linha(tel="123"), CFG, "x"))

    def test_datas_e_respondeu(self):
        r = sn.registro(linha(status="CONFIRMADO"), CFG, "x")
        self.assertTrue(r["enviado_em"].startswith("2026-12-09T10:15:00"))
        self.assertEqual(r["data_entrevista"], "2026-12-10")
        self.assertTrue(r["respondeu"])
        self.assertFalse(sn.registro(linha(), CFG, "x")["respondeu"])
        self.assertIsNone(sn.para_iso("lixo"))

    def test_so_o_que_mudou(self):
        r1, r2 = sn.registro(linha(), CFG, "x"), sn.registro(linha(tel="81911112222"), CFG, "x")
        enviados = {r1["id"]: sn.assinatura(r1)}
        self.assertEqual(sn.mudados([r1, r2], enviados), [r2])
        r1b = dict(r1, status="CONFIRMADO")
        self.assertEqual(sn.mudados([r1b], enviados), [r1b])


class FakePlanilha:
    def __init__(self, linhas):
        self._l = linhas

    def linhas(self, forcar=False):
        return [dict(d) for d in self._l]


class FakeApp:
    def __init__(self, linhas):
        self.cfg = dict(CFG)
        self.planilha = FakePlanilha(linhas)
        self.presencas = sn.Presencas()
        self.logs = []

    def log(self, m):
        self.logs.append(m)


class TestSincronizador(unittest.TestCase):
    def setUp(self):
        for f in ("candidatos/nuvem.json", "candidatos/presenca.json"):
            config.caminho(f).unlink(missing_ok=True)

    def test_manda_so_mudancas_e_recebe_presenca(self):
        app = FakeApp([linha(), linha(tel="81911112222", n=3)])
        chamadas = []
        id1 = sn.id_candidato("5581987654321", CFG["nuvem_segredo"])

        def falso(url, chave, corpo, timeout=20):
            chamadas.append(corpo)
            pres = [{"id": id1, "valor": "VEIO", "marcado_em": "2026-12-10T15:00:00-03:00"}] if len(chamadas) == 1 else []
            return {"ok": True, "agora": "2026-12-10T15:01:00+00:00", "presencas": pres}
        s = sn.Sincronizador(app)
        with mock.patch.object(sn, "chamar", falso):
            self.assertTrue(s.uma_vez())
            self.assertEqual(len(chamadas[0]["p_candidatos"]), 2)
            self.assertEqual(app.presencas.valor("5581987654321"), "VEIO")  # marcada no dashboard
            self.assertTrue(s.uma_vez())  # nada mudou: só o "estou ligado"
            self.assertEqual(chamadas[1]["p_candidatos"], [])
            self.assertEqual(chamadas[1]["p_desde"], "2026-12-10T15:01:00+00:00")
            app.planilha._l[0]["STATUS"] = "CONFIRMADO"
            app.presencas.marcar("5581911112222", "FALTOU")  # marcada no app
            s.uma_vez()
            self.assertEqual([c["status"] for c in chamadas[2]["p_candidatos"]], ["CONFIRMADO"])
            self.assertEqual([p["valor"] for p in chamadas[2]["p_presencas"]], ["FALTOU"])
            s.uma_vez()
            self.assertEqual(chamadas[3]["p_presencas"], [])  # já subiu

    def test_sem_internet_nao_derruba_e_avisa_uma_vez(self):
        app = FakeApp([linha()])
        s = sn.Sincronizador(app)

        def cai(*a, **k):
            raise sn.ErroNuvem("sem conexão com a nuvem (teste)")
        with mock.patch.object(sn, "chamar", cai):
            self.assertFalse(s.uma_vez())
            self.assertFalse(s.uma_vez())
        self.assertIn("⚠", s.situacao)
        self.assertEqual(len(app.logs), 1)
        with mock.patch.object(sn, "chamar", lambda *a, **k: {"ok": True, "presencas": []}):
            self.assertTrue(s.uma_vez())  # voltou: manda o que ficou pendente
        self.assertIn("✓", s.situacao)

    def test_erro_inesperado_tambem_nao_derruba(self):
        app = FakeApp([linha()])
        app.planilha.linhas = lambda forcar=False: 1 / 0
        self.assertFalse(sn.Sincronizador(app).uma_vez())

    def test_presenca_mais_nova_vence(self):
        p = sn.Presencas()
        p.marcar("5581900000000", "VEIO", "2026-12-10T16:00:00-03:00")
        idp = sn.id_candidato("5581900000000", "k")
        n = p.aplicar_remotas([{"id": idp, "valor": "FALTOU", "marcado_em": "2026-12-10T15:00:00-03:00"}],
                              {idp: "5581900000000"})
        self.assertEqual((n, p.valor("5581900000000")), (0, "VEIO"))
        p.aplicar_remotas([{"id": idp, "valor": "FALTOU", "marcado_em": "2026-12-10T17:00:00-03:00"}],
                          {idp: "5581900000000"})
        self.assertEqual(p.valor("5581900000000"), "FALTOU")
        self.assertFalse(p.marcar("5581900000000", "TALVEZ"))


class TestChamar(unittest.TestCase):
    def test_exige_https(self):
        with self.assertRaises(sn.ErroNuvem):
            sn.chamar("http://inseguro", "k", {})

    def test_sem_rede_vira_erro_curto(self):
        import urllib.error
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(sn.ErroNuvem):
                sn.chamar("https://x.supabase.co", "k", {})


class TestBackup(unittest.TestCase):
    def test_backup_nao_leva_acesso_da_nuvem(self):
        import zipfile
        config.ARQUIVO.write_text(json.dumps(dict(CFG, gemini_chave="g")), encoding="utf-8")
        destino = sistema.fazer_backup(Path(tempfile.mkdtemp()) / "b.zip")
        with zipfile.ZipFile(destino) as z:
            dados = json.loads(z.read("config_entrevista.json"))
        for k in ("nuvem_senha", "nuvem_chave", "gemini_chave"):
            self.assertNotIn(k, dados)
        self.assertIn("nuvem_segredo", dados)  # sem ele os ids mudariam ao restaurar



class TestPeriodoUltimoDia(unittest.TestCase):
    def test_ultimo_dia_pula_fim_de_semana(self):
        from datetime import date
        import aba_relatorio as ar
        hoje = date(2026, 12, 14)  # segunda
        linhas = [{"TELEFONE": "81987654321", "ORIGEM": "InfoJobs", "STATUS": "ENVIADO", "ENVIADO_EM": e}
                  for e in ("11/12/2026 09:00", "12/12/2026 10:00", "12/12/2026 11:00", "14/12/2026 08:00")]
        self.assertEqual(ar.ultimo_dia(linhas, hoje), date(2026, 12, 12))  # sábado, não domingo nem hoje
        self.assertEqual(ar.contar(linhas, "Último dia", hoje)["InfoJobs"]["total"], 2)
        self.assertIsNone(ar.ultimo_dia([], hoje))


class TestProjetoAntigo(unittest.TestCase):
    def test_troca_projeto_antigo_pelo_novo(self):
        import json
        with open(config.ARQUIVO, "w", encoding="utf-8") as f:
            json.dump({"nuvem_url": "https://qnvernpnlllubwrebcir.supabase.co",
                       "nuvem_chave": "sb_publishable_ALNbw4EhIt7F5jPilyjVEA__9iGYYf6",
                       "nuvem_ativo": False, "_nuvem_embutida": True}, f)
        cfg = config.carregar()
        self.assertEqual(cfg["nuvem_url"], config.NUVEM_EMBUTIDA["nuvem_url"])
        self.assertEqual(cfg["nuvem_chave"], config.NUVEM_EMBUTIDA["nuvem_chave"])
        self.assertFalse(cfg["nuvem_ativo"])  # respeita quem desligou


class TestNuvemEmbutida(unittest.TestCase):
    def test_app_sai_conectado_e_respeita_desligar(self):
        config.ARQUIVO.unlink(missing_ok=True)
        c = config.carregar()
        self.assertTrue(c["nuvem_ativo"])
        self.assertTrue(c["nuvem_url"].startswith("https://"))
        self.assertTrue(c["nuvem_chave"] and c["nuvem_senha"])
        c["nuvem_ativo"] = False
        config.salvar(c)
        self.assertFalse(config.carregar()["nuvem_ativo"])  # desligou na tela: fica desligado

    def test_backup_restaurado_recupera_chave(self):
        config.ARQUIVO.write_text(json.dumps({"nuvem_url": "https://x.supabase.co", "_nuvem_embutida": True}),
                                  encoding="utf-8")
        c = config.carregar()
        self.assertEqual(c["nuvem_chave"], config.NUVEM_EMBUTIDA["nuvem_chave"])


if __name__ == "__main__":
    unittest.main()
