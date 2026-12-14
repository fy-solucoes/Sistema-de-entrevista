"""Aba Relatório: quantos candidatos vieram de cada lugar (InfoJobs, Indeed, Planilha...) e como cada origem
está indo — convites enviados, presenças confirmadas, sem interesse etc. Só lê a planilha, não muda nada."""
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import ttk

import tema

PERIODOS = ["Tudo", "Hoje", "Último dia", "Últimos 7 dias", "Últimos 30 dias", "Este mês"]
PRINCIPAIS = ["InfoJobs", "Indeed", "Planilha", "Indicação"]
# status que mostram que o convite chegou (mesmo que depois mudou para confirmado, atender...)
RECEBEU = {"ENVIADO", "CONFIRMADO", "REAGENDAR", "ATENDER", "ATENDIDO", "SEM_INTERESSE"}
COLUNAS = [  # (chave, título, largura)
    ("origem", "Origem", 110), ("total", "Total", 50), ("fila", "Na fila", 60), ("enviados", "Enviados", 80),
    ("confirmados", "Confirmou", 100), ("taxa", "%", 40), ("reagendar", "Outra data", 100),
    ("atender", "P/ você", 85), ("atendidos", "Atendeu", 75),
    ("sem_interesse", "Desistiu", 75), ("sem_whats", "Sem zap", 70), ("erro", "Erro", 40),
]


def nome_origem(origem: str) -> str:
    o = (origem or "").strip()
    baixa = o.lower().replace(" ", "")
    if "infojobs" in baixa:
        return "InfoJobs"
    if "indeed" in baixa:
        return "Indeed"
    if baixa in ("planilha", "excel", "csv"):
        return "Planilha"
    if baixa.startswith("indica"):
        return "Indicação"
    return o or "Sem origem"


def _data(txt: str):
    try:
        return datetime.strptime((txt or "")[:10], "%d/%m/%Y").date()
    except ValueError:
        return None


def ultimo_dia(linhas: list[dict], hoje=None):
    """Último dia ANTES de hoje em que saiu convite (pula domingo, feriado e dia com o PC desligado)."""
    hoje = hoje or datetime.now().date()
    dias = [q for q in (_data(d.get("ENVIADO_EM", "")) for d in linhas) if q and q < hoje]
    return max(dias) if dias else None


def no_periodo(d: dict, periodo: str, hoje=None, ultimo=None) -> bool:
    """Tudo: todas as linhas. Outros períodos: pela data do convite (quem ainda está na fila não tem data)."""
    if periodo == "Tudo":
        return True
    quando = _data(d.get("ENVIADO_EM", ""))
    if quando is None:
        return False
    hoje = hoje or datetime.now().date()
    if periodo == "Hoje":
        return quando == hoje
    if periodo == "Último dia":
        return quando == ultimo
    if periodo == "Últimos 7 dias":
        return quando > hoje - timedelta(days=7)
    if periodo == "Últimos 30 dias":
        return quando > hoje - timedelta(days=30)
    if periodo == "Este mês":
        return (quando.year, quando.month) == (hoje.year, hoje.month)
    return True


def contar(linhas: list[dict], periodo: str = "Tudo", hoje=None) -> dict[str, dict]:
    """{origem: {total, fila, enviados, confirmados, ...}} — InfoJobs, Indeed e Planilha sempre aparecem."""
    res = {o: _zero() for o in PRINCIPAIS}
    ultimo = ultimo_dia(linhas, hoje) if periodo == "Último dia" else None
    for d in linhas:
        if not d.get("TELEFONE") or not no_periodo(d, periodo, hoje, ultimo):
            continue
        c = res.setdefault(nome_origem(d.get("ORIGEM", "")), _zero())
        st = (d.get("STATUS") or "").upper()
        c["total"] += 1
        if st in ("", "NOVO"):
            c["fila"] += 1
        if st in RECEBEU:
            c["enviados"] += 1
        chave = {"CONFIRMADO": "confirmados", "REAGENDAR": "reagendar", "ATENDER": "atender",
                 "ATENDIDO": "atendidos", "SEM_INTERESSE": "sem_interesse", "SEM_WHATSAPP": "sem_whats",
                 "ERRO": "erro"}.get(st)
        if chave:
            c[chave] += 1
    return res


def _zero() -> dict:
    return {k: 0 for k, _, _ in COLUNAS if k not in ("origem", "taxa")}


