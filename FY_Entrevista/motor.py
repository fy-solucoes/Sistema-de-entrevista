"""Os dois trabalhos do sistema, cada um numa thread:

    Envio        lê a planilha e manda o convite para quem está com STATUS vazio/NOVO,
                 revezando entre os aparelhos conectados (cada um com seu limite do dia)
    Atendimento  olha as conversas não lidas de todos os aparelhos e responde pelas regras do bot

Proteções contra bloqueio do WhatsApp (o número comum cai com volume alto de mensagens novas):
    - limite por aparelho por dia, contado pela planilha (fechar e abrir não zera)
    - intervalo sorteado entre envios + pausa longa a cada X envios
    - só envia dentro do horário configurado
    - várias versões do convite, sorteadas
    - aparelho que cai ou erra 3 vezes seguidas sai do revezamento
"""
import csv
import json
import random
import re
import threading
import time
from datetime import date, datetime

import bot
import config
import entrevista
import fotos
import gemini_ia
import lembrete
import planilha as pl
import sistema
import telefone
import textos
from whatsapp_web import ErroWhatsApp

_SEM_INVISIVEIS = re.compile(r"[​-‏‪-‮⁦-⁩ ﻿]")
RE_TITULO_TEL = re.compile(r"^[+\d\s().\-]{10,}$")


def limite_do_aparelho(cfg, nome) -> int:
    for a in cfg.get("aparelhos", []):
        if a.get("nome") == nome:
            return int(a.get("limite_dia", cfg.get("limite_dia", 30)))
    return int(cfg.get("limite_dia", 30))


def dentro_do_horario(cfg, agora: datetime | None = None) -> bool:
    agora = agora or datetime.now()
    try:
        ini, fim = [x.strip() for x in str(cfg.get("horario_envio", "08:00-19:00")).split("-")]
        hi, mi = map(int, ini.split(":"))
        hf, mf = map(int, fim.split(":"))
    except ValueError:
        return True
    m = agora.hour * 60 + agora.minute
    return hi * 60 + mi <= m < hf * 60 + mf


def segundos_ate_fim_do_horario(cfg, agora: datetime | None = None) -> float:
    """Quanto falta (s) para acabar o horário de envio de hoje (0 se já acabou)."""
    agora = agora or datetime.now()
    try:
        fim = str(cfg.get("horario_envio", "08:00-19:00")).split("-")[1].strip()
        hf, mf = map(int, fim.split(":"))
    except (ValueError, IndexError):
        return 0.0
    m = agora.hour * 3600 + agora.minute * 60 + agora.second
    return max(0.0, hf * 3600 + mf * 60 - m)


def intervalo_espalhado(cfg, faltam_enviar: int, agora: datetime | None = None) -> float:
    """Modo 'espalhar no dia': distribui os convites que faltam pelo resto do horário, como uma pessoa
    faria (sem rajadas). Nunca menos que o intervalo mínimo configurado; no máximo 45 min."""
    resto = segundos_ate_fim_do_horario(cfg, agora)
    minimo = float(cfg.get("intervalo_min", 60))
    if faltam_enviar <= 0 or resto <= 0:
        return minimo
    base = resto / (faltam_enviar + 0.5)
    return max(minimo, min(2700.0, base * random.uniform(0.7, 1.3)))


def cfg_do_candidato(cfg: dict, reg: dict) -> tuple[dict, dict]:
    """(dados da entrevista deste candidato, dados da data seguinte para quem pedir outra)."""
    c = dict(cfg)
    d = entrevista.ler_data(reg.get("DATA_ENTREVISTA", ""))
    if d:
        c.update(entrevista.dados_da_data(cfg, d))
    else:
        entrevista.atualizar_cfg(c)
        d = entrevista.ler_data(c.get("data", "")) or date.today()
    seg = dict(cfg)
    seg.update(entrevista.dados_da_data(cfg, entrevista.seguinte(cfg, max(d, date.today()))))
    return c, seg


