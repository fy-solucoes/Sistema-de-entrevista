"""Piloto automático: deixa o sistema rodando sozinho no PC.

A cada `INTERVALO` segundos ele:
  1. confere a internet (caiu / voltou → avisa);
  2. confere cada aparelho: abre o Chrome se estiver fechado; percebe quando o WhatsApp DESCONECTA
     (pede QR de novo — é o que acontece num banimento) e grava a "queda" com hora, motivo e quantos
     convites aquele aparelho tinha mandado no dia; quando o aparelho VOLTA (QR lido de novo), grava a volta;
  3. liga o bot se estiver desligado;
  4. começa o envio sozinho quando: tem fila + está no horário + tem aparelho conectado com limite + não
     foi parado à mão. Se o envio parou (banimento, fim do horário, sem internet), recomeça quando der;
  5. avisa (notificação do Windows) quando a fila está vazia ou acabando.

Histórico de quedas e avisos: candidatos/piloto.json
"""
import json
import threading
import time
from datetime import datetime

import config
import entrevista
import motor
import sistema

INTERVALO = 60           # segundos entre uma conferência e outra
AVISO_FILA_HORAS = 3     # repete o aviso de fila vazia/acabando a cada X horas
ESPERA_REINICIO = 600    # se um envio automático terminou sem enviar nada, espera 10 min para tentar de novo
RECARREGAR_QR = 300      # recarrega a página do QR a cada 5 min (o QR vence)


