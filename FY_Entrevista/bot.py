"""Regras do bot de atendimento (sem IA).

decidir() é uma função pura: recebe a mensagem do candidato e a situação dele na planilha
e devolve o que responder e qual STATUS gravar. Fácil de testar e de ajustar.
"""
import re
import unicodedata
from dataclasses import dataclass

import textos

# Statuses em que o bot não fala mais nada (uma pessoa assume ou o candidato pediu para sair)
SILENCIO = {"ATENDER", "SEM_INTERESSE", "CONFIRMADO", "ATENDIDO"}  # CONFIRMADO: presença confirmada = conversa encerrada


MAX_REAGENDAR = 3  # quantas datas novas o bot oferece antes de passar para uma pessoa


@dataclass
class Decisao:
    resposta: str | None       # texto a enviar (None = não responder)
    status: str | None = None  # novo STATUS na planilha (None = manter)
    obs: str | None = None     # anotação para a coluna OBS
    contar_falha: bool = False  # mensagem não entendida (conta para chamar atendente)
    nova_data: str | None = None  # nova DATA_ENTREVISTA (quem pediu outra data)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip()


def _tem(txt: str, *padroes) -> bool:
    return any(re.search(p, txt) for p in padroes)


P_SAIR = (r"^sair$", r"\bsair\b", r"nao tenho (mais )?interesse", r"sem interesse", r"nao quero",
          r"\bpare\b", r"\bparar\b", r"descadastr", r"nao me (mande|envie)", r"ja (estou )?trabalhando",
          r"ja consegui (um )?emprego")
P_PESSOA = (r"^4\b", r"^4$", r"falar com (alguem|uma pessoa|um atendente|atendente|humano|o recrutador|o eduardo)",
            r"\batendente\b", r"\bfalar com voce\b", r"\bme liga\b", r"\bpode me ligar\b")
P_REAGENDAR = (r"^2\b", r"^2$", r"outr[ao] (data|dia|horario)", r"remarc", r"reagend", r"nao (vou )?(posso|poderei|consigo|conseguirei)",
               r"nao vou (poder|conseguir)", r"tenho (um )?compromisso", r"(mudar|trocar) (a )?(data|dia|horario)",
               r"nao da (pra|para)", r"impossibilitad")
P_CONFIRMA = (r"^1\b", r"^1$", r"confirm", r"\bestarei\b", r"\bvou sim\b", r"^sim\b", r"\bpode ser\b",
              r"\bcom certeza\b", r"\bestarei la\b", r"\bvou (estar|comparecer|ir)\b", r"\bcompareco\b", r"\bcombinado\b",
              r"\bpresenca\b")
P_INFO = (r"^3\b", r"^3$", r"informac", r"detalhe", r"sobre a vaga", r"salari", r"beneficio", r"escala",
          r"(qual|que) (e|eh) a vaga", r"funcao", r"cargo", r"remunera", r"carteira assinada", r"\bclt\b")
P_ENDERECO = (r"endereco", r"\bonde\b", r"\blocal\b", r"localizacao", r"como chego", r"\bfica\b.*\bonde\b", r"\bbairro\b")
P_HORARIO = (r"horario", r"que horas", r"\bhora\b", r"\bquando\b", r"\bque dia\b", r"\bqual (o )?dia\b", r"\bdata\b")
P_DOCS = (r"documento", r"\blevar\b", r"curriculo", r"\brg\b", r"\bcpf\b", r"carteira de trabalho", r"\bctps\b", r"preciso levar")
P_OBRIGADO = (r"obrigad", r"\bvaleu\b", r"\bgrat[oa]\b", r"^ok\b", r"^ok$", r"^certo\b", r"^beleza\b", r"^blz\b",
              r"^ta bom\b", r"^ta$", r"^show\b", r"^perfeito\b", r"^otimo\b", r"^entendi\b", r"^[👍🙏😊🙂❤️👏✅]+$")