class Envio(threading.Thread):
    """Envia os convites da fila. Controles (usados pela tela):
        pausar() / continuar()   segura o envio onde está
        pular_espera()           corta a espera atual e envia o próximo já
        parar.set()              termina depois da mensagem atual
    `estado` e `proximo_em` mostram na tela o que ele está fazendo e a contagem regressiva."""

    DESCANSO_APARELHO = 300   # aparelho que errou 3 vezes seguidas descansa 5 min
    ESPERA_RECONEXAO = 600    # se nenhum aparelho estiver conectado, espera até 10 min

    def __init__(self, cfg, planilha, aparelhos, log, ao_terminar=None):
        super().__init__(daemon=True)
        self.cfg, self.planilha, self.aparelhos, self.log = cfg, planilha, aparelhos, log
        self.ao_terminar = ao_terminar
        self.parar = threading.Event()
        self._pausado = threading.Event()
        self._pular = threading.Event()
        self.estado = "Preparando..."
        self.proximo_em = 0.0  # timestamp do próximo envio (0 = agora / nenhum)
        self.enviados = 0
        self.total = 0
        self.fim = 0.0

    # ---------- controles ----------
    def pausar(self):
        self._pausado.set()
        self.log("⏸ Envio pausado. Clique em Continuar quando quiser.")

    def continuar(self):
        if self._pausado.is_set():
            self._pausado.clear()
            self.log("▶ Envio continuando.")

    def pular_espera(self):
        self._pular.set()

    @property
    def pausado(self) -> bool:
        return self._pausado.is_set()

    def _esperar(self, segundos: float, motivo: str):
        """Espera `segundos` respeitando Parar, Pular e Pausar."""
        self._pular.clear()
        self.proximo_em = time.time() + segundos
        self.estado = motivo
        while not self.parar.is_set():
            if self._pular.is_set():
                self._pular.clear()
                self.log("⏭ Espera pulada: enviando o próximo agora.")
                break
            if self._pausado.is_set():
                restante = max(0.0, self.proximo_em - time.time())
                self.estado = "⏸ Pausado"
                self.proximo_em = 0
                while self._pausado.is_set() and not self.parar.is_set() and not self._pular.is_set():
                    time.sleep(0.3)
                self.estado = motivo
                self.proximo_em = time.time() + restante  # continua a contagem de onde parou
                continue
            if time.time() >= self.proximo_em:
                break
            time.sleep(0.3)
        self.proximo_em = 0

    def _esperar_internet(self) -> bool:
        """Sem internet: espera voltar (sem limite de tempo). False só se mandarem parar."""
        if sistema.internet_ok():
            return True
        self.log("📡 Sem internet. O envio espera a conexão voltar e continua sozinho.")
        while not self.parar.is_set():
            self._esperar(20, "📡 Sem internet — esperando voltar")
            if sistema.internet_ok():
                self.log("📡 Internet voltou. Continuando o envio.")
                return True
        return False

    def _segurar_se_pausado(self):
        if self._pausado.is_set():
            self.estado = "⏸ Pausado"
            while self._pausado.is_set() and not self.parar.is_set():
                time.sleep(0.3)

    # ---------- planilha e relatório ----------
    def _gravar(self, linha, **campos) -> bool:
        """Grava na planilha tentando várias vezes (Excel aberto trava o arquivo). Nunca derruba o envio."""
        for tentativa in range(6):
            try:
                self.planilha.atualizar(linha, **campos)
                return True
            except Exception as e:  # noqa: BLE001
                if tentativa == 0:
                    self.log(f"⚠ Não consegui gravar na planilha ({_msg_erro(e)}). FECHE O EXCEL — tentando de novo...")
                time.sleep(5)
        self.log("⚠ A planilha não foi atualizada para esse número (o relatório do dia guardou o envio).")
        return False

    def _relatorio(self):
        config.PASTA_RELATORIOS.mkdir(exist_ok=True)
        arq = config.PASTA_RELATORIOS / f"envios_{datetime.now():%Y-%m-%d}.csv"
        novo = not arq.exists()
        f = arq.open("a", newline="", encoding="utf-8-sig")
        w = csv.writer(f, delimiter=";")
        if novo:
            w.writerow(["Data/Hora", "Aparelho", "Nome", "Telefone", "Entrevista", "Resultado", "Detalhe"])
        return f, w

    @staticmethod
    def ja_enviados_nos_relatorios(dias: int = 30) -> set[str]:
        """Telefones que aparecem como 'enviado' nos relatórios recentes: proteção contra convite duplicado
        mesmo se a planilha não tiver sido gravada (Excel aberto, programa fechado no meio...)."""
        ultimo: dict[str, str] = {}  # telefone -> último resultado (a verificação pode desfazer um "enviado")
        limite = time.time() - dias * 86400
        try:
            arquivos = sorted(config.PASTA_RELATORIOS.glob("envios_*.csv"))  # nome tem a data: ordem cronológica
        except OSError:
            return set()
        for arq in arquivos:
            try:
                if arq.stat().st_mtime < limite:
                    continue
                with arq.open(encoding="utf-8-sig") as fh:
                    for row in csv.DictReader(fh, delimiter=";"):
                        tel = telefone.normalizar(row.get("Telefone") or "")
                        if tel:
                            ultimo[tel] = (row.get("Resultado") or "").strip()
            except (OSError, csv.Error):
                continue
        return {t for t, r in ultimo.items() if r in ("enviado", "confirmado")}

    # ---------- aparelhos ----------
    def _escolher_aparelho(self, cota, descanso, vez, tem_trabalho=None):
        agora = time.time()
        prontos = [wa for wa in self.aparelhos if cota.get(wa.nome, 0) > 0 and descanso.get(wa.nome, 0) <= agora]
        prontos = [wa for wa in prontos if wa.conectado(esperar=0) and (tem_trabalho is None or tem_trabalho(wa))]
        if prontos:
            return prontos[vez % len(prontos)], None
        com_cota = [wa for wa in self.aparelhos if cota.get(wa.nome, 0) > 0]
        if not com_cota:
            return None, "limite"
        if any(descanso.get(wa.nome, 0) > agora for wa in com_cota):
            return None, "descanso"
        return None, "desconectado"

    def _esperar_manual(self):
        """Modo manual ligado: o envio fica parado (sem tocar no WhatsApp) até você desligar."""
        self.log("✋ Modo manual: envio de convites parado até você desligar.")
        antes = self.estado
        while MANUAL.is_set() and not self.parar.is_set():
            self.estado, self.proximo_em = "✋ Modo manual (envio parado)", 0
            time.sleep(1)
        self.estado = antes
        if not self.parar.is_set():
            self.log("▶ Modo manual desligado: envio de convites continua.")

    def _repetido_agora(self, c: dict, tel: str) -> str:
        """Última checagem antes de mandar o convite: o número já está em OUTRA linha que recebeu convite
        (ou está com a equipe), ou o relatório de envios diz que já foi. Devolve o motivo ('' = pode enviar)."""
        ddd = self.cfg["ddd_padrao"]
        try:
            linhas = self.planilha.linhas(forcar=True)
        except Exception:  # noqa: BLE001 - Excel travado: segue com as outras proteções
            linhas = []
        for d in linhas:
            if d["_linha"] == c["_linha"]:
                # a própria linha mudou depois que a fila foi montada (você editou, o bot adotou, outro aparelho...)
                st = d["STATUS"].upper()
                if telefone.normalizar(d["TELEFONE"], ddd) != tel:
                    return "A linha mudou na planilha (outro número nela agora)"
                if st not in ("", "NOVO"):
                    return f"Esta linha já está como {st}"
                continue
            if not d["TELEFONE"]:
                continue
            st = d["STATUS"].upper()
            if st in pl.NAO_CONTA_COMO_CONVITE:
                continue
            if telefone.normalizar(d["TELEFONE"], ddd) == tel:
                return f"Número repetido: já está na linha {d['_linha']} ({st})"
        if not c.get("ENVIADO_EM") and tel in self.ja_enviados_nos_relatorios():
            return "Número repetido: o relatório de envios mostra convite já enviado"
        return ""

    # ---------- envio ----------
    def run(self):
        f = None
        try:
            entrevista.atualizar_cfg(self.cfg)
            if self.cfg.get("verificar_antes", True):
                self.estado = "🔎 Conferindo envios anteriores"
                self.log("🔎 Conferindo se os convites das últimas 48 h foram mesmo enviados...")
                try:
                    r = verificar_anteriores(self.cfg, self.planilha, self.aparelhos, self.log, parar=self.parar)
                    self.log(f"🔎 Conferência: {r['conferidos']} conferido(s), {r['ok']} ok, "
                             f"{r['reenviar']} voltaram para a fila, {r['rascunhos']} rascunho(s) apagado(s)"
                             + (f", {r['pulados']} ficaram para depois (aparelho desconectado)" if r["pulados"] else ""))
                except Exception as e:  # noqa: BLE001 - a conferência nunca impede o envio
                    self.log(f"🔎 Conferência não terminou ({_msg_erro(e)}). Seguindo com o envio.")
            self.log(f"Convites para a entrevista de {self.cfg['dia_semana']}, {self.cfg['data']} às {self.cfg['hora']}.")
            cota = {}
            for wa in self.aparelhos:
                lim = limite_do_aparelho(self.cfg, wa.nome)
                ja = self.planilha.enviados_hoje(wa.nome)
                cota[wa.nome] = max(0, lim - ja)
                if wa.conectado(esperar=0):
                    self.log(f"{wa.nome}: {ja} enviados hoje, limite {lim}, restam {cota[wa.nome]}.")
            # Proteção contra convite duplicado: o relatório diz que já foi, mas a planilha não registrou
            # (ENVIADO_EM vazio = Excel travado / programa fechado no meio). Se a linha tem ENVIADO_EM e o
            # STATUS foi apagado, é reenvio de propósito (pessoa ou conferência): envia.
            ja_enviados = self.ja_enviados_nos_relatorios()
            # Repetidos: o mesmo número duas vezes na fila, ou na fila e já enviado antes → sai da fila
            try:
                rep = self.planilha.repetidos_na_fila()
                if rep:
                    self.planilha.remover([d["_linha"] for d in rep], "REPETIDO", "Número repetido")
                    self.log(f"🧹 {len(rep)} número(s) repetido(s) tirado(s) da fila (cada pessoa recebe um convite só).")
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ Não consegui tirar os repetidos da fila ({_msg_erro(e)}). Sigo sem repetir pela memória.")
            fila_planilha = self.planilha.para_enviar()
            fila, vistos = [], set()
            for c in fila_planilha:
                tel_c = telefone.normalizar(c["TELEFONE"], self.cfg["ddd_padrao"])
                if tel_c and tel_c in vistos:
                    continue  # repetido que não deu para apagar da planilha
                if not c["ENVIADO_EM"] and tel_c in ja_enviados:
                    self._gravar(c["_linha"], STATUS="REPETIDO",
                                 OBS="Já recebeu convite (está no relatório de envios); não enviei de novo")
                    continue
                vistos.add(tel_c)
                fila.append(c)
            pulados = len(fila_planilha) - len(fila)
            if pulados:
                self.log(f"{pulados} número(s) da fila já receberam convite ou estão repetidos — não envio de novo.")
            ja_enviados = set()  # daqui para frente: só os enviados nesta rodada
            self.total = len(fila)
            self.log(f"{len(fila)} candidato(s) na fila.")
            if not fila:
                return

            # ---- DIVISÃO DA FILA: cada candidato fica reservado para UM aparelho (nunca os dois) ----
            nomes = [wa.nome for wa in self.aparelhos]
            por_nome = {wa.nome: wa for wa in self.aparelhos}
            filas: dict[str, list] = {n: [] for n in nomes}
            reservas: dict[int, dict] = {}
            ligados = {n for n in nomes if por_nome[n].conectado(esperar=0)}
            ordem = ([n for n in nomes if cota.get(n, 0) > 0 and n in ligados]
                     or [n for n in nomes if cota.get(n, 0) > 0] or nomes)
            k = 0
            for c in fila:
                dono = c["APARELHO"] if c["APARELHO"] in filas else ""
                if dono and dono not in ligados and not c["ENVIADO_EM"] and ligados:
                    # reservado para um aparelho que caiu/foi banido e nunca tentou: passa para um conectado
                    self.log(f"↪ {c['NOME'] or telefone.bonito(c['TELEFONE'])}: estava reservado para o {dono} "
                             "(desconectado) — vai por outro aparelho")
                    dono = ""
                if not dono:
                    dono = ordem[k % len(ordem)]
                    k += 1
                    reservas[c["_linha"]] = {"APARELHO": dono}
                filas[dono].append(c)
            if reservas:
                try:
                    self.planilha.atualizar_varios(reservas)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ Não consegui gravar a divisão na planilha ({_msg_erro(e)}). Sigo com ela na memória.")
            self.log("📋 Fila dividida: " + " · ".join(f"{n}: {len(filas[n])}" for n in nomes)
                     + " (cada candidato só recebe pelo aparelho dele).")
            tentados: set[int] = set()  # linhas que já tentaram por um aparelho: só esse aparelho tenta de novo

            def restantes() -> int:
                return sum(len(v) for v in filas.values())

            def proximo_para(wa):
                """Próximo da fila DESTE aparelho; se ela acabou, pega um nunca tentado de aparelho sem cota/desconectado."""
                if filas[wa.nome]:
                    return filas[wa.nome].pop(0)
                for outro, lista in filas.items():
                    if outro == wa.nome or not lista:
                        continue
                    o = por_nome[outro]
                    if cota.get(outro, 0) > 0 and o.conectado(esperar=0):
                        continue  # o dono está trabalhando: não mexe na fila dele
                    for j, c in enumerate(lista):
                        # só muda de aparelho quem foi reservado AGORA e nunca tentou (sem risco de já ter saído)
                        if c["_linha"] not in tentados and c["_linha"] in reservas:
                            lista.pop(j)
                            self.log(f"↪ {c['NOME'] or telefone.bonito(c['TELEFONE'])}: passou do {outro} "
                                     f"(sem limite/desconectado) para o {wa.nome}")
                            return c
                return None

            def tem_trabalho(wa) -> bool:
                if filas[wa.nome]:
                    return True
                return any(c["_linha"] not in tentados and c["_linha"] in reservas for n, lista in filas.items() if n != wa.nome
                           and not (cota.get(n, 0) > 0 and por_nome[n].conectado(esperar=0)) for c in lista)

            f, w = self._relatorio()
            erros = {wa.nome: 0 for wa in self.aparelhos}
            descanso: dict[str, float] = {}
            vez = 0
            pausa_a_cada = max(0, int(self.cfg.get("pausa_a_cada", 0)))
            tentativas: dict[int, int] = {}
            espera_reconexao_ate = 0.0
            sem_prioridade_ate: dict[str, float] = {}
            while restantes() and not self.parar.is_set():
                self._segurar_se_pausado()
                if self.parar.is_set():
                    break
                if not dentro_do_horario(self.cfg):
                    self.log(f"Fora do horário de envio ({self.cfg['horario_envio']}). Continue no próximo horário.")
                    break
                if not self._esperar_internet():
                    break
                wa, motivo = self._escolher_aparelho(cota, descanso, vez, tem_trabalho)
                if wa is None:
                    if motivo == "limite":
                        self.log("Todos os aparelhos chegaram no limite de hoje (o resto da fila fica para amanhã, "
                                 "cada um no aparelho dele).")
                        break
                    if motivo == "descanso":
                        volta = min(t for t in descanso.values() if t > time.time())
                        self._esperar(volta - time.time(), "Aparelho descansando depois de erros")
                        continue
                    if not espera_reconexao_ate:
                        espera_reconexao_ate = time.time() + self.ESPERA_RECONEXAO
                        self.log("⚠ Nenhum aparelho com fila está conectado. Reconecte na aba Envio — espero até 10 min.")
                    if time.time() > espera_reconexao_ate:
                        self.log("Envio parado: nenhum aparelho com fila conectado há 10 min.")
                        break
                    self._esperar(15, "Esperando um aparelho conectar")
                    continue
                espera_reconexao_ate = 0.0
                if MANUAL.is_set():
                    self._esperar_manual()
                    continue
                # PRIORIDADE: candidato que respondeu é atendido antes de mandar convite novo (até 10 min)
                if respostas_pendentes(wa.nome) and time.time() >= sem_prioridade_ate.get(wa.nome, 0):
                    n = respostas_pendentes(wa.nome)
                    self.log(f"💬 [{wa.nome}] {n} candidato(s) esperando resposta: respondo primeiro, depois sigo o envio.")
                    limite_prio = time.time() + 600
                    while respostas_pendentes(wa.nome) and time.time() < limite_prio and not self.parar.is_set():
                        self._esperar(5, f"💬 Respondendo candidatos primeiro ({respostas_pendentes(wa.nome)})")
                    if respostas_pendentes(wa.nome):  # o bot não deu conta em 10 min: não trava o envio
                        sem_prioridade_ate[wa.nome] = time.time() + 600
                    continue
                c = proximo_para(wa)
                if c is None:
                    vez += 1
                    continue
                vez += 1
                tel = telefone.normalizar(c["TELEFONE"], self.cfg["ddd_padrao"])
                if not tel:
                    self._gravar(c["_linha"], STATUS="ERRO", OBS="Telefone inválido")
                    continue
                if tel in ja_enviados:  # mesmo número duas vezes: já foi nesta rodada
                    continue
                nome_log = c["NOME"] or telefone.bonito(tel)
                motivo_rep = self._repetido_agora(c, tel)
                if motivo_rep:  # conferido de novo NA HORA de enviar (a planilha pode ter mudado no meio do dia)
                    self._gravar(c["_linha"], STATUS="REPETIDO", OBS=motivo_rep[:200])
                    self.log(f"🧹 {nome_log}: {motivo_rep} — não enviei")
                    continue
                self.estado = f"Enviando para {nome_log} ({self.enviados + 1}/{self.total}) pelo {wa.nome}"
                msg = textos.sortear_convite(self.cfg, c["NOME"])
                tentados.add(c["_linha"])
                try:
                    img = imagem_do_convite(self.cfg)
                    r = wa.enviar(tel, msg, int(self.cfg.get("dias_sem_repetir", 15)), **({"imagem": img} if img else {}))
                except Exception as e:  # noqa: BLE001 - qualquer falha: tenta de novo PELO MESMO APARELHO
                    filas[wa.nome].append(c)  # nunca passa para o outro número: o convite pode ter saído
                    if not sistema.internet_ok():  # caiu a internet: não conta tentativa
                        self.log(f"📡 Internet caiu ao enviar para {nome_log} — vai de novo pelo {wa.nome} quando voltar")
                        continue
                    if not wa.conectado(esperar=0):  # o aparelho caiu: culpa do aparelho, não do número
                        self.log(f"⚠ {wa.nome} desconectou ao enviar para {nome_log} — fica reservado para o {wa.nome}")
                        continue
                    erros[wa.nome] = erros.get(wa.nome, 0) + 1
                    tentativas[c["_linha"]] = tentativas.get(c["_linha"], 0) + 1
                    msg_e = _msg_erro(e)
                    if tentativas[c["_linha"]] < 2:
                        self.log(f"↻ [{wa.nome}] {nome_log}: {msg_e} — tento de novo no fim da fila (pelo mesmo aparelho)")
                    else:
                        filas[wa.nome].remove(c)
                        self._gravar(c["_linha"], STATUS="ERRO", OBS=msg_e[:200], APARELHO=wa.nome)
                        w.writerow([pl.agora(), wa.nome, c["NOME"], tel, self.cfg["data"], "erro", msg_e])
                        f.flush()
                        self.log(f"✗ [{wa.nome}] {nome_log}: {msg_e} (marcado ERRO)")
                    if erros[wa.nome] >= 3:
                        erros[wa.nome] = 0
                        descanso[wa.nome] = time.time() + self.DESCANSO_APARELHO
                        self.log(f"{wa.nome} errou 3 vezes seguidas: descansa 5 min e volta.")
                    self._esperar(5, "Tentando de novo")
                    continue
                erros[wa.nome] = 0
                if r == "ja_contatado":
                    # já existe convite nosso na conversa: NÃO repete; o bot responde o que o candidato mandou
                    antigo = getattr(wa, "ultimo_convite_em", "") or pl.agora()
                    data_ent = self.cfg["data"]
                    try:
                        dt = datetime.strptime(antigo[:10], "%d/%m/%Y").date()
                        data_ent = entrevista.fmt(entrevista.proximas(self.cfg, dt, 1)[0][0])
                    except (ValueError, IndexError):
                        pass
                    self._gravar(c["_linha"], STATUS="ENVIADO", ENVIADO_EM=antigo, DATA_ENTREVISTA=data_ent,
                                 APARELHO=wa.nome, OBS=f"Já tinha convite na conversa ({antigo}): não repeti")
                    w.writerow([pl.agora(), wa.nome, c["NOME"], tel, data_ent, "ja_contatado", antigo])
                    f.flush()
                    ja_enviados.add(tel)
                    self.log(f"⏭ {nome_log}: já recebeu convite em {antigo} — não repeti (o bot responde o que ele mandou)")
                    self._esperar(3, "Conferindo o próximo")
                    continue
                if r == "sem_whatsapp":
                    self._gravar(c["_linha"], STATUS="SEM_WHATSAPP", ENVIADO_EM=pl.agora(), APARELHO=wa.nome)
                    w.writerow([pl.agora(), wa.nome, c["NOME"], tel, "", "sem whatsapp", ""])
                    f.flush()
                    self.log(f"– {nome_log}: número sem WhatsApp")
                    continue
                # registra PRIMEIRO no relatório (protege contra duplicar mesmo se a planilha falhar)
                w.writerow([pl.agora(), wa.nome, c["NOME"], tel, self.cfg["data"], "enviado", ""])
                f.flush()
                ja_enviados.add(tel)
                self.enviados += 1
                cota[wa.nome] -= 1
                self._gravar(c["_linha"], STATUS="ENVIADO", ENVIADO_EM=pl.agora(), OBS="",
                             DATA_ENTREVISTA=self.cfg["data"], APARELHO=wa.nome)
                self.log(f"✓ [{wa.nome}] {nome_log} · {self.enviados}/{self.total} · restam {cota[wa.nome]} hoje neste aparelho")
                if not restantes() or not any(v > 0 for v in cota.values()):
                    continue  # foi o último: não precisa esperar
                if self.cfg.get("espalhar_no_dia", True):
                    faltam = min(restantes(), sum(v for v in cota.values() if v > 0))
                    espera = intervalo_espalhado(self.cfg, faltam)
                    self.log(f"🕐 Próximo convite em ~{espera / 60:.0f} min (cota espalhada no horário: "
                             f"{faltam} ainda hoje). As respostas dos candidatos continuam na hora.")
                    self._esperar(espera, "🕐 Espalhando os convites no dia")
                elif pausa_a_cada and self.enviados % pausa_a_cada == 0:
                    espera = random.uniform(float(self.cfg["pausa_min"]), float(self.cfg["pausa_max"]))
                    self.log(f"☕ Pausa de proteção: {espera / 60:.0f} min (use 'Pular espera' para seguir agora).")
                    self._esperar(espera, "☕ Pausa de proteção")
                else:
                    espera = random.uniform(float(self.cfg["intervalo_min"]), float(self.cfg["intervalo_max"]))
                    self._esperar(espera, "Aguardando o próximo envio")
            self.log(f"Envio terminado: {self.enviados} convite(s) enviado(s) agora.")
            if self.enviados and self.cfg.get("verificar_antes", True) and not self.parar.is_set():
                # conferência final: abre de novo as conversas desta rodada e confere que o convite está lá
                self.estado = "🔎 Conferindo os convites desta rodada"
                try:
                    r = verificar_anteriores(self.cfg, self.planilha, self.aparelhos, self.log, horas=12, parar=self.parar,
                                            voltar_erros=False)
                    self.log(f"🔎 Conferência final: {r['conferidos']} conferido(s), {r['ok']} ok, "
                             f"{r['reenviar']} voltaram para a fila (vão no próximo envio)")
                except Exception as e:  # noqa: BLE001
                    self.log(f"🔎 Conferência final não terminou ({_msg_erro(e)}).")
        except Exception as e:  # noqa: BLE001 - último recurso: mostra na tela em vez de morrer calado
            self.log(f"Envio parou com erro inesperado: {_msg_erro(e)}")
        finally:
            self.estado = "Parado"
            self.proximo_em = 0
            self.fim = time.time()
            if f:
                f.close()
            if self.ao_terminar:
                self.ao_terminar()


