import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json  # noqa: E402
import tempfile  # noqa: E402
from datetime import date, datetime  # noqa: E402

import config  # noqa: E402

config.PASTA_TEXTOS = Path(tempfile.mkdtemp()) / "textos"  # testes não mexem nos textos reais

import lembrete  # noqa: E402

HOJE = date(2026, 12, 9)            # quarta
AMANHA = "10/12/2026"               # quinta
CFG = {"dias_entrevista": {"terca": "14:30", "quinta": "14:30"}, "endereco": "Rua X, 10, sala 1099",
       "recrutador": "Eduardo", "empresa": "FY Soluções", "vaga": "Televendas", "ddd_padrao": "81",
       "horario_envio": "08:00-19:00", "lembrete_ativo": True, "feriados": []}


def linha(n, tel, status, data=AMANHA, nome="Maria Silva", obs=""):
    return {"NOME": nome, "TELEFONE": tel, "STATUS": status, "DATA_ENTREVISTA": data, "OBS": obs, "_linha": n}


class FakePlanilha:
    def __init__(self, linhas):
        self._linhas = linhas
        self.mudancas = []

    def linhas(self, forcar=False):
        return [dict(r) for r in self._linhas]

    def atualizar(self, linha_n, **campos):
        self.mudancas.append((linha_n, campos))
        for r in self._linhas:
            if r["_linha"] == linha_n:
                r.update(campos)


class TestQuemLembrar(unittest.TestCase):
    def test_status(self):
        linhas = [linha(2, "81911110001", "CONFIRMADO"), linha(3, "81911110002", "ENVIADO"),
                  linha(4, "81911110003", "REAGENDAR"), linha(5, "81911110004", "SEM_INTERESSE"),
                  linha(6, "81911110005", "ATENDER"), linha(7, "81911110006", ""),
                  linha(8, "81911110007", "ERRO")]
        r = lembrete.quem_lembrar(linhas, HOJE, CFG, set())
        self.assertEqual([(x["_linha"], t) for x, t in r], [(2, "vespera"), (3, "sem_resposta")])

    def test_sem_resposta_desligado(self):
        linhas = [linha(2, "81911110001", "CONFIRMADO"), linha(3, "81911110002", "ENVIADO")]
        r = lembrete.quem_lembrar(linhas, HOJE, {**CFG, "lembrete_sem_resposta": False}, set())
        self.assertEqual([x["_linha"] for x, _ in r], [2])

    def test_data(self):
        linhas = [linha(2, "81911110001", "CONFIRMADO", data="15/12/2026"),
                  linha(3, "81911110002", "CONFIRMADO", data=""),
                  linha(4, "81911110003", "CONFIRMADO", data="09/12/2026"),
                  linha(5, "81911110004", "CONFIRMADO", data="lixo")]
        self.assertEqual(lembrete.quem_lembrar(linhas, HOJE, CFG, set()), [])
        r = lembrete.quem_lembrar(linhas, HOJE, {**CFG, "lembrete_hoje": True}, set())
        self.assertEqual([(x["_linha"], t) for x, t in r], [(4, "hoje")])

    def test_hoje_so_confirmado(self):
        linhas = [linha(2, "81911110001", "ENVIADO", data="09/12/2026")]
        self.assertEqual(lembrete.quem_lembrar(linhas, HOJE, {**CFG, "lembrete_hoje": True}, set()), [])

    def test_feriado(self):
        linhas = [linha(2, "81911110001", "CONFIRMADO")]
        self.assertEqual(lembrete.quem_lembrar(linhas, HOJE, {**CFG, "feriados": [AMANHA]}, set()), [])

    def test_um_por_telefone(self):
        linhas = [linha(2, "(81) 91111-0001", "CONFIRMADO"), linha(3, "5581911110001", "CONFIRMADO"),
                  linha(4, "81 91111 0001", "ENVIADO"), linha(5, "", "CONFIRMADO")]
        r = lembrete.quem_lembrar(linhas, HOJE, CFG, set())
        self.assertEqual([x["_linha"] for x, _ in r], [2])

    def test_ja_lembrado(self):
        linhas = [linha(2, "81911110001", "CONFIRMADO"), linha(3, "81911110002", "CONFIRMADO")]
        ja = {lembrete.chave("5581911110001", AMANHA, "vespera")}
        r = lembrete.quem_lembrar(linhas, HOJE, CFG, ja)
        self.assertEqual([x["_linha"] for x, _ in r], [3])
        # mesmo telefone, outro tipo (sem_resposta) é outro lembrete
        ja = {lembrete.chave("5581911110001", AMANHA, "sem_resposta")}
        self.assertEqual(len(lembrete.quem_lembrar(linhas, HOJE, CFG, ja)), 2)


