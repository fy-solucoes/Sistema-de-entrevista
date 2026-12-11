"""💬 Caixa de entrada (topo da aba Controle): quem escreveu e ficou SEM RESPOSTA.

Lista à esquerda (mais antigo primeiro). Clica num candidato -> vê o que ele escreveu, escolhe uma resposta
pronta (um clique), a IA ou escreve, e "Enviar e próximo" pula para o seguinte.
"⚡ Bot responde todos agora" agenda TODOS da lista para o bot responder já (bot precisa estar ligado).
"""
from __future__ import annotations

import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import gemini_ia
import motor
import telefone
import tema
import textos

# estados que aparecem na caixa (quem ainda não teve resposta)
MOSTRAR = motor.PRECISA_VOCE | {"esperando"}

# botões de resposta rápida: (rótulo, chave em textos.respostas() | "_convite" | "_info")
RAPIDAS = (("✅ Confirmação", "confirmado"), ("📍 Endereço", "endereco"), ("📅 Outra data", "reagendar"),
           ("🕑 Dia/horário", "horario"), ("📄 O que levar", "documentos"), ("ℹ Detalhes da vaga", "_info"),
           ("✉ Convite de novo", "_convite"))

FONTE = ("Segoe UI", 11)


def pendentes(planilha, cfg) -> list[dict]:
    """Quem está sem resposta, o mais antigo primeiro."""
    itens = [x for x in motor.caixa_de_respostas(planilha, cfg) if x["estado"] in MOSTRAR]
    return sorted(itens, key=lambda x: x["em"] or 0)


def texto_pronto(cfg, x: dict, chave: str) -> str:
    cand, seg = motor.cfg_do_candidato(cfg, {"DATA_ENTREVISTA": x.get("data_entrevista", "")})
    nome = x.get("nome", "")
    if chave == "_convite":
        return textos.sortear_convite(cand, nome)
    if chave == "_info":
        return textos.preencher(textos.vaga_detalhes(), cand, nome)
    return textos.preencher(textos.respostas().get(chave, ""), seg if chave == "reagendar" else cand, nome)


def bot_responde_todos(itens: list[dict]) -> int:
    """Agenda todos para o bot responder agora. Devolve quantos."""
    mem = motor.memoria_atual()
    agora = time.time()
    n = 0
    for x in itens:
        mem.gravar(x["tel"], responder_em=agora, msg_estado="esperando", erros=0,
                   msg_obs="Você pediu: bot responde agora", **({"aparelho": x["aparelho"]} if x.get("aparelho") else {}))
        n += 1
    return n


