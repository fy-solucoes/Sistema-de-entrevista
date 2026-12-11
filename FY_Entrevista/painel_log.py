"""Painel de log: cores por tipo, filtros (Tudo / Envios / Respostas / Problemas / Avisos), busca,
contadores do dia, rolar sozinho, limpar a tela e abrir o arquivo do log."""
import os
import re
import time
import tkinter as tk
from tkinter import ttk

import config
import tema

MAX_LINHAS = 4000

# tipo -> (cor do texto, negrito)
CORES = {
    "enviado": ("#1B7F3B", True),     # ✓ convite enviado
    "resposta": ("#0B5CAD", False),   # 💬 bot respondeu
    "espera": ("#8A5A00", False),     # ⏳ resposta agendada
    "achado": ("#6A1B9A", True),      # 🔎 sem resposta encontrado / 📎 assumido
    "problema": ("#B00020", True),    # ✗ ⚠ erro
    "aviso": ("#E25E00", True),       # 🔔 🤖 📡 avisos do sistema
    "normal": ("#202020", False),
}

FILTROS = {
    "Tudo": None,
    "Envios": {"enviado", "envio"},
    "Respostas do bot": {"resposta", "espera", "achado"},
    "Problemas": {"problema"},
    "Avisos": {"aviso", "achado"},
}


def classificar(msg: str) -> tuple[str, str]:
    """(tipo para a cor, grupo para o filtro)."""
    corpo = msg[9:] if re.match(r"^\d\d:\d\d:\d\d ", msg) else msg
    if re.search(r"✗|⚠|\berro\b|Erro|não consegui|parou com erro|ATENDER", corpo):
        return "problema", "problema"
    if corpo.startswith("✓"):
        return "enviado", "enviado"
    if "SEM RESPOSTA" in corpo or corpo.startswith("📎") or corpo.startswith("🔎"):
        return "achado", "achado"
    if "💬" in corpo:
        return "resposta", "resposta"
    if corpo.startswith("⏳"):
        return "espera", "espera"
    if corpo[:2].strip() and corpo[0] in "🔔🤖📡":
        return "aviso", "aviso"
    if re.search(r"convite|Envio|envio|↻|⏭|☕|🕐|– ", corpo):
        return "normal", "envio"
    return "normal", "outro"


class PainelLog(ttk.Frame):
    def __init__(self, pai, filtro_inicial="Tudo", altura=None):
        super().__init__(pai)
        self.linhas: list[tuple[str, str, str]] = []  # (texto, tipo, grupo)
        self.cont = {"enviado": 0, "resposta": 0, "achado": 0, "problema": 0}

        barra = ttk.Frame(self)
        barra.pack(fill="x", pady=(0, 4))
        ttk.Label(barra, text="Mostrar:").pack(side="left")
        self.var_filtro = tk.StringVar(value=filtro_inicial)
        for nome in FILTROS:
            ttk.Radiobutton(barra, text=nome, value=nome, variable=self.var_filtro,
                            command=self._redesenhar).pack(side="left", padx=(4, 0))
        ttk.Button(barra, text="📄 Abrir log do dia", style="Claro.TButton", command=self._abrir_arquivo).pack(side="right")
        ttk.Button(barra, text="🧹 Limpar tela", style="Claro.TButton", command=self._limpar).pack(side="right", padx=4)

        barra2 = ttk.Frame(self)
        barra2.pack(fill="x", pady=(0, 4))
        ttk.Label(barra2, text="🔍 Procurar:").pack(side="left")
        self.var_busca = tk.StringVar()
        e = ttk.Entry(barra2, textvariable=self.var_busca, width=22)
        e.pack(side="left", padx=4)
        self.var_busca.trace_add("write", lambda *a: self._agendar_redesenho())
        ttk.Button(barra2, text="✕", width=3, style="Claro.TButton",
                   command=lambda: self.var_busca.set("")).pack(side="left")
        self.var_rolar = tk.BooleanVar(value=True)
        ttk.Checkbutton(barra2, text="Rolar sozinho", variable=self.var_rolar).pack(side="left", padx=10)
        self.lbl_cont = ttk.Label(self, text="", font=(tema.FONTE, 9, "bold"))
        self.lbl_cont.pack(anchor="w", pady=(0, 4))

        corpo = ttk.Frame(self)
        corpo.pack(fill="both", expand=True)
        self.txt = tema.caixa_log(corpo, altura)
        sb = ttk.Scrollbar(corpo, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)
        for tipo, (cor, negrito) in CORES.items():
            self.txt.tag_configure(tipo, foreground=cor,
                                   font=("Consolas", 9, "bold") if negrito else ("Consolas", 9))
        self.txt.tag_configure("hora", foreground="#888888")
        self.txt.tag_configure("achou", background="#FFE7C2")
        self._timer = None
        self._mostrar_contadores()

    # ---------- entrada ----------
    def adicionar(self, msg: str):
        tipo, grupo = classificar(msg)
        self.linhas.append((msg, tipo, grupo))
        if tipo in self.cont:
            self.cont[tipo] += 1
        if len(self.linhas) > MAX_LINHAS:
            del self.linhas[:500]
            self._redesenhar()
        elif self._passa(msg, grupo):
            self._escrever(msg, tipo)
        self._mostrar_contadores()

    # ---------- desenho ----------
    def _passa(self, msg, grupo) -> bool:
        grupos = FILTROS.get(self.var_filtro.get())
        if grupos is not None and grupo not in grupos:
            return False
        busca = self.var_busca.get().strip().lower()
        if busca:
            alvo = msg.lower()
            so_dig = re.sub(r"\D", "", busca)
            if busca not in alvo and not (len(so_dig) >= 4 and so_dig in re.sub(r"\D", "", alvo)):
                return False
        return True

    def _escrever(self, msg, tipo):
        self.txt.configure(state="normal")
        if re.match(r"^\d\d:\d\d:\d\d ", msg):
            self.txt.insert("end", msg[:9], "hora")
            self.txt.insert("end", msg[9:] + "\n", tipo)
        else:
            self.txt.insert("end", msg + "\n", tipo)
        self.txt.configure(state="disabled")
        if self.var_rolar.get():
            self.txt.see("end")

    def _agendar_redesenho(self):
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(250, self._redesenhar)

    def _redesenhar(self):
        self._timer = None
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.configure(state="disabled")
        for msg, tipo, grupo in self.linhas:
            if self._passa(msg, grupo):
                self._escrever(msg, tipo)
        busca = self.var_busca.get().strip()
        if busca:
            self.txt.tag_remove("achou", "1.0", "end")
            ini = "1.0"
            while True:
                pos = self.txt.search(busca, ini, stopindex="end", nocase=True)
                if not pos:
                    break
                fim = f"{pos}+{len(busca)}c"
                self.txt.tag_add("achou", pos, fim)
                ini = fim
        self.txt.see("end")

    def _mostrar_contadores(self):
        c = self.cont
        self.lbl_cont.config(text=f"✓ {c['enviado']} enviados  💬 {c['resposta']} respondidos  "
                                  f"🔎 {c['achado']} achados  ⚠ {c['problema']} problemas")

    def _limpar(self):
        self.linhas.clear()
        self._redesenhar()

    def _abrir_arquivo(self):
        arq = config.PASTA_RELATORIOS / f"log_{time.strftime('%Y-%m-%d')}.txt"
        try:
            if arq.exists():
                os.startfile(str(arq))  # noqa: S606 - abre no Bloco de Notas
            else:
                os.startfile(str(config.PASTA_RELATORIOS))
        except OSError:
            pass
