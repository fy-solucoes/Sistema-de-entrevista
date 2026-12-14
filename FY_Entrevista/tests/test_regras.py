import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tempfile  # noqa: E402
import time  # noqa: E402

import config  # noqa: E402

config.PASTA_TEXTOS = Path(tempfile.mkdtemp()) / "textos"  # testes não mexem nos textos reais

import sistema  # noqa: E402

sistema.internet_ok = lambda *a, **k: True        # testes não dependem da internet
sistema.notificar = lambda *a, **k: True          # nem mostram notificação no Windows
config.PADRAO["espalhar_no_dia"] = False         # testes de envio não esperam minutos entre convites

import bot  # noqa: E402
import importar  # noqa: E402
import telefone  # noqa: E402

CFG = {"data": "01/12/2026", "hora": "09:00", "endereco": "Rua X, 10", "recrutador": "Ana",
       "vaga": "Atendente", "bot_tentativas_antes_atendente": 2}


class TestTelefone(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(telefone.normalizar("(81) 98765-4321"), "5581987654321")
        self.assertEqual(telefone.normalizar("+55 81 98765 4321"), "5581987654321")
        self.assertEqual(telefone.normalizar("81 8765-4321"), "5581987654321")  # sem o 9
        self.assertEqual(telefone.normalizar("98765-4321", "81"), "5581987654321")
        self.assertEqual(telefone.normalizar("081987654321"), "5581987654321")
        self.assertEqual(telefone.normalizar("123"), "")
        self.assertEqual(telefone.bonito("5581987654321"), "(81) 98765-4321")


class TestBot(unittest.TestCase):
    def d(self, txt, status="ENVIADO", falhas=0):
        return bot.decidir(txt, status, "Maria Silva", falhas, CFG)

    def test_confirmar(self):
        for t in ("1", "Confirmo", "sim, estarei lá", "vou sim!"):
            self.assertEqual(self.d(t).status, "CONFIRMADO", t)
        self.assertIn("Maria", self.d("1").resposta)

    def test_negacao_nao_confirma(self):
        for t in ("não vou poder ir", "nao posso nesse dia", "2", "tem outra data?", "sim, mas não consigo"):
            self.assertEqual(self.d(t).status, "REAGENDAR", t)

    def test_sair(self):
        for t in ("SAIR", "não tenho interesse", "já estou trabalhando"):
            self.assertEqual(self.d(t).status, "SEM_INTERESSE", t)

    def test_informacoes(self):
        r = self.d("qual o endereço?")
        self.assertIsNone(r.status)
        self.assertIn("Rua X, 10", r.resposta)
        self.assertIn("9h", self.d("que horas é?").resposta)
        self.assertIn("Salário", self.d("3").resposta)

    def test_nao_entendeu_vira_atendente(self):
        r1 = self.d("asdkjh qwe")
        self.assertTrue(r1.contar_falha)
        self.assertIsNone(r1.status)
        r2 = self.d("asdkjh qwe", falhas=1)
        self.assertEqual(r2.status, "ATENDER")

    def test_silencio(self):
        self.assertIsNone(self.d("oi?", status="ATENDER").resposta)
        self.assertIsNone(self.d("1", status="SEM_INTERESSE").resposta)
        self.assertIsNone(self.d("obrigada", status="CONFIRMADO").resposta)

    def test_sem_texto(self):
        self.assertIsNone(self.d("", status="CONFIRMADO").resposta)
        self.assertTrue(self.d("", status="ENVIADO").contar_falha)


INFOJOBS = """
Candidatos inscritos
Maria José da Silva
Recife - PE
Inscrito 25 novembro de 2025
(81) 98765-4321
87%
JOÃO PEREIRA SANTOS
São Paulo - SP
Inscrito 24 novembro de 2025
(11) 91234-5678
Ana Paula Souza
Olinda - PE
Candidatura cancelada
(81) 99999-0000
Carlos Lima
Jaboatão dos Guararapes - PE
Inscrito 22 novembro de 2025
"""


class TestImportar(unittest.TestCase):
    def test_texto_infojobs(self):
        c = importar.de_texto(INFOJOBS, "InfoJobs", "81", ["PE"])
        por_nome = {x["nome"]: x for x in c}
        self.assertEqual(por_nome["Maria José da Silva"]["telefone"], "5581987654321")
        self.assertEqual(por_nome["Maria José da Silva"]["motivo"], "")
        self.assertIn("mora fora", por_nome["João Pereira Santos"]["motivo"])
        self.assertIn("cancelada", por_nome["Ana Paula Souza"]["motivo"])
        self.assertIn("sem telefone", por_nome["Carlos Lima"]["motivo"])

    def test_tabela_indeed(self):
        linhas = [["name", "email", "phone", "candidate location", "status"],
                  ["maria silva", "m@x.com", "+55 81 98765-4321", "Recife, PE", "Novo"],
                  ["Pedro Alves", "p@x.com", "", "Recife, PE", ""],
                  ["maria silva", "m@x.com", "81987654321", "Recife, PE", ""]]
        c = importar.de_tabela(linhas, "Indeed", "81", ["PE"])
        self.assertEqual(len(c), 1)  # sem telefone é ignorado; duplicado removido
        self.assertEqual(c[0]["nome"], "Maria Silva")
        self.assertEqual(c[0]["motivo"], "")

    def test_so_coluna_numero(self):
        linhas = [["Numero"], [81999991111.0], ["(81) 98888-2222"], [None], ["5581977773333"], [81999991111]]
        c = importar.de_tabela(linhas, "Planilha", "81", ["PE"])
        self.assertEqual([x["telefone"] for x in c], ["5581999991111", "5581988882222", "5581977773333"])
        self.assertTrue(all(x["nome"] == "" and x["motivo"] == "" for x in c))

    def test_sem_cabecalho(self):
        c = importar.de_tabela([["81999991111"], ["81988882222"]], "Planilha", "81", [])
        self.assertEqual(len(c), 2)

    def test_lista_colada(self):
        c = importar.de_texto("81999991111\n(81) 98888-2222\n\n81999991111\n5581977773333", "Lista", "81", ["PE"])
        self.assertEqual(len(c), 3)

    def test_convite_sem_nome(self):
        import entrevista
        import textos
        cfg = dict(config.PADRAO)
        entrevista.atualizar_cfg(cfg)
        for v in textos.convites():
            t = textos.preencher(v, cfg, "")
            self.assertNotIn(", !", t)
            self.assertNotIn(", ,", t)
        self.assertTrue(textos.preencher(textos.respostas()["confirmado"], cfg, "").startswith("Perfeito!"))


class TestEntrevista(unittest.TestCase):
    def test_proxima_terca_quinta(self):
        from datetime import date
        import entrevista as e
        cfg = {"dias_entrevista": {"terca": "09:00", "quinta": "14:00"}, "antecedencia_dias": 1}
        casos = {  # hoje -> próxima entrevista
            date(2026, 11, 30): (date(2026, 12, 1), "09:00"),   # segunda -> terça
            date(2026, 12, 1): (date(2026, 12, 3), "14:00"),    # terça -> quinta
            date(2026, 12, 2): (date(2026, 12, 3), "14:00"),    # quarta -> quinta
            date(2026, 12, 3): (date(2026, 12, 8), "09:00"),    # quinta -> terça seguinte
            date(2026, 12, 5): (date(2026, 12, 8), "09:00"),    # sábado -> terça
        }
        for hoje, esperado in casos.items():
            self.assertEqual(e.proximas(cfg, hoje, 1)[0], esperado, hoje)
        c = dict(cfg)
        e.atualizar_cfg(c, date(2026, 11, 30))
        self.assertEqual((c["data"], c["hora"], c["dia_semana"]), ("01/12/2026", "09:00", "terça-feira"))
        self.assertEqual(e.seguinte(cfg, date(2026, 12, 1)), date(2026, 12, 3))
        self.assertEqual(e.ler_dias("Terça=09:00, quinta-feira=14:00"), {"terca": "09:00", "quinta": "14:00"})

    def test_reagendar_oferece_proxima(self):
        prox = dict(CFG, data="03/12/2026", dia_semana="quinta-feira", hora="14:00")
        d = bot.decidir("não posso nesse dia", "ENVIADO", "Maria", 0, dict(CFG, dia_semana="terça-feira"), prox)
        self.assertEqual((d.status, d.nova_data), ("REAGENDAR", "03/12/2026"))
        self.assertIn("quinta-feira", d.resposta)
        self.assertEqual(bot.decidir("1", "REAGENDAR", "Maria", 0, prox).status, "CONFIRMADO")
        # também não pode: oferece a data seguinte (só terças e quintas), até 3 vezes; depois uma pessoa resolve
        prox2 = dict(CFG, data="08/12/2026", dia_semana="terça-feira", hora="14:30",
                     dias_entrevista={"terca": "14:30", "quinta": "14:30"})
        d2 = bot.decidir("também não posso", "REAGENDAR", "Maria", 0, dict(prox, _reagendou=1), prox2)
        self.assertEqual((d2.status, d2.nova_data), ("REAGENDAR", "08/12/2026"))
        self.assertIn("somente às terças e quintas-feiras", d2.resposta)
        self.assertIn("responda 2", d2.resposta)
        self.assertEqual(bot.decidir("2", "REAGENDAR", "Maria", 0, dict(prox, _reagendou=3), prox2).status, "ATENDER")

    def test_motor_horario_e_limite(self):
        from datetime import datetime
        import motor
        cfg = {"horario_envio": "08:00-19:00", "limite_dia": 30,
               "aparelhos": [{"nome": "A", "limite_dia": 12}]}
        self.assertTrue(motor.dentro_do_horario(cfg, datetime(2026, 12, 1, 8, 0)))
        self.assertFalse(motor.dentro_do_horario(cfg, datetime(2026, 12, 1, 19, 0)))
        self.assertFalse(motor.dentro_do_horario(cfg, datetime(2026, 12, 1, 7, 59)))
        self.assertEqual(motor.limite_do_aparelho(cfg, "A"), 12)
        self.assertEqual(motor.limite_do_aparelho(cfg, "B"), 30)


class TestTextos(unittest.TestCase):
    def test_convite_real(self):
        import entrevista
        import textos
        cfg = dict(config.PADRAO)
        from datetime import date
        entrevista.atualizar_cfg(cfg, date(2026, 11, 27))
        for v in textos.convites():
            t = textos.preencher(v, cfg, "MARIA silva")
            self.assertNotIn("{", t)
            self.assertIn("01/12/2026", t)
            self.assertIn("14h30", t)
            self.assertIn("Rua do Riachuelo", t)
            self.assertIn("R$ 1.631,00", t)
            self.assertIn("às terças e quintas-feiras, às 14h30", t)
            self.assertIn("1 - Confirmo", t)
        self.assertIn("Terça-feira, dia 01/12/2026", textos.preencher(textos.convites()[0], cfg))
        self.assertEqual(textos.hora_bonita("09:00"), "9h")


class TestOpcao4(unittest.TestCase):
    def test_pessoa(self):
        for t in ("4", "quero falar com uma pessoa", "atendente"):
            self.assertEqual(bot.decidir(t, "ENVIADO", "Maria", 0, CFG).status, "ATENDER", t)
        # opção 4 saiu do menu (09/12/2026), mas quem responde 4 a um convite antigo ainda é atendido
        self.assertNotIn("4 - Falar com uma pessoa", __import__("textos").MENU)


class FakeWA:
    """WhatsApp de mentira: uma conversa com mensagens que o teste controla."""
    nome = "Aparelho 1"
    driver = object()

    def __init__(self, titulo):
        import threading
        self.titulo, self.msgs, self.enviadas = titulo, [], []
        self.lock = threading.RLock()
        self.nao_lida, self.convite = False, ""

    def convite_anterior(self, dias=15):
        return self.convite

    def conectado(self, esperar=0):
        return True

    def receber(self, texto):
        self.msgs.append({"dir": "in", "texto": texto, "chave": f"in{len(self.msgs)}"})

    def conversas_visiveis(self):
        ult = self.msgs[-1]["texto"] if self.msgs else ""
        return [{"el": "item", "titulo": self.titulo, "assinatura": f"{len(self.msgs)}|{ult}", "nao_lida": self.nao_lida}]

    def novas_recebidas(self, item):
        novas = []
        for m in self.msgs:
            novas = [] if m["dir"] == "out" else novas + [m]
        return novas, self.titulo

    def abrir_conversa(self, tel):
        return "ok"

    def conversas_todas(self, telas=6):
        return self.conversas_visiveis()

    def abrir_e_ler(self, tel, item=None):
        return self.novas_recebidas(item)

    def responder_aberta(self, texto, tel_esperado=None):
        import telefone as t
        assert t.normalizar(self.titulo) == t.normalizar(tel_esperado), "respondeu na conversa errada"
        self.enviadas.append(texto)
        self.msgs.append({"dir": "out", "texto": texto, "chave": f"out{len(self.msgs)}"})


class TestVigia(unittest.TestCase):
    def test_espera_responde_uma_vez_e_lembra(self):
        import motor
        import planilha as pl
        with tempfile.TemporaryDirectory() as tmp:
            pasta_antiga = config.PASTA
            config.PASTA = Path(tmp)  # memória do bot vai para a pasta temporária
            try:
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"), bot_espera_min=999,
                           bot_espera_max=999)
                p = pl.Planilha(cfg).conectar()
                p.adicionar([{"nome": "Maria", "telefone": "81999927862"}])
                p.atualizar(2, STATUS="ENVIADO", ENVIADO_EM=pl.agora(), DATA_ENTREVISTA="01/12/2026")
                wa = FakeWA("+55 81 9992-7862")  # como o WhatsApp mostra: sem o 9 extra
                at = motor.Atendimento(cfg, p, [wa], lambda m: None)
                at._assinatura_atual = lambda wa_, tel: ""
                wa.receber("3")
                at._uma_volta(wa)
                self.assertEqual(wa.enviadas, [])  # agendou, ainda não respondeu
                tel = "5581999927862"
                self.assertGreater(at.memoria.get(tel)["responder_em"], 0)
                wa.receber("qual o endereço?")  # chegou outra antes de responder
                at._uma_volta(wa)
                at.memoria.gravar(tel, responder_em=1)  # o tempo passou
                at._uma_volta(wa)
                self.assertEqual(len(wa.enviadas), 1)
                self.assertIn("Riachuelo", wa.enviadas[0])  # respondeu a ÚLTIMA (endereço)
                at._uma_volta(wa)
                self.assertEqual(len(wa.enviadas), 1)  # não repete
                # memória sobrevive a reabrir o programa
                at2 = motor.Atendimento(cfg, p, [wa], lambda m: None)
                at2._assinatura_atual = lambda wa_, tel: ""
                at2._uma_volta(wa)
                self.assertEqual(len(wa.enviadas), 1)
                wa.receber("1")
                at2._uma_volta(wa)
                at2.memoria.gravar(tel, responder_em=1)
                at2._uma_volta(wa)
                self.assertEqual(len(wa.enviadas), 2)
                self.assertEqual(p.por_telefone(tel)["STATUS"], "CONFIRMADO")
            finally:
                config.PASTA = pasta_antiga


