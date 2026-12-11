"""Galeria de fotos da entrevista: guarda várias fotos e escolhe quais vão junto com cada mensagem.

Tudo fica em textos/fotos/ (ao lado do programa, sobrevive às atualizações):
    textos/fotos/fotos.json  -> {"fotos": [{"id", "nome", "arquivo"}], "uso": {"convite": [ids...], ...}}
    textos/fotos/<id>.<ext>  -> cópia de cada foto (continua valendo se o original sumir)

Cada foto é uma mensagem a mais no WhatsApp, por isso no máximo MAX_POR_MENSAGEM por mensagem.
"""
import json
import os
import shutil
import threading
import uuid
from pathlib import Path

import config

MAX_POR_MENSAGEM = 2
EXTENSOES = (".jpg", ".jpeg", ".png", ".webp")
TAMANHO_MAX = 15 * 1024 * 1024  # limite do WhatsApp Web para imagem
INDICE = "fotos.json"

# chave da mensagem -> nome que aparece na tela
CHAVES = {
    "convite": "Convite",
    "confirmado": "Confirmação de presença",
    "endereco": "Resposta de endereço",
    "lembrete_vespera": "Lembrete da véspera",
    "lembrete_sem_resposta": "Lembrete para quem não respondeu",
    "lembrete_hoje": "Lembrete do dia",
    "aviso_feriado": "Aviso de feriado",
}

_trava = threading.RLock()  # tela e bot (outra thread) mexem no mesmo índice


# ---------- arquivo de índice ----------
def pasta() -> Path:
    """Pasta das fotos (lida na hora: os testes trocam config.PASTA_TEXTOS)."""
    return Path(config.PASTA_TEXTOS) / "fotos"


def _vazio() -> dict:
    return {"fotos": [], "uso": {}}


def _ler() -> dict:
    arq = pasta() / INDICE
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _vazio()  # sem arquivo ou estragado: começa vazio
    if not isinstance(dados, dict):
        return _vazio()
    fotos = [f for f in dados.get("fotos") or [] if isinstance(f, dict)
             and isinstance(f.get("id"), str) and isinstance(f.get("arquivo"), str)]
    for f in fotos:
        f["nome"] = str(f.get("nome") or "Foto")
    uso = dados.get("uso") if isinstance(dados.get("uso"), dict) else {}
    ids = {f["id"] for f in fotos}
    uso = {k: [i for i in v if i in ids][:MAX_POR_MENSAGEM] for k, v in uso.items()
           if k in CHAVES and isinstance(v, list)}
    limpo = {"fotos": fotos, "uso": uso}
    if isinstance(dados.get("migrado_convite"), str):
        limpo["migrado_convite"] = dados["migrado_convite"]
    return limpo


def _gravar(dados: dict) -> None:
    """Grava num arquivo temporário e troca de uma vez (nunca fica meio escrito)."""
    p = pasta()
    p.mkdir(parents=True, exist_ok=True)
    tmp = p / (INDICE + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p / INDICE)


def _achar(dados: dict, id_: str) -> dict:
    for f in dados["fotos"]:
        if f["id"] == id_:
            return f
    raise ValueError("Foto não encontrada.")


def _nome_unico(dados: dict, nome: str, ignorar: str = "") -> str:
    """Evita dois nomes iguais (a tela escolhe as fotos pelo nome)."""
    nome = " ".join(str(nome or "").split()) or "Foto"
    usados = {f["nome"].lower() for f in dados["fotos"] if f["id"] != ignorar}
    if nome.lower() not in usados:
        return nome
    n = 2
    while f"{nome} ({n})".lower() in usados:
        n += 1
    return f"{nome} ({n})"


# ---------- API ----------
def validar(caminho_origem) -> str:
    """Confere se a imagem serve para o WhatsApp. Devolve a extensão; levanta ValueError com o motivo."""
    p = Path(caminho_origem)
    ext = p.suffix.lower()
    if ext not in EXTENSOES:
        raise ValueError("Use uma imagem JPG, PNG ou WEBP.")
    if not p.is_file():
        raise ValueError(f"Imagem não encontrada: {p.name}")
    if p.stat().st_size > TAMANHO_MAX:
        raise ValueError("Imagem grande demais (máximo 15 MB).")
    return ext


