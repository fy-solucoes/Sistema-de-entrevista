"""Lembrete da entrevista: mensagem na véspera (e, se ligado, na manhã do dia).

Não é uma thread: o laço do bot chama `Lembretes.rodar(enviar)` de vez em quando e ele manda no
máximo alguns lembretes por chamada. Quem manda de verdade é a função `enviar(linha, texto)`
recebida de fora (levanta exceção se falhar), então tudo aqui funciona sem WhatsApp.

Quem recebe:
    CONFIRMADO com entrevista amanhã  -> "vespera"        (lembrete com endereço e recrutador)
    ENVIADO com entrevista amanhã     -> "sem_resposta"   (lembra e pede 1 para confirmar ou 2 para outra data)
    CONFIRMADO com entrevista hoje    -> "hoje"           (só se cfg["lembrete_hoje"] estiver ligado)
Nunca manda duas vezes para o mesmo telefone na mesma data e tipo (mesmo com duas linhas na planilha).
"""
import json
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import entrevista
import telefone
import textos

TEXTO_VESPERA_CONFIRMADO = (
    "Oi, {nome}! Passando para lembrar: amanhã ({Dia_semana}, {data}) é a sua entrevista às {hora}.\n"
    "📍 {endereco}\n"
    "Quando chegar, fale com o recrutador {recrutador}. Leve seu currículo atualizado. Até amanhã! 😊"
)
TEXTO_VESPERA_SEM_RESPOSTA = (
    "Oi, {nome}! Passando para lembrar: amanhã ({Dia_semana}, {data}) às {hora} tem a sua entrevista "
    "para {vaga} na {empresa}.\n"
    "📍 {endereco}\n"
    "Ainda não recebemos sua confirmação. Responda *1* para confirmar ou *2* se precisar de outra data."
)
TEXTO_DIA = (
    "Bom dia, {nome}! Hoje às {hora} é a sua entrevista.\n"
    "📍 {endereco}\n"
    "Quando chegar, fale com o recrutador {recrutador}. Até mais tarde! 😊"
)

# tipo do lembrete -> chave do texto em textos.respostas()
CHAVE_TEXTO = {"vespera": "lembrete_vespera", "sem_resposta": "lembrete_sem_resposta", "hoje": "lembrete_hoje"}
NOME_TIPO = {"vespera": "Lembrete da véspera", "sem_resposta": "Lembrete da véspera (sem resposta)",
             "hoje": "Lembrete do dia"}

MAX_FALHAS = 2      # depois de 2 falhas para o mesmo lembrete, desiste
DIAS_GUARDAR = 30   # registros mais velhos que isso saem do arquivo
MAX_OBS = 200


def textos_padrao() -> dict:
    """Textos de fábrica para juntar em textos.RESPOSTAS_PADRAO (ficam editáveis na tela)."""
    return {"lembrete_vespera": TEXTO_VESPERA_CONFIRMADO,
            "lembrete_sem_resposta": TEXTO_VESPERA_SEM_RESPOSTA,
            "lembrete_hoje": TEXTO_DIA}


def _texto_do_tipo(tipo: str) -> str:
    chave = CHAVE_TEXTO[tipo]
    try:
        editado = textos.respostas().get(chave)
    except Exception:  # noqa: BLE001 — pasta de textos com problema: usa o de fábrica
        editado = None
    return editado if isinstance(editado, str) and editado.strip() else textos_padrao()[chave]


def chave(tel: str, data: str, tipo: str) -> str:
    """Identifica um lembrete: '5581987654321|10/12/2026|vespera'."""
    return f"{tel}|{data}|{tipo}"


def _tel(cfg: dict, row: dict) -> str:
    return telefone.normalizar(row.get("TELEFONE", ""), str(cfg.get("ddd_padrao", "81")))