class TestHora(unittest.TestCase):
    def h(self, hh, mm, cfg=CFG):
        return lembrete.hora_de_lembrar(cfg, datetime(2026, 12, 9, hh, mm))

    def test_limites(self):
        self.assertFalse(self.h(9, 59))
        self.assertTrue(self.h(10, 0))
        self.assertTrue(self.h(18, 59))
        self.assertFalse(self.h(19, 0))

    def test_desligado_e_config(self):
        self.assertFalse(self.h(12, 0, {**CFG, "lembrete_ativo": False}))
        self.assertFalse(self.h(12, 0, {k: v for k, v in CFG.items() if k != "lembrete_ativo"}))
        self.assertTrue(self.h(8, 30, {**CFG, "lembrete_hora": "08:30"}))
        self.assertTrue(self.h(18, 59, {**CFG, "horario_envio": "bagunça"}))   # sem fim: 19:00
        self.assertFalse(self.h(19, 0, {**CFG, "horario_envio": "bagunça"}))
        self.assertFalse(self.h(17, 0, {**CFG, "horario_envio": "08:00-17:00"}))


class TestTexto(unittest.TestCase):
    def test_vespera(self):
        t = lembrete.montar_texto(CFG, linha(2, "81911110001", "CONFIRMADO"), "vespera")
        self.assertIn("amanhã", t)
        self.assertIn("Maria", t)
        self.assertIn("10/12/2026", t)
        self.assertIn("Quinta-feira", t)
        self.assertIn("14h30", t)
        self.assertIn("sala 1099", t)
        self.assertIn("Eduardo", t)
        self.assertNotIn("{", t)

    def test_sem_resposta_e_hoje(self):
        t = lembrete.montar_texto(CFG, linha(2, "81911110001", "ENVIADO"), "sem_resposta")
        self.assertIn("amanhã", t)
        self.assertIn("*1*", t)
        self.assertIn("*2*", t)
        self.assertNotIn("{", t)
        cfg = {**CFG, "dias_entrevista": {"quarta": "14:30"}}  # 09/12/2026 é quarta
        t = lembrete.montar_texto(cfg, linha(2, "81911110001", "CONFIRMADO", data="09/12/2026"), "hoje")
        self.assertIn("Hoje às 14h30", t)
        self.assertIn("Eduardo", t)

    def test_textos_padrao(self):
        self.assertEqual(set(lembrete.textos_padrao()),
                         {"lembrete_vespera", "lembrete_sem_resposta", "lembrete_hoje"})