_LOCK_VERIFICAR = threading.Lock()


def verificar_anteriores(cfg, planilha, aparelhos, log, horas: float = 48, parar=None,
                         voltar_erros: bool = True, maximo: int = 0) -> dict:
    """Uma conferência por vez (envio e bot usam o mesmo arquivo verificados.json)."""
    with _LOCK_VERIFICAR:
        return _verificar_anteriores(cfg, planilha, aparelhos, log, horas, parar, voltar_erros, maximo)


def _verificar_anteriores(cfg, planilha, aparelhos, log, horas, parar, voltar_erros, maximo) -> dict:
    """Confere no WhatsApp se os convites marcados ENVIADO nas últimas `horas` estão mesmo na conversa
    (no aparelho que enviou). O que não estiver volta para a fila; linhas com ERRO também voltam.
    Já conferidos ficam em candidatos/verificados.json e não são abertos de novo.
    Devolve {'conferidos', 'ok', 'reenviar', 'rascunhos', 'pulados'}."""
    arq = config.caminho("candidatos/verificados.json")
    try:
        feitos = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        feitos = {}
    res = {"conferidos": 0, "ok": 0, "reenviar": 0, "rascunhos": 0, "pulados": 0}
    por_nome = {wa.nome: wa for wa in aparelhos}
    limite = time.time() - horas * 3600
    linhas = planilha.linhas(forcar=True)

    # ERRO: volta para a fila (ganha novas tentativas)
    for d in linhas if voltar_erros else []:
        if d["STATUS"].upper() == "ERRO" and d["TELEFONE"]:
            chave = "erro:" + telefone.normalizar(d["TELEFONE"], cfg["ddd_padrao"])
            if feitos.get(chave):
                continue  # já voltou uma vez e falhou de novo: fica como ERRO para a equipe olhar
            feitos[chave] = pl.agora()
            planilha.atualizar(d["_linha"], STATUS="", OBS=f"Voltou para a fila (antes: {d['OBS']})"[:200])
            res["reenviar"] += 1
            log(f"↻ {d['NOME'] or telefone.bonito(d['TELEFONE'])}: estava com ERRO — voltou para a fila (1 vez)")

    for d in linhas:
        if parar is not None and parar.is_set():
            break
        if MANUAL.is_set():
            break  # você está usando o WhatsApp: confere depois
        if maximo and res["conferidos"] >= maximo:
            break  # o resto fica para a próxima rodada (não segura o bot muito tempo)
        if d["STATUS"].upper() != "ENVIADO" or not d["ENVIADO_EM"]:
            continue
        try:
            quando = datetime.strptime(d["ENVIADO_EM"][:16], "%d/%m/%Y %H:%M").timestamp()
        except ValueError:
            continue
        tel = telefone.normalizar(d["TELEFONE"], cfg["ddd_padrao"])
        if quando < limite or not tel or feitos.get(tel) == d["ENVIADO_EM"]:
            continue
        wa = por_nome.get(d["APARELHO"]) or (aparelhos[0] if len(aparelhos) == 1 else None)
        if wa is None or not wa.conectado(esperar=0):
            res["pulados"] += 1  # o aparelho que enviou não está conectado: confere outra hora
            continue
        try:
            r = wa.verificar_envio(tel, d["ENVIADO_EM"][:10])
        except Exception as e:  # noqa: BLE001
            log(f"Verificação de {telefone.bonito(tel)}: não consegui abrir a conversa ({_msg_erro(e)})")
            res["pulados"] += 1
            continue
        res["conferidos"] += 1
        if r["rascunho"]:
            res["rascunhos"] += 1
        nome = d["NOME"] or telefone.bonito(tel)
        if r["ok"]:
            res["ok"] += 1
            feitos[tel] = d["ENVIADO_EM"]
            if r["rascunho"]:
                log(f"🧹 {nome}: convite OK, apaguei um rascunho que tinha ficado na caixa")
            continue
        if not r.get("certeza", True):
            # Não achou o convite, mas a conversa pode não ter carregado: NÃO reenvia (nunca duplicar).
            feitos[tel] = d["ENVIADO_EM"]
            planilha.atualizar(d["_linha"], OBS=f"Conferência: {r['motivo']} — confira a conversa"[:200])
            log(f"❔ {nome}: {r['motivo']}. Não reenviei (para não duplicar) — confira a conversa.")
            continue
        res["reenviar"] += 1
        planilha.atualizar(d["_linha"], STATUS="", OBS=f"Reenviar: {r['motivo']} (verificação)"[:200])
        _registrar_relatorio(wa.nome, d["NOME"], tel, "nao_confirmado", r["motivo"])
        log(f"↻ {nome}: {r['motivo']} — voltou para a fila")
    try:
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(feitos, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return res


def _registrar_relatorio(aparelho, nome, tel, resultado, detalhe=""):
    try:
        config.PASTA_RELATORIOS.mkdir(exist_ok=True)
        arq = config.PASTA_RELATORIOS / f"envios_{datetime.now():%Y-%m-%d}.csv"
        novo = not arq.exists()
        with arq.open("a", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            if novo:
                w.writerow(["Data/Hora", "Aparelho", "Nome", "Telefone", "Entrevista", "Resultado", "Detalhe"])
            w.writerow([pl.agora(), aparelho, nome, tel, "", resultado, detalhe])
    except OSError:
        pass


class Memoria:
    """O que o bot já viu e respondeu em cada conversa (candidatos/bot_memoria.json).
    Sobrevive a fechar e abrir o programa: nunca responde a mesma mensagem duas vezes."""

    def __init__(self, arquivo):
        self.arquivo = arquivo
        self._lock = threading.Lock()
        try:
            self.dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.dados = {}

    def get(self, tel) -> dict:
        return self.dados.get(tel, {})

    def gravar(self, tel, **campos):
        with self._lock:
            self.dados.setdefault(tel, {}).update(campos)
            try:
                self.arquivo.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.arquivo.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.dados, ensure_ascii=False, indent=1), encoding="utf-8")
                tmp.replace(self.arquivo)
            except OSError:
                pass


# Situações da Caixa de respostas que pedem uma pessoa
PRECISA_VOCE = {"voce", "falhou_tentando"}

