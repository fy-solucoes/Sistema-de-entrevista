"""Planilha de candidatos em Excel, na pasta do programa (candidatos/candidatos.xlsx).

Não precisa de conta Google nem internet: o arquivo é criado sozinho na primeira vez.
Pode abrir no Excel para conferir, mas FECHE antes de enviar/atender (o Windows trava
o arquivo aberto e o programa não consegue gravar).

Colunas:
    NOME | TELEFONE | ORIGEM | STATUS | ENVIADO_EM | ULTIMA_RESPOSTA | OBS | DATA_ENTREVISTA | APARELHO

STATUS usados pelo sistema:
    NOVO           na lista, ainda não recebeu o convite
    ENVIADO        convite enviado, aguardando resposta
    CONFIRMADO     candidato confirmou presença
    REAGENDAR      pediu outra data
    SEM_INTERESSE  respondeu SAIR / não tem interesse (nunca mais recebe mensagem)
    ATENDER        o bot não entendeu: uma pessoa precisa responder
    SEM_WHATSAPP   número sem WhatsApp
    ERRO           falhou no envio (ver OBS)
    REPETIDO       o número já está em outra linha que recebeu convite (não envia de novo)
    REMOVIDO       tirado da fila por você (a linha fica: apagar mudaria o número das outras linhas)
"""
import threading
import time
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

import config
import telefone

COLUNAS = ["NOME", "TELEFONE", "ORIGEM", "STATUS", "ENVIADO_EM", "ULTIMA_RESPOSTA", "OBS", "DATA_ENTREVISTA", "APARELHO"]
COL = {n: i + 1 for i, n in enumerate(COLUNAS)}  # número da coluna (1 = A)
LARGURAS = [30, 16, 10, 15, 17, 50, 40, 16, 16]
ABA = "Candidatos"

NAO_ENVIAR = {"ENVIADO", "CONFIRMADO", "REAGENDAR", "SEM_INTERESSE", "ATENDER", "ATENDIDO", "SEM_WHATSAPP", "ERRO",
              "REPETIDO", "REMOVIDO"}
# status que NÃO contam como "este número já recebeu convite" (o número pode ser convidado de novo)
NAO_CONTA_COMO_CONVITE = {"", "NOVO", "ERRO", "REPETIDO", "REMOVIDO", "SEM_WHATSAPP"}


class ErroPlanilha(Exception):
    pass