def _taxa(c: dict) -> str:
    return f"{100 * c['confirmados'] / c['enviados']:.0f}%" if c["enviados"] else "—"


class AbaRelatorio:
    def __init__(self, app, abas):
        self.app = app
        f = tema.aba_rolavel(abas, "  Relatório  ")

        topo = ttk.Frame(f)
        topo.pack(fill="x")
        ttk.Label(topo, text="De onde vieram os candidatos", style="Titulo.TLabel").pack(side="left")
        ttk.Button(topo, text="↻ Atualizar", style="Claro.TButton", command=self.carregar).pack(side="right")
        self.var_periodo = tk.StringVar(value="Tudo")
        cb = ttk.Combobox(topo, textvariable=self.var_periodo, values=PERIODOS, state="readonly", width=16)
        cb.pack(side="right", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._mostrar())
        ttk.Label(topo, text="Período (data do convite):").pack(side="right")

        # cartões grandes: InfoJobs, Indeed, Planilha
        cards = ttk.Frame(f)
        cards.pack(fill="x", pady=(10, 6))
        self.cards: dict[str, ttk.Label] = {}
        for o in PRINCIPAIS + ["Outros"]:
            c = ttk.Frame(cards, style="Card.TFrame", padding=(14, 8))
            c.pack(side="left", fill="x", expand=True, padx=(0, 8))
            ttk.Label(c, text=o.upper(), style="Sub.TLabel", font=("Segoe UI", 9, "bold")).pack(anchor="w")
            n = ttk.Label(c, text="0", font=("Segoe UI", 22, "bold"), foreground=tema.LARANJA_ESCURO, background=tema.LARANJA_CLARO)
            n.pack(anchor="w")
            det = ttk.Label(c, text="", style="Sub.TLabel")
            det.pack(anchor="w")
            self.cards[o] = (n, det)

        corpo = ttk.Frame(f)
        corpo.pack(fill="both", expand=True)
        cols = [k for k, _, _ in COLUNAS]
        self.tv = ttk.Treeview(corpo, columns=cols, show="headings", height=8)
        for k, t, w in COLUNAS:
            self.tv.heading(k, text=t)
            self.tv.column(k, width=w, minwidth=40, anchor="w" if k == "origem" else "center", stretch=True)
        self.tv.pack(fill="both", expand=True)
        self.tv.tag_configure("total", font=("Segoe UI", 10, "bold"), background="#FFF1E6")

        self.lbl_obs = ttk.Label(f, text=(
            "Enviados = quem recebeu o convite, mesmo que depois confirmou, pediu outra data ou "
            "disse que não tem interesse. P/ você = o bot passou para você responder. Atendeu = você respondeu pelo celular. Desistiu = sem interesse. Origem vem da coluna ORIGEM da planilha (escolhida ao importar)."),
            wraplength=1100, justify="left")
        self.lbl_obs.pack(anchor="w", pady=(6, 0))
        self.linhas: list[dict] = []

    def carregar(self):
        self.app._em_thread(lambda: self.app.planilha.linhas(forcar=True), self._recebeu)

    def _recebeu(self, linhas):
        self.linhas = linhas or []
        self._mostrar()

    def _mostrar(self):
        res = contar(self.linhas, self.var_periodo.get())
        self.tv.delete(*self.tv.get_children())
        total = _zero()
        ordem = PRINCIPAIS + sorted(o for o in res if o not in PRINCIPAIS)
        for o in ordem:
            c = res[o]
            for k in total:
                total[k] += c[k]
            self.tv.insert("", "end", values=[o] + [_taxa(c) if k == "taxa" else c[k] for k, _, _ in COLUNAS[1:]])
        self.tv.insert("", "end", tags=("total",),
                       values=["TOTAL"] + [_taxa(total) if k == "taxa" else total[k] for k, _, _ in COLUNAS[1:]])
        outros = _zero()
        for o, c in res.items():
            if o not in PRINCIPAIS:
                for k in outros:
                    outros[k] += c[k]
        for o in PRINCIPAIS + ["Outros"]:
            c = outros if o == "Outros" else res[o]
            n, det = self.cards[o]
            n.config(text=str(c["total"]))
            det.config(text=f"{c['enviados']} convidados\n{c['confirmados']} confirmaram ({_taxa(c)})")