# Status que o bot vigia: quem recebeu convite e ainda pode responder 1, 2, 3 ou 4.
# CONFIRMADO continua sendo lido (para aparecer na Caixa de respostas), mas o bot NÃO responde mais.
VIGIAR = {"ENVIADO", "CONFIRMADO", "REAGENDAR"}
# Status de quem ainda NÃO recebeu convite por esta planilha (fila/erro): se a conversa já tem convite nosso
# (mandado por outra instalação, outro PC, versão antiga), o bot assume e responde.
ADOTAR = {"", "NOVO", "ERRO"}

# O atendimento ligado agora (o envio pergunta a ele se há resposta para dar antes de mandar convite)
_ATEND: dict = {"obj": None}

# ✋ MODO MANUAL: você está usando o WhatsApp Web. Bot, envio, conferências e piloto não mexem no navegador
# (não abrem conversa, não recarregam, não colam texto) até você desligar.
MANUAL = threading.Event()
VARRER_A_CADA = 30 * 60  # bot ligado: confere TODAS as conversas vigiadas a cada 30 min


def em_modo_manual() -> bool:
    return MANUAL.is_set()


def respostas_pendentes(nome_aparelho: str, folga: float = 30) -> int:
    """Quantos candidatos desse aparelho estão esperando resposta do bot agora (ou nos próximos `folga` s).
    Responder quem escreveu tem PRIORIDADE sobre mandar convite novo."""
    a = _ATEND["obj"]
    if a is None or not a.is_alive():
        return 0
    try:
        return a.pendentes(nome_aparelho, folga)
    except Exception:  # noqa: BLE001
        return 0