def adicionar(caminho_origem, nome: str = "") -> dict:
    """Copia a imagem para a galeria. Devolve a foto {'id', 'nome', 'arquivo'}."""
    ext = validar(caminho_origem)
    with _trava:
        dados = _ler()
        id_ = uuid.uuid4().hex[:10]
        foto = {"id": id_, "nome": _nome_unico(dados, nome or Path(caminho_origem).stem), "arquivo": id_ + ext}
        pasta().mkdir(parents=True, exist_ok=True)
        shutil.copyfile(caminho_origem, pasta() / foto["arquivo"])
        dados["fotos"].append(foto)
        _gravar(dados)
        return dict(foto)


def remover(id_: str) -> None:
    """Apaga a foto da galeria (e de todas as mensagens que a usavam)."""
    with _trava:
        dados = _ler()
        foto = _achar(dados, id_)
        dados["fotos"].remove(foto)
        for chave in list(dados["uso"]):
            dados["uso"][chave] = [i for i in dados["uso"][chave] if i != id_]
        _gravar(dados)
        try:
            (pasta() / foto["arquivo"]).unlink()
        except OSError:
            pass


def renomear(id_: str, nome: str) -> dict:
    with _trava:
        dados = _ler()
        foto = _achar(dados, id_)
        foto["nome"] = _nome_unico(dados, nome, ignorar=id_)
        _gravar(dados)
        return dict(foto)


def listar() -> list[dict]:
    """Fotos na ordem em que foram adicionadas: [{'id', 'nome', 'arquivo'}]."""
    with _trava:
        return [dict(f) for f in _ler()["fotos"]]


def caminho(foto: dict) -> Path:
    return pasta() / foto["arquivo"]


def uso() -> dict:
    """{chave_mensagem: [ids]} só das mensagens que têm foto."""
    with _trava:
        return {k: list(v) for k, v in _ler()["uso"].items() if v}


def definir_uso(chave: str, ids) -> list[str]:
    """Escolhe as fotos de uma mensagem (na ordem dada, sem repetir, no máximo MAX_POR_MENSAGEM).
    Ids que não existem são ignorados. Devolve os ids gravados."""
    if chave not in CHAVES:
        raise ValueError(f"Mensagem desconhecida: {chave}")
    with _trava:
        dados = _ler()
        existentes = {f["id"] for f in dados["fotos"]}
        escolhidos = []
        for i in ids or []:
            if i in existentes and i not in escolhidos:
                escolhidos.append(i)
        escolhidos = escolhidos[:MAX_POR_MENSAGEM]
        dados["uso"][chave] = escolhidos
        _gravar(dados)
        return list(escolhidos)


def fotos_para(chave: str) -> list[str]:
    """Caminhos completos das fotos da mensagem, na ordem; pula arquivo que sumiu do disco."""
    with _trava:
        dados = _ler()
    por_id = {f["id"]: f for f in dados["fotos"]}
    saida = []
    for i in dados["uso"].get(chave, []):
        p = caminho(por_id[i])
        if p.is_file():
            saida.append(str(p.resolve()))
    return saida


def migrar_imagem_convite(cfg: dict) -> bool:
    """Uma vez só: a antiga 'imagem_convite' entra na galeria como "Convite" e fica escolhida para o convite.
    Não mexe no cfg. Devolve True se migrou agora."""
    c = str(cfg.get("imagem_convite") or "").strip()
    if not c or not Path(c).is_file():
        return False
    chave_orig = os.path.normcase(str(Path(c).resolve()))
    with _trava:
        dados = _ler()
        if dados.get("migrado_convite") == chave_orig:
            return False  # já migrou essa imagem (mesmo que depois tenha sido apagada da galeria)
        try:
            foto = adicionar(c, "Convite")
        except ValueError:
            return False
        dados = _ler()
        atuais = [i for i in dados["uso"].get("convite", []) if i != foto["id"]]
        dados["uso"]["convite"] = ([foto["id"]] + atuais)[:MAX_POR_MENSAGEM]
        dados["migrado_convite"] = chave_orig
        _gravar(dados)
        return True


# ---------- janela ----------
NENHUMA = "(nenhuma)"