class CaixaEntrada:
    def __init__(self, app, pai):
        self.app = app
        self.itens: dict[str, dict] = {}
        self.imagem: str | list = ""
        quadro = ttk.LabelFrame(pai, text="💬 CAIXA DE ENTRADA — quem escreveu e está SEM RESPOSTA", padding=8)
        quadro.pack(fill="x", pady=(0, 10))

        topo = ttk.Frame(quadro)
        topo.pack(fill="x")
        self.lbl_total = tk.Label(topo, text="", font=(tema.FONTE, 12, "bold"), fg=tema.PRETO)
        self.lbl_total.pack(side="left")
        ttk.Button(topo, text="↻ Atualizar", style="Claro.TButton", command=self.carregar).pack(side="right")
        ttk.Button(topo, text="⚡ Bot responde todos agora", command=self._todos).pack(side="right", padx=6)

        corpo = ttk.Frame(quadro)
        corpo.pack(fill="x", pady=(6, 0))
        # ----- lista (esquerda) -----
        esq = ttk.Frame(corpo)
        esq.pack(side="left", fill="y")
        st = ttk.Style()
        st.configure("Caixa.Treeview", font=FONTE, rowheight=30)
        st.configure("Caixa.Treeview.Heading", font=(tema.FONTE, 10, "bold"))
        self.tv = ttk.Treeview(esq, columns=("ha", "nome", "msg"), show="headings", height=9,
                               selectmode="browse", style="Caixa.Treeview")
        for c, t, w in (("ha", "Há", 70), ("nome", "Candidato", 150), ("msg", "Escreveu", 230)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(esq, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="y")
        sb.pack(side="left", fill="y")
        self.tv.tag_configure("voce", background="#FFE3E3")
        self.tv.tag_configure("falhou_tentando", background="#FFF1D6")
        self.tv.tag_configure("esperando", background="#F2F2F2")
        self.tv.bind("<<TreeviewSelect>>", lambda e: self._abrir())

        # ----- conversa (direita) -----
        dir_ = ttk.Frame(corpo)
        dir_.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.lbl_nome = tk.Label(dir_, text="Escolha um candidato na lista", font=(tema.FONTE, 14, "bold"),
                                 anchor="w", fg=tema.PRETO)
        self.lbl_nome.pack(fill="x")
        self.lbl_info = ttk.Label(dir_, text="", style="Cinza.TLabel")
        self.lbl_info.pack(fill="x")
        self.txt_dele = tk.Text(dir_, height=3, wrap="word", font=FONTE, bg="#E9F7EF", relief="flat",
                                padx=8, pady=6, state="disabled")
        self.txt_dele.pack(fill="x", pady=(4, 6))

        chips = ttk.Frame(dir_)
        chips.pack(fill="x")
        for i, (rot, chave) in enumerate(RAPIDAS):
            tk.Button(chips, text=rot, font=(tema.FONTE, 10), relief="groove", bd=1, padx=8, pady=3,
                      cursor="hand2", command=lambda k=chave: self._pronta(k)).grid(row=i // 4, column=i % 4,
                                                                                  sticky="ew", padx=2, pady=2)
        tk.Button(chips, text="✨ Sugerir com IA", font=(tema.FONTE, 10), relief="groove", bd=1, padx=8, pady=3,
                  cursor="hand2", command=self._ia).grid(row=1, column=3, sticky="ew", padx=2, pady=2)

        self.txt = tk.Text(dir_, height=5, wrap="word", font=FONTE, relief="solid", bd=1, padx=6, pady=4)
        self.txt.pack(fill="x", pady=(6, 4))
        bt = ttk.Frame(dir_)
        bt.pack(fill="x")
        tk.Button(bt, text="📤 Enviar e ir para o próximo", font=(tema.FONTE, 11, "bold"), bg=tema.LARANJA,
                  fg=tema.BRANCO, relief="flat", padx=14, pady=6, cursor="hand2",
                  command=self._enviar).pack(side="left")
        ttk.Button(bt, text="🖼 Foto...", style="Claro.TButton", command=self._foto).pack(side="left", padx=6)
        ttk.Button(bt, text="✍ Já respondi pelo celular", style="Claro.TButton",
                   command=self._ja_respondi).pack(side="left")
        ttk.Button(bt, text="⏭ Pular", style="Claro.TButton", command=self._proximo).pack(side="left", padx=6)
        self.lbl_foto = ttk.Label(dir_, text="", style="Cinza.TLabel")
        self.lbl_foto.pack(fill="x")

        self.app.after(1500, self._auto)

    # ---------- dados ----------
    def _auto(self):
        try:
            if self.app.winfo_viewable() and not self.txt.get("1.0", "end").strip():
                self.carregar()  # não atualiza enquanto você escreve
        except tk.TclError:
            return
        self.app.after(20000, self._auto)

    def carregar(self):
        def busca():
            return pendentes(self.app.planilha, self.app.cfg)
        self.app._em_thread(busca, self._mostrar)

    def _mostrar(self, itens):
        sel = self.tv.selection()
        self.tv.delete(*self.tv.get_children())
        self.itens = {}
        agora = time.time()
        for x in itens:
            ha = agora - x["em"] if x["em"] else 0
            quando = "-" if not x["em"] else (f"{ha / 60:.0f} min" if ha < 3600 else
                                             f"{ha / 3600:.0f} h" if ha < 86400 else f"{ha / 86400:.0f} d")
            self.tv.insert("", "end", iid=x["tel"], tags=(x["estado"],), values=(
                quando, x["nome"] or telefone.bonito(x["tel"]), (x["texto"] or "").replace("\n", " ")[:80]))
            self.itens[x["tel"]] = x
        n = len(itens)
        self.lbl_total.config(text=f"🔴 {n} sem resposta" if n else "✅ Ninguém esperando resposta",
                              fg="#C62828" if n else "#1B7F3B")
        if sel and sel[0] in self.itens:
            self.tv.selection_set(sel[0])

    def _atual(self, avisar=True) -> dict:
        sel = self.tv.selection()
        if not sel:
            if avisar:
                messagebox.showinfo("FY Soluções", "Escolha um candidato na lista da Caixa de entrada.")
            return {}
        return self.itens.get(sel[0], {})

    def _abrir(self):
        x = self._atual(avisar=False)
        if not x:
            return
        self.lbl_nome.config(text=x["nome"] or telefone.bonito(x["tel"]))
        info = [motor.ROTULO_CAIXA.get(x["estado"], x["estado"]), x.get("status") or ""]
        if x.get("data_entrevista"):
            info.append(f"entrevista {x['data_entrevista']}")
        if x.get("aparelho"):
            info.append(x["aparelho"])
        self.lbl_info.config(text="  ·  ".join(i for i in info if i))
        self.txt_dele.config(state="normal")
        self.txt_dele.delete("1.0", "end")
        self.txt_dele.insert("1.0", x["texto"] or "(sem texto)")
        self.txt_dele.config(state="disabled")
        self.txt.delete("1.0", "end")
        self._sem_foto()

    def _proximo(self):
        filhos = self.tv.get_children()
        sel = self.tv.selection()
        if not filhos:
            return
        i = filhos.index(sel[0]) + 1 if sel and sel[0] in filhos else 0
        if i < len(filhos):
            self.tv.selection_set(filhos[i])
            self.tv.see(filhos[i])

    def _tirar(self, tel):
        filhos = list(self.tv.get_children())
        if tel in filhos:
            i = filhos.index(tel)
            self.tv.delete(tel)
            self.itens.pop(tel, None)
            resto = self.tv.get_children()
            if resto:
                self.tv.selection_set(resto[min(i, len(resto) - 1)])
            else:
                self.txt.delete("1.0", "end")
                self.lbl_nome.config(text="✅ Todos respondidos")
            n = len(resto)
            self.lbl_total.config(text=f"🔴 {n} sem resposta" if n else "✅ Ninguém esperando resposta",
                                  fg="#C62828" if n else "#1B7F3B")

    # ---------- ações ----------
    def _pronta(self, chave):
        x = self._atual()
        if not x:
            return
        try:
            texto = texto_pronto(self.app.cfg, x, chave)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("FY Soluções", f"Não consegui montar a mensagem: {e}")
            return
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", texto)
        if chave == "_convite":
            imgs = motor.imagem_do_convite(self.app.cfg)
            if imgs:
                self._com_foto(imgs)

    def _ia(self):
        x = self._atual()
        if not x:
            return
        if not gemini_ia.ativo(self.app.cfg):
            messagebox.showinfo("FY Soluções", "Ligue a IA Gemini e cole a chave em Configurações.")
            return
        cand, seg = motor.cfg_do_candidato(self.app.cfg, {"DATA_ENTREVISTA": x.get("data_entrevista", "")})
        detalhes = textos.preencher(textos.vaga_detalhes(), cand, x["nome"])
        conversa = [{"dir": "in", "texto": motor._sem_telefones(x["texto"] or "")}]

        def pede():
            return gemini_ia.sugerir(cand, seg, x["nome"], conversa, detalhes)

        def mostra(r):
            if not r:
                messagebox.showwarning("FY Soluções", f"A IA não respondeu: {gemini_ia.ultimo_erro() or 'sem resposta'}.")
                return
            self.txt.delete("1.0", "end")
            self.txt.insert("1.0", r["resposta"])
        self.app._em_thread(pede, mostra)

    def _com_foto(self, imgs):
        self.imagem = imgs
        nomes = ", ".join(os.path.basename(i) for i in (imgs if isinstance(imgs, list) else [imgs]))
        self.lbl_foto.config(text=f"🖼 Vai junto: {nomes}   (clique em 🖼 Foto... de novo para tirar)")

    def _sem_foto(self):
        self.imagem = ""
        self.lbl_foto.config(text="")

    def _foto(self):
        if self.imagem:
            self._sem_foto()
            return
        arq = filedialog.askopenfilename(title="Foto para mandar",
                                         filetypes=[("Imagens", "*.jpg *.jpeg *.png *.webp"), ("Todos", "*.*")])
        if arq:
            if os.path.getsize(arq) > 15 * 1024 * 1024:
                messagebox.showwarning("FY Soluções", "Imagem grande demais (máximo 15 MB).")
                return
            self._com_foto(arq)

    def _enviar(self):
        x = self._atual()
        if not x:
            return
        texto = self.txt.get("1.0", "end").strip()
        imagem = self.imagem
        if not texto and not imagem:
            messagebox.showinfo("FY Soluções", "Clique numa resposta pronta, na IA ou escreva a mensagem.")
            return
        wa = self.app._wa_do_item(x)
        if not wa:
            return
        tel = x["tel"]

        def faz():
            motor.responder_manual(wa, tel, texto, self.app.log, imagem=imagem)

        def fim(_):
            self.txt.delete("1.0", "end")
            self._sem_foto()
            self._tirar(tel)
        self.app._em_thread(faz, fim)

    def _ja_respondi(self):
        x = self._atual()
        if not x:
            return
        motor.memoria_atual().gravar(x["tel"], responder_em=0, msg_estado="manual",
                                     msg_obs="Marcado como respondido por você")
        if x.get("status", "").upper() == "ATENDER" and x.get("linha"):
            self.app.planilha.atualizar(x["linha"], STATUS="ATENDIDO", OBS="Você respondeu pelo celular")
        self._tirar(x["tel"])

    def _todos(self):
        itens = list(self.itens.values())
        if not itens:
            messagebox.showinfo("FY Soluções", "Ninguém esperando resposta.")
            return
        if not (self.app.atend and self.app.atend.is_alive()):
            messagebox.showwarning("FY Soluções", "Ligue o bot primeiro (aba Atendimento ou Piloto automático).")
            return
        if motor.em_modo_manual():
            messagebox.showwarning("FY Soluções", "Desligue o ✋ Modo manual primeiro.")
            return
        if not messagebox.askyesno("FY Soluções", f"O bot vai responder agora os {len(itens)} candidato(s) da lista "
                                                  "(um por vez). Continuar?"):
            return
        n = bot_responde_todos(itens)
        self.app.log(f"⚡ Você pediu: bot responde agora {n} candidato(s) sem resposta.")
        if getattr(self.app.atend, "acordar", None) is not None:
            self.app.atend.acordar.set()
        self.carregar()