class Atendimento(threading.Thread):
    """Fica de olho em TODAS as conversas dos números que receberam convite (não só nas não lidas):
    se a última mensagem mudou e é do candidato, responde — mesmo que alguém já tenha aberto no celular."""

    def __init__(self, cfg, planilha, aparelhos, log, ao_mudar=None):
        super().__init__(daemon=True)
        self.cfg, self.planilha, self.aparelhos, self.log = cfg, planilha, aparelhos, log
        self.ao_mudar = ao_mudar  # avisa a tela que algum STATUS mudou
        self.parar = threading.Event()
        self.memoria = Memoria(config.caminho("candidatos/bot_memoria.json"))
        self._varredura: dict[str, float] = {}  # última vez que rolou a lista inteira, por aparelho
        self._nomes = {wa.nome for wa in aparelhos}
        self._ultima_rotacao: dict[str, float] = {}
        self._ultimo_rascunho: dict[str, float] = {}
        self._ia_ultimo_aviso = ""
        self.lembretes = lembrete.Lembretes(cfg, planilha, config.caminho("candidatos/lembretes.json"), log)
        self._ultimo_lembrete = 0.0
        self._ultima_conferencia = time.time()  # 1ª conferência de envios 20 min depois de ligar
        self.rascunhos_resolvidos = 0
        self._varrer = True             # ao ligar: confere todas as conversas (pega quem ficou sem resposta)
        self.sem_resposta_achados = 0
        self.progresso = ""
        self.ultima_varredura = ""
        self._varrida_em = 0.0          # conferência completa a cada VARRER_A_CADA (ninguém fica para trás)
        _ATEND["obj"] = self

    # ---------- cada aparelho tem a SUA conversa com o candidato ----------
    def _aparelho_de(self, tel, reg=None) -> str:
        """Em qual aparelho está a conversa que o bot tem que responder ('' = não sei)."""
        ap = self.memoria.get(tel).get("aparelho", "")
        if ap in self._nomes:
            return ap
        ap = (reg or {}).get("APARELHO", "")
        return ap if ap in self._nomes else ""

    def _assinatura(self, tel, aparelho) -> str | None:
        m = self.memoria.get(tel)
        por_ap = m.get("assinaturas") or {}
        if aparelho in por_ap:
            return por_ap[aparelho]
        if m.get("aparelho", aparelho) == aparelho:
            return m.get("assinatura")  # memória antiga (antes de separar por aparelho)
        return None

    def _assinaturas_com(self, tel, aparelho, valor) -> dict:
        d = dict(self.memoria.get(tel).get("assinaturas") or {})
        d[aparelho] = valor
        return d

    def pendentes(self, nome_aparelho: str, folga: float = 30) -> int:
        limite = time.time() + folga
        n = 0
        for tel, m in list(self.memoria.dados.items()):
            quando = m.get("responder_em") or 0
            if quando and quando <= limite and m.get("aparelho", nome_aparelho) == nome_aparelho:
                n += 1
        return n

    def _vigiados(self) -> dict:
        dias = int(self.cfg.get("bot_dias_vigiando", 15))
        limite = datetime.now().timestamp() - dias * 86400
        saida = {}
        for d in self.planilha.linhas():
            if d["STATUS"].upper() not in VIGIAR:
                continue
            try:
                enviado = datetime.strptime(d["ENVIADO_EM"][:16], "%d/%m/%Y %H:%M").timestamp()
            except ValueError:
                enviado = limite  # sem data: vigia mesmo assim
            if enviado >= limite:
                tel = telefone.normalizar(d["TELEFONE"], self.cfg["ddd_padrao"])
                if tel:
                    saida[tel] = d
        return saida

    def _tel_do_titulo(self, titulo: str) -> str:
        # o WhatsApp põe caracteres invisíveis de direção do texto em volta do número (‪+55 81 ...‬)
        titulo = re.sub(r"[​-‏‪-‮⁦-⁩ ﻿]", " ", titulo or "")
        if not RE_TITULO_TEL.match(titulo.strip()):
            # contato salvo com NOME no celular: só vale se já vimos esse nome na conversa de um candidato
            return self._nomes_vistos().get(titulo.strip().lower(), "")
        return telefone.normalizar(titulo, self.cfg["ddd_padrao"])

    def _nomes_vistos(self) -> dict:
        """{nome do contato no WhatsApp (minúsculo): telefone} aprendidos ao abrir a conversa pelo número.
        Nome repetido em dois números não vale (não dá para saber qual é)."""
        agora = time.time()
        if agora - getattr(self, "_nomes_t", 0) > 30:
            mapa, repetidos = {}, set()
            for tel, m in list(self.memoria.dados.items()):
                n = (m.get("titulo_wa") or "").strip().lower()
                if n:
                    if n in mapa and mapa[n] != tel:
                        repetidos.add(n)
                    mapa[n] = tel
            self._nomes_cache = {k: v for k, v in mapa.items() if k not in repetidos}
            self._nomes_t = agora
        return self._nomes_cache

    def _aprender_titulo(self, tel, titulo):
        t = _SEM_INVISIVEIS.sub(" ", titulo or "").strip()
        if t and not RE_TITULO_TEL.match(t) and self.memoria.get(tel).get("titulo_wa") != t:
            self.memoria.gravar(tel, titulo_wa=t)
            self._nomes_t = 0

    def _soltar_orfaos(self, vigiados):
        """Resposta agendada de quem saiu do acompanhamento (você mudou o status, voltou para a fila...):
        o bot não vai responder; vai para 'Precisa de você' em vez de travar o envio e a conferência."""
        atrasado = time.time() - 600
        for tel, m in list(self.memoria.dados.items()):
            quando = m.get("responder_em") or 0
            if quando and quando < atrasado and tel not in vigiados:
                self.memoria.gravar(tel, responder_em=0, msg_estado="voce",
                                    msg_obs="Saiu do acompanhamento do bot antes da resposta: veja você")

    def _uma_volta(self, wa):
        if MANUAL.is_set():
            return
        vigiados = self._vigiados()
        if wa is self.aparelhos[0]:
            self._soltar_orfaos(vigiados)
        # 1º responde quem já está esperando; 2º procura respostas novas; 3º responde o que venceu nesse meio-tempo
        self._responder_vencidos(wa, vigiados)
        self._detectar(wa, vigiados)
        self._responder_vencidos(wa, vigiados)
        # rascunho que ficou ao sair de uma conversa: resolve já
        deixados = getattr(wa, "rascunhos_deixados", None)
        while deixados:
            tel = deixados.pop()
            if self.parar.is_set() or em_modo_manual():
                break
            try:
                if self._resolver_um_rascunho(wa, tel, vigiados):
                    self.rascunhos_resolvidos += 1
            except Exception as e:  # noqa: BLE001
                msg = _msg_erro(e)
                if not _erro_de_pagina(msg):
                    self.log(f"📝 [{wa.nome}] {telefone.bonito(tel)}: rascunho não resolvido ({msg}), tento depois")
        # rascunhos esquecidos na lista (convite/resposta que não saiu): resolve a cada 3 min
        if time.time() - self._ultimo_rascunho.get(wa.nome, 0) >= 180:
            self._ultimo_rascunho[wa.nome] = time.time()
            try:
                self.resolver_rascunhos(wa, vigiados)
            except Exception as e:  # noqa: BLE001
                msg = _msg_erro(e)
                if not _erro_de_pagina(msg):
                    self.log(f"📝 [{wa.nome}] Não consegui conferir os rascunhos ({msg}). Tento daqui a pouco.")
        # lembretes da véspera/do dia (a cada 2 min, poucos por vez, com o bot em dia)
        if self.aparelhos and wa is self.aparelhos[0] and time.time() - self._ultimo_lembrete >= 120 \
                and not any(self.pendentes(w.nome, folga=0) for w in self.aparelhos):
            self._ultimo_lembrete = time.time()
            try:
                self.lembretes.rodar(self._enviar_lembrete, maximo=3)
            except Exception as e:  # noqa: BLE001 - nunca derruba o bot
                self.log(f"🔔 Lembretes: {_msg_erro(e)}")
        # 2ª conferência dos convites (a cada 20 min, com o bot em dia, até 8 conversas):
        # convite que não chegou volta para a fila
        hora_de_conferir = time.time() - self._ultima_conferencia >= self.CONFERIR_ENVIOS_SEG
        if self.aparelhos and wa is self.aparelhos[0] and hora_de_conferir and not any(self.pendentes(w.nome, folga=0) for w in self.aparelhos):
            self._ultima_conferencia = time.time()
            self.conferir_envios()
        # 4º conferência contínua: abre UMA conversa vigiada (a conferida há mais tempo) a cada 20 s
        if time.time() - self._ultima_rotacao.get(wa.nome, 0) >= self.ROTACAO_SEG \
                and not self.pendentes(wa.nome, folga=0):
            self._ultima_rotacao[wa.nome] = time.time()
            alvo = self._mais_antigo_para_conferir(wa, vigiados)
            if alvo:
                self._conferir_seguro(wa, alvo, vigiados[alvo])

    # ---------- conferência: ninguém fica sem resposta ----------
    TENTATIVAS_RESPOSTA = 5   # erros seguidos ao responder antes de passar para você (com espera crescente)
    ROTACAO_SEG = 20          # conferência contínua: 1 conversa a cada 20 s por aparelho
    def _enviar_lembrete(self, row: dict, texto: str):
        """Manda um lembrete pelo aparelho que conversa com o candidato (levanta erro se não saiu)."""
        tel = telefone.normalizar(row["TELEFONE"], self.cfg["ddd_padrao"])
        if not tel:
            raise ValueError("telefone inválido")
        ap = self.memoria.get(tel).get("aparelho") or row.get("APARELHO", "")
        conectados = [w for w in self.aparelhos if w.conectado(esperar=0)]
        wa = next((w for w in conectados if w.nome == ap), None) or (conectados[0] if conectados else None)
        if wa is None:
            raise ErroWhatsApp("nenhum WhatsApp conectado")
        tipo = getattr(self.lembretes, "tipo_atual", "vespera")
        responder_manual(wa, tel, texto, lambda m: None, imagem=fotos.fotos_para(f"lembrete_{tipo}"))
        self.memoria.gravar(tel, msg_obs="Lembrete da entrevista enviado")

    CONFERIR_ENVIOS_SEG = 1200  # 2ª conferência dos convites enviados (até 8 conversas por vez)

    def conferir_envios(self, horas: float = 24) -> dict | None:
        try:
            r = verificar_anteriores(self.cfg, self.planilha, self.aparelhos, self.log, horas=horas, parar=self.parar,
                                     voltar_erros=False, maximo=8)
        except Exception as e:  # noqa: BLE001 - nunca derruba o bot
            self.log(f"🔎 2ª conferência não terminou ({_msg_erro(e)}). Tento de novo em 20 min.")
            return None
        if r["conferidos"] or r["reenviar"]:
            self.log(f"🔎 2ª conferência: {r['conferidos']} conferido(s), {r['ok']} ok, "
                     f"{r['reenviar']} voltaram para a fila")
        return r

    RECONFERIR_SEG = 1800     # a mesma conversa é reconferida no máximo a cada 30 min

    def _do_aparelho(self, wa, tel, reg) -> bool:
        """Essa conversa deve ser conferida neste aparelho? (o que enviou o convite; sem registro: qualquer um)"""
        ap = reg.get("APARELHO", "")
        if ap in self._nomes:
            return ap == wa.nome
        ap = self.memoria.get(tel).get("aparelho", "")
        return ap == wa.nome if ap in self._nomes else True

    def _mais_antigo_para_conferir(self, wa, vigiados, idade=None, pular=()) -> str:
        idade = self.RECONFERIR_SEG if idade is None else idade
        limite = time.time() - idade
        melhor, quando = "", None
        for tel, reg in vigiados.items():
            m = self.memoria.get(tel)
            if tel in pular or m.get("responder_em") or not self._do_aparelho(wa, tel, reg):
                continue
            c = float(m.get("conferido_em_" + wa.nome, 0))
            if c <= limite and (quando is None or c < quando):
                melhor, quando = tel, c
        return melhor

    def _conferir_seguro(self, wa, tel, reg) -> bool:
        try:
            return self.conferir_conversa(wa, tel, reg)
        except Exception as e:  # noqa: BLE001
            self.memoria.gravar(tel, **{"conferido_em_" + wa.nome: time.time() - self.RECONFERIR_SEG + 300})
            msg = _msg_erro(e)
            if not _erro_de_pagina(msg):
                self.log(f"🔎 [{wa.nome}] {reg['NOME'] or telefone.bonito(tel)}: não consegui conferir ({msg}), tento depois")
            return False

    def conferir_conversa(self, wa, tel, reg) -> bool:
        """Abre a conversa e confere se a ÚLTIMA mensagem é do candidato e ainda não foi respondida.
        Se for, agenda a resposta para logo (ele já esperou). True = estava sem resposta."""
        with wa.lock:
            item = next((c["el"] for c in wa.conversas_visiveis() if self._tel_do_titulo(c["titulo"]) == tel), None)
            novas, aberta = wa.abrir_e_ler(tel, item)  # clica na lista se estiver visível (rápido)
            self._aprender_titulo(tel, aberta)
            if not aberta and not novas:
                self.memoria.gravar(tel, **{"conferido_em_" + wa.nome: time.time()})
                return False
        mem = self.memoria.get(tel)
        self.memoria.gravar(tel, **{"conferido_em_" + wa.nome: time.time()})
        ultima = novas[-1] if novas else None
        if not ultima or ultima["chave"] == mem.get("ultima_recebida") or mem.get("responder_em"):
            return False
        espera = random.uniform(20, 60)
        texto = next((m["texto"] for m in reversed(novas) if m["texto"].strip()), "[áudio/figurinha]")
        self.memoria.gravar(tel, responder_em=time.time() + espera, aparelho=wa.nome,
                            msg_texto=texto[:300], msg_em=time.time(), msg_estado="esperando",
                            msg_obs="achado na conferência")
        self.log(f"🔎 [{wa.nome}] {reg['NOME'] or telefone.bonito(tel)}: estava SEM RESPOSTA (\"{texto[:50]}\") "
                 f"→ respondo em ~{espera:.0f} s")
        self.sem_resposta_achados += 1
        return True

    def varredura_completa(self, wa, vigiados) -> tuple[int, int]:
        """Confere TODAS as conversas vigiadas deste aparelho (as conferidas há mais de 5 min).
        Responde no meio do caminho quem já venceu. Devolve (conferidas, sem resposta)."""
        feitas = achadas = 0
        try:
            agora = time.time()
            for c in wa.conversas_todas(telas=40):
                tel = self._tel_do_titulo(c["titulo"])
                if tel in vigiados and c.get("nossa") and not c["nao_lida"]:
                    self.memoria.gravar(tel, **{"conferido_em_" + wa.nome: agora})
        except Exception:  # noqa: BLE001 - sem a lista, confere uma por uma
            pass
        tentadas: set[str] = set()
        while not self.parar.is_set() and not MANUAL.is_set():
            tel = self._mais_antigo_para_conferir(wa, vigiados, idade=300, pular=tentadas)
            if not tel:
                break
            tentadas.add(tel)  # cada conversa uma vez por conferência (com erro, fica para a conferência contínua)
            if self._conferir_seguro(wa, tel, vigiados[tel]):
                achadas += 1
            feitas += 1
            self.progresso = f"Conferindo conversas: {feitas} feitas ({wa.nome})"
            if feitas % 2 == 0:  # candidato que escreveu agora não espera a conferência acabar
                self._responder_vencidos(wa, vigiados)
                try:
                    self._detectar(wa, vigiados)
                except Exception:  # noqa: BLE001
                    pass
                self._responder_vencidos(wa, vigiados)
        self._responder_vencidos(wa, vigiados)
        return feitas, achadas

    def pedir_varredura(self):
        self._varrer = True

    def esperando(self) -> list[dict]:
        """Quem está esperando resposta do bot agora: [{'tel','nome','aparelho','em'}] (em = segundos)."""
        agora = time.time()
        saida = []
        try:
            regs = {telefone.normalizar(d["TELEFONE"], self.cfg["ddd_padrao"]): d for d in self.planilha.linhas()}
        except Exception:  # noqa: BLE001
            regs = {}
        for tel, m in list(self.memoria.dados.items()):
            q = m.get("responder_em") or 0
            if q:
                d = regs.get(tel, {})
                saida.append({"tel": tel, "nome": d.get("NOME", ""), "aparelho": m.get("aparelho", ""),
                              "em": q - agora, "status": d.get("STATUS", "")})
        return sorted(saida, key=lambda x: x["em"])

    def _detectar(self, wa, vigiados):
        """Acha conversas vigiadas que mudaram e agenda a resposta (espera configurada)."""
        # a cada minuto (e na primeira volta) rola a lista inteira: acha quem ficou fora de vista
        agora = time.time()
        completa = agora - self._varredura.get(wa.nome, 0) >= 60
        lista = wa.conversas_todas() if completa else wa.conversas_visiveis()
        if completa:
            self._varredura[wa.nome] = agora
        alvos, vistos, adotar = [], set(), []
        for c in lista:
            tel = self._tel_do_titulo(c["titulo"])
            if not tel or tel in vistos:
                continue
            nossa = c.get("nossa", False)
            if tel not in vigiados:
                # conversa de quem não está sendo vigiado em que ELE falou por último: pode ser resposta a um
                # convite mandado por outra instalação/versão/celular. Confere uma vez por mudança na conversa.
                if (c["nao_lida"] or not nossa) and self.memoria.get(tel).get("conferido_" + wa.nome) != c["assinatura"]:
                    vistos.add(tel)
                    adotar.append((c, tel))
                continue
            vistos.add(tel)
            if nossa and not c["nao_lida"]:
                # a última mensagem é nossa: está respondido, não precisa abrir
                self.memoria.gravar(tel, **{"conferido_em_" + wa.nome: agora})
                continue
            mem = self.memoria.get(tel)
            if not c["nao_lida"] and self._assinatura(tel, wa.nome) == c["assinatura"] \
                    and (mem.get("checado_" + wa.nome) == c["assinatura"] or mem.get("responder_em")):
                continue  # nada mudou e já foi conferida assim
            alvos.append((c, tel))
        alvos.sort(key=lambda x: not x[0]["nao_lida"])  # não lidas primeiro
        for c, tel in alvos[:15]:  # no máximo 15 conversas por volta em cada aparelho
            if self.parar.is_set():
                return
            try:
                self._detectar_um(wa, c, tel, vigiados[tel])
                self.memoria.gravar(tel, **{"checado_" + wa.nome: c["assinatura"], "conferido_em_" + wa.nome: time.time()})
            except Exception as e:  # noqa: BLE001 - um candidato com problema não trava os outros
                msg = _msg_erro(e)
                if not _erro_de_pagina(msg):
                    self.log(f"[{wa.nome}] {vigiados[tel]['NOME'] or telefone.bonito(tel)}: erro ao ler ({msg})")
        for c, tel in adotar[:5]:
            if self.parar.is_set():
                return
            try:
                reg = self._adotar(wa, c, tel)
                if reg:
                    vigiados[tel] = reg
                    self._detectar_um(wa, c, tel, reg)
            except Exception as e:  # noqa: BLE001
                msg = _msg_erro(e)
                if not _erro_de_pagina(msg):
                    self.log(f"[{wa.nome}] {telefone.bonito(tel)}: erro ao conferir conversa ({msg})")

    def _adotar(self, wa, c, tel):
        """Conversa não lida de número que a planilha não vigia: se tem convite NOSSO recente, passa a vigiar
        (marca ENVIADO com a data do convite) para o bot responder. Devolve a linha da planilha ou None."""
        dias = int(self.cfg.get("bot_dias_vigiando", 15))
        with wa.lock:
            visivel = next((v["el"] for v in wa.conversas_visiveis() if self._tel_do_titulo(v["titulo"]) == tel), None)
            wa.abrir_e_ler(tel, visivel)
            convite = wa.convite_anterior(dias)
        self.memoria.gravar(tel, **{"conferido_" + wa.nome: c["assinatura"]})
        if not convite:
            return None
        reg = self.planilha.por_telefone(tel)
        if reg is None:
            self.planilha.adicionar([{"telefone": tel, "origem": "Achado na conversa"}])
            reg = self.planilha.por_telefone(tel)
            if reg is None:
                return None
        elif reg["STATUS"].upper() not in ADOTAR:
            return None  # SAIR, ATENDER, SEM_WHATSAPP...: não mexe
        data_ent = self.cfg.get("data", "")
        try:
            dt = datetime.strptime(convite[:10], "%d/%m/%Y").date()
            data_ent = entrevista.fmt(entrevista.proximas(self.cfg, dt, 1)[0][0])
        except (ValueError, IndexError, KeyError):
            pass
        campos = dict(STATUS="ENVIADO", ENVIADO_EM=convite, DATA_ENTREVISTA=data_ent, APARELHO=wa.nome,
                      OBS=f"Convite achado na conversa ({convite}): o bot assumiu")
        self.planilha.atualizar(reg["_linha"], **campos)
        reg = dict(reg, **campos)
        self.memoria.gravar(tel, aparelho=wa.nome)
        self.log(f"📎 [{wa.nome}] {telefone.bonito(tel)}: respondeu a um convite que não estava na planilha "
                 f"({convite}) — o bot assumiu")
        if self.ao_mudar:
            self.ao_mudar()
        return reg

    def _detectar_um(self, wa, c, tel, reg):
        visivel = next((v["el"] for v in wa.conversas_visiveis() if self._tel_do_titulo(v["titulo"]) == tel), None)
        novas, titulo = wa.abrir_e_ler(tel, visivel)
        self._aprender_titulo(tel, titulo)
        ultima = novas[-1] if novas else None
        mem = self.memoria.get(tel)
        assin = self._assinaturas_com(tel, wa.nome, c["assinatura"])
        if not ultima or ultima["chave"] == mem.get("ultima_recebida"):
            # nada novo do candidato NESTE aparelho (não mexe no que está agendado em outro aparelho)
            if mem.get("aparelho", wa.nome) == wa.nome:
                extra = {"msg_estado": "manual"} if (not ultima and mem.get("msg_estado") in PRECISA_VOCE) else {}
                self.memoria.gravar(tel, assinaturas=assin, responder_em=0, **extra)
            else:
                self.memoria.gravar(tel, assinaturas=assin)
            return
        if mem.get("responder_em") and mem.get("aparelho", wa.nome) == wa.nome:
            self.memoria.gravar(tel, assinaturas=assin)  # já agendado: responde a última na hora
            return
        espera = random.uniform(float(self.cfg.get("bot_espera_min", 180)), float(self.cfg.get("bot_espera_max", 300)))
        texto = next((m["texto"] for m in reversed(novas) if m["texto"].strip()), "[áudio/figurinha]")
        self.memoria.gravar(tel, assinaturas=assin, responder_em=time.time() + espera, aparelho=wa.nome,
                            msg_texto=texto[:300], msg_em=time.time(), msg_estado="esperando", msg_obs="")
        quando = f"~{espera / 60:.0f} min" if espera >= 90 else f"~{espera:.0f} s"
        self.log(f"⏳ [{wa.nome}] {reg['NOME'] or telefone.bonito(tel)}: {texto[:60]}  → respondo em {quando}")

    def _responder_vencidos(self, wa, vigiados):
        agora = time.time()
        for tel, reg in list(vigiados.items()):
            if self.parar.is_set():
                return
            quando = self.memoria.get(tel).get("responder_em") or 0
            if not quando or quando > agora:
                continue
            ap = self._aparelho_de(tel, reg)
            if ap and ap != wa.nome:
                continue  # a conversa está no OUTRO aparelho: ele responde quando for a vez dele
            try:
                novo = self._responder_um(wa, tel, reg)
                self.memoria.gravar(tel, erros=0)
            except Exception as e:  # noqa: BLE001 - um candidato com problema não trava os outros
                novo = "ATENDER" if self._falhou(wa, tel, reg, e) else None
            if novo:
                # o STATUS mudou: o resto desta volta já usa o novo (quem foi para ATENDER sai da vigia)
                if novo.upper() in VIGIAR:
                    reg["STATUS"] = novo
                else:
                    vigiados.pop(tel, None)

    def _responder_um(self, wa, tel, reg):
        if MANUAL.is_set():
            return None  # modo manual: a resposta fica agendada; ao sair, o bot confere se você já respondeu
        # Segura o WhatsApp do abrir ao responder: o envio de convites não troca de conversa no meio.
        with wa.lock:
            item = next((c["el"] for c in wa.conversas_visiveis() if self._tel_do_titulo(c["titulo"]) == tel), None)
            novas, titulo = wa.abrir_e_ler(tel, item)
            self._aprender_titulo(tel, titulo)
            ultima = novas[-1] if novas else None
            if not ultima or ultima["chave"] == self.memoria.get(tel).get("ultima_recebida"):
                # já respondido: pelo bot antes, ou por alguém no celular (a última mensagem da conversa é nossa)
                extra = {}
                if not ultima and self.memoria.get(tel).get("msg_estado") in PRECISA_VOCE | {"esperando"}:
                    extra["msg_estado"] = "manual"
                self.memoria.gravar(tel, responder_em=0, **extra)
                return None
            # INDICAÇÕES: número escrito na mensagem ou cartão de contato -> vai para a fila
            indicados, contatos_sem_numero = self._indicados(wa, tel, novas)
            # decide pela última mensagem com texto (a intenção mais recente do candidato), sem os números indicados
            texto = next((m["texto"] for m in reversed(novas) if m["texto"].strip()), "")
            texto_bot = _sem_telefones(texto) if indicados else texto
            falhas = int(self.memoria.get(tel).get("falhas", 0))
            cand, seg = cfg_do_candidato(self.cfg, reg)
            reagendou = int(self.memoria.get(tel).get("reagendou", 1 if reg["STATUS"].upper() == "REAGENDAR" else 0))
            cand["_reagendou"] = reagendou
            if (indicados or contatos_sem_numero) and not texto_bot.strip():
                d = bot.Decisao(None)  # só mandou a indicação: agradece, não conta como "não entendi"
            else:
                d = bot.decidir(texto_bot, reg["STATUS"], reg["NOME"], falhas, cand, seg)
                d = self._reforco_ia(wa, d, texto_bot, reg, cand, seg)
            if indicados:
                novos = self._registrar_indicados(indicados, tel, reg)
                obrigado = textos.preencher(textos.respostas().get("indicacao_recebida", ""), cand, reg["NOME"]).strip()
                if novos and obrigado and reg["STATUS"].upper() not in bot.SILENCIO - {"CONFIRMADO"}:
                    d = bot.Decisao(obrigado + ("\n\n" + d.resposta if d.resposta else ""), d.status, d.obs,
                                    False, d.nova_data)
            if contatos_sem_numero:
                d = bot.Decisao(d.resposta, "ATENDER" if not d.status else d.status,
                                f"Mandou contato indicado ({contatos_sem_numero[0][:40]}): lance o número em Controle"
                                if not d.obs else d.obs, False, d.nova_data)
            if d.resposta:
                imgs = self._fotos_da_resposta(d, reg, cand)
                # confere o número da conversa antes de enviar
                wa.responder_aberta(d.resposta, tel, **({"imagem": imgs} if imgs else {}))
            nova_assin = self._assinatura_atual(wa, tel) or self._assinatura(tel, wa.nome) or ""
            if d.status == "ATENDER":
                estado, obs = "voce", d.obs or "Precisa de uma pessoa"
            elif not d.resposta and reg["STATUS"].upper() == "CONFIRMADO":
                estado, obs = "voce", "Já confirmado e escreveu de novo: o bot não responde mais — veja você"
            elif d.resposta:
                estado, obs = "respondido", d.resposta.splitlines()[0][:80]
            else:
                estado, obs = "ok_sem_resposta", "Não precisava de resposta (ex.: obrigado)"
            if d.status == "REAGENDAR":
                self.memoria.gravar(tel, reagendou=reagendou + 1)
            self.memoria.gravar(
                tel, ultima_recebida=ultima["chave"], responder_em=0, aparelho=wa.nome,
                falhas=falhas + 1 if d.contar_falha else 0,
                assinaturas=self._assinaturas_com(tel, wa.nome, nova_assin),
                msg_texto=(texto or "[áudio/figurinha]")[:300], msg_em=self.memoria.get(tel).get("msg_em") or time.time(),
                msg_estado=estado, msg_obs=obs, msg_respondido_em=time.time())
        campos = {"ULTIMA_RESPOSTA": f"{pl.agora()} {texto or '[áudio/figurinha]'}"[:250]}
        if d.status:
            campos["STATUS"] = d.status
        if d.obs:
            campos["OBS"] = d.obs
        if d.nova_data:
            campos["DATA_ENTREVISTA"] = d.nova_data
        try:
            self.planilha.atualizar(reg["_linha"], **campos)
        except Exception as e:  # noqa: BLE001 - Excel aberto: a resposta já foi; avisa e segue
            self.log(f"⚠ Não consegui gravar na planilha ({_msg_erro(e)}). Feche o Excel.")
        self.log(
            f"💬 [{wa.nome}] {reg['NOME'] or telefone.bonito(tel)}: {texto[:60] or '[sem texto]'}"
            + (f"  → {d.status}" if d.status else "")
            + (f" ({d.nova_data})" if d.nova_data else "")
            + ("  ✓ respondido" if d.resposta else "  (sem resposta automática)")
        )
        if d.status and self.ao_mudar:
            self.ao_mudar()
        return d.status

    @staticmethod
    def _fotos_da_resposta(d, reg, cand) -> list[str]:
        """Fotos da galeria para a resposta: confirmação nova ou pergunta de endereço."""
        try:
            if d.status == "CONFIRMADO" and (reg.get("STATUS") or "").upper() != "CONFIRMADO":
                return fotos.fotos_para("confirmado")
            end = textos.preencher(textos.respostas()["endereco"], cand, reg.get("NOME", "")).strip()
            if end and end in (d.resposta or ""):
                return fotos.fotos_para("endereco")
        except Exception:  # noqa: BLE001 - foto nunca impede a resposta
            pass
        return []

    def _reforco_ia(self, wa, d, texto, reg, cand, seg):
        """Bot não entendeu? Pergunta ao Gemini (se ligado). Confirmação, outra data e sair usam os textos
        do próprio bot (datas certas); a IA escreve só respostas de dúvida e o 'vou chamar alguém'."""
        nao_entendeu = d.contar_falha or (d.status == "ATENDER" and (d.obs or "").startswith("Bot não entendeu"))
        # a IA lê TODA resposta escrita; só "1", "2", "3" (opção do menu) fica com a regra fixa
        so_opcao = re.fullmatch(r"\W*[1-3]\W*", texto or "") is not None
        silencio = not nao_entendeu and not d.resposta  # bot escolheu não responder (ex.: "obrigado" de quem já confirmou)
        if (so_opcao and not nao_entendeu) or silencio or not texto.strip() or not gemini_ia.ativo(self.cfg):
            return d
        try:
            conversa = wa.mensagens_da_aberta() or [{"dir": "in", "texto": texto}]
        except Exception:  # noqa: BLE001
            conversa = [{"dir": "in", "texto": texto}]
        # privacidade: nenhum número de telefone vai para o Google (ex.: amigo indicado)
        conversa = [dict(m, texto=_sem_telefones(m.get("texto") or "")) for m in conversa]
        detalhes = textos.preencher(textos.vaga_detalhes(), cand, reg["NOME"])
        r = gemini_ia.sugerir(cand, seg, reg["NOME"], conversa, detalhes)
        if not r:
            erro = gemini_ia.ultimo_erro()
            if erro and erro != self._ia_ultimo_aviso:
                self._ia_ultimo_aviso = erro
                self.log(f"🤖 IA não respondeu ({erro}); o bot segue sem ela.")
            return d
        self._ia_ultimo_aviso = ""
        acao, resp = r["acao"], r["resposta"]
        nome, status = reg["NOME"], reg["STATUS"]
        self.log(f"🤖 IA ({acao}): {resp.splitlines()[0][:80]}")
        if acao == "confirmar":
            return bot.decidir("1", status, nome, 0, cand, seg)
        if acao == "outra_data":
            return bot.decidir("2", status, nome, 0, cand, seg)
        if acao == "sem_interesse":
            return bot.Decisao(textos.preencher(textos.respostas()["sem_interesse"], cand, nome),
                               status="SEM_INTERESSE", obs=f"IA: sem interesse — {texto.strip()[:100]}")
        if acao == "pessoa":
            return bot.Decisao(resp, status="ATENDER", obs=f"IA chamou uma pessoa: {texto.strip()[:110]}")
        return bot.Decisao(resp, obs=None)

    def resolver_rascunhos(self, wa, vigiados) -> int:
        """Conversas com RASCUNHO na lista (texto que ficou na caixa sem sair). Para cada uma:
        - igual a uma mensagem nossa que já saiu: só apaga (era sobra);
        - convite e a pessoa ainda não tem convite na conversa: ENVIA (no horário de envio);
        - resposta do bot ou outro texto: apaga e o bot responde de novo, certinho, o que o candidato mandou.
        Devolve quantos resolveu."""
        feitos = 0
        for c in wa.conversas_todas(telas=40):
            if self.parar.is_set():
                break
            if not c.get("rascunho"):
                continue
            tel = self._tel_do_titulo(c["titulo"])
            if not tel:
                continue  # conversa que não é de candidato: não mexe
            try:
                if self._resolver_um_rascunho(wa, tel, vigiados):
                    feitos += 1
            except Exception as e:  # noqa: BLE001
                msg = _msg_erro(e)
                if not _erro_de_pagina(msg):
                    self.log(f"📝 [{wa.nome}] {telefone.bonito(tel)}: rascunho não resolvido ({msg}), tento depois")
        self.rascunhos_resolvidos += feitos
        return feitos

    def _resolver_um_rascunho(self, wa, tel, vigiados) -> bool:
        reg = vigiados.get(tel) or self.planilha.por_telefone(tel)
        nome = (reg or {}).get("NOME") or telefone.bonito(tel)
        with wa.lock:
            if wa.abrir_conversa(tel) != "ok":
                return False
            rascunho = wa.texto_na_caixa().strip()
            if not rascunho:
                return False
            sig = WhatsAppAssinatura(rascunho)
            nossas = [m for m in wa.mensagens_da_aberta() if m.get("dir") == "out" and not m.get("erro")]
            if any(WhatsAppAssinatura(m.get("texto", "")) == sig for m in nossas):
                wa.apagar_rascunho()
                self.log(f"📝 [{wa.nome}] {nome}: rascunho repetido de uma mensagem que já saiu — apaguei")
                return True
            eh_convite = "entrevista" in rascunho.lower() and ("responda com o n" in rascunho.lower()
                                                               or "confirmo presen" in rascunho.lower())
            if eh_convite and not wa.convite_anterior(int(self.cfg.get("dias_sem_repetir", 15))):
                if not dentro_do_horario(self.cfg):
                    return False  # fora do horário: manda quando o horário abrir
                wa.enviar_o_que_esta_na_caixa()
                campos = dict(STATUS="ENVIADO", ENVIADO_EM=pl.agora(), APARELHO=wa.nome,
                              OBS="Convite estava em rascunho: enviado")
                try:
                    if reg and reg.get("_linha"):
                        if not reg.get("DATA_ENTREVISTA"):
                            campos["DATA_ENTREVISTA"] = self.cfg.get("data", "")
                        self.planilha.atualizar(reg["_linha"], **campos)
                    else:
                        self.planilha.adicionar([{"telefone": tel, "origem": "Achado na conversa",
                                                  "obs": "Convite estava em rascunho: enviado"}])
                        novo = self.planilha.por_telefone(tel)
                        if novo:
                            campos["DATA_ENTREVISTA"] = self.cfg.get("data", "")
                            self.planilha.atualizar(novo["_linha"], **campos)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ Não consegui gravar na planilha ({_msg_erro(e)}). Feche o Excel.")
                _registrar_relatorio(wa.nome, (reg or {}).get("NOME", ""), tel, "enviado", "estava em rascunho")
                self.memoria.gravar(tel, aparelho=wa.nome)
                self.log(f"📝 [{wa.nome}] {nome}: o convite estava em RASCUNHO — enviei agora ✓")
                if self.ao_mudar:
                    self.ao_mudar()
                return True
            wa.apagar_rascunho()
        # resposta que ficou presa: o bot lê a conversa de novo e responde o que o candidato mandou
        if tel in vigiados and not self.memoria.get(tel).get("responder_em"):
            self.memoria.gravar(tel, responder_em=time.time() + 5, aparelho=wa.nome, msg_estado="esperando",
                                msg_obs="resposta tinha ficado em rascunho")
        self.log(f"📝 [{wa.nome}] {nome}: apaguei um rascunho que não saiu"
                 + (" — o bot responde de novo agora" if tel in vigiados else ""))
        return True

    def _indicados(self, wa, tel, novas) -> tuple[list[str], list[str]]:
        """Números que o candidato indicou nas mensagens novas: escritos no texto ou em cartão de contato.
        Devolve (números, nomes de cartões em que não consegui achar o número)."""
        ddd = self.cfg["ddd_padrao"]
        proprio = telefone.normalizar(tel, ddd)
        achados, sem_numero = [], []
        for m in novas:
            nums = telefone.achar_telefones(m.get("texto", ""), ddd)
            if m.get("contato"):
                nums += telefone.achar_telefones(m.get("contato_txt", ""), ddd)
                if not nums:
                    try:
                        n = wa.numero_do_contato(m["chave"], tel)
                    except Exception:  # noqa: BLE001 - não conseguiu abrir: a equipe confere
                        n = ""
                    if n:
                        nums.append(n)
                    else:
                        sem_numero.append((m.get("contato_txt") or "contato").splitlines()[0])
            for n in nums:
                if n != proprio and n not in achados:
                    achados.append(n)
        return achados, sem_numero

    def _registrar_indicados(self, numeros, tel, reg) -> int:
        quem = reg["NOME"] or telefone.bonito(tel)
        try:
            novos, _ = self.planilha.adicionar([{"telefone": n, "origem": "Indicação",
                                                "obs": f"Indicado por {quem} ({telefone.bonito(tel)})"} for n in numeros])
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ Não consegui pôr a indicação de {quem} na fila ({_msg_erro(e)}). Feche o Excel.")
            return 0
        self.log(f"👥 {quem} indicou {len(numeros)} número(s): " + ", ".join(telefone.bonito(n) for n in numeros)
                 + (f" — {novos} entraram na fila" if novos else " — já estavam na planilha"))
        if novos and self.ao_mudar:
            self.ao_mudar()
        return novos

    def _assinatura_atual(self, wa, tel) -> str:
        time.sleep(1.0)  # dá tempo da lista mostrar a nossa resposta como última mensagem
        for c in wa.conversas_visiveis():
            if self._tel_do_titulo(c["titulo"]) == tel:
                return c["assinatura"]
        return ""

    def _falhou(self, wa, tel, reg, e):
        """Erro ao atender UM candidato: não trava os outros. Na 3ª falha seguida passa para a equipe."""
        msg = _msg_erro(e)
        n = int(self.memoria.get(tel).get("erros", 0)) + 1
        if n >= self.TENTATIVAS_RESPOSTA:
            self.memoria.gravar(tel, erros=0, responder_em=0, msg_estado="voce",
                                msg_obs=f"O bot falhou {n}x ao responder ({msg}) — responda você")
            try:
                self.planilha.atualizar(reg["_linha"], STATUS="ATENDER", OBS=f"Bot não conseguiu responder: {msg}"[:200])
            except Exception:  # noqa: BLE001
                pass
            self.log(f"⚠ [{wa.nome}] {reg['NOME'] or telefone.bonito(tel)}: o bot não conseguiu responder ({msg}) → ATENDER")
            if self.ao_mudar:
                self.ao_mudar()
            return True
        else:
            # tenta de novo daqui a 1, 2, 3, 4 min (erro passageiro: página recarregando, envio no meio...)
            self.memoria.gravar(tel, erros=n, responder_em=time.time() + 60 * n, msg_estado="falhou_tentando",
                                msg_obs=f"Erro ao responder ({msg}); tentativa {n + 1} em {n} min")
            self.log(f"↻ [{wa.nome}] {reg['NOME'] or telefone.bonito(tel)}: erro ao responder ({msg}), "
                     f"tento de novo em {n} min ({n}/{self.TENTATIVAS_RESPOSTA - 1})")
            return False

    def devolver_falhas_ao_bot(self) -> int:
        """Quem foi para ATENDER só porque o bot FALHOU ao responder (ex.: contato salvo com nome, erro já
        corrigido) volta para o bot: ele relê a conversa e responde. Quem pediu uma pessoa continua com você."""
        n = 0
        try:
            linhas = self.planilha.linhas(forcar=True)
        except Exception:  # noqa: BLE001
            return 0
        for d in linhas:
            if d["STATUS"].upper() != "ATENDER" or not d["OBS"].startswith("Bot não conseguiu responder"):
                continue
            tel = telefone.normalizar(d["TELEFONE"], self.cfg["ddd_padrao"])
            if not tel:
                continue
            try:
                self.planilha.atualizar(d["_linha"], STATUS="ENVIADO", OBS="Devolvido ao bot (falha corrigida)")
            except Exception:  # noqa: BLE001
                continue
            self.memoria.gravar(tel, responder_em=time.time() + 10 + 5 * n, erros=0, msg_estado="esperando",
                                msg_obs="devolvido ao bot: a falha foi corrigida")
            n += 1
        if n:
            self.log(f"↩ {n} candidato(s) que o bot não tinha conseguido responder voltaram para o bot — "
                     "ele responde agora.")
            if self.ao_mudar:
                self.ao_mudar()
        return n

    def run(self):
        self.log("Atendimento automático ligado (vigiando os números que receberam convite).")
        if not self.cfg.get("_devolveu_falhas_v2"):
            if self.devolver_falhas_ao_bot() >= 0:
                self.cfg["_devolveu_falhas_v2"] = True
                try:
                    config.salvar(self.cfg)
                except OSError:
                    pass
        avisou_sem_aparelho = False
        avisou_sem_internet = False
        em_manual = False
        while not self.parar.is_set():
            if MANUAL.is_set():
                if not em_manual:
                    self.log("✋ Modo manual: o bot parou de mexer no WhatsApp. Escreva à vontade.")
                    em_manual = True
                self.progresso = "✋ Modo manual"
                self.parar.wait(2)
                continue
            if em_manual:
                em_manual = False
                self.progresso = ""
                self._varrer = True  # pega tudo que chegou enquanto você usava (e vê o que você já respondeu)
                self.log("🤖 Modo manual desligado: conferindo todas as conversas para pegar o que chegou nesse tempo...")
            if not sistema.internet_ok():
                if not avisou_sem_internet:
                    self.log("📡 Atendimento: sem internet. Volto a vigiar quando a conexão voltar.")
                    avisou_sem_internet = True
                self.parar.wait(30)
                continue
            if avisou_sem_internet:
                self.log("📡 Atendimento: internet voltou.")
                avisou_sem_internet = False
            conectados = [wa for wa in self.aparelhos if wa.conectado(esperar=0)]
            if not conectados:  # pode ser só um recarregamento: espera até 60 s por aparelho
                conectados = [wa for wa in self.aparelhos if wa.driver and wa.conectado(esperar=60)]
            if not conectados:
                if not avisou_sem_aparelho:
                    self.log("Atendimento: nenhum aparelho conectado. Conecte na aba Envio — o bot continua esperando.")
                    avisou_sem_aparelho = True
                self.parar.wait(30)
                continue
            if avisou_sem_aparelho:
                self.log("Atendimento: aparelho conectado de novo, voltando a vigiar.")
                avisou_sem_aparelho = False
            if not self._varrer and self._varrida_em and time.time() - self._varrida_em >= VARRER_A_CADA \
                    and not any(self.pendentes(w.nome) for w in conectados):
                self._varrer = True
            if self._varrer:
                self._varrer = False
                self._varrida_em = time.time()
                try:
                    vig = self._vigiados()
                    self.log(f"🔎 Conferindo as conversas de {len(vig)} candidato(s) que receberam convite "
                             "(acha quem ficou sem resposta)...")
                    total_f = total_a = 0
                    for wa in conectados:
                        f_, a_ = self.varredura_completa(wa, vig)
                        total_f, total_a = total_f + f_, total_a + a_
                    self.ultima_varredura = (f"{datetime.now():%H:%M} — {total_f} conversa(s) conferida(s), "
                                             f"{total_a} sem resposta")
                    self.log(f"🔎 Conferência terminada: {self.ultima_varredura}.")
                except Exception as e:  # noqa: BLE001
                    self.log(f"🔎 Conferência parou ({_msg_erro(e)}). A conferência contínua segue.")
                finally:
                    self.progresso = ""
            for wa in conectados:
                try:
                    self._uma_volta(wa)
                except Exception as e:  # noqa: BLE001 - nunca desliga sozinho
                    msg = _msg_erro(e)
                    if not _erro_de_pagina(msg):
                        self.log(f"Atendimento [{wa.nome}]: erro ({msg}). Continuo vigiando.")
                    self.parar.wait(5)
            self.parar.wait(float(self.cfg["bot_intervalo_verificacao"]))
        self.log("Atendimento automático desligado.")


