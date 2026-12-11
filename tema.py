"""Identidade visual FY Soluções: laranja (principal), preto e branco."""
import tkinter as tk
from tkinter import ttk

LARANJA = "#FF7A1A"
LARANJA_ESCURO = "#E0620A"
LARANJA_CLARO = "#FFE7D6"
PRETO = "#111111"
CINZA_ESCURO = "#2B2B2B"
CINZA = "#6B6B6B"
CINZA_CLARO = "#F4F4F4"
BRANCO = "#FFFFFF"
VERDE = "#1B7F3B"
VERMELHO = "#B00020"
FONTE = "Segoe UI"


def aplicar(root: tk.Tk):
    root.configure(bg=BRANCO)
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BRANCO, foreground=PRETO, font=(FONTE, 10), fieldbackground=BRANCO,
                bordercolor="#D9D9D9", lightcolor=BRANCO, darkcolor=BRANCO)
    s.configure("TFrame", background=BRANCO)
    s.configure("TLabel", background=BRANCO, foreground=PRETO)
    s.configure("Cinza.TLabel", foreground=CINZA)
    s.configure("Titulo.TLabel", font=(FONTE, 12, "bold"), foreground=PRETO)
    s.configure("Destaque.TLabel", font=(FONTE, 13, "bold"), foreground=LARANJA_ESCURO, background=LARANJA_CLARO)
    s.configure("Sub.TLabel", foreground=CINZA_ESCURO, background=LARANJA_CLARO)
    s.configure("Card.TFrame", background=LARANJA_CLARO)

    s.configure("TButton", background=LARANJA, foreground=BRANCO, font=(FONTE, 10, "bold"),
                borderwidth=0, focusthickness=0, padding=(12, 6))
    s.map("TButton", background=[("pressed", LARANJA_ESCURO), ("active", LARANJA_ESCURO), ("disabled", "#F3B98F")],
          foreground=[("disabled", BRANCO)])
    s.configure("Preto.TButton", background=PRETO, foreground=BRANCO)
    s.map("Preto.TButton", background=[("pressed", CINZA_ESCURO), ("active", CINZA_ESCURO)])
    s.configure("Claro.TButton", background=CINZA_CLARO, foreground=PRETO, font=(FONTE, 10))
    s.map("Claro.TButton", background=[("pressed", "#E2E2E2"), ("active", "#E2E2E2")])

    s.configure("TNotebook", background=BRANCO, borderwidth=0, tabmargins=(8, 6, 8, 0))
    s.configure("TNotebook.Tab", background=CINZA_CLARO, foreground=PRETO, padding=(18, 8),
                font=(FONTE, 10, "bold"), borderwidth=0)
    s.map("TNotebook.Tab", background=[("selected", LARANJA)], foreground=[("selected", BRANCO)])

    s.configure("Treeview", background=BRANCO, fieldbackground=BRANCO, rowheight=26, borderwidth=0)
    s.configure("Treeview.Heading", background=PRETO, foreground=BRANCO, font=(FONTE, 10, "bold"),
                relief="flat", padding=(6, 4))
    s.map("Treeview.Heading", background=[("active", CINZA_ESCURO)])
    s.map("Treeview", background=[("selected", LARANJA)], foreground=[("selected", BRANCO)])

    s.configure("TLabelframe", background=BRANCO, bordercolor=LARANJA, borderwidth=1)
    s.configure("TLabelframe.Label", background=BRANCO, foreground=LARANJA_ESCURO, font=(FONTE, 10, "bold"))
    s.configure("TEntry", padding=4)
    s.configure("TCombobox", padding=4)
    root.option_add("*TCombobox*Listbox.selectBackground", LARANJA)
    return s