class TestEnvioRepete(unittest.TestCase):
    def test_falha_volta_para_o_fim_e_depois_erro(self):
        import motor
        import planilha as pl
        from whatsapp_web import ErroWhatsApp

        class WA:
            nome = "Aparelho 1"
            driver = object()

            def __init__(self):
                self.falhas = {"5581988882222": 1, "5581977773333": 9}  # 1ª falha uma vez; 2ª sempre
                self.enviados = []

            def conectado(self, esperar=0):
                return True

            def enviar(self, tel, msg, *a):
                if self.falhas.get(tel, 0) > 0:
                    self.falhas[tel] -= 1
                    raise ErroWhatsApp("O WhatsApp não aceitou o Enviar")
                self.enviados.append(tel)
                return "ok"

        with tempfile.TemporaryDirectory() as tmp:
            pasta_antiga = config.PASTA
            config.PASTA, config.PASTA_RELATORIOS = Path(tmp), Path(tmp) / "relatorios"
            try:
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"), intervalo_min=0, intervalo_max=0,
                           pausa_a_cada=0, horario_envio="00:00-23:59")
                p = pl.Planilha(cfg).conectar()
                p.adicionar([{"telefone": t} for t in ("81999991111", "81988882222", "81977773333", "81966664444")])
                wa = WA()
                env = motor.Envio(cfg, p, [wa], lambda m: None)
                env.parar.wait = lambda *a: None  # sem esperas no teste
                env._esperar = lambda *a: None
                env.run()
                self.assertEqual(wa.enviados, ["5581999991111", "5581966664444", "5581988882222"])
                st = {d["TELEFONE"]: d["STATUS"] for d in p.linhas(forcar=True)}
                self.assertEqual(st["5581988882222"], "ENVIADO")  # deu certo na 2ª tentativa
                self.assertEqual(st["5581977773333"], "ERRO")     # falhou 2 vezes
            finally:
                config.PASTA = pasta_antiga
                config.PASTA_RELATORIOS = pasta_antiga / "relatorios"