def _msg_erro(e) -> str:
    return (str(e).splitlines()[0][:160] if str(e) else type(e).__name__)


def _erro_de_pagina(msg: str) -> bool:
    """Erros de 'a página mudou no meio' (o envio abriu outra conversa etc.): normais, só tenta de novo."""
    return bool(re.search(r"stale|no such element|not attached|detached|is not clickable|intercepted|"
                          r"javascript error|target frame detached", msg, re.I))


# ---------------- Caixa de respostas (tela) e ações manuais ----------------
ROTULO_CAIXA = {
    "voce": "👤 Responda você",
    "falhou_tentando": "⚠ Bot com erro (tentando de novo)",
    "esperando": "⏳ Bot vai responder",
    "respondido": "✓ Bot respondeu",
    "manual": "✍ Respondido por você",
    "ok_sem_resposta": "· Não precisava de resposta",
}


def memoria_atual() -> "Memoria":
    """A memória do bot ligado (para não brigar com ele) ou a do arquivo, se o bot estiver desligado."""
    a = _ATEND["obj"]
    if a is not None and a.is_alive():
        return a.memoria
    return Memoria(config.caminho("candidatos/bot_memoria.json"))


def caixa_de_respostas(planilha, cfg, horas: float = 72) -> list[dict]:
    """Toda mensagem de candidato das últimas `horas` e o que aconteceu com ela, mais quem está em ATENDER.
    [{'tel','nome','status','aparelho','texto','em','estado','obs','linha'}] — 'precisa de você' primeiro."""
    mem = memoria_atual()
    limite = time.time() - horas * 3600
    regs = {}
    for d in planilha.linhas():
        tel = telefone.normalizar(d["TELEFONE"], cfg["ddd_padrao"])
        if tel:
            regs[tel] = d
    saida, vistos = [], set()
    for tel, m in list(mem.dados.items()):
        em = float(m.get("msg_em") or 0)
        estado = m.get("msg_estado", "")
        if not estado or (em < limite and estado not in PRECISA_VOCE):
            continue
        d = regs.get(tel, {})
        if d.get("STATUS", "").upper() == "ATENDIDO" and estado in PRECISA_VOCE:
            estado = "manual"
        saida.append({"tel": tel, "nome": d.get("NOME", ""), "status": d.get("STATUS", ""),
                      "aparelho": m.get("aparelho") or d.get("APARELHO", ""), "texto": m.get("msg_texto", ""),
                      "em": em, "estado": estado, "obs": m.get("msg_obs", ""), "linha": d.get("_linha"),
                      "data_entrevista": d.get("DATA_ENTREVISTA", ""), "quando_responde": m.get("responder_em") or 0})
        vistos.add(tel)
    for tel, d in regs.items():  # ATENDER antigos (antes da Caixa existir)
        if tel not in vistos and d["STATUS"].upper() == "ATENDER":
            saida.append({"tel": tel, "nome": d["NOME"], "status": "ATENDER", "aparelho": d["APARELHO"],
                          "texto": d["ULTIMA_RESPOSTA"], "em": 0, "estado": "voce", "obs": d["OBS"], "linha": d["_linha"],
                          "data_entrevista": d["DATA_ENTREVISTA"], "quando_responde": 0})
    ordem = {"voce": 0, "falhou_tentando": 1, "esperando": 2}
    return sorted(saida, key=lambda x: (ordem.get(x["estado"], 3), -x["em"]))