class Planilha:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._lock = threading.RLock()
        self._wb = None
        self._ws = None
        self._mtime = 0.0

    @property
    def arquivo(self) -> Path:
        return config.caminho(self.cfg.get("arquivo_planilha") or "candidatos/candidatos.xlsx")

    # ---------- arquivo ----------
    def _criar(self):
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        ws = wb.active
        ws.title = ABA
        ws.append(COLUNAS)
        for i, larg in enumerate(LARGURAS, start=1):
            c = ws.cell(row=1, column=i)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="FF7A1A")
            ws.column_dimensions[chr(ord("A") + i - 1)].width = larg
        ws.freeze_panes = "A2"
        wb.save(self.arquivo)

    def _carregar(self, forcar=False):
        """Relê o arquivo se ele mudou no disco (ex.: alguém editou no Excel)."""
        if not self.arquivo.exists():
            self._criar()
        mt = self.arquivo.stat().st_mtime
        if self._wb is not None and not forcar and mt == self._mtime:
            return
        try:
            wb = load_workbook(self.arquivo)
        except PermissionError as e:
            raise ErroPlanilha(f"Não consegui abrir {self.arquivo.name}. Ela está aberta no Excel? Feche e tente de novo.") from e
        ws = wb[ABA] if ABA in wb.sheetnames else wb.worksheets[0]
        cab = [str(c.value or "").strip().upper() for c in ws[1][: len(COLUNAS)]]
        if cab != COLUNAS and cab[: len(cab)] == COLUNAS[: len(cab)] and len(cab) >= 7:
            for i in range(len(cab), len(COLUNAS)):  # planilha de versão anterior: acrescenta colunas
                ws.cell(row=1, column=i + 1, value=COLUNAS[i])
            cab = COLUNAS
        if cab != COLUNAS:
            raise ErroPlanilha(f"A planilha {self.arquivo.name} não tem o cabeçalho esperado: {' | '.join(COLUNAS)}")
        self._wb, self._ws, self._mtime = wb, ws, mt

    def _salvar(self):
        for tentativa in range(5):
            try:
                self._wb.save(self.arquivo)
                self._mtime = self.arquivo.stat().st_mtime
                return
            except PermissionError:
                time.sleep(2)
        raise ErroPlanilha(f"Não consegui gravar em {self.arquivo.name}: feche a planilha no Excel.")

    def conectar(self):
        with self._lock:
            self._carregar(forcar=True)
        return self

    # ---------- leitura ----------
    def linhas(self, forcar=False) -> list[dict]:
        """Cada linha como dict + chave '_linha' (número da linha no Excel)."""
        with self._lock:
            self._carregar(forcar)
            saida = []
            for i, row in enumerate(self._ws.iter_rows(min_row=2, max_col=len(COLUNAS), values_only=True), start=2):
                vals = ["" if v is None else str(v).strip() for v in row]
                if not any(vals):
                    continue
                d = dict(zip(COLUNAS, vals))
                d["_linha"] = i
                saida.append(d)
            return saida

    def por_telefone(self, tel: str) -> dict | None:
        tel = telefone.normalizar(tel, self.cfg["ddd_padrao"]) or tel
        for d in self.linhas():
            if telefone.normalizar(d["TELEFONE"], self.cfg["ddd_padrao"]) == tel:
                return d
        return None

    def para_enviar(self) -> list[dict]:
        """Linhas com telefone e STATUS vazio ou NOVO."""
        return [
            d for d in self.linhas(forcar=True)
            if d["TELEFONE"] and d["STATUS"].upper() not in NAO_ENVIAR
        ]

    def enviados_hoje(self, aparelho: str | None = None) -> int:
        hoje = datetime.now().strftime("%d/%m/%Y")
        return sum(
            1 for d in self.linhas()
            if d["ENVIADO_EM"].startswith(hoje) and d["STATUS"].upper() != "SEM_WHATSAPP"
            and (aparelho is None or d["APARELHO"] == aparelho)
        )

    # ---------- escrita ----------
    def adicionar(self, candidatos: list[dict]) -> tuple[int, int]:
        """Acrescenta candidatos [{'nome','telefone','origem'}]. Ignora telefones já na planilha.
        Devolve (adicionados, repetidos)."""
        with self._lock:
            existentes = {telefone.normalizar(d["TELEFONE"], self.cfg["ddd_padrao"]) for d in self.linhas(forcar=True)}
            novos = repetidos = 0
            for c in candidatos:
                tel = telefone.normalizar(c["telefone"], self.cfg["ddd_padrao"])
                if not tel or tel in existentes:
                    repetidos += 1
                    continue
                existentes.add(tel)
                self._ws.append([c.get("nome", "").strip(), tel, c.get("origem", ""), "NOVO", "", "",
                                 c.get("obs", ""), "", ""])
                self._ws.cell(row=self._ws.max_row, column=COL["TELEFONE"]).number_format = "@"
                novos += 1
            if novos:
                self._salvar()
            return novos, repetidos

    def atualizar(self, linha: int, **campos):
        """atualizar(5, STATUS='ENVIADO', OBS='...')"""
        with self._lock:
            self._carregar()
            for nome, valor in campos.items():
                self._ws.cell(row=linha, column=COL[nome], value=str(valor))
            self._salvar()


    def atualizar_varios(self, mudancas: dict[int, dict]):
        """Várias linhas de uma vez (uma só gravação): {linha: {'APARELHO': 'Aparelho 1'}, ...}"""
        if not mudancas:
            return
        with self._lock:
            self._carregar()
            for linha, campos in mudancas.items():
                for nome, valor in campos.items():
                    self._ws.cell(row=linha, column=COL[nome], value=str(valor))
            self._salvar()

    def repetidos_na_fila(self) -> list[dict]:
        """Linhas da FILA cujo telefone aparece em outra linha da planilha (fila ou já enviada).
        Fica a primeira da fila; se o número já foi enviado/atendido antes, todas as da fila são repetidas."""
        todas = self.linhas(forcar=True)
        ddd = self.cfg["ddd_padrao"]
        fora_da_fila = {telefone.normalizar(d["TELEFONE"], ddd) for d in todas
                        if d["STATUS"].upper() not in NAO_CONTA_COMO_CONVITE}
        vistos, rep = set(), []
        for d in todas:
            if d["STATUS"].upper() in NAO_ENVIAR or not d["TELEFONE"]:
                continue
            tel = telefone.normalizar(d["TELEFONE"], ddd)
            if not tel:
                continue
            if tel in fora_da_fila or tel in vistos:
                rep.append(d)
            vistos.add(tel)
        return rep

    def fila(self) -> list[dict]:
        """Quem vai receber o convite no próximo envio (STATUS vazio ou NOVO)."""
        return self.para_enviar()

    def remover(self, linhas: list[int], status: str = "REMOVIDO", obs: str = "Tirado da fila") -> int:
        """Tira da fila (só as que ainda estão na fila). NÃO apaga a linha: o envio e o bot guardam o número
        da linha e, se as linhas de baixo subissem, gravariam no candidato errado."""
        with self._lock:
            self._carregar(forcar=True)
            na_fila = {d["_linha"] for d in self.para_enviar()}
            tirar = sorted({ln for ln in linhas if ln in na_fila})
            for ln in tirar:
                self._ws.cell(row=ln, column=COL["STATUS"], value=status)
                self._ws.cell(row=ln, column=COL["OBS"], value=f"{obs} em {agora()}")
            if tirar:
                self._salvar()
            return len(tirar)


def agora() -> str:
    return datetime.now().strftime("%d/%m/%Y %H:%M")