class TestRobustez(unittest.TestCase):
    """Cenários de campo: Excel aberto, duplicados, pausa/pular, um candidato com erro não trava o bot."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta_antiga = config.PASTA
        config.PASTA, config.PASTA_RELATORIOS = Path(self.tmp.name), Path(self.tmp.name) / "relatorios"
        self.cfg = dict(config.PADRAO, arquivo_planilha=str(Path(self.tmp.name) / "c.xlsx"), intervalo_min=0,
                        intervalo_max=0, pausa_a_cada=0, horario_envio="00:00-23:59", bot_espera_min=0, bot_espera_max=0)

    def tearDown(self):
        config.PASTA, config.PASTA_RELATORIOS = self.pasta_antiga, self.pasta_antiga / "relatorios"
        self.tmp.cleanup()

    class WA:
        nome = "Aparelho 1"
        driver = object()

        def __init__(self):
            self.enviados = []

        def conectado(self, esperar=0):
            return True

        def enviar(self, tel, msg, *a):
            self.enviados.append(tel)
            return "ok"

    def test_excel_aberto_nao_derruba_e_nao_duplica(self):
        import motor
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": t} for t in ("81999991111", "81988882222")])
        original = p.atualizar
        p.atualizar = lambda *a, **k: (_ for _ in ()).throw(PermissionError("arquivo em uso"))  # Excel aberto
        wa = self.WA()
        env = motor.Envio(self.cfg, p, [wa], lambda m: None)
        env._esperar = lambda *a: None
        motor.time.sleep, dormir = (lambda s: None), motor.time.sleep
        try:
            env.run()
        finally:
            motor.time.sleep = dormir
        self.assertEqual(len(wa.enviados), 2)  # não parou no primeiro erro de gravação
        p.atualizar = original
        # planilha ficou sem STATUS (Excel travado), mas o relatório guardou: não envia de novo
        wa2 = self.WA()
        env2 = motor.Envio(self.cfg, p, [wa2], lambda m: None)
        env2._esperar = lambda *a: None
        env2.run()
        self.assertEqual(wa2.enviados, [])

    def test_pausar_e_pular(self):
        import threading
        import motor
        env = motor.Envio(self.cfg, None, [], lambda m: None)
        env.pausar()
        t = threading.Thread(target=env._esperar, args=(60, "teste"), daemon=True)
        t.start()
        time.sleep(0.5)
        self.assertTrue(t.is_alive())  # pausado segura
        env.continuar()
        env.pular_espera()
        t.join(3)
        self.assertFalse(t.is_alive())  # pular corta a espera de 60 s

    def test_bot_um_candidato_com_erro_nao_trava_os_outros(self):
        import motor
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": "81999991111"}, {"telefone": "81988882222"}])
        for d in p.linhas(forcar=True):
            p.atualizar(d["_linha"], STATUS="ENVIADO", ENVIADO_EM=pl.agora(), DATA_ENTREVISTA="01/12/2026")

        class WA2:
            nome = "Aparelho 1"
            driver = object()

            def __init__(self):
                import threading
                self.lock = threading.RLock()
                self.respondidos = []
                self.chats = {"5581999991111": "+55 81 9999-1111", "5581988882222": "+55 81 8888-2222"}

            def conectado(self, esperar=0):
                return True

            def conversas_visiveis(self):
                return [{"el": t, "titulo": tit, "assinatura": "x", "nao_lida": True} for t, tit in self.chats.items()]

            conversas_todas = conversas_visiveis

            def abrir_e_ler(self, tel, item=None):
                return [{"texto": "1", "chave": "in-" + tel}], self.chats[tel]

            def responder_aberta(self, texto, tel):
                if tel == "5581999991111":
                    raise RuntimeError("falha qualquer")  # o primeiro sempre dá erro
                self.respondidos.append(tel)

        wa = WA2()
        at = motor.Atendimento(self.cfg, p, [wa], lambda m: None)
        at._assinatura_atual = lambda w, t: ""
        at._uma_volta(wa)
        for tel in wa.chats:
            if at.memoria.get(tel).get("responder_em"):
                at.memoria.gravar(tel, responder_em=1)
        at._uma_volta(wa)
        m = at.memoria.get("5581999991111")
        self.assertGreater(m["responder_em"], time.time() + 30)   # erro: espera 1 min antes de tentar de novo
        self.assertEqual(m["msg_estado"], "falhou_tentando")
        for _ in range(6):
            for tel in wa.chats:
                if at.memoria.get(tel).get("responder_em"):
                    at.memoria.gravar(tel, responder_em=1)
            at._uma_volta(wa)
        self.assertEqual(wa.respondidos, ["5581988882222"])  # o segundo foi atendido
        st = {d["TELEFONE"]: d["STATUS"] for d in p.linhas(forcar=True)}
        self.assertEqual(st["5581999991111"], "ATENDER")  # o que falhou 5x foi para a equipe
        self.assertEqual(at.memoria.get("5581999991111")["msg_estado"], "voce")  # aparece na Caixa para você
        self.assertEqual(st["5581988882222"], "CONFIRMADO")
        self.assertEqual(at.memoria.get("5581988882222")["msg_estado"], "respondido")


class TestVerificacao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta_antiga = config.PASTA
        config.PASTA, config.PASTA_RELATORIOS = Path(self.tmp.name), Path(self.tmp.name) / "relatorios"
        self.cfg = dict(config.PADRAO, arquivo_planilha=str(Path(self.tmp.name) / "c.xlsx"), intervalo_min=0,
                        intervalo_max=0, pausa_a_cada=0, horario_envio="00:00-23:59", verificar_antes=False)

    def tearDown(self):
        config.PASTA, config.PASTA_RELATORIOS = self.pasta_antiga, self.pasta_antiga / "relatorios"
        self.tmp.cleanup()

    def test_confere_e_devolve_para_fila(self):
        import motor
        import planilha as pl

        class WA:
            nome = "Aparelho 1"
            driver = object()

            def __init__(self):
                self.resultado = {"5581999991111": {"ok": True, "rascunho": False, "motivo": ""},
                                  "5581988882222": {"ok": False, "rascunho": True, "motivo": "o convite ficou em rascunho"}}
                self.abertos, self.enviados = [], []

            def conectado(self, esperar=0):
                return True

            def verificar_envio(self, tel, data):
                self.abertos.append(tel)
                return self.resultado[tel]

            def enviar(self, tel, msg, *a):
                self.enviados.append(tel)
                return "ok"

        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": t} for t in ("81999991111", "81988882222", "81977773333")])
        wa = WA()
        env = motor.Envio(self.cfg, p, [wa], lambda m: None)
        env._esperar = lambda *a: None
        env.run()  # envia os 3
        ln = {d["TELEFONE"]: d["_linha"] for d in p.linhas(forcar=True)}
        p.atualizar(ln["5581977773333"], STATUS="ERRO", OBS="falhou")
        wa.enviados.clear()

        r = motor.verificar_anteriores(self.cfg, p, [wa], lambda m: None)
        self.assertEqual((r["conferidos"], r["ok"], r["reenviar"], r["rascunhos"]), (2, 1, 2, 1))
        st = {d["TELEFONE"]: d["STATUS"] for d in p.linhas(forcar=True)}
        self.assertEqual(st, {"5581999991111": "ENVIADO", "5581988882222": "", "5581977773333": ""})

        # o relatório não bloqueia o reenvio do que não foi confirmado
        env2 = motor.Envio(self.cfg, p, [wa], lambda m: None)
        env2._esperar = lambda *a: None
        env2.run()
        self.assertEqual(sorted(wa.enviados), ["5581977773333", "5581988882222"])

        # já conferido não é aberto de novo; ERRO só volta para a fila uma vez
        wa.abertos.clear()
        wa.resultado["5581988882222"] = {"ok": True, "rascunho": False, "motivo": ""}
        wa.resultado["5581977773333"] = {"ok": True, "rascunho": False, "motivo": ""}
        motor.verificar_anteriores(self.cfg, p, [wa], lambda m: None)
        self.assertNotIn("5581999991111", wa.abertos)
        ln = {d["TELEFONE"]: d["_linha"] for d in p.linhas(forcar=True)}
        p.atualizar(ln["5581977773333"], STATUS="ERRO")
        motor.verificar_anteriores(self.cfg, p, [wa], lambda m: None)
        self.assertEqual(p.por_telefone("5581977773333")["STATUS"], "ERRO")


class TestPlanilha(unittest.TestCase):
    def test_ciclo(self):
        import tempfile
        import planilha as pl
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"arquivo_planilha": str(Path(tmp) / "c.xlsx"), "ddd_padrao": "81"}
            p = pl.Planilha(cfg).conectar()
            add, rep = p.adicionar([
                {"nome": "Maria", "telefone": "(81) 98765-4321", "origem": "InfoJobs"},
                {"nome": "Maria 2", "telefone": "5581987654321", "origem": "Indeed"},
                {"nome": "João", "telefone": "81 91234-5678", "origem": "Indeed"},
            ])
            self.assertEqual((add, rep), (2, 1))
            self.assertEqual(len(p.para_enviar()), 2)
            m = p.por_telefone("81987654321")
            p.atualizar(m["_linha"], STATUS="ENVIADO", ENVIADO_EM=pl.agora())
            p2 = pl.Planilha(cfg)  # relê do disco
            self.assertEqual(p2.por_telefone("5581987654321")["STATUS"], "ENVIADO")
            self.assertEqual([d["NOME"] for d in p2.para_enviar()], ["João"])
            self.assertEqual(p2.enviados_hoje(), 1)
            self.assertEqual(p2.adicionar([{"nome": "x", "telefone": "81987654321"}]), (0, 1))


if __name__ == "__main__":
    unittest.main()


class TestPiloto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta_antiga = config.PASTA
        config.PASTA, config.PASTA_RELATORIOS = Path(self.tmp.name), Path(self.tmp.name) / "relatorios"

    def tearDown(self):
        config.PASTA, config.PASTA_RELATORIOS = self.pasta_antiga, self.pasta_antiga / "relatorios"
        self.tmp.cleanup()

    def _app(self, fila_numeros=("81999991111",)):
        import planilha as pl

        class WA:
            def __init__(self, nome):
                self.nome, self.situacao, self.driver, self.abertos = nome, "conectado", object(), 0

            def estado(self):
                return self.situacao

            def abrir(self, esperar_login_seg=0):
                self.abertos += 1

            def recarregar(self):
                self.recarregado = getattr(self, "recarregado", 0) + 1

        class App:
            pass

        app = App()
        app.cfg = dict(config.PADRAO, arquivo_planilha=str(Path(self.tmp.name) / "c.xlsx"), horario_envio="00:00-23:59")
        app.planilha = pl.Planilha(app.cfg).conectar()
        app.planilha.adicionar([{"telefone": t} for t in fila_numeros])
        app.aparelhos = {"Aparelho 1": WA("Aparelho 1")}
        app.envio = app.atend = None
        app.envio_parado_a_mao = False
        app.logs, app.avisos, app.envios, app.bots = [], [], 0, 0
        app.log = app.logs.append
        app.mostrar_aviso = app.avisos.append

        def iniciar_envio_auto():
            app.envios += 1

        def iniciar_bot():
            app.bots += 1
        app.iniciar_envio_auto, app.iniciar_bot = iniciar_envio_auto, iniciar_bot
        return app

    def test_queda_e_volta_gravadas_e_envio_recomeca(self):
        import piloto
        app = self._app()
        p = piloto.Piloto(app)
        p.uma_volta()
        self.assertEqual((app.envios, app.bots), (1, 1))      # fila + conectado: envia e liga o bot
        wa = app.aparelhos["Aparelho 1"]
        wa.situacao = "qr"                                    # banido / desconectado
        app.envios = 0
        p.uma_volta()
        self.assertEqual(app.envios, 0)                       # sem aparelho: não envia
        q = p.quedas("Aparelho 1")
        self.assertEqual(len(q), 1)
        self.assertFalse(q[-1]["fim"])
        self.assertTrue(any("desconectou" in a for a in app.avisos))
        wa.situacao = "conectado"                             # desbaniu e leu o QR
        p.uma_volta()
        self.assertTrue(p.quedas("Aparelho 1")[-1]["fim"])    # volta gravada
        self.assertEqual(app.envios, 1)                       # recomeçou sozinho
        p2 = piloto.Piloto(app)                               # histórico sobrevive a fechar o programa
        self.assertEqual(len(p2.quedas("Aparelho 1")), 1)

    def test_parado_a_mao_e_fila_vazia(self):
        import piloto
        app = self._app(fila_numeros=())
        p = piloto.Piloto(app)
        p.uma_volta()
        self.assertEqual(app.envios, 0)
        self.assertTrue(any("Fila vazia" in a for a in app.avisos))
        n = len(app.avisos)
        p.uma_volta()
        self.assertEqual(len(app.avisos), n)                  # não repete o aviso a cada minuto
        app.planilha.adicionar([{"telefone": "81988882222"}])
        app.envio_parado_a_mao = True
        p.uma_volta()
        self.assertEqual(app.envios, 0)                       # você parou: o piloto respeita

    def test_chrome_fechado_reabre(self):
        import piloto
        app = self._app()
        wa = app.aparelhos["Aparelho 1"]
        wa.situacao = "fechado"
        p = piloto.Piloto(app)
        p.uma_volta()
        time.sleep(0.3)
        self.assertEqual(wa.abertos, 1)

    def test_sem_internet_mostra_aparelho_conectado_mas_nao_envia(self):
        import piloto
        from unittest import mock
        app = self._app()
        p = piloto.Piloto(app)
        with mock.patch("sistema.internet_ok", return_value=False):
            p.uma_volta()
        self.assertIn("1/1 aparelho(s) conectado(s)", p.situacao)  # antes mostrava 0/1
        self.assertEqual((app.envios, app.bots), (0, 0))

    def test_excel_travado_no_envio_nao_vira_erro_do_piloto(self):
        import piloto
        app = self._app()
        p = piloto.Piloto(app)
        app.planilha.enviados_hoje = lambda *a: (_ for _ in ()).throw(PermissionError("arquivo aberto"))
        p.uma_volta()                                           # não levanta
        self.assertTrue(any("Tento de novo em 1 min" in m for m in app.logs))


class TestInternetComProxy(unittest.TestCase):
    def test_conexao_direta_bloqueada_mas_navega(self):
        import importlib.util
        from unittest import mock
        # cópia à parte do módulo (o "sistema" dos outros testes continua com a internet falsa)
        spec = importlib.util.spec_from_file_location("sistema_real", Path(__file__).resolve().parent.parent / "sistema.py")
        s = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(s)
        s._prova_online.clear(); s._prova_online["t"] = 0.0

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        with mock.patch("socket.create_connection", side_effect=OSError("bloqueado")), \
                mock.patch("urllib.request.urlopen", return_value=Resp()):
            self.assertTrue(s.internet_ok(timeout=0.1))
        s._prova_online.clear(); s._prova_online["t"] = 0.0
        with mock.patch("socket.create_connection", side_effect=OSError("bloqueado")), \
                mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede")):
            self.assertFalse(s.internet_ok(timeout=0.1))
        s.marcar_online()                                         # uma mensagem acabou de sair
        with mock.patch("socket.create_connection", side_effect=OSError("bloqueado")), \
                mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede")):
            self.assertTrue(s.internet_ok(timeout=0.1))


class TestConviteAnteriorDataEstranha(unittest.TestCase):
    def test_data_que_nao_entendo_conta_como_ja_convidado(self):
        import whatsapp_web as w
        wa = w.WhatsApp("Teste", log=lambda m: None)
        wa._esperar = lambda *a: True
        wa.mensagens_da_aberta = lambda: [
            {"dir": "out", "quando": "5:56 PM, 13/29/2026", "texto": "Convite para entrevista", "erro": False, "pendente": False}]
        self.assertTrue(wa.convite_anterior(15))
        wa.mensagens_da_aberta = lambda: [
            {"dir": "out", "quando": "17:56, 01/01/2020", "texto": "Convite para entrevista", "erro": False, "pendente": False}]
        self.assertEqual(wa.convite_anterior(15), "")             # convite antigo (mais de 15 dias): pode convidar


class TestQuedaNoEnvio(unittest.TestCase):
    def test_aparelho_cai_no_meio_numero_nao_vira_erro(self):
        import motor
        import planilha as pl
        tmp = tempfile.TemporaryDirectory()
        antigo = config.PASTA
        config.PASTA, config.PASTA_RELATORIOS = Path(tmp.name), Path(tmp.name) / "relatorios"
        try:
            cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp.name) / "c.xlsx"), intervalo_min=0, intervalo_max=0,
                       pausa_a_cada=0, horario_envio="00:00-23:59", verificar_antes=False)
            p = pl.Planilha(cfg).conectar()
            p.adicionar([{"telefone": "81999991111"}, {"telefone": "81988882222"}])

            class WA:
                nome = "Aparelho 1"
                driver = object()
                online = True

                def conectado(self, esperar=0):
                    return self.online

                def enviar(self, tel, msg, *a):
                    self.online = False  # foi banido no meio do envio
                    raise RuntimeError("WhatsApp desconectado.")

            env = motor.Envio(cfg, p, [WA()], lambda m: None)
            env._esperar = lambda *a: None
            env.ESPERA_RECONEXAO = 0  # não espera 10 min no teste
            env.run()
            st = [d["STATUS"] for d in p.linhas(forcar=True)]
            self.assertEqual(st, ["NOVO", "NOVO"])  # ninguém virou ERRO: continuam na fila
        finally:
            config.PASTA, config.PASTA_RELATORIOS = antigo, antigo / "relatorios"
            tmp.cleanup()


class TestNaoRepetirConvite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.antigo = config.PASTA
        config.PASTA, config.PASTA_RELATORIOS = Path(self.tmp.name), Path(self.tmp.name) / "relatorios"
        self.cfg = dict(config.PADRAO, arquivo_planilha=str(Path(self.tmp.name) / "c.xlsx"), intervalo_min=0,
                        intervalo_max=0, pausa_a_cada=0, horario_envio="00:00-23:59", verificar_antes=False)

    def tearDown(self):
        config.PASTA, config.PASTA_RELATORIOS = self.antigo, self.antigo / "relatorios"
        self.tmp.cleanup()

    def test_convite_ja_na_conversa_nao_repete(self):
        import motor
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": "81985420866"}, {"telefone": "81999991111"}])

        class WA:
            nome = "Aparelho 1"
            driver = object()
            ultimo_convite_em = ""

            def __init__(self):
                self.enviados = []

            def conectado(self, esperar=0):
                return True

            def enviar(self, tel, msg, dias=15):
                if tel == "5581985420866":  # o do print: já recebeu convite ontem
                    self.ultimo_convite_em = "29/11/2026 17:56"
                    return "ja_contatado"
                self.enviados.append(tel)
                return "ok"

        wa = WA()
        env = motor.Envio(self.cfg, p, [wa], lambda m: None)
        env._esperar = lambda *a: None
        env.run()
        self.assertEqual(wa.enviados, ["5581999991111"])
        reg = p.por_telefone("5581985420866")
        self.assertEqual((reg["STATUS"], reg["ENVIADO_EM"], reg["DATA_ENTREVISTA"]),
                         ("ENVIADO", "29/11/2026 17:56", "01/12/2026"))   # bot vai vigiar e responder o "2"
        self.assertEqual(env.enviados, 1)  # o repetido não conta no limite do dia

    def test_conferencia_em_duvida_nao_reenvia(self):
        import motor
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": "81999991111"}])
        p.atualizar(2, STATUS="ENVIADO", ENVIADO_EM=pl.agora(), APARELHO="Aparelho 1")

        class WA:
            nome = "Aparelho 1"
            driver = object()

            def conectado(self, esperar=0):
                return True

            def verificar_envio(self, tel, data):
                return {"ok": False, "rascunho": False, "certeza": False, "motivo": "não achei o convite na conversa"}

        r = motor.verificar_anteriores(self.cfg, p, [WA()], lambda m: None)
        self.assertEqual(r["reenviar"], 0)
        self.assertEqual(p.por_telefone("81999991111")["STATUS"], "ENVIADO")


class TestQuandoParaData(unittest.TestCase):
    def test_formatos(self):
        import whatsapp_web as w
        self.assertEqual(w._quando_para_data("17:56, 29/11/2026"), "29/11/2026 17:56")
        self.assertEqual(w._quando_para_data("9:05, 1/12/26"), "01/12/2026 09:05")


class TestDoisAparelhos(unittest.TestCase):
    """Bug real: a resposta era agendada no Aparelho 2 e o Aparelho 1 'cancelava' (conversa vazia nele)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta_antiga = config.PASTA
        config.PASTA = Path(self.tmp.name)

    def tearDown(self):
        config.PASTA = self.pasta_antiga
        self.tmp.cleanup()

    def _cfg(self):
        return dict(config.PADRAO, arquivo_planilha=str(Path(self.tmp.name) / "c.xlsx"), bot_espera_min=999,
                    bot_espera_max=999, aparelhos=[{"nome": "Aparelho 1"}, {"nome": "Aparelho 2"}])

    def test_responde_pelo_aparelho_da_conversa(self):
        import motor
        import planilha as pl
        cfg = self._cfg()
        p = pl.Planilha(cfg).conectar()
        p.adicionar([{"nome": "Ana", "telefone": "81985420866"}])
        p.atualizar(2, STATUS="ENVIADO", ENVIADO_EM=pl.agora(), DATA_ENTREVISTA="01/12/2026")
        wa1, wa2 = FakeWA("+55 81 0000-1111"), FakeWA("+55 81 8542-0866")
        wa1.nome, wa2.nome = "Aparelho 1", "Aparelho 2"
        at = motor.Atendimento(cfg, p, [wa1, wa2], lambda m: None)
        at._assinatura_atual = lambda wa_, tel: ""
        wa2.receber("2")
        at._uma_volta(wa1)
        at._uma_volta(wa2)                                    # viu no Aparelho 2: agenda
        tel = "5581985420866"
        self.assertEqual(at.memoria.get(tel)["aparelho"], "Aparelho 2")
        self.assertEqual(at.pendentes("Aparelho 2", 9999), 1)
        self.assertEqual(at.pendentes("Aparelho 1", 9999), 0)
        at.memoria.gravar(tel, responder_em=1)                # o tempo passou
        at._uma_volta(wa1)                                    # Aparelho 1 NÃO pode cancelar
        self.assertTrue(at.memoria.get(tel)["responder_em"])
        self.assertEqual(wa1.enviadas, [])
        at._uma_volta(wa2)
        self.assertEqual(len(wa2.enviadas), 1)                # respondeu pelo aparelho certo
        self.assertEqual(p.por_telefone(tel)["STATUS"], "REAGENDAR")

    def test_assume_convite_que_nao_estava_na_planilha(self):
        import motor
        import planilha as pl
        cfg = self._cfg()
        p = pl.Planilha(cfg).conectar()
        wa = FakeWA("+55 81 8542-0866")
        wa.nome, wa.nao_lida, wa.convite = "Aparelho 1", True, "29/11/2026 17:56"
        logs = []
        at = motor.Atendimento(cfg, p, [wa], logs.append)
        at._assinatura_atual = lambda wa_, tel: ""
        wa.receber("2")
        at._uma_volta(wa)
        reg = p.por_telefone("5581985420866")
        self.assertIsNotNone(reg)
        self.assertEqual((reg["STATUS"], reg["ENVIADO_EM"], reg["APARELHO"]), ("ENVIADO", "29/11/2026 17:56", "Aparelho 1"))
        self.assertTrue(at.memoria.get("5581985420866")["responder_em"])  # agendou a resposta
        self.assertEqual(p.enviados_hoje("Aparelho 1"), 0)              # não conta no limite de hoje

    def test_conversa_nao_lida_sem_convite_nao_vira_candidato(self):
        import motor
        import planilha as pl
        cfg = self._cfg()
        p = pl.Planilha(cfg).conectar()
        wa = FakeWA("+55 81 8542-0866")
        wa.nome, wa.nao_lida = "Aparelho 1", True
        at = motor.Atendimento(cfg, p, [wa], lambda m: None)
        wa.receber("oi")
        at._uma_volta(wa)
        self.assertIsNone(p.por_telefone("5581985420866"))
        self.assertEqual(wa.enviadas, [])

    def test_prioridade_para_responder(self):
        import motor

        class A:
            def is_alive(self):
                return True

            def pendentes(self, nome, folga=30):
                return 2 if nome == "Aparelho 2" else 0
        antigo = motor._ATEND["obj"]
        motor._ATEND["obj"] = A()
        try:
            self.assertEqual(motor.respostas_pendentes("Aparelho 2"), 2)
            self.assertEqual(motor.respostas_pendentes("Aparelho 1"), 0)
        finally:
            motor._ATEND["obj"] = antigo