class Piloto(threading.Thread):
    def __init__(self, app):
        """`app` precisa ter: cfg, planilha, aparelhos (dict nome->WhatsApp), log(msg), envio, atend,
        iniciar_bot(), iniciar_envio_auto(), mostrar_aviso(texto), envio_parado_a_mao (bool)."""
        super().__init__(daemon=True)
        self.app = app
        self.parar = threading.Event()
        self.acordar = threading.Event()
        self.arq = config.caminho("candidatos/piloto.json")
        self.dados = self._carregar()
        self.internet = True
        self._abrindo: set[str] = set()
        self._recarregado: dict[str, float] = {}
        self.situacao = "Iniciando..."

    # ---------- histórico ----------
    def _carregar(self) -> dict:
        try:
            d = json.loads(self.arq.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            d = {}
        d.setdefault("aparelhos", {})
        d.setdefault("avisos", {})
        return d

    def _salvar(self):
        try:
            self.arq.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.arq.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.dados, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.arq)
        except OSError:
            pass

    def quedas(self, nome: str) -> list[dict]:
        return self.dados["aparelhos"].get(nome, {}).get("quedas", [])

    def estado_salvo(self, nome: str) -> str:
        return self.dados["aparelhos"].get(nome, {}).get("estado", "")

    # ---------- avisos ----------
    def _avisar(self, chave: str, titulo: str, texto: str, horas: float = 0):
        """Notificação do Windows + aviso na tela + log. Com `horas`, não repete antes disso."""
        agora = time.time()
        if horas and agora - self.dados["avisos"].get(chave, 0) < horas * 3600:
            return
        self.dados["avisos"][chave] = agora
        self._salvar()
        sistema.notificar(titulo, texto)
        self.app.log(f"🔔 {titulo} — {texto}")
        try:
            self.app.mostrar_aviso(f"{titulo}: {texto}")
        except Exception:  # noqa: BLE001
            pass

    # ---------- partes da conferência ----------
    def _conferir_internet(self):
        ok = sistema.internet_ok()
        if ok != self.internet:
            if ok:
                self._avisar("internet_voltou", "Internet voltou", "O FY Entrevista continuou sozinho.")
            else:
                self._avisar("internet_caiu", "Sem internet", "Envio e bot esperando a conexão voltar.", horas=1)
        self.internet = ok
        return ok

    def _abrir_em_segundo_plano(self, wa):
        if wa.nome in self._abrindo:
            return
        self._abrindo.add(wa.nome)

        def abre():
            try:
                wa.abrir(esperar_login_seg=0)
            except Exception as e:  # noqa: BLE001
                self.app.log(f"[{wa.nome}] " + " ".join(str(e).split())[:600])
            finally:
                self._abrindo.discard(wa.nome)
        threading.Thread(target=abre, daemon=True).start()

    def _conferir_aparelhos(self) -> list:
        conectados = []
        for nome, wa in list(self.app.aparelhos.items()):
            if self.parar.is_set():
                break
            est = wa.estado()
            if est == "fechado":
                if self.app.cfg.get("piloto_conectar", True):
                    self._abrir_em_segundo_plano(wa)
                continue
            if est == "ocupado":  # está enviando agora: está conectado
                est = "conectado"
            if est == "carregando":
                continue  # decide na próxima volta
            reg = self.dados["aparelhos"].setdefault(nome, {"estado": "", "quedas": []})
            antes = reg.get("estado", "")
            if est == "conectado":
                conectados.append(wa)
                if antes in ("qr", "banido"):
                    if reg["quedas"] and not reg["quedas"][-1].get("fim"):
                        reg["quedas"][-1]["fim"] = datetime.now().strftime("%d/%m/%Y %H:%M")
                    self._avisar(f"volta_{nome}", f"✅ {nome} voltou",
                                 "WhatsApp conectado de novo. Os envios recomeçam sozinhos.")
            elif est in ("qr", "banido") and antes == "conectado":
                try:
                    hoje = self.app.planilha.enviados_hoje(nome)
                except Exception:  # noqa: BLE001
                    hoje = None
                motivo = "aviso de banimento na tela" if est == "banido" else "WhatsApp desconectou (pediu QR Code)"
                reg["quedas"].append({"inicio": datetime.now().strftime("%d/%m/%Y %H:%M"), "fim": "",
                                      "motivo": motivo, "enviados_no_dia": hoje})
                self._avisar(f"queda_{nome}", f"⚠ {nome} desconectou do WhatsApp",
                             f"{motivo}. Pode ser banimento. O envio desse aparelho parou e está tudo gravado. "
                             "Quando o número voltar, leia o QR Code na janela do Chrome: o envio recomeça sozinho.")
            elif est in ("qr", "banido") and not antes:
                self._avisar(f"qr_{nome}", f"{nome} precisa do QR Code",
                             "Leia o QR Code na janela do Chrome com o celular desse aparelho.", horas=6)
            if est in ("qr", "banido"):
                # o QR Code do WhatsApp vence em poucos minutos: mantém um QR válido esperando você
                if time.time() - self._recarregado.get(nome, 0) >= RECARREGAR_QR:
                    self._recarregado[nome] = time.time()
                    if est == "qr" and antes in ("qr", "banido"):
                        wa.recarregar()
            if est != antes:
                reg["estado"] = est
                reg["desde"] = datetime.now().strftime("%d/%m/%Y %H:%M")
                self._salvar()
        return conectados

    def _conferir_fila(self) -> int:
        try:
            fila = len(self.app.planilha.fila())
        except Exception:  # noqa: BLE001 - Excel aberto etc.
            return -1
        if not motor.dentro_do_horario(self.app.cfg):
            return fila
        cfg = dict(self.app.cfg)
        entrevista.atualizar_cfg(cfg)
        selecao = f"{cfg.get('dia_semana', '')}, {cfg.get('data', '')}".strip(", ")
        minimo = int(self.app.cfg.get("aviso_fila_min", 10))
        if fila == 0:
            self._avisar("fila_vazia", "Fila vazia — faltam números",
                         f"Não há números na fila para a seleção de {selecao}. Coloque novos na aba Candidatos.",
                         horas=AVISO_FILA_HORAS)
        elif fila < minimo:
            self._avisar("fila_baixa", f"Fila acabando ({fila} números)",
                         f"Faltam números para a seleção de {selecao}. Coloque novos na aba Candidatos.",
                         horas=AVISO_FILA_HORAS)
        return fila

    def _talvez_enviar(self, conectados, fila):
        app = self.app
        if not app.cfg.get("piloto_enviar", True) or getattr(app, "envio_parado_a_mao", False):
            return
        if app.envio and app.envio.is_alive():
            return
        if fila <= 0 or not conectados or not self.internet or not motor.dentro_do_horario(app.cfg):
            return
        ultimo = app.envio
        if ultimo is not None and ultimo.enviados == 0 and time.time() - getattr(ultimo, "fim", 0) < ESPERA_REINICIO:
            return  # o último envio terminou sem conseguir mandar nada: espera um pouco antes de tentar de novo
        com_limite = [wa for wa in conectados
                      if motor.limite_do_aparelho(app.cfg, wa.nome) > app.planilha.enviados_hoje(wa.nome)]
        if not com_limite:
            return
        app.log("🤖 Piloto automático: começando o envio da fila.")
        app.iniciar_envio_auto()

    # ---------- laço ----------
    def conferir_agora(self):
        self.acordar.set()

    def desligar(self):
        self.parar.set()
        self.acordar.set()

    def uma_volta(self):
        if motor.MANUAL.is_set():
            return  # modo manual: não recarrega, não reconecta, não começa envio
        internet = self._conferir_internet()
        # confere os aparelhos mesmo sem internet: a tela mostra o estado real de cada um
        conectados = self._conferir_aparelhos()
        if not internet:
            conectados_envio = []
        else:
            conectados_envio = conectados
        if conectados_envio and self.app.cfg.get("piloto_bot", True) and not (self.app.atend and self.app.atend.is_alive()):
            self.app.iniciar_bot()
        fila = self._conferir_fila()
        try:
            self._talvez_enviar(conectados_envio, fila)
        except Exception as e:  # noqa: BLE001 - planilha aberta no Excel etc.: tenta na próxima volta
            self.app.log(f"🤖 Piloto: não consegui conferir o envio agora ({motor._msg_erro(e)}). Tento de novo em 1 min.")
        partes = ["🟢 internet" if internet else "🔴 sem internet",
                  f"{len(conectados)}/{len(self.app.aparelhos)} aparelho(s) conectado(s)"]
        if fila >= 0:
            partes.append(f"fila: {fila}")
        partes.append(f"conferido às {datetime.now():%H:%M}")
        self.situacao = "  ·  ".join(partes)

    def run(self):
        self.app.log("🤖 Piloto automático ligado: conecta, envia e responde sozinho.")
        while not self.parar.is_set():
            try:
                self.uma_volta()
            except Exception as e:  # noqa: BLE001 - o piloto nunca morre
                self.app.log(f"🤖 Piloto: erro ({motor._msg_erro(e)}). Continuo.")
            self.acordar.wait(INTERVALO)
            self.acordar.clear()
        self.app.log("🤖 Piloto automático desligado.")