def _ultima_recebida_aberta(wa) -> str:
    novas, _ = wa.novas_recebidas(None)
    return novas[-1]["chave"] if novas else ""


def WhatsAppAssinatura(t: str) -> str:  # noqa: N802 - mesma regra do whatsapp_web (só letras e números)
    return re.sub(r"[\W_]+", "", t or "").lower()


def _sem_telefones(texto: str) -> str:
    """Tira os números de telefone do texto (o resto da mensagem ainda é lido pelo bot)."""
    return re.sub(r"\+?\d[\d\s().-]{7,}\d", " ", texto or "").strip()


def outra_linha_com_convite(planilha, cfg: dict, d: dict) -> dict | None:
    """Outra linha da planilha com o mesmo número que já recebeu convite (ou está com a equipe)."""
    tel = telefone.normalizar(d.get("TELEFONE", ""), cfg["ddd_padrao"])
    if not tel:
        return None
    for o in planilha.linhas(forcar=True):
        if o["_linha"] == d.get("_linha") or o["STATUS"].upper() in pl.NAO_CONTA_COMO_CONVITE:
            continue
        if telefone.normalizar(o["TELEFONE"], cfg["ddd_padrao"]) == tel:
            return o
    return None


def imagem_do_convite(cfg: dict) -> list[str]:
    """Fotos que vão junto com o convite (galeria de Fotos; [] = só texto)."""
    imgs = fotos.fotos_para("convite")
    if imgs:
        return imgs
    from pathlib import Path  # versão antiga: uma imagem só, ainda não migrada
    c = (cfg.get("imagem_convite") or "").strip()
    return [c] if c and Path(c).is_file() and not fotos.listar() else []