def quem_lembrar(linhas: list[dict], hoje: date, cfg: dict, ja_lembrados: set[str]) -> list[tuple[dict, str]]:
    """[(linha, tipo)] de quem precisa de lembrete agora. Tipo: 'vespera', 'sem_resposta' ou 'hoje'.
    Um por telefone; pula feriado, data errada e quem já foi lembrado (chave em ja_lembrados)."""
    amanha = hoje + timedelta(days=1)
    fora = entrevista.feriados(cfg)
    sem_resposta = cfg.get("lembrete_sem_resposta", True)
    no_dia = cfg.get("lembrete_hoje", False)
    saida, vistos = [], set()
    for row in linhas:
        d = entrevista.ler_data(row.get("DATA_ENTREVISTA", ""))
        if not d or d in fora:
            continue
        status = (row.get("STATUS") or "").strip().upper()
        tipo = None
        if d == amanha:
            if status == "CONFIRMADO":
                tipo = "vespera"
            elif status == "ENVIADO" and sem_resposta:
                tipo = "sem_resposta"
        elif d == hoje and no_dia and status == "CONFIRMADO":
            tipo = "hoje"
        if not tipo:
            continue
        tel = _tel(cfg, row)
        if not tel or tel in vistos:
            continue
        k = chave(tel, entrevista.fmt(d), tipo)
        if k in ja_lembrados:
            continue
        vistos.add(tel)
        saida.append((row, tipo))
    return saida


def _hora(texto: str, padrao: str) -> tuple[int, int]:
    try:
        hh, mm = str(texto).strip().split(":", 1)
        return int(hh), int(mm)
    except (ValueError, AttributeError):
        hh, mm = padrao.split(":")
        return int(hh), int(mm)


def hora_de_lembrar(cfg: dict, agora: datetime) -> bool:
    """Ligado, já passou de lembrete_hora (padrão 10:00) e ainda dentro do horário de envio."""
    if not cfg.get("lembrete_ativo", False):
        return False
    inicio = _hora(cfg.get("lembrete_hora", "10:00"), "10:00")
    partes = str(cfg.get("horario_envio", "")).split("-")
    fim = _hora(partes[1] if len(partes) == 2 else "", "19:00")
    atual = (agora.hour, agora.minute)
    return inicio <= atual < fim


def _cfg_da_linha(cfg: dict, row: dict) -> dict:
    """Dados da entrevista deste candidato (data/hora/dia da semana da coluna DATA_ENTREVISTA)."""
    try:
        import motor
        return motor.cfg_do_candidato(cfg, row)[0]
    except Exception:  # noqa: BLE001 — motor indisponível: mesma conta, feita aqui
        c = dict(cfg)
        d = entrevista.ler_data(row.get("DATA_ENTREVISTA", ""))
        if d:
            c.update(entrevista.dados_da_data(cfg, d))
        return c


def montar_texto(cfg: dict, row: dict, tipo: str) -> str:
    """Texto pronto do lembrete para esta linha (com nome, data, hora, endereço, recrutador...)."""
    return textos.preencher(_texto_do_tipo(tipo), _cfg_da_linha(cfg, row), row.get("NOME", ""))