def cabecalho(root: tk.Tk) -> dict:
    """Faixa preta com a marca. Devolve os labels do resumo para atualizar."""
    barra = tk.Frame(root, bg=PRETO, height=64)
    barra.pack(fill="x")
    marca = tk.Frame(barra, bg=PRETO)
    marca.pack(side="left", padx=16, pady=8)
    tk.Label(marca, text="FY", bg=LARANJA, fg=BRANCO, font=(FONTE, 18, "bold"), padx=8).pack(side="left")
    tk.Label(marca, text=" Soluções", bg=PRETO, fg=BRANCO, font=(FONTE, 18, "bold")).pack(side="left")
    tk.Label(marca, text="   Convites de entrevista", bg=PRETO, fg=LARANJA, font=(FONTE, 11)).pack(side="left", pady=(6, 0))

    resumo = tk.Frame(barra, bg=PRETO)
    resumo.pack(side="right", padx=16)
    labels = {}
    for chave, rotulo in (("fila", "Na fila"), ("hoje", "Enviados hoje"), ("confirmados", "Confirmados"),
                          ("atender", "Atender")):
        bloco = tk.Frame(resumo, bg=PRETO)
        bloco.pack(side="left", padx=10)
        v = tk.Label(bloco, text="–", bg=PRETO, fg=LARANJA if chave != "atender" else BRANCO,
                     font=(FONTE, 16, "bold"))
        v.pack()
        tk.Label(bloco, text=rotulo, bg=PRETO, fg="#BBBBBB", font=(FONTE, 8)).pack()
        labels[chave] = v
    tk.Frame(root, bg=LARANJA, height=4).pack(fill="x")
    return labels


def caixa_log(pai, altura=None) -> tk.Text:
    t = tk.Text(pai, state="disabled", wrap="word", bg=CINZA_CLARO, fg=PRETO, relief="flat",
                font=("Consolas", 9), padx=8, pady=6, **({"height": altura} if altura else {}))
    return t


def caixa_texto(pai, altura=8) -> tk.Text:
    return tk.Text(pai, height=altura, wrap="word", relief="solid", bd=1, font=(FONTE, 10), padx=6, pady=4,
                   highlightthickness=1, highlightcolor=LARANJA, highlightbackground="#D9D9D9")


# ---------------- abas com barra de rolagem ----------------
_PAGINAS: set[str] = set()   # canvases das abas roláveis (para a rodinha do mouse achar a certa)
_ROLAVEIS_PROPRIOS = ("Text", "Treeview", "Listbox")  # esses rolam sozinhos quando têm conteúdo a mais


def aba_rolavel(abas: ttk.Notebook, texto: str, padding=10) -> ttk.Frame:
    """Cria uma aba que rola para baixo (barra à direita e rodinha do mouse) quando a janela é menor que o
    conteúdo. Com a janela grande, o conteúdo estica até o fim da aba como antes. Devolve o quadro de dentro."""
    fora = ttk.Frame(abas)
    abas.add(fora, text=texto)
    tela = tk.Canvas(fora, highlightthickness=0, bd=0, bg=BRANCO)
    barra = ttk.Scrollbar(fora, orient="vertical", command=tela.yview)
    tela.configure(yscrollcommand=barra.set)
    tela.pack(side="left", fill="both", expand=True)
    dentro = ttk.Frame(tela, padding=padding)
    janela = tela.create_window((0, 0), window=dentro, anchor="nw")

    def ajustar(_=None):
        larg, alt = tela.winfo_width(), tela.winfo_height()
        if larg <= 1:
            return
        precisa = dentro.winfo_reqheight()
        tela.itemconfigure(janela, width=larg, height=max(alt, precisa))
        tela.configure(scrollregion=(0, 0, larg, max(alt, precisa)))
        if precisa > alt + 2:
            if not barra.winfo_ismapped():
                barra.pack(side="right", fill="y", before=tela)
        elif barra.winfo_ismapped():
            barra.pack_forget()
            tela.yview_moveto(0)

    tela.bind("<Configure>", ajustar)
    dentro.bind("<Configure>", lambda e: tela.after_idle(ajustar))
    _PAGINAS.add(str(tela))
    if len(_PAGINAS) == 1:
        abas.bind_all("<MouseWheel>", _rodinha, add="+")
    return dentro


def _rodinha(e):
    try:
        w = e.widget.winfo_containing(e.x_root, e.y_root)
    except (tk.TclError, AttributeError, KeyError):
        return
    while w is not None:
        classe = w.winfo_class()
        if classe in _ROLAVEIS_PROPRIOS:
            try:
                ini, fim = w.yview()
                if ini > 0 or fim < 1:
                    return  # a lista/caixa de texto rola ela mesma
            except tk.TclError:
                pass
        if str(w) in _PAGINAS:
            try:
                if w.yview() != (0.0, 1.0):
                    w.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")
            except tk.TclError:
                pass
            return
        w = w.master