def abrir_janela(app):
    """Janela "🖼 Fotos da entrevista": cadastra fotos e escolhe quais vão em cada mensagem."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    try:
        from PIL import Image, ImageTk
    except ImportError:  # sem Pillow: funciona, só não mostra a prévia
        Image = ImageTk = None

    def log(txt):
        try:
            app.log(txt)
        except Exception:  # noqa: BLE001
            pass

    jan = tk.Toplevel(app)
    jan.title("🖼 Fotos da entrevista")
    jan.transient(app)
    try:
        jan.grab_set()
    except tk.TclError:
        pass
    fr = ttk.Frame(jan, padding=14)
    fr.pack(fill="both", expand=True)
    ttk.Label(fr, text="🖼 Fotos que vão junto com as mensagens", style="Titulo.TLabel").grid(
        row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(fr, text=f"Cada foto é uma mensagem a mais no WhatsApp: no máximo {MAX_POR_MENSAGEM} por mensagem. "
                       "A foto vai antes do texto.", style="Cinza.TLabel", wraplength=720).grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))

    # ----- esquerda: lista de fotos -----
    esq = ttk.LabelFrame(fr, text="FOTOS", padding=8)
    esq.grid(row=2, column=0, sticky="nsew", padx=(0, 10))
    lista = tk.Listbox(esq, height=10, width=28, font=("Segoe UI", 10), relief="solid", bd=1,
                       exportselection=False, activestyle="none", selectbackground="#FF7A1A")
    lista.pack(fill="x")
    botoes = ttk.Frame(esq)
    botoes.pack(fill="x", pady=(6, 0))
    previa = ttk.Label(esq, text="", style="Cinza.TLabel", anchor="center")
    previa.pack(fill="both", expand=True, pady=(8, 0))

    # ----- direita: qual foto em cada mensagem -----
    dir_ = ttk.LabelFrame(fr, text="QUAIS FOTOS EM CADA MENSAGEM", padding=8)
    dir_.grid(row=2, column=1, sticky="nsew")
    escolha = {k: list(v) for k, v in uso().items()}  # chave -> ids (vale o que está na tela até Salvar)
    combos = {}
    for lin, (chave, rotulo) in enumerate(CHAVES.items()):
        ttk.Label(dir_, text=rotulo + ":").grid(row=lin, column=0, sticky="w", pady=2)
        combos[chave] = []
        for n in range(MAX_POR_MENSAGEM):
            v = tk.StringVar(value=NENHUMA)
            cb = ttk.Combobox(dir_, textvariable=v, state="readonly", width=20)
            cb.grid(row=lin, column=1 + n, padx=(6, 0), pady=2)
            combos[chave].append((v, cb))

    estado = {"fotos": [], "img": None}

    def ids_da_tela(chave):
        por_nome = {f["nome"]: f["id"] for f in estado["fotos"]}
        return [por_nome[v.get()] for v, _ in combos[chave] if v.get() in por_nome]

    def recarregar(selecionar=None):
        # guarda o que está escolhido na tela (por id) antes de trocar os nomes
        if estado["fotos"]:
            for chave in CHAVES:
                escolha[chave] = ids_da_tela(chave)
        estado["fotos"] = listar()
        por_id = {f["id"]: f["nome"] for f in estado["fotos"]}
        nomes = [NENHUMA] + [f["nome"] for f in estado["fotos"]]
        lista.delete(0, "end")
        for f in estado["fotos"]:
            lista.insert("end", f["nome"])
        for chave in CHAVES:
            ids = [i for i in escolha.get(chave, []) if i in por_id]
            for n, (v, cb) in enumerate(combos[chave]):
                cb.configure(values=nomes)
                v.set(por_id[ids[n]] if n < len(ids) else NENHUMA)
        if selecionar:
            for n, f in enumerate(estado["fotos"]):
                if f["id"] == selecionar:
                    lista.selection_set(n)
                    lista.see(n)
        mostrar_previa()

    def selecionada():
        sel = lista.curselection()
        return estado["fotos"][sel[0]] if sel and sel[0] < len(estado["fotos"]) else None

    def mostrar_previa(*_):
        f = selecionada()
        estado["img"] = None
        if not f:
            previa.configure(image="", text="Escolha uma foto para ver a prévia." if estado["fotos"]
                             else "Nenhuma foto ainda. Clique em Adicionar...")
            return
        p = caminho(f)
        if not p.is_file():
            previa.configure(image="", text="Arquivo sumiu da pasta fotos.")
            return
        if Image is None:
            previa.configure(image="", text=f["arquivo"])
            return
        try:
            with Image.open(p) as im:
                im.thumbnail((220, 220))
                estado["img"] = ImageTk.PhotoImage(im.copy(), master=jan)
            previa.configure(image=estado["img"], text="")
        except Exception:  # noqa: BLE001  (imagem que o Pillow não abre: só não mostra)
            previa.configure(image="", text="Sem prévia para esta imagem.")

    def pedir_nome(titulo, atual):
        d = tk.Toplevel(jan)
        d.title(titulo)
        d.transient(jan)
        d.grab_set()
        f = ttk.Frame(d, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Nome da foto:").pack(anchor="w")
        v = tk.StringVar(value=atual)
        e = ttk.Entry(f, textvariable=v, width=34)
        e.pack(fill="x", pady=(2, 8))
        e.select_range(0, "end")
        e.focus_set()
        res = {"nome": None}

        def ok(*_):
            res["nome"] = v.get().strip()
            d.destroy()
        b = ttk.Frame(f)
        b.pack(fill="x")
        ttk.Button(b, text="OK", command=ok).pack(side="right")
        ttk.Button(b, text="Cancelar", style="Claro.TButton", command=d.destroy).pack(side="right", padx=6)
        d.bind("<Return>", ok)
        d.bind("<Escape>", lambda e: d.destroy())
        jan.wait_window(d)
        try:
            jan.grab_set()
        except tk.TclError:
            pass
        return res["nome"]

    def adicionar_tela():
        arqs = filedialog.askopenfilenames(parent=jan, title="Fotos da entrevista",
                                           filetypes=[("Imagens", "*.jpg *.jpeg *.png *.webp"), ("Todos", "*.*")])
        ultimo = None
        for arq in arqs or []:
            try:
                foto = adicionar(arq, Path(arq).stem)
            except (ValueError, OSError) as e:
                messagebox.showwarning("FY Soluções", f"{Path(arq).name}: {e}", parent=jan)
                continue
            ultimo = foto["id"]
            log(f"🖼 Foto adicionada: {foto['nome']}")
        if ultimo:
            recarregar(ultimo)

    def renomear_tela():
        f = selecionada()
        if not f:
            messagebox.showinfo("FY Soluções", "Escolha uma foto na lista.", parent=jan)
            return
        novo = pedir_nome("Renomear foto", f["nome"])
        if not novo or novo == f["nome"]:
            return
        foto = renomear(f["id"], novo)
        log(f"🖼 Foto renomeada: {f['nome']} → {foto['nome']}")
        recarregar(f["id"])

    def remover_tela():
        f = selecionada()
        if not f:
            messagebox.showinfo("FY Soluções", "Escolha uma foto na lista.", parent=jan)
            return
        if not messagebox.askyesno("FY Soluções", f"Apagar a foto \"{f['nome']}\"?\n"
                                   "Ela sai de todas as mensagens.", parent=jan):
            return
        remover(f["id"])
        log(f"🖼 Foto apagada: {f['nome']}")
        recarregar()

    def salvar_tela():
        try:
            for chave in CHAVES:
                definir_uso(chave, ids_da_tela(chave))
        except (ValueError, OSError) as e:
            messagebox.showerror("FY Soluções", f"Não consegui salvar: {e}", parent=jan)
            return
        partes = [f"{CHAVES[k]} ({len(v)})" for k, v in uso().items()]
        log("🖼 Fotos das mensagens: " + (", ".join(partes) if partes else "nenhuma (só texto)"))
        jan.destroy()

    ttk.Button(botoes, text="Adicionar...", command=adicionar_tela).pack(side="left")
    ttk.Button(botoes, text="Renomear", style="Claro.TButton", command=renomear_tela).pack(side="left", padx=4)
    ttk.Button(botoes, text="Remover", style="Claro.TButton", command=remover_tela).pack(side="left")
    lista.bind("<<ListboxSelect>>", mostrar_previa)

    rod = ttk.Frame(fr)
    rod.grid(row=3, column=0, columnspan=2, sticky="e", pady=(10, 0))
    ttk.Button(rod, text="Cancelar", style="Claro.TButton", command=jan.destroy).pack(side="right")
    ttk.Button(rod, text="Salvar", command=salvar_tela).pack(side="right", padx=6)
    fr.columnconfigure(1, weight=1)
    fr.rowconfigure(2, weight=1)

    recarregar()
    if estado["fotos"]:
        lista.selection_set(0)
        mostrar_previa()
    return jan