class Lembretes:
    """Passo de lembretes que o laço do bot chama. Guarda em `memoria_arquivo` (JSON) o que já foi
    mandado e as falhas, para não repetir nem depois de fechar e abrir o programa."""

    def __init__(self, cfg: dict, planilha, memoria_arquivo: Path, log=None):
        self.cfg, self.planilha = cfg, planilha
        self.arquivo = Path(memoria_arquivo)
        self.log = log or (lambda *a, **k: None)
        self._lock = threading.Lock()
        try:
            self.dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
            if not isinstance(self.dados, dict):
                self.dados = {}
        except (OSError, json.JSONDecodeError):
            self.dados = {}
        self._podar()

    # ---- arquivo ----
    def _gravar(self):
        try:
            self.arquivo.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.arquivo.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.dados, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.arquivo)
        except OSError:
            pass

    def _podar(self, agora: datetime | None = None):
        """Tira registros com mais de 30 dias."""
        limite = (agora or datetime.now()) - timedelta(days=DIAS_GUARDAR)
        velhos = []
        for k, v in self.dados.items():
            try:
                quando = datetime.strptime(v.get("em", ""), "%d/%m/%Y %H:%M")
            except (ValueError, AttributeError):
                velhos.append(k)
                continue
            if quando < limite:
                velhos.append(k)
        for k in velhos:
            self.dados.pop(k, None)
        if velhos:
            self._gravar()

    def ja_lembrados(self) -> set[str]:
        """Chaves que não devem ser tentadas de novo: enviadas ou que já falharam 2 vezes."""
        return {k for k, v in self.dados.items()
                if v.get("enviado") or int(v.get("falhas", 0)) >= MAX_FALHAS}

    # ---- uso ----
    def pendentes(self, hoje: date | None = None) -> list[tuple[dict, str]]:
        hoje = hoje or date.today()
        return quem_lembrar(self.planilha.linhas(forcar=True), hoje, self.cfg, self.ja_lembrados())

    def rodar(self, enviar, agora: datetime | None = None, maximo: int = 5) -> int:
        """Manda até `maximo` lembretes pendentes (só no horário). Devolve quantos saíram.
        `enviar(linha, texto)` manda a mensagem e levanta exceção se não conseguir."""
        agora = agora or datetime.now()
        if not hora_de_lembrar(self.cfg, agora):
            return 0
        with self._lock:
            self._podar(agora)
            enviados = 0
            for row, tipo in self.pendentes(agora.date()):
                if enviados >= maximo:
                    break
                tel = _tel(self.cfg, row)
                d = entrevista.ler_data(row.get("DATA_ENTREVISTA", ""))
                k = chave(tel, entrevista.fmt(d), tipo)
                quando = agora.strftime("%d/%m/%Y %H:%M")
                nome = (row.get("NOME") or tel).strip()
                self.tipo_atual = tipo  # quem envia pode escolher as fotos do tipo (fotos.CHAVES "lembrete_<tipo>")
                try:
                    enviar(row, montar_texto(self.cfg, row, tipo))
                except Exception as e:  # noqa: BLE001 — qualquer falha conta como tentativa
                    reg = self.dados.setdefault(k, {})
                    reg["falhas"] = int(reg.get("falhas", 0)) + 1
                    reg["em"] = quando
                    reg["erro"] = str(e)[:200]
                    self._gravar()
                    desiste = " — desisti deste lembrete" if reg["falhas"] >= MAX_FALHAS else ""
                    self.log(f"{NOME_TIPO[tipo]} falhou para {nome} ({reg['falhas']}ª vez): {e}{desiste}")
                    continue
                self.dados[k] = {"enviado": True, "em": quando, "linha": row.get("_linha")}
                self._gravar()
                enviados += 1
                self.log(f"{NOME_TIPO[tipo]} enviado para {nome} (entrevista {entrevista.fmt(d)})")
                self._anotar(row, f"{NOME_TIPO[tipo]} enviado {agora.strftime('%d/%m %H:%M')}")
            return enviados

    def _anotar(self, row: dict, nota: str):
        """Acrescenta a nota no fim da OBS (sem apagar o que já estava), até 200 caracteres."""
        linha = row.get("_linha")
        if not linha:
            return
        obs = (row.get("OBS") or "").strip()
        sep = " · "
        if obs and len(obs) + len(sep) + len(nota) > MAX_OBS:  # corta o fim da OBS antiga para a nota caber
            obs = obs[:max(0, MAX_OBS - len(sep) - len(nota))].rstrip()
        novo = (f"{obs}{sep}{nota}" if obs else nota)[:MAX_OBS]
        try:
            self.planilha.atualizar(linha, OBS=novo)
        except Exception as e:  # noqa: BLE001 — planilha aberta no Excel etc.: o lembrete já saiu
            self.log(f"Não consegui anotar o lembrete na planilha (linha {linha}): {e}")