def responder_manual(wa, tel: str, texto: str, log=print, imagem: str | list = ""):
    """Você escreve na tela, o programa manda pela conversa do candidato. O bot não responde de novo a mesma mensagem."""
    with wa.lock:
        if wa.abrir_conversa(tel) != "ok":
            raise ErroWhatsApp("Esse número não tem WhatsApp.")
        chave = _ultima_recebida_aberta(wa)
        wa.responder_aberta(texto, tel, **({"imagem": imagem} if imagem else {}))
    if imagem and not texto.strip():
        texto = "[imagem]"
    campos = dict(responder_em=0, msg_estado="manual", msg_obs=f"Você respondeu: {texto[:60]}", erros=0, aparelho=wa.nome)
    if chave:
        campos["ultima_recebida"] = chave
    memoria_atual().gravar(tel, **campos)
    log(f"✍ [{wa.nome}] {telefone.bonito(tel)}: você respondeu pelo programa — \"{texto[:60]}\"")


FERIADO_AVISAR = ("ENVIADO", "CONFIRMADO", "REAGENDAR")  # recebem o aviso e voltam a "aguardando resposta"
FERIADO_SO_DATA = ("ATENDER", "ATENDIDO")                 # estão com você: só muda a data, sem mensagem


def separar_feriado(linhas: list[dict], data: str) -> tuple[list[dict], list[dict]]:
    """Candidatos com entrevista no dia do feriado: (quem avisar, quem só troca a data).
    SEM_INTERESSE, SEM_WHATSAPP, ERRO e NOVO ficam como estão."""
    avisar, so_data, vistos = [], [], set()
    for d in linhas:
        if (d.get("DATA_ENTREVISTA") or "").strip()[:10] != data or not d.get("TELEFONE"):
            continue
        tel = telefone.normalizar(d["TELEFONE"])
        if tel in vistos:
            continue  # mesmo número em duas linhas: um aviso só
        vistos.add(tel)
        s = (d.get("STATUS") or "").strip().upper()
        if s in FERIADO_AVISAR:
            avisar.append(d)
        elif s in FERIADO_SO_DATA:
            so_data.append(d)
    return avisar, so_data


def texto_feriado(cfg: dict, data_antiga: str, nova: str, nome: str) -> str:
    """Mensagem 'dia X é feriado, a entrevista passou para Y'."""
    c = dict(cfg)
    d = entrevista.ler_data(nova)
    if d:
        c.update(entrevista.dados_da_data(cfg, d))
    modelo = textos.respostas()["aviso_feriado"].replace("{data_antiga}", data_antiga)
    return textos.preencher(modelo, c, nome)


def remarcar_feriado(planilha, cfg: dict, data: str, nova: str, log=print) -> tuple[list[dict], list[dict]]:
    """Marca o feriado (o programa não convida mais para esse dia) e passa todos de `data` para `nova`.
    Quem estava aguardando/confirmado volta para ENVIADO: o aviso pede 1 para confirmar a nova data."""
    feriados = [f for f in (cfg.get("feriados") or []) if f != data] + [data]
    cfg["feriados"] = feriados[-30:]
    config.salvar(cfg)
    todas = planilha.linhas(forcar=True)
    avisar, so_data = separar_feriado(todas, data)
    mudancas = {}
    ja = {d["_linha"] for d in avisar + so_data}
    for d in todas:  # mesmo número em outra linha do mesmo dia: também muda a data (sem 2ª mensagem)
        if d["_linha"] not in ja and (d.get("DATA_ENTREVISTA") or "").strip()[:10] == data \
                and (d.get("STATUS") or "").upper() in FERIADO_AVISAR + FERIADO_SO_DATA:
            mudancas[d["_linha"]] = dict(DATA_ENTREVISTA=nova, STATUS="ENVIADO" if d["STATUS"].upper() in FERIADO_AVISAR
                                         else d["STATUS"], OBS=f"Feriado {data}: remarcado para {nova}")
    for d in avisar:
        antes = (d.get("STATUS") or "").upper()
        obs = f"Feriado {data}: remarcado para {nova}" + (" (tinha confirmado)" if antes == "CONFIRMADO" else "")
        mudancas[d["_linha"]] = dict(STATUS="ENVIADO", DATA_ENTREVISTA=nova, OBS=obs)
    for d in so_data:
        mudancas[d["_linha"]] = dict(DATA_ENTREVISTA=nova, OBS=f"Feriado {data}: remarcado para {nova}. "
                                                              + (d.get("OBS") or ""))
    if mudancas:
        planilha.atualizar_varios(mudancas)
    log(f"🎉 Feriado {data}: {len(avisar) + len(so_data)} entrevista(s) passada(s) para {nova}")
    return avisar, so_data


def dispensar(wa, tel: str, log=print):
    """'Já respondi pelo celular' / 'não precisa responder': o bot não responde mais ESSA mensagem."""
    chave = ""
    with wa.lock:
        if wa.abrir_conversa(tel) == "ok":
            chave = _ultima_recebida_aberta(wa)
    campos = dict(responder_em=0, msg_estado="manual", msg_obs="Marcado como respondido por você", erros=0)
    if chave:
        campos["ultima_recebida"] = chave
    memoria_atual().gravar(tel, **campos)
    log(f"✍ {telefone.bonito(tel)}: marcado como respondido por você")


def abrir_no_chrome(wa, tel: str):
    """Abre a conversa do candidato na janela do Chrome do aparelho e traz a janela para a frente."""
    with wa.lock:
        r = wa.abrir_conversa(tel)
        try:
            wa.driver.minimize_window()
            wa.driver.set_window_rect(60, 40, 1280, 900)
        except Exception:  # noqa: BLE001
            pass
    return r