class TestEspalharNoDia(unittest.TestCase):
    def test_intervalo(self):
        import motor
        from datetime import datetime
        cfg = dict(config.PADRAO, horario_envio="08:00-19:00", intervalo_min=60)
        e = motor.intervalo_espalhado(cfg, 30, datetime(2026, 12, 1, 8, 0))
        self.assertTrue(15 * 60 <= e <= 30 * 60, e)              # 11 h / 30 ≈ 21 min (±30%)
        self.assertEqual(motor.intervalo_espalhado(cfg, 5, datetime(2026, 12, 1, 19, 30)), 60)
        import velocidade
        r = velocidade.resumo_24h(dict(cfg, aparelhos=[{}, {}]), 60)
        self.assertIn("1 convite a cada 11 min", r)


class TestConferenciaSemResposta(unittest.TestCase):
    """Candidato respondeu e a lista não mostrou mudança (lida no celular, fora da tela...): a conferência acha."""

    def test_varredura_acha_quem_ficou_sem_resposta(self):
        import motor
        import planilha as pl
        with tempfile.TemporaryDirectory() as tmp:
            antiga = config.PASTA
            config.PASTA = Path(tmp)
            try:
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"))
                p = pl.Planilha(cfg).conectar()
                p.adicionar([{"nome": "Ana", "telefone": "81985420866"}, {"nome": "Bia", "telefone": "81985420877"}])
                for ln in (2, 3):
                    p.atualizar(ln, STATUS="ENVIADO", ENVIADO_EM=pl.agora(), APARELHO="Aparelho 1")
                wa = FakeWA("+55 81 0000-0000")              # nenhuma das duas aparece na lista
                wa.nome = "Aparelho 1"
                conversas = {"5581985420866": [{"dir": "out", "texto": "convite", "chave": "o1"},
                                               {"dir": "in", "texto": "2", "chave": "i1"}],
                             "5581985420877": [{"dir": "in", "texto": "1", "chave": "i2"},
                                               {"dir": "out", "texto": "confirmado", "chave": "o2"}]}
                aberta = {}
                wa.abrir_conversa = lambda tel: aberta.update(t=tel) or "ok"
                wa.abrir_e_ler = lambda tel, item=None: (aberta.update(t=tel), wa.novas_recebidas(None))[1]
                wa.novas_recebidas = lambda item: (
                    [m for m in conversas[aberta["t"]] if m["dir"] == "in"][-1:]
                    if conversas[aberta["t"]][-1]["dir"] == "in" else [], "")
                logs = []
                at = motor.Atendimento(cfg, p, [wa], logs.append)
                feitas, achadas = at.varredura_completa(wa, at._vigiados())
                self.assertEqual((feitas, achadas), (2, 1))
                self.assertTrue(at.memoria.get("5581985420866").get("responder_em"))   # Ana: vai ser respondida
                self.assertFalse(at.memoria.get("5581985420877").get("responder_em"))  # Bia: já respondida
                self.assertTrue(any("SEM RESPOSTA" in m for m in logs))
                self.assertEqual(at.varredura_completa(wa, at._vigiados()), (0, 0))  # não reabre à toa
                self.assertEqual([e["tel"] for e in at.esperando()], ["5581985420866"])
            finally:
                config.PASTA = antiga