class TestRodar(unittest.TestCase):
    AGORA = datetime(2026, 12, 9, 11, 0)

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.arq = self.pasta / "lembretes.json"
        self.logs = []

    def novo(self, planilha, cfg=CFG):
        return lembrete.Lembretes(cfg, planilha, self.arq, self.logs.append)

    def test_envia_e_nao_repete(self):
        p = FakePlanilha([linha(2, "81911110001", "CONFIRMADO", obs="Veio do InfoJobs"),
                          linha(3, "81911110002", "ENVIADO")])
        mandados = []
        lb = self.novo(p)
        self.assertEqual(lb.rodar(lambda r, t: mandados.append((r["_linha"], t)), agora=self.AGORA), 2)
        self.assertEqual([m[0] for m in mandados], [2, 3])
        obs = dict(p.mudancas)[2]["OBS"]
        self.assertTrue(obs.startswith("Veio do InfoJobs · Lembrete da véspera enviado 09/12 11:00"), obs)
        # de novo (mesma instância e outra instância lendo o arquivo): nada
        self.assertEqual(lb.rodar(lambda r, t: mandados.append(r), agora=self.AGORA), 0)
        self.assertEqual(self.novo(p).rodar(lambda r, t: mandados.append(r), agora=self.AGORA), 0)
        self.assertEqual(len(mandados), 2)
        self.assertEqual(len(json.loads(self.arq.read_text(encoding="utf-8"))), 2)

    def test_fora_do_horario(self):
        p = FakePlanilha([linha(2, "81911110001", "CONFIRMADO")])
        self.assertEqual(self.novo(p).rodar(lambda r, t: None, agora=datetime(2026, 12, 9, 9, 0)), 0)
        self.assertEqual(self.novo(p, {**CFG, "lembrete_ativo": False}).rodar(lambda r, t: None,
                                                                              agora=self.AGORA), 0)

    def test_falha_duas_vezes_desiste(self):
        p = FakePlanilha([linha(2, "81911110001", "CONFIRMADO")])
        tentativas = []

        def falha(r, t):
            tentativas.append(1)
            raise RuntimeError("sem conexão")

        self.assertEqual(self.novo(p).rodar(falha, agora=self.AGORA), 0)
        self.assertEqual(self.novo(p).rodar(falha, agora=self.AGORA), 0)
        self.assertEqual(self.novo(p).rodar(falha, agora=self.AGORA), 0)
        self.assertEqual(len(tentativas), 2)
        self.assertEqual(p.mudancas, [])
        self.assertTrue(any("desisti" in m for m in self.logs))

    def test_falha_uma_vez_depois_envia(self):
        p = FakePlanilha([linha(2, "81911110001", "CONFIRMADO")])
        lb = self.novo(p)

        def falha(r, t):
            raise RuntimeError("caiu")

        self.assertEqual(lb.rodar(falha, agora=self.AGORA), 0)
        self.assertEqual(lb.rodar(lambda r, t: None, agora=self.AGORA), 1)

    def test_maximo(self):
        p = FakePlanilha([linha(n, f"819111100{n:02d}", "CONFIRMADO") for n in range(2, 9)])
        mandados = []
        lb = self.novo(p)
        self.assertEqual(lb.rodar(lambda r, t: mandados.append(r["_linha"]), agora=self.AGORA, maximo=3), 3)
        self.assertEqual(lb.rodar(lambda r, t: mandados.append(r["_linha"]), agora=self.AGORA, maximo=3), 3)
        self.assertEqual(lb.rodar(lambda r, t: mandados.append(r["_linha"]), agora=self.AGORA, maximo=3), 1)
        self.assertEqual(sorted(mandados), list(range(2, 9)))

    def test_duas_linhas_mesmo_telefone(self):
        p = FakePlanilha([linha(2, "81911110001", "CONFIRMADO"), linha(3, "(81) 91111-0001", "CONFIRMADO")])
        mandados = []
        self.assertEqual(self.novo(p).rodar(lambda r, t: mandados.append(r), agora=self.AGORA), 1)
        self.assertEqual(self.novo(p).rodar(lambda r, t: mandados.append(r), agora=self.AGORA), 0)

    def test_obs_longa(self):
        p = FakePlanilha([linha(2, "81911110001", "CONFIRMADO", obs="x" * 250)])
        self.novo(p).rodar(lambda r, t: None, agora=self.AGORA)
        obs = dict(p.mudancas)[2]["OBS"]
        self.assertLessEqual(len(obs), 200)
        self.assertTrue(obs.endswith("Lembrete da véspera enviado 09/12 11:00"))

    def test_poda_registros_velhos(self):
        self.arq.write_text(json.dumps({
            "5581911110009|01/10/2026|vespera": {"enviado": True, "em": "30/09/2026 10:00"},
            "5581911110008|08/12/2026|vespera": {"enviado": True, "em": "07/12/2026 10:00"},
        }), encoding="utf-8")
        lb = self.novo(FakePlanilha([]))
        lb._podar(self.AGORA)
        self.assertEqual(list(lb.dados), ["5581911110008|08/12/2026|vespera"])


if __name__ == "__main__":
    unittest.main()