_PALAVRAS_OPCAO = {"um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "quatro": "4"}


def _opcao(t: str) -> str:
    """Acha a opção (1–4) numa mensagem curta: 'opcao 3', '*3*', 'bom dia, 3', 'numero 2', 'tres', '3️⃣'.
    Só vale se aparece UMA opção e a mensagem é curta (até 6 palavras). Datas/horas (03/12, 14h30) não contam."""
    limpo = re.sub(r"[️⃣*_~()\[\].,!?:;-]", " ", t)
    palavras = limpo.split()
    if not palavras or len(palavras) > 6:
        return ""
    achadas = set(re.findall(r"(?<![\d/h:])\b([1-4])\b(?![\d/h:])", limpo))
    if len(palavras) <= 3:
        achadas |= {_PALAVRAS_OPCAO[w] for w in palavras if w in _PALAVRAS_OPCAO}
    return achadas.pop() if len(achadas) == 1 else ""


def decidir(texto: str, status: str, nome: str, falhas: int, cfg: dict, cfg_seguinte: dict | None = None) -> Decisao:
    """falhas = quantas mensagens seguidas o bot não entendeu deste candidato.
    cfg = dados da entrevista DESTE candidato; cfg_seguinte = a próxima data (para quem pede outra)."""
    status = (status or "").strip().upper()
    if status in SILENCIO:
        return Decisao(None)

    r = textos.respostas()
    p = lambda chave: textos.preencher(r[chave], cfg, nome)  # noqa: E731
    t = _norm(texto)
    if not t:  # só figurinha, áudio ou foto
        if status in ("CONFIRMADO", "REAGENDAR"):
            return Decisao(None)
        return Decisao(p("nao_entendi"), contar_falha=True)

    # A ordem importa: "não posso ir" não pode virar confirmação.
    if _tem(t, *P_SAIR):
        return Decisao(p("sem_interesse"), status="SEM_INTERESSE")
    if _tem(t, *P_PESSOA):
        return Decisao(p("atendente"), status="ATENDER", obs=f"Pediu para falar com uma pessoa: {texto.strip()[:120]}")
    if _tem(t, *P_REAGENDAR):
        if status == "REAGENDAR" and int(cfg.get("_reagendou", 1)) >= MAX_REAGENDAR:
            return Decisao(p("reagendar_de_novo"), status="ATENDER",
                           obs=f"Não pode em {MAX_REAGENDAR + 1} datas: {texto.strip()[:120]}")
        prox = cfg_seguinte or cfg
        return Decisao(textos.preencher(r["reagendar"], prox, nome), status="REAGENDAR",
                       obs=f"Pediu outra data: {texto.strip()[:120]}", nova_data=prox.get("data"))
    if _tem(t, *P_CONFIRMA):
        if status == "CONFIRMADO" and not _tem(t, r"^1"):
            return Decisao(p("agradecimento"))
        return Decisao(textos.com_indicacao(p("confirmado"), cfg, nome, antes_do_menu=False), status="CONFIRMADO")

    # Número da opção escrito de outro jeito: "Opção 3", "*3*", "Bom dia, 3", "número 2", "três"...
    op = _opcao(t)
    if op == "1":
        return Decisao(textos.com_indicacao(p("confirmado"), cfg, nome, antes_do_menu=False), status="CONFIRMADO")
    if op == "2":
        if status == "REAGENDAR" and int(cfg.get("_reagendou", 1)) >= MAX_REAGENDAR:
            return Decisao(p("reagendar_de_novo"), status="ATENDER",
                           obs=f"Não pode em {MAX_REAGENDAR + 1} datas: {texto.strip()[:120]}")
        prox = cfg_seguinte or cfg
        return Decisao(textos.preencher(r["reagendar"], prox, nome), status="REAGENDAR",
                       obs=f"Pediu outra data: {texto.strip()[:120]}", nova_data=prox.get("data"))
    if op == "4":
        return Decisao(p("atendente"), status="ATENDER", obs=f"Pediu para falar com uma pessoa: {texto.strip()[:120]}")

    partes = []
    if op == "3" or _tem(t, *P_INFO):
        partes.append(textos.preencher(textos.vaga_detalhes(), cfg, nome))
    if _tem(t, *P_ENDERECO):
        partes.append(p("endereco"))
    if _tem(t, *P_HORARIO) and not _tem(t, *P_ENDERECO):
        partes.append(p("horario"))
    if _tem(t, *P_DOCS):
        partes.append(p("documentos"))
    if partes:
        if status not in ("CONFIRMADO",):
            partes.append(textos.MENU)
        return Decisao("\n\n".join(partes))

    if _tem(t, *P_OBRIGADO):
        if status == "CONFIRMADO":
            return Decisao(None)  # evita conversa infinita de "obrigado"/"por nada"
        return Decisao(None) if status == "REAGENDAR" else Decisao(p("nao_entendi"), contar_falha=True)

    # Não entendeu
    limite = int(cfg.get("bot_tentativas_antes_atendente", 2))
    if falhas + 1 >= limite:
        return Decisao(p("atendente"), status="ATENDER", obs=f"Bot não entendeu: {texto.strip()[:120]}")
    return Decisao(p("nao_entendi"), contar_falha=True)