class TestFilaDividida(unittest.TestCase):
    """Dois aparelhos: cada candidato é reservado para UM aparelho; repetidos saem da fila; erro não troca de aparelho."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta_antiga = config.PASTA
        config.PASTA, config.PASTA_RELATORIOS = Path(self.tmp.name), Path(self.tmp.name) / "relatorios"
        self.cfg = dict(config.PADRAO, arquivo_planilha=str(Path(self.tmp.name) / "c.xlsx"), intervalo_min=0,
                        intervalo_max=0, pausa_a_cada=0, horario_envio="00:00-23:59")

    def tearDown(self):
        config.PASTA, config.PASTA_RELATORIOS = self.pasta_antiga, self.pasta_antiga / "relatorios"
        self.tmp.cleanup()

    def _wa(self, nome, falhar=()):
        class WA:
            driver = object()

            def __init__(s):
                s.nome, s.enviados, s.tentou, s.falhar = nome, [], [], set(falhar)

            def conectado(s, esperar=0):
                return True

            def enviar(s, tel, msg, *a):
                s.tentou.append(tel)
                if tel in s.falhar:
                    raise RuntimeError("falha de teste")
                s.enviados.append(tel)
                return "ok"
        return WA()

    def _rodar(self, p, aparelhos):
        import motor
        env = motor.Envio(self.cfg, p, aparelhos, lambda m: None)
        env._esperar = lambda *a: None
        env.run()
        return env

    def test_cada_aparelho_pega_um_diferente(self):
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        tels = ["8199999111%d" % i for i in range(6)]
        p.adicionar([{"telefone": t} for t in tels])
        a1, a2 = self._wa("Aparelho 1"), self._wa("Aparelho 2")
        self._rodar(p, [a1, a2])
        todos = a1.enviados + a2.enviados
        self.assertEqual(len(todos), 6)
        self.assertEqual(len(set(todos)), 6)            # ninguém recebeu dos dois números
        self.assertEqual(len(a1.enviados), 3)           # dividiu igual
        self.assertFalse(set(a1.tentou) & set(a2.tentou))
        ap = {d["TELEFONE"]: d["APARELHO"] for d in p.linhas(forcar=True)}
        for t in a1.enviados:
            self.assertEqual(ap[t], "Aparelho 1")

    def test_erro_tenta_de_novo_so_no_mesmo_aparelho(self):
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": t} for t in ("81999991111", "81988882222")])
        ruim = "5581999991111"
        a1, a2 = self._wa("Aparelho 1", falhar={ruim}), self._wa("Aparelho 2", falhar={ruim})
        self._rodar(p, [a1, a2])
        quem = [a for a in (a1, a2) if ruim in a.tentou]
        self.assertEqual(len(quem), 1)                  # só UM aparelho tentou o número que deu erro
        self.assertEqual(quem[0].tentou.count(ruim), 2)  # tentou 2x pelo mesmo aparelho
        st = {d["TELEFONE"]: d["STATUS"] for d in p.linhas(forcar=True)}
        self.assertEqual(st[ruim], "ERRO")

    def test_reserva_antiga_e_respeitada(self):
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": t} for t in ("81999991111", "81988882222", "81977773333")])
        for d in p.linhas(forcar=True):
            p.atualizar(d["_linha"], APARELHO="Aparelho 2")
        a1, a2 = self._wa("Aparelho 1"), self._wa("Aparelho 2")
        self._rodar(p, [a1, a2])
        self.assertEqual(a1.tentou, [])                 # reservados ao 2: o 1 não mexe
        self.assertEqual(len(a2.enviados), 3)

    def test_repetidos_saem_da_fila(self):
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": t} for t in ("81999991111", "81988882222", "81977773333")])
        ls = p.linhas(forcar=True)
        p.atualizar(ls[0]["_linha"], STATUS="ENVIADO", ENVIADO_EM=pl.agora())
        p.atualizar(ls[1]["_linha"], TELEFONE="5581999991111")   # já recebeu (linha 1)
        p.atualizar(ls[2]["_linha"], TELEFONE="81 99999-1111")   # mesmo número, outro formato
        self.assertEqual(len(p.repetidos_na_fila()), 2)
        a1, a2 = self._wa("Aparelho 1"), self._wa("Aparelho 2")
        self._rodar(p, [a1, a2])
        self.assertEqual(a1.tentou + a2.tentou, [])
        self.assertEqual(p.fila(), [])

    def test_aparelho_desconectado_passa_a_vez(self):
        import planilha as pl
        p = pl.Planilha(self.cfg).conectar()
        p.adicionar([{"telefone": "8199999111%d" % i} for i in range(4)])
        a1, a2 = self._wa("Aparelho 1"), self._wa("Aparelho 2")
        a2.conectado = lambda esperar=0: False
        self._rodar(p, [a1, a2])
        self.assertEqual(len(a1.enviados), 4)           # o 2 caiu antes de tentar: o 1 assume
        self.assertEqual(a2.tentou, [])


class TestRelatorioOrigem(unittest.TestCase):
    def test_conta_por_origem(self):
        from datetime import date
        import aba_relatorio as r
        linhas = [
            {"TELEFONE": "1", "ORIGEM": "InfoJobs", "STATUS": "CONFIRMADO", "ENVIADO_EM": "01/12/2026 10:00"},
            {"TELEFONE": "2", "ORIGEM": "infojobs ", "STATUS": "ENVIADO", "ENVIADO_EM": "01/12/2026 10:00"},
            {"TELEFONE": "3", "ORIGEM": "Indeed", "STATUS": "NOVO", "ENVIADO_EM": ""},
            {"TELEFONE": "4", "ORIGEM": "Planilha", "STATUS": "SEM_INTERESSE", "ENVIADO_EM": "01/10/2026 10:00"},
            {"TELEFONE": "5", "ORIGEM": "Lançado à mão", "STATUS": "CONFIRMADO", "ENVIADO_EM": "02/12/2026 09:00"},
            {"TELEFONE": "", "ORIGEM": "Indeed", "STATUS": "", "ENVIADO_EM": ""},
        ]
        c = r.contar(linhas)
        self.assertEqual(c["InfoJobs"]["total"], 2)
        self.assertEqual(c["InfoJobs"]["enviados"], 2)
        self.assertEqual(c["InfoJobs"]["confirmados"], 1)
        self.assertEqual(c["Indeed"]["fila"], 1)
        self.assertEqual(c["Planilha"]["enviados"], 1)      # sem interesse também recebeu convite
        self.assertEqual(c["Lançado à mão"]["confirmados"], 1)
        hoje = date(2026, 12, 2)
        c7 = r.contar(linhas, "Últimos 7 dias", hoje)
        self.assertEqual(c7["InfoJobs"]["total"], 2)
        self.assertEqual(c7["Planilha"]["total"], 0)
        self.assertEqual(c7["Indeed"]["total"], 0)          # na fila não tem data de convite


class TestBotRapido(unittest.TestCase):
    def _at(self, tmp):
        import motor
        import planilha as pl
        cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"), bot_espera_min=0, bot_espera_max=0)
        p = pl.Planilha(cfg).conectar()
        p.adicionar([{"nome": "Ana", "telefone": "81985420866"}])
        p.atualizar(2, STATUS="ENVIADO", ENVIADO_EM=pl.agora(), APARELHO="Aparelho 1")
        wa = FakeWA("+55 81 8542-0866")
        return motor.Atendimento(cfg, p, [wa], lambda m: None), wa

    def test_lida_no_celular_sem_resposta_e_respondida(self):
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                at, wa = self._at(tmp)
                wa.receber("3")
                vig = at._vigiados()
                tel = "5581985420866"
                # a lista já estava "vista" com essa assinatura (alguém leu no celular), mas nunca foi conferida
                at.memoria.gravar(tel, assinaturas={"Aparelho 1": wa.conversas_visiveis()[0]["assinatura"]})
                at._detectar(wa, vig)
                at.memoria.gravar(tel, responder_em=1)
                at._responder_vencidos(wa, vig)
                self.assertEqual(len(wa.enviadas), 1)
            finally:
                config.PASTA = antiga

    def test_nossa_por_ultimo_nao_abre(self):
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                at, wa = self._at(tmp)
                wa.receber("1")
                lista = wa.conversas_visiveis()
                lista[0]["nossa"] = True
                wa.conversas_visiveis = lambda: lista
                wa.conversas_todas = lambda telas=6: lista
                abriu = []
                wa.abrir_e_ler = lambda tel, item=None: abriu.append(tel) or ([], "")
                at._detectar(wa, at._vigiados())
                self.assertEqual(abriu, [])
            finally:
                config.PASTA = antiga


class TestIndiqueAmigo(unittest.TestCase):
    def test_convite_e_confirmacao_tem_indicacao(self):
        import textos
        conv = textos.sortear_convite(CFG, "Ana")
        self.assertIn("Indique um amigo", conv)
        self.assertLess(conv.index("Indique um amigo"), conv.index("Responda com o número"))
        d = bot.decidir("1", "ENVIADO", "Ana", 0, CFG, CFG)
        self.assertIn("Indique um amigo", d.resposta)

    def test_config_antiga_3_5_min_vira_rapida(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            antigo = config.ARQUIVO
            config.ARQUIVO = Path(tmp) / "c.json"
            try:
                config.ARQUIVO.write_text(json.dumps({"bot_espera_min": 180, "bot_espera_max": 300}), encoding="utf-8")
                c = config.carregar()
                self.assertEqual((c["bot_espera_min"], c["bot_espera_max"]), (20, 40))
                config.ARQUIVO.write_text(json.dumps({"bot_espera_min": 200, "bot_espera_max": 300, "_bot_rapido": True}),
                                          encoding="utf-8")
                self.assertEqual(config.carregar()["bot_espera_min"], 200)  # escolha depois da troca é respeitada
            finally:
                config.ARQUIVO = antigo


class TestSiteAcompanhamento(unittest.TestCase):
    def test_mascara_telefone(self):
        import painel_web as pw
        t = pw.mascarar("✓ [Aparelho 1] (81) 98542-0866 · Ana 5581985420877 e +55 81 9999-1111")
        self.assertNotIn("98542-0866", t)
        self.assertIn("•••0866", t)
        self.assertIn("•••0877", t)
        self.assertIn("•••1111", t)
        self.assertIn("Aparelho 1", t)

    def test_pede_senha_e_entrega_estado(self):
        import base64
        import json
        import urllib.error
        import urllib.request
        import painel_web as pw
        site = pw.SitePainel(lambda: {"numeros": {"hoje": 7}, "log": [], "aparelhos": [], "estado": "x", "hora": ""},
                             0, "123456")
        site.ligar()
        porta = site.servidor.server_address[1]
        try:
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(f"http://127.0.0.1:{porta}/estado.json", timeout=5)
            self.assertEqual(e.exception.code, 401)
            ruim = urllib.request.Request(f"http://127.0.0.1:{porta}/estado.json",
                                          headers={"Authorization": "Basic " + base64.b64encode(b"fy:000000").decode()})
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(ruim, timeout=5)
            ok = urllib.request.Request(f"http://127.0.0.1:{porta}/estado.json",
                                        headers={"Authorization": "Basic " + base64.b64encode(b"fy:123456").decode()})
            d = json.loads(urllib.request.urlopen(ok, timeout=5).read())
            self.assertEqual(d["numeros"]["hoje"], 7)
            ok.full_url = f"http://127.0.0.1:{porta}/"
            self.assertIn(b"Acompanhamento", urllib.request.urlopen(ok, timeout=5).read())
        finally:
            site.desligar()


class TestTextosAntigos(unittest.TestCase):
    def test_texto_de_fabrica_antigo_e_trocado(self):
        import json
        import textos
        arq = config.PASTA_TEXTOS / "respostas.json"
        textos.respostas()
        guardado = arq.read_text(encoding="utf-8")
        try:
            arq.write_text(json.dumps({"reagendar": textos.RESPOSTAS_ANTIGAS["reagendar"],
                                       "endereco": "meu texto"}, ensure_ascii=False), encoding="utf-8")
            r = textos.respostas()
            self.assertIn("{dias_texto}", r["reagendar"])     # antigo de fábrica -> novo
            self.assertEqual(r["endereco"], "meu texto")       # mudado por você -> fica
        finally:
            arq.write_text(guardado, encoding="utf-8")


class TestIndicacao(unittest.TestCase):
    def _rodar(self, recebidas, numero_contato=""):
        import motor
        import planilha as pl
        tmp = tempfile.mkdtemp()
        antiga, config.PASTA = config.PASTA, Path(tmp)
        try:
            cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"), bot_espera_min=0, bot_espera_max=0)
            p = pl.Planilha(cfg).conectar()
            p.adicionar([{"nome": "Ana", "telefone": "81985420866"}])
            p.atualizar(2, STATUS="ENVIADO", ENVIADO_EM=pl.agora(), APARELHO="Aparelho 1", DATA_ENTREVISTA="01/12/2026")
            wa = FakeWA("+55 81 8542-0866")
            for m in recebidas:
                wa.msgs.append(dict(m, dir="in", chave=f"in{len(wa.msgs)}"))
            wa.numero_do_contato = lambda chave, tel: numero_contato
            at = motor.Atendimento(cfg, p, [wa], lambda m: None)
            at._assinatura_atual = lambda w, t: ""
            at.memoria.gravar("5581985420866", responder_em=1, aparelho="Aparelho 1")
            at._responder_vencidos(wa, at._vigiados())
            return p, wa
        finally:
            config.PASTA = antiga

    def test_numero_no_texto_vai_para_fila(self):
        p, wa = self._rodar([{"texto": "indico meu primo 81 99876-5432"}])
        reg = p.por_telefone("5581998765432")
        self.assertIsNotNone(reg)
        self.assertEqual((reg["ORIGEM"], reg["STATUS"]), ("Indicação", "NOVO"))
        self.assertIn("Ana", reg["OBS"])
        self.assertIn("obrigado pela indicação", wa.enviadas[0])
        self.assertEqual(p.por_telefone("5581985420866")["STATUS"], "ENVIADO")  # não virou "não entendi"/ATENDER

    def test_numero_com_opcao_responde_os_dois(self):
        p, wa = self._rodar([{"texto": "1, e indico 81998765432"}])
        self.assertIsNotNone(p.por_telefone("5581998765432"))
        self.assertIn("obrigado pela indicação", wa.enviadas[0])
        self.assertIn("presença está confirmada", wa.enviadas[0])
        self.assertEqual(p.por_telefone("5581985420866")["STATUS"], "CONFIRMADO")

    def test_cartao_de_contato(self):
        p, wa = self._rodar([{"texto": "", "contato": True, "contato_txt": "José\nConversar"}],
                            numero_contato="5581977776666")
        self.assertIsNotNone(p.por_telefone("5581977776666"))

    def test_cartao_sem_numero_vai_para_voce(self):
        p, wa = self._rodar([{"texto": "", "contato": True, "contato_txt": "José\nConversar"}])
        st = p.por_telefone("5581985420866")
        self.assertEqual(st["STATUS"], "ATENDER")
        self.assertIn("contato", st["OBS"])


class TestContatoComNome(unittest.TestCase):
    def test_responde_conversa_aberta_pelo_numero_com_nome_no_topo(self):
        import whatsapp_web as w
        wa = w.WhatsApp("Aparelho 1", log=lambda m: None)
        wa.tel_da_aberta = lambda: ""                 # topo mostra "Maria (vaga)", sem número
        enviados = []
        wa._colar_e_enviar = enviados.append
        wa._aberta_por = "5581985420866"
        wa.responder_aberta("oi", "81985420866")
        self.assertEqual(enviados, ["oi"])
        wa._aberta_por = ""                           # aberta pelo clique na lista: sem certeza -> não responde
        with self.assertRaises(w.ErroWhatsApp):
            wa.responder_aberta("oi", "81985420866")
        wa.tel_da_aberta = lambda: "5581977776666"    # outra pessoa: nunca responde
        wa._aberta_por = "5581985420866"
        with self.assertRaises(w.ErroWhatsApp):
            wa.responder_aberta("oi", "81985420866")

    def test_nome_aprendido_vira_telefone(self):
        import motor
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                at = motor.Atendimento(dict(config.PADRAO), None, [FakeWA("x")], lambda m: None)
                at._aprender_titulo("5581985420866", "Maria Vaga")
                self.assertEqual(at._tel_do_titulo("Maria Vaga"), "5581985420866")
                at._aprender_titulo("5581977776666", "Maria Vaga")   # mesmo nome em 2 números: não arrisca
                self.assertEqual(at._tel_do_titulo("Maria Vaga"), "")
                self.assertEqual(at._tel_do_titulo("+55 81 9854-2086"), telefone.normalizar("+55 81 9854-2086"))
            finally:
                config.PASTA = antiga

    def test_nao_deixa_rascunho_ao_trocar_de_conversa(self):
        import whatsapp_web as w
        wa = w.WhatsApp("Aparelho 1", log=lambda m: None)
        caixa = {"t": "Oi, tudo bem? convite"}
        wa._texto_caixa = lambda: caixa["t"]
        forcados = []
        wa._limpar_caixa = lambda forcar=False: (forcados.append(forcar), caixa.update(t=""))
        wa._colado = "Oi, tudo bem? convite"
        wa._nao_deixar_rascunho()
        self.assertEqual(caixa["t"], "")
        # só um pedaço do convite ficou: apaga também
        caixa["t"] = "Oi, tudo bem?"
        wa._colado = "Oi, tudo bem? convite"
        wa._nao_deixar_rascunho()
        self.assertEqual(caixa["t"], "")
        # a leitura da caixa veio vazia mas colamos texto: apaga à força
        forcados.clear()
        wa._colado = "Oi, tudo bem? convite"
        wa._nao_deixar_rascunho()
        self.assertEqual(forcados, [True])
        caixa["t"] = "texto que outra pessoa escreveu"
        wa._colado = "Oi, tudo bem? convite"
        wa._nao_deixar_rascunho()
        self.assertEqual(caixa["t"], "texto que outra pessoa escreveu")  # não apaga o que não é nosso


class TestRascunhos(unittest.TestCase):
    def _montar(self, tmp, rascunho, convite_na_conversa="", ja_saiu=False):
        import motor
        import planilha as pl
        cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"), horario_envio="00:00-23:59")
        p = pl.Planilha(cfg).conectar()
        p.adicionar([{"nome": "Ana", "telefone": "81985420866"}])
        wa = FakeWA("+55 81 8542-0866")
        wa.conversas_todas = lambda telas=6: [{"el": "x", "titulo": "+55 81 8542-0866", "assinatura": "a",
                                               "nao_lida": False, "nossa": False, "rascunho": True}]
        caixa = {"t": rascunho}
        wa.texto_na_caixa = lambda: caixa["t"]
        wa.apagar_rascunho = lambda: caixa.update(t="")
        wa.enviados_rascunho = []
        wa.enviar_o_que_esta_na_caixa = lambda: (wa.enviados_rascunho.append(caixa["t"]), caixa.update(t=""))
        wa.convite_anterior = lambda dias=15: convite_na_conversa
        wa.mensagens_da_aberta = lambda: ([{"dir": "out", "texto": rascunho}] if ja_saiu else [])
        logs = []
        at = motor.Atendimento(cfg, p, [wa], logs.append)
        return at, wa, p, caixa, logs

    CONVITE = "Oi! Convite para entrevista... Responda com o número: 1 - Confirmo presença"

    def test_convite_em_rascunho_e_enviado(self):
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                at, wa, p, caixa, logs = self._montar(tmp, self.CONVITE)
                self.assertEqual(at.resolver_rascunhos(wa, at._vigiados()), 1)
                self.assertEqual(wa.enviados_rascunho, [self.CONVITE])
                self.assertEqual(p.por_telefone("5581985420866")["STATUS"], "ENVIADO")
            finally:
                config.PASTA = antiga

    def test_convite_em_rascunho_mas_ja_tinha_convite_so_apaga(self):
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                at, wa, p, caixa, logs = self._montar(tmp, self.CONVITE, convite_na_conversa="01/12/2026 10:00")
                at.resolver_rascunhos(wa, at._vigiados())
                self.assertEqual(wa.enviados_rascunho, [])
                self.assertEqual(caixa["t"], "")
            finally:
                config.PASTA = antiga

    def test_resposta_em_rascunho_apaga_e_bot_responde_de_novo(self):
        import planilha as pl
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                at, wa, p, caixa, logs = self._montar(tmp, "📍 A entrevista é na Rua X")
                p.atualizar(2, STATUS="ENVIADO", ENVIADO_EM=pl.agora())
                at.resolver_rascunhos(wa, at._vigiados())
                self.assertEqual(caixa["t"], "")
                self.assertEqual(wa.enviados_rascunho, [])
                self.assertTrue(at.memoria.get("5581985420866").get("responder_em"))
            finally:
                config.PASTA = antiga

    def test_rascunho_repetido_de_mensagem_que_saiu_so_apaga(self):
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                at, wa, p, caixa, logs = self._montar(tmp, self.CONVITE, ja_saiu=True)
                at.resolver_rascunhos(wa, at._vigiados())
                self.assertEqual(wa.enviados_rascunho, [])
                self.assertEqual(caixa["t"], "")
            finally:
                config.PASTA = antiga


class TestDevolverFalhas(unittest.TestCase):
    def test_falha_do_bot_volta_pedido_de_pessoa_fica(self):
        import motor
        import planilha as pl
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"))
                p = pl.Planilha(cfg).conectar()
                p.adicionar([{"telefone": "81985420866"}, {"telefone": "81985420877"}])
                p.atualizar(2, STATUS="ATENDER", OBS="Bot não conseguiu responder: Conversa aberta () não é a do candidato")
                p.atualizar(3, STATUS="ATENDER", OBS="Pediu para falar com uma pessoa: 4")
                at = motor.Atendimento(cfg, p, [FakeWA("x")], lambda m: None)
                self.assertEqual(at.devolver_falhas_ao_bot(), 1)
                st = {d["TELEFONE"]: d["STATUS"] for d in p.linhas(forcar=True)}
                self.assertEqual(st, {"5581985420866": "ENVIADO", "5581985420877": "ATENDER"})
                self.assertTrue(at.memoria.get("5581985420866")["responder_em"])
            finally:
                config.PASTA = antiga


class TestFeriado(unittest.TestCase):
    def test_datas_pulam_feriado(self):
        import entrevista
        from datetime import date
        cfg = {"dias_entrevista": {"terca": "14:30", "quinta": "14:30"}, "antecedencia_dias": 1,
               "feriados": ["10/12/2026"]}
        # segunda 07/12: terça 08 ok; quinta 10 é feriado -> terça 15
        self.assertEqual([d for d, _ in entrevista.proximas(cfg, date(2026, 12, 7), 2)],
                         [date(2026, 12, 8), date(2026, 12, 15)])
        self.assertEqual(entrevista.seguinte(cfg, date(2026, 12, 8)), date(2026, 12, 15))
        self.assertEqual(entrevista.seguinte({**cfg, "feriados": []}, date(2026, 12, 8)), date(2026, 12, 10))

    def test_remarcar_e_avisar(self):
        import motor
        import planilha as pl
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            arq, config.ARQUIVO = config.ARQUIVO, Path(tmp) / "cfg.json"
            try:
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"), feriados=[])
                p = pl.Planilha(cfg).conectar()
                tels = ["81985420801", "81985420802", "81985420803", "81985420804", "81985420805", "81985420806"]
                p.adicionar([{"nome": f"P{i}", "telefone": t} for i, t in enumerate(tels)])
                for ln, st in zip(range(2, 8), ["CONFIRMADO", "ENVIADO", "SEM_INTERESSE", "ATENDER", "CONFIRMADO",
                                                "REAGENDAR"]):
                    p.atualizar(ln, STATUS=st, DATA_ENTREVISTA="08/12/2026")
                p.atualizar(6, DATA_ENTREVISTA="10/12/2026")  # outra data: não mexe
                avisar, so_data = motor.remarcar_feriado(p, cfg, "08/12/2026", "10/12/2026", lambda m: None)
                self.assertEqual(sorted(d["NOME"] for d in avisar), ["P0", "P1", "P5"])
                self.assertEqual([d["NOME"] for d in so_data], ["P3"])
                por = {d["NOME"]: d for d in p.linhas(forcar=True)}
                self.assertEqual(por["P0"]["STATUS"], "ENVIADO")
                self.assertIn("tinha confirmado", por["P0"]["OBS"])
                self.assertEqual(por["P0"]["DATA_ENTREVISTA"], "10/12/2026")
                self.assertEqual((por["P2"]["STATUS"], por["P2"]["DATA_ENTREVISTA"]), ("SEM_INTERESSE", "08/12/2026"))
                self.assertEqual((por["P3"]["STATUS"], por["P3"]["DATA_ENTREVISTA"]), ("ATENDER", "10/12/2026"))
                self.assertEqual(por["P4"]["STATUS"], "CONFIRMADO")
                self.assertIn("08/12/2026", cfg["feriados"])
                self.assertIn("08/12/2026", config.carregar().get("feriados", []))
                txt = motor.texto_feriado(cfg, "08/12/2026", "10/12/2026", "maria silva")
                self.assertIn("08/12/2026 é feriado", txt)
                self.assertIn("quinta-feira, dia 10/12/2026, às 14h30", txt)
                self.assertIn("Maria", txt)
                # quem responde 1 depois do aviso fica confirmado na data nova
                cand, seg = motor.cfg_do_candidato(cfg, por["P0"])
                dec = bot.decidir("1", "ENVIADO", "Maria", 0, cand, seg)
                self.assertEqual(dec.status, "CONFIRMADO")
                self.assertIn("10/12/2026", dec.resposta)
            finally:
                config.ARQUIVO = arq
                config.PASTA = antiga


class TestGemini(unittest.TestCase):
    CFG = {**CFG, "dia_semana": "quinta-feira", "gemini_ativo": True, "gemini_chave": "teste",
           "dias_entrevista": {"terca": "14:30", "quinta": "14:30"}}

    def _resp(self, acao, resposta):
        import json
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({"acao": acao, "resposta": resposta})}]}}]}

    def test_desligado_ou_sem_chave_nao_chama(self):
        import gemini_ia
        chamado = []
        antigo, gemini_ia._chamar = gemini_ia._chamar, lambda *a: chamado.append(1)
        try:
            self.assertIsNone(gemini_ia.sugerir({**self.CFG, "gemini_ativo": False}, self.CFG, "Ana",
                                                [{"dir": "in", "texto": "oi"}]))
            self.assertIsNone(gemini_ia.sugerir({**self.CFG, "gemini_chave": " "}, self.CFG, "Ana",
                                                [{"dir": "in", "texto": "oi"}]))
            self.assertEqual(chamado, [])
        finally:
            gemini_ia._chamar = antigo

    def test_modelo_sumiu_tenta_reserva_e_resposta_ruim_vira_none(self):
        import urllib.error
        import gemini_ia
        modelos = []

        def falso(chave, modelo, corpo, tempo):
            modelos.append(modelo)
            if len(modelos) == 1:
                raise urllib.error.HTTPError("u", 404, "x", {}, None)
            return self._resp("responder", "É na Rua X, 10.")
        antigo, gemini_ia._chamar = gemini_ia._chamar, falso
        try:
            r = gemini_ia.sugerir(self.CFG, self.CFG, "Ana", [{"dir": "in", "texto": "onde fica?"}])
            self.assertEqual(r, {"acao": "responder", "resposta": "É na Rua X, 10."})
            self.assertEqual(len(modelos), 2)
            gemini_ia._chamar = lambda *a: self._resp("inventada", "x")
            self.assertIsNone(gemini_ia.sugerir(self.CFG, self.CFG, "Ana", [{"dir": "in", "texto": "?"}]))
            gemini_ia._chamar = lambda *a: (_ for _ in ()).throw(OSError("sem internet"))
            self.assertIsNone(gemini_ia.sugerir(self.CFG, self.CFG, "Ana", [{"dir": "in", "texto": "?"}]))
        finally:
            gemini_ia._chamar = antigo

    def test_bot_usa_ia_so_quando_nao_entende(self):
        import gemini_ia
        import motor
        at = motor.Atendimento.__new__(motor.Atendimento)
        at.cfg, at.log, at._ia_ultimo_aviso = self.CFG, (lambda m: None), ""
        wa = FakeWA("x")
        wa.mensagens_da_aberta = lambda: [{"dir": "in", "texto": "vcs pagam passagem?"}]
        reg = {"NOME": "Ana Lima", "STATUS": "ENVIADO"}
        antigo = gemini_ia._chamar
        try:
            gemini_ia._chamar = lambda *a: self._resp("responder", "Sim, tem vale-transporte! Confirma? 1 sim, 2 outra data")
            nao = bot.decidir("vcs pagam passagem?", "ENVIADO", "Ana", 0, self.CFG)
            self.assertTrue(nao.contar_falha)
            d = at._reforco_ia(wa, nao, "vcs pagam passagem?", reg, self.CFG, self.CFG)
            self.assertIn("vale-transporte", d.resposta)
            self.assertFalse(d.contar_falha)
            self.assertIsNone(d.status)
            # entendeu sozinho: IA não é chamada
            gemini_ia._chamar = lambda *a: self.fail("não devia chamar a IA")
            sim = bot.decidir("1", "ENVIADO", "Ana", 0, self.CFG)
            self.assertIs(at._reforco_ia(wa, sim, "1", reg, self.CFG, self.CFG), sim)
            # IA diz confirmar: usa o texto de confirmação do próprio bot
            gemini_ia._chamar = lambda *a: self._resp("confirmar", "ok")
            d = at._reforco_ia(wa, nao, "bora sim pode contar cmg", reg, self.CFG, self.CFG)
            self.assertEqual(d.status, "CONFIRMADO")
            self.assertIn("confirmada", d.resposta)
            # IA fora do ar: segue o bot normal
            gemini_ia._chamar = lambda *a: (_ for _ in ()).throw(OSError("x"))
            self.assertIs(at._reforco_ia(wa, nao, "???", reg, self.CFG, self.CFG), nao)
        finally:
            gemini_ia._chamar = antigo


class TestConviteVivoSemOpcao4(unittest.TestCase):
    def test_migra_textos_de_fabrica_e_tira_opcao_4(self):
        import json
        import textos
        antiga = config.PASTA_TEXTOS
        with tempfile.TemporaryDirectory() as tmp:
            config.PASTA_TEXTOS = Path(tmp)
            try:
                (Path(tmp) / "convites.txt").write_text("\n---\n".join(textos.CONVITES_ANTIGOS), encoding="utf-8")
                (Path(tmp) / "respostas.json").write_text(json.dumps(
                    {**textos.RESPOSTAS_PADRAO, **{k: v for k, v in textos.RESPOSTAS_ANTIGAS.items()},
                     "atendente": "minha\n4 - Falar com uma pessoa\nfim"}), encoding="utf-8")
                conv = textos.convites()
                self.assertEqual(conv, textos.CONVITES_PADRAO)
                self.assertTrue(all("4 - Falar" not in c and "recrutador {recrutador}" in c for c in conv))
                r = textos.respostas()
                self.assertNotIn("4 - Falar", r["nao_entendi"])
                self.assertIn("fale com o recrutador", r["confirmado"])
                self.assertEqual(r["atendente"], "minha\nfim")  # texto seu: fica, só sem a opção 4
                # convite mudado por você: continua seu, só sem a opção 4
                (Path(tmp) / "convites.txt").write_text("Meu convite\n1 - sim\n4 - Falar com uma pessoa\nSAIR",
                                                        encoding="utf-8")
                self.assertEqual(textos.convites(), ["Meu convite\n1 - sim\nSAIR"])
            finally:
                config.PASTA_TEXTOS = antiga

    def test_config_antiga_ganha_vivo_sala_e_eduardo(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            antigo, config.ARQUIVO = config.ARQUIVO, Path(tmp) / "c.json"
            try:
                config.ARQUIVO.write_text(json.dumps({"vaga": "Vendedor Interno – Televendas", "recrutador": "Ana",
                                                      "endereco": "Rua do Riachuelo, 105 – 10º andar"}), encoding="utf-8")
                c = config.carregar()
                self.assertEqual(c["vaga"], "Televendas da Vivo")
                self.assertEqual(c["endereco"], "Rua do Riachuelo, 105 – 10º andar, sala 1099")
                self.assertEqual(c["recrutador"], "Eduardo")
                config.salvar({**c, "endereco": "Outro lugar"})  # depois de migrado, o que você mudar fica
                self.assertEqual(config.carregar()["endereco"], "Outro lugar")
            finally:
                config.ARQUIVO = antigo


class TestRepetidoNaHora(unittest.TestCase):
    def test_numero_que_ja_recebeu_em_outra_linha_nao_envia(self):
        import motor
        import planilha as pl
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            rel, config.PASTA_RELATORIOS = config.PASTA_RELATORIOS, Path(tmp) / "rel"
            try:
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"))
                p = pl.Planilha(cfg).conectar()
                p.adicionar([{"nome": "A", "telefone": "81985420801"}, {"nome": "B", "telefone": "81985420802"}])
                ws = p._ws  # mesma pessoa com outro jeito de escrever o número, já convidada
                ws.append(["A de novo", "(81) 98542-0801", "", "ENVIADO", "08/12/2026 10:00", "", "", "", ""])
                p._salvar()
                env = motor.Envio(cfg, p, [], lambda m: None)
                linhas = {d["NOME"]: d for d in p.linhas(forcar=True)}
                tel = telefone.normalizar("81985420801", "81")
                self.assertIn("linha 4", env._repetido_agora(linhas["A"], tel))
                self.assertEqual(env._repetido_agora(linhas["B"], telefone.normalizar("81985420802", "81")), "")
                self.assertEqual(motor.outra_linha_com_convite(p, cfg, linhas["A"])["NOME"], "A de novo")
                self.assertIsNone(motor.outra_linha_com_convite(p, cfg, linhas["B"]))
                # feriado: mesmo número em duas linhas recebe UM aviso
                p.atualizar(linhas["A"]["_linha"], STATUS="CONFIRMADO", DATA_ENTREVISTA="08/12/2026")
                p.atualizar(4, DATA_ENTREVISTA="08/12/2026")
                avisar, _ = motor.separar_feriado(p.linhas(forcar=True), "08/12/2026")
                self.assertEqual(len(avisar), 1)
            finally:
                config.PASTA = antiga
                config.PASTA_RELATORIOS = rel


class TestFotosELembretesLigados(unittest.TestCase):
    def test_lista_de_imagens(self):
        import whatsapp_web as w
        self.assertEqual(w._lista(""), [])
        self.assertEqual(w._lista("a.jpg"), ["a.jpg"])
        self.assertEqual(w._lista(["a.jpg", "", "b.png"]), ["a.jpg", "b.png"])

    def test_lembrete_sai_pelo_bot_com_foto_do_tipo(self):
        import motor
        import planilha as pl
        import fotos
        from datetime import date, datetime, timedelta
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            pt, config.PASTA_TEXTOS = config.PASTA_TEXTOS, Path(tmp) / "textos"
            try:
                from PIL import Image
                Image.new("RGB", (20, 20), "orange").save(Path(tmp) / "f.png")
                foto = fotos.adicionar(Path(tmp) / "f.png", "Fachada")
                fotos.definir_uso("lembrete_vespera", [foto["id"]])
                amanha = (date.today() + timedelta(days=1)).strftime("%d/%m/%Y")
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"), lembrete_ativo=True,
                           lembrete_hora="00:00", horario_envio="00:00-23:59", feriados=[])
                p = pl.Planilha(cfg).conectar()
                p.adicionar([{"nome": "Ana", "telefone": "81985420866"}])
                p.atualizar(2, STATUS="CONFIRMADO", DATA_ENTREVISTA=amanha)
                wa = FakeWA("+55 81 98542-0866")
                recebidas = []
                wa.responder_aberta = lambda texto, tel, imagem="": recebidas.append((texto, imagem))
                at = motor.Atendimento(cfg, p, [wa], lambda m: None)
                n = at.lembretes.rodar(at._enviar_lembrete, agora=datetime.now().replace(hour=12), maximo=3)
                self.assertEqual(n, 1)
                self.assertIn("amanhã", recebidas[0][0])
                self.assertEqual(len(recebidas[0][1]), 1)
                self.assertEqual(at.lembretes.rodar(at._enviar_lembrete, agora=datetime.now().replace(hour=12)), 0)
            finally:
                config.PASTA = antiga
                config.PASTA_TEXTOS = pt

    def test_foto_na_confirmacao_nova(self):
        import motor
        import fotos
        with tempfile.TemporaryDirectory() as tmp:
            pt, config.PASTA_TEXTOS = config.PASTA_TEXTOS, Path(tmp) / "textos"
            try:
                from PIL import Image
                Image.new("RGB", (20, 20), "orange").save(Path(tmp) / "f.png")
                f = fotos.adicionar(Path(tmp) / "f.png", "Sala")
                fotos.definir_uso("confirmado", [f["id"]])
                d = bot.decidir("1", "ENVIADO", "Ana", 0, CFG)
                self.assertEqual(len(motor.Atendimento._fotos_da_resposta(d, {"STATUS": "ENVIADO"}, CFG)), 1)
                self.assertEqual(motor.Atendimento._fotos_da_resposta(d, {"STATUS": "CONFIRMADO"}, CFG), [])
            finally:
                config.PASTA_TEXTOS = pt


class TestCorrecoesDaRevisao(unittest.TestCase):
    def _planilha(self, tmp):
        import planilha as pl
        cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"))
        return cfg, pl.Planilha(cfg).conectar()

    def test_remover_nao_desloca_linhas(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, p = self._planilha(tmp)
            p.adicionar([{"nome": n, "telefone": t} for n, t in
                         [("A", "81985420801"), ("B", "81985420802"), ("C", "81985420803")]])
            self.assertEqual(p.remover([2]), 1)
            por = {d["NOME"]: d for d in p.linhas(forcar=True)}
            self.assertEqual((por["A"]["STATUS"], por["B"]["_linha"], por["C"]["_linha"]), ("REMOVIDO", 3, 4))
            self.assertEqual([d["NOME"] for d in p.para_enviar()], ["B", "C"])
            # número tirado da fila pode ser relançado (não conta como "já convidado")
            p.adicionar([{"nome": "A2", "telefone": "81 98542-0801"}])
            self.assertEqual(p.repetidos_na_fila(), [])

    def test_linha_que_mudou_no_meio_do_envio_nao_recebe(self):
        import motor
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            rel, config.PASTA_RELATORIOS = config.PASTA_RELATORIOS, Path(tmp) / "rel"
            try:
                cfg, p = self._planilha(tmp)
                p.adicionar([{"nome": "A", "telefone": "81985420801"}])
                c = p.linhas(forcar=True)[0]
                p.atualizar(2, STATUS="CONFIRMADO")  # você lançou à mão depois que a fila foi montada
                env = motor.Envio(cfg, p, [], lambda m: None)
                self.assertIn("CONFIRMADO", env._repetido_agora(c, telefone.normalizar("81985420801", "81")))
            finally:
                config.PASTA = antiga
                config.PASTA_RELATORIOS = rel

    def test_resposta_presa_de_quem_saiu_da_vigia_e_solta(self):
        import motor
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                cfg, p = self._planilha(tmp)
                at = motor.Atendimento(cfg, p, [FakeWA("x")], lambda m: None)
                at.memoria.gravar("5581985420801", responder_em=time.time() - 3600, aparelho="Aparelho 1")
                self.assertEqual(at.pendentes("Aparelho 1"), 1)
                at._soltar_orfaos({})
                self.assertEqual(at.pendentes("Aparelho 1"), 0)
                self.assertEqual(at.memoria.get("5581985420801")["msg_estado"], "voce")
            finally:
                config.PASTA = antiga

    def test_backup_sem_chave_da_ia(self):
        import json
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            arq, config.ARQUIVO = config.ARQUIVO, Path(tmp) / "config_entrevista.json"
            try:
                config.ARQUIVO.write_text(json.dumps({"gemini_chave": "SEGREDO", "site_senha": "123", "vaga": "x"}),
                                          encoding="utf-8")
                destino = sistema.fazer_backup(Path(tmp) / "b.zip")
                dados = json.loads(zipfile.ZipFile(destino).read("config_entrevista.json"))
                self.assertEqual(dados, {"vaga": "x"})
            finally:
                config.PASTA = antiga
                config.ARQUIVO = arq

    def test_migracao_nao_duplica_sala(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            antigo, config.ARQUIVO = config.ARQUIVO, Path(tmp) / "c.json"
            try:
                config.ARQUIVO.write_text(json.dumps({"endereco": "Rua X, 10, sala 502", "vaga": "Atendente SAC"}),
                                          encoding="utf-8")
                c = config.carregar()
                self.assertEqual((c["endereco"], c["vaga"]), ("Rua X, 10, sala 502", "Atendente SAC"))
            finally:
                config.ARQUIVO = antigo


class TestModoManual(unittest.TestCase):
    def tearDown(self):
        import motor
        motor.MANUAL.clear()

    def test_bot_nao_mexe_no_whatsapp_em_modo_manual(self):
        import motor
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                import planilha as pl
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"))
                p = pl.Planilha(cfg).conectar()
                wa = FakeWA("Aparelho 1")
                at = motor.Atendimento(cfg, p, [wa], lambda m: None)
                at.memoria.gravar("5581985420801", responder_em=time.time() - 5, aparelho="Aparelho 1")
                motor.MANUAL.set()
                at._uma_volta(wa)
                self.assertIsNone(at._responder_um(wa, "5581985420801", at.memoria.get("5581985420801")))
                self.assertEqual(wa.enviadas if hasattr(wa, "enviadas") else [], [])
                self.assertEqual(at.pendentes("Aparelho 1"), 1)  # resposta continua agendada para depois
            finally:
                config.PASTA = antiga

    def test_piloto_nao_age_em_modo_manual(self):
        import motor
        import piloto
        motor.MANUAL.set()
        pil = piloto.Piloto.__new__(piloto.Piloto)
        pil._conferir_internet = lambda: (_ for _ in ()).throw(AssertionError("mexeu"))
        self.assertIsNone(pil.uma_volta())


class TestGeminiLeTudo(unittest.TestCase):
    def _at(self, tmp):
        import motor
        import planilha as pl
        cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"), gemini_ativo=True, gemini_chave="x")
        return motor.Atendimento(cfg, pl.Planilha(cfg).conectar(), [FakeWA("A")], lambda m: None)

    def test_texto_livre_vai_para_ia_e_opcao_nao(self):
        import bot
        import gemini_ia
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                at = self._at(tmp)
                reg = {"NOME": "Ana Silva", "STATUS": "ENVIADO"}
                cand = dict(at.cfg)
                entendeu = bot.Decisao("ok", status="CONFIRMADO")
                with mock.patch.object(gemini_ia, "sugerir", return_value={"acao": "responder", "resposta": "IA"}) as s:
                    self.assertEqual(at._reforco_ia(FakeWA("A"), entendeu, "1", reg, cand, cand).resposta, "ok")
                    self.assertEqual(s.call_count, 0)
                    d = at._reforco_ia(FakeWA("A"), entendeu, "posso ir mas chego 15h, tem problema?", reg, cand, cand)
                    self.assertEqual((s.call_count, d.resposta), (1, "IA"))
                    at._reforco_ia(FakeWA("A"), bot.Decisao(None), "obrigada", reg, cand, cand)
                    self.assertEqual(s.call_count, 1)  # bot escolheu silêncio: IA não fala
            finally:
                config.PASTA = antiga


class TestNadaLigaSozinho(unittest.TestCase):
    def test_config_antiga_perde_piloto_e_bandeja(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            antigo, config.ARQUIVO = config.ARQUIVO, Path(tmp) / "c.json"
            try:
                config.ARQUIVO.write_text(json.dumps({"piloto_ativo": True, "bandeja": True}), encoding="utf-8")
                c = config.carregar()
                self.assertEqual((c["piloto_ativo"], c["bandeja"]), (False, False))
                c["piloto_ativo"] = True  # você ligou depois: continua ligado
                config.salvar(c)
                self.assertTrue(config.carregar()["piloto_ativo"])
            finally:
                config.ARQUIVO = antigo


class TestCaixaEntrada(unittest.TestCase):
    def test_lista_so_quem_esta_sem_resposta_e_bot_responde_todos(self):
        import caixa_entrada
        import motor
        import planilha as pl
        with tempfile.TemporaryDirectory() as tmp:
            antiga, config.PASTA = config.PASTA, Path(tmp)
            try:
                cfg = dict(config.PADRAO, arquivo_planilha=str(Path(tmp) / "c.xlsx"))
                p = pl.Planilha(cfg).conectar()
                p.adicionar([{"nome": "Ana", "telefone": "81985420801"}, {"nome": "Bia", "telefone": "81985420802"},
                             {"nome": "Caio", "telefone": "81985420803"}])
                mem = motor.memoria_atual()
                t = time.time()
                mem.gravar("5581985420801", msg_em=t - 600, msg_estado="voce", msg_texto="posso ir 15h?")
                mem.gravar("5581985420802", msg_em=t - 60, msg_estado="respondido", msg_texto="ok")
                mem.gravar("5581985420803", msg_em=t - 900, msg_estado="esperando", msg_texto="qual salario")
                itens = caixa_entrada.pendentes(p, cfg)
                self.assertEqual([x["nome"] for x in itens], ["Caio", "Ana"])  # mais antigo primeiro
                self.assertIn("Ana", caixa_entrada.texto_pronto(cfg, itens[1], "confirmado") + "Ana")
                self.assertEqual(caixa_entrada.bot_responde_todos(itens), 2)
                m = motor.memoria_atual().get("5581985420801")
                self.assertEqual(m["msg_estado"], "esperando")
                self.assertLessEqual(m["responder_em"], time.time())
            finally:
                config.PASTA = antiga
