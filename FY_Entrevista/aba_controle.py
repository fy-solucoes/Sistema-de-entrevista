"""Aba Controle: ver e EDITAR à mão a planilha inteira — quem recebeu convite, quem confirmou presença,
quem você atendeu pelo celular. Também lança números à mão (ex.: convites/confirmações feitos pelo celular)."""
import os
import random
import time
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, ttk

import entrevista
import fotos
import gemini_ia
from caixa_entrada import CaixaEntrada
import motor
import planilha as pl
import tema
import telefone
import textos

STATUS_EDITAVEIS = ["ENVIADO", "CONFIRMADO", "REAGENDAR", "ATENDER", "ATENDIDO", "SEM_INTERESSE", "SEM_WHATSAPP",
                    "ERRO", "REPETIDO", "REMOVIDO", "NOVO"]
FILTROS_STATUS = ["Todos", "Na fila (ainda não enviado)"] + STATUS_EDITAVEIS
NOMES_STATUS = {
    "ENVIADO": "Convite enviado", "CONFIRMADO": "✅ Presença confirmada", "REAGENDAR": "Pediu outra data",
    "ATENDER": "👤 Precisa de você", "ATENDIDO": "✍ Você atendeu", "SEM_INTERESSE": "Sem interesse",
    "SEM_WHATSAPP": "Sem WhatsApp", "ERRO": "Erro no envio", "REPETIDO": "🧹 Repetido", "REMOVIDO": "Tirado da fila", "NOVO": "Na fila", "": "Na fila",
}
# o bot não fala mais com quem está nesses status: some da Caixa de respostas
SILENCIAR = {"CONFIRMADO", "ATENDIDO", "SEM_INTERESSE", "SEM_WHATSAPP"}


class AbaControle:
    def __init__(self, app, abas):
        self.app = app
        f = tema.aba_rolavel(abas, "  Controle  ")
        self.linhas: list[dict] = []
        self.caixa = CaixaEntrada(app, f)  # 💬 quem está sem resposta, no topo

        # ----- filtros -----
        fl = ttk.Frame(f)
        fl.pack(fill="x")
        ttk.Label(fl, text="🔍 Procurar:").pack(side="left")
        self.var_busca = tk.StringVar()
        ttk.Entry(fl, textvariable=self.var_busca, width=22).pack(side="left", padx=4)
        self.var_busca.trace_add("write", lambda *a: self._mostrar())
        ttk.Label(fl, text="Status:").pack(side="left", padx=(10, 0))
        self.var_status = tk.StringVar(value="Todos")
        cb = ttk.Combobox(fl, textvariable=self.var_status, values=FILTROS_STATUS, state="readonly", width=24)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._mostrar())
        ttk.Label(fl, text="Entrevista:").pack(side="left", padx=(10, 0))
        self.var_data = tk.StringVar(value="Todas")
        self.cb_data = ttk.Combobox(fl, textvariable=self.var_data, values=["Todas"], state="readonly", width=12)
        self.cb_data.pack(side="left", padx=4)
        self.cb_data.bind("<<ComboboxSelected>>", lambda e: self._mostrar())
        ttk.Button(fl, text="↻ Atualizar", style="Claro.TButton", command=self.carregar).pack(side="left", padx=6)
        ttk.Button(fl, text="📄 Exportar lista (Excel)", style="Claro.TButton",
                   command=self._exportar).pack(side="right")

        self.lbl_presencas = ttk.Label(f, text="", font=("Segoe UI", 10, "bold"), foreground="#1B7F3B")
        self.lbl_presencas.pack(anchor="w", pady=(6, 2))

        # ----- tabela -----
        corpo = ttk.Frame(f)
        corpo.pack(fill="both", expand=True)
        cols = ("nome", "tel", "status", "enviado", "entrevista", "veio", "aparelho", "ultima", "obs")
        self.tv = ttk.Treeview(corpo, columns=cols, show="headings", selectmode="extended", height=12)
        for c, t, w in zip(cols, ("Nome", "Telefone", "Situação", "Convite em", "Entrevista", "Veio?", "Aparelho",
                                  "Última mensagem", "Obs"), (120, 115, 150, 110, 80, 70, 80, 200, 160)):
            self.tv.heading(c, text=t, command=lambda c=c: self._ordenar(c))
            self.tv.column(c, width=w, anchor="w", stretch=(c in ("ultima", "obs")))
        sb = ttk.Scrollbar(corpo, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tv.pack(side="left", fill="both", expand=True)
        self.tv.tag_configure("CONFIRMADO", background="#E3F6E8")
        self.tv.tag_configure("ATENDER", background="#FFE3E3")
        self.tv.tag_configure("ATENDIDO", background="#EEF0FF")
        self.tv.bind("<Double-1>", lambda e: self._editar())
        self._ordem = ("", False)

        b = ttk.Frame(f)
        b.pack(fill="x", pady=(6, 0))
        ttk.Label(b, text="Selecionados:").pack(side="left")
        for st, txt in (("ENVIADO", "✓ Convite enviado"), ("CONFIRMADO", "✅ Presença confirmada"),
                        ("ATENDIDO", "✍ Eu atendi (bot para)"), ("SEM_INTERESSE", "❌ Sem interesse")):
            ttk.Button(b, text=txt, style="Claro.TButton",
                       command=lambda s=st: self._marcar(s)).pack(side="left", padx=(6, 0))
        b2 = ttk.Frame(f)
        b2.pack(fill="x", pady=(4, 0))
        ttk.Button(b2, text="✏ Editar (ou dois cliques na linha)", command=self._editar).pack(side="left")
        ttk.Button(b2, text="↩ Voltar para a fila", style="Claro.TButton",
                   command=lambda: self._marcar("")).pack(side="left", padx=(6, 0))
        ttk.Label(b2, text="Entrevista:").pack(side="left", padx=(18, 0))
        for val, txt in (("VEIO", "🙋 Veio"), ("FALTOU", "🚫 Faltou"), ("", "↺ Desmarcar")):
            ttk.Button(b2, text=txt, style="Claro.TButton",
                       command=lambda v=val: self._presenca(v)).pack(side="left", padx=(6, 0))
        ttk.Button(b2, text="🎉 Feriado: remarcar um dia inteiro",
                   command=self._feriado).pack(side="left", padx=(18, 0))

        # ----- mandar mensagem para o selecionado (quando o bot não respondeu) -----
        em = ttk.LabelFrame(f, text="📤 MANDAR MENSAGEM PARA O SELECIONADO (quando o bot não respondeu)", padding=8)
        em.pack(fill="x", pady=(8, 0))
        topo_em = ttk.Frame(em)
        topo_em.pack(fill="x")
        ttk.Label(topo_em, text="Mensagem pronta:").pack(side="left")
        self.var_msg = tk.StringVar(value="Escolha...")
        cb_msg = ttk.Combobox(topo_em, textvariable=self.var_msg, state="readonly", width=34,
                              values=self._nomes_prontas())
        cb_msg.pack(side="left", padx=6)
        cb_msg.bind("<<ComboboxSelected>>", lambda e: self._usar_pronta())
        ttk.Button(topo_em, text="✨ Sugerir com IA", style="Claro.TButton",
                   command=self._sugerir_ia).pack(side="left")
        self.lbl_ultima = ttk.Label(topo_em, text="", style="Cinza.TLabel")
        self.lbl_ultima.pack(side="left", padx=(8, 0))
        corpo_em = ttk.Frame(em)
        corpo_em.pack(fill="x", pady=(4, 0))
        self.txt_msg = tk.Text(corpo_em, height=3, wrap="word", font=("Segoe UI", 10), relief="solid", bd=1)
        self.txt_msg.pack(side="left", fill="x", expand=True)
        lado_em = ttk.Frame(corpo_em)
        lado_em.pack(side="left", padx=(6, 0))
        ttk.Button(lado_em, text="📤 Enviar", command=self._enviar_msg).pack(fill="x")
        ttk.Button(lado_em, text="🖼 Imagem...", style="Claro.TButton", command=self._escolher_imagem).pack(fill="x", pady=(4, 0))
        self.imagem_msg = ""
        self.lbl_img = ttk.Label(em, text="", style="Cinza.TLabel")
        self.lbl_img.pack(anchor="w")
        self.tv.bind("<<TreeviewSelect>>", lambda e: self._mostrar_ultima(), add="+")

        # ----- lançar números à mão -----
        lm = ttk.LabelFrame(f, text="LANÇAR À MÃO (números que você convidou ou confirmou pelo celular)", padding=8)
        lm.pack(fill="x", pady=(8, 0))
        self.txt_nums = tk.Text(lm, height=3, width=40, wrap="word", font=("Segoe UI", 10), relief="solid", bd=1)
        self.txt_nums.pack(side="left", fill="x", expand=True)
        opc = ttk.Frame(lm)
        opc.pack(side="left", padx=8)
        ttk.Label(opc, text="Marcar como:").grid(row=0, column=0, sticky="w")
        self.var_lanc_status = tk.StringVar(value="CONFIRMADO")
        ttk.Combobox(opc, textvariable=self.var_lanc_status, state="readonly", width=16,
                     values=["CONFIRMADO", "ENVIADO", "ATENDIDO", "SEM_INTERESSE", "REAGENDAR"]).grid(row=0, column=1)
        ttk.Label(opc, text="Entrevista (dd/mm/aaaa):").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.var_lanc_data = tk.StringVar(value=app.cfg.get("data", ""))
        ttk.Entry(opc, textvariable=self.var_lanc_data, width=18).grid(row=1, column=1, pady=(4, 0))
        ttk.Button(lm, text="Aplicar", command=self._lancar).pack(side="left")
        ttk.Label(f, text="Cole um número por linha (ou separados por vírgula). Número que não está na planilha é "
                          "acrescentado. Quem fica CONFIRMADO, ATENDIDO ou SEM_INTERESSE não recebe mais resposta do bot.",
                  style="Cinza.TLabel", wraplength=900).pack(anchor="w", pady=(2, 0))

    # ---------- feriado ----------
    def _feriado(self):
        """Passa todas as entrevistas de um dia para outro e avisa cada candidato pelo WhatsApp."""
        hoje = entrevista.fmt(date.today())
        datas = sorted({d["DATA_ENTREVISTA"][:10] for d in self.linhas if d["DATA_ENTREVISTA"]
                        and (d["DATA_ENTREVISTA"][6:10] + d["DATA_ENTREVISTA"][3:5] + d["DATA_ENTREVISTA"][0:2])
                        >= time.strftime("%Y%m%d")}, key=lambda x: (x[6:10], x[3:5], x[0:2]))
        jan = tk.Toplevel(self.app)
        jan.title("Feriado: remarcar entrevistas")
        jan.transient(self.app)
        jan.grab_set()
        fr = ttk.Frame(jan, padding=14)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text="🎉 Remarcar todas as entrevistas de um dia", font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Label(fr, text="Dia do feriado (dd/mm/aaaa):").grid(row=1, column=0, sticky="w")
        v_de = tk.StringVar(value=hoje if hoje in datas else (datas[0] if datas else hoje))
        cb_de = ttk.Combobox(fr, textvariable=v_de, values=datas, width=14)
        cb_de.grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(fr, text="Passar para (dd/mm/aaaa):").grid(row=2, column=0, sticky="w", pady=(6, 0))
        v_para = tk.StringVar()
        ttk.Entry(fr, textvariable=v_para, width=16).grid(row=2, column=1, sticky="w", padx=6, pady=(6, 0))
        v_avisar = tk.BooleanVar(value=True)
        ttk.Checkbutton(fr, text="Mandar o aviso pelo WhatsApp para cada candidato", variable=v_avisar).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        resumo = ttk.Label(fr, text="", wraplength=460, justify="left")
        resumo.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        exemplo = tk.Text(fr, height=7, width=60, wrap="word", font=("Segoe UI", 9), relief="solid", bd=1)
        exemplo.grid(row=5, column=0, columnspan=2, sticky="we", pady=(6, 0))

        def sugerir_para():
            d = entrevista.ler_data(v_de.get())
            if not d:
                return
            c = dict(self.app.cfg)
            c["feriados"] = list(c.get("feriados") or []) + [v_de.get().strip()]
            v_para.set(entrevista.fmt(entrevista.seguinte(c, d)))

        def atualizar(*_):
            de, para = v_de.get().strip(), v_para.get().strip()
            avisar, so_data = motor.separar_feriado(self.linhas, de)
            conf = sum(1 for d in avisar if d["STATUS"].upper() == "CONFIRMADO")
            resumo.config(text=(
                f"{len(avisar)} candidato(s) recebem o aviso ({conf} tinham confirmado, "
                f"{len(avisar) - conf} ainda sem resposta ou pediram outra data). Eles voltam para "
                f"'Convite enviado' e o bot confirma quando responderem 1.\n"
                f"{len(so_data)} em 'Atender'/'Eu atendi' só mudam a data (sem mensagem: fale você com eles).\n"
                f"Quem disse que não tem interesse fica de fora."))
            exemplo.delete("1.0", "end")
            if entrevista.ler_data(para):
                exemplo.insert("1.0", motor.texto_feriado(self.app.cfg, de, para,
                                                          avisar[0]["NOME"] if avisar else "Maria"))

        cb_de.bind("<<ComboboxSelected>>", lambda e: (sugerir_para(), atualizar()))
        v_para.trace_add("write", atualizar)
        sugerir_para()
        atualizar()

        def confirmar():
            de, para = v_de.get().strip(), v_para.get().strip()
            if not entrevista.ler_data(de) or not entrevista.ler_data(para):
                messagebox.showwarning("FY Soluções", "Escreva as duas datas como dd/mm/aaaa.", parent=jan)
                return
            if de == para:
                messagebox.showwarning("FY Soluções", "As duas datas são iguais.", parent=jan)
                return
            avisar, so_data = motor.separar_feriado(self.linhas, de)
            if not avisar and not so_data:
                messagebox.showinfo("FY Soluções", f"Ninguém com entrevista em {de}.", parent=jan)
                return
            mandar = v_avisar.get() and bool(avisar)
            wa_por_ap = {}
            if mandar:
                for d in avisar:
                    tel = telefone.normalizar(d["TELEFONE"], self.app.cfg["ddd_padrao"])
                    ap = (motor.memoria_atual().get(tel).get("aparelho") if tel else "") or d.get("APARELHO", "")
                    if ap not in wa_por_ap:
                        wa_por_ap[ap] = self.app._wa_do_item({"aparelho": ap}, avisar=False)
                if not any(wa_por_ap.values()):
                    messagebox.showwarning("FY Soluções", "Nenhum WhatsApp conectado. Conecte na aba Envio "
                                                          "ou desmarque 'Mandar o aviso'.", parent=jan)
                    return
            if not messagebox.askyesno("FY Soluções", f"Passar {len(avisar) + len(so_data)} entrevista(s) de {de} "
                                       f"para {para}?" + (f"\n\nO aviso vai para {len(avisar)} candidato(s), "
                                                          "um de cada vez (leva alguns minutos)." if mandar else ""),
                                       parent=jan):
                return
            jan.destroy()
            self._rodar_feriado(de, para, mandar, wa_por_ap)

        bt = ttk.Frame(fr)
        bt.grid(row=6, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(bt, text="Cancelar", style="Claro.TButton", command=jan.destroy).pack(side="right")
        ttk.Button(bt, text="🎉 Remarcar", command=confirmar).pack(side="right", padx=(0, 6))

    def _rodar_feriado(self, de: str, para: str, mandar: bool, wa_por_ap: dict):
        log = self.app.log

        def faz():
            avisar, _ = motor.remarcar_feriado(self.app.planilha, self.app.cfg, de, para, log)
            self.app.after(0, self._depois)
            if not mandar:
                return 0, []
            ok, falhou = 0, []
            for i, d in enumerate(avisar):
                tel = telefone.normalizar(d["TELEFONE"], self.app.cfg["ddd_padrao"])
                ap = (motor.memoria_atual().get(tel).get("aparelho") if tel else "") or d.get("APARELHO", "")
                wa = wa_por_ap.get(ap) or next((w for w in wa_por_ap.values() if w), None)
                nome = d["NOME"] or telefone.bonito(d["TELEFONE"])
                try:
                    if not tel or not wa or not wa.driver:
                        raise ValueError("sem WhatsApp conectado")
                    motor.responder_manual(wa, tel, motor.texto_feriado(self.app.cfg, de, para, d["NOME"]), log,
                                           imagem=fotos.fotos_para("aviso_feriado"))
                    ok += 1
                except Exception as e:  # noqa: BLE001
                    falhou.append(d)
                    log(f"⚠ Feriado: não consegui avisar {nome}: {e}")
                    try:
                        self.app.planilha.atualizar(d["_linha"], STATUS="ATENDER",
                                                    OBS=f"Feriado {de}: remarcado para {para}, mas o aviso NÃO foi")
                    except Exception:  # noqa: BLE001
                        pass
                log(f"🎉 Feriado: aviso {i + 1}/{len(avisar)} ({nome})")
                if i < len(avisar) - 1:
                    time.sleep(random.uniform(12, 25))  # um de cada vez, como uma pessoa
            return ok, falhou

        def fim(r):
            ok, falhou = r
            self._depois()
            if mandar:
                messagebox.showinfo("FY Soluções", f"Pronto! Entrevistas de {de} passadas para {para}.\n\n"
                                    f"Avisados: {ok}" + (f"\nNão consegui avisar: {len(falhou)} (ficaram em "
                                                         "'Atender' para você falar com eles)" if falhou else ""))
            else:
                messagebox.showinfo("FY Soluções", f"Pronto! Entrevistas de {de} passadas para {para}.")
        self.app._em_thread(faz, fim)

    # ---------- mandar mensagem ----------
    CONVITE = "Convite de entrevista"
    INFO = "Informações da vaga (3)"

    def _nomes_prontas(self) -> list[str]:
        return [self.CONVITE, self.INFO] + list(self.app.NOMES_RESPOSTAS.values())

    def _um_selecionado(self) -> dict:
        sel = self.tv.selection()
        if len(sel) != 1:
            messagebox.showinfo("FY Soluções", "Selecione UM candidato na tabela.")
            return {}
        return self._por_linha(int(sel[0]))

    def _mostrar_ultima(self):
        sel = self.tv.selection()
        d = self._por_linha(int(sel[0])) if len(sel) == 1 else {}
        ult = d.get("ULTIMA_RESPOSTA", "")
        self.lbl_ultima.config(text=f"Última do candidato: {ult[:90]}" if ult else "")

    def _usar_pronta(self):
        d = self._um_selecionado()
        if not d:
            return
        escolha = self.var_msg.get()
        cand, seg = motor.cfg_do_candidato(self.app.cfg, d)
        try:
            if escolha == self.CONVITE:
                texto = textos.sortear_convite(cand, d["NOME"])
                imgs = motor.imagem_do_convite(self.app.cfg)
                if imgs:  # o convite vai com as mesmas fotos do envio automático
                    self.imagem_msg = imgs
                    self.lbl_img.config(text="🖼 Vai junto: " + ", ".join(os.path.basename(i) for i in imgs)
                                             + "   (clique em 🖼 Imagem... de novo para tirar)")
            elif escolha == self.INFO:
                texto = textos.preencher(textos.vaga_detalhes(), cand, d["NOME"])
            else:
                chave = next(k for k, v in self.app.NOMES_RESPOSTAS.items() if v == escolha)
                texto = textos.preencher(textos.respostas()[chave], seg if chave == "reagendar" else cand, d["NOME"])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("FY Soluções", f"Não consegui montar a mensagem: {e}")
            return
        self.txt_msg.delete("1.0", "end")
        self.txt_msg.insert("1.0", texto)

    def _sugerir_ia(self):
        """Pede ao Gemini uma resposta para a última mensagem do candidato (você confere antes de enviar)."""
        d = self._um_selecionado()
        if not d:
            return
        if not gemini_ia.ativo(self.app.cfg):
            messagebox.showinfo("FY Soluções", "Ligue a IA Gemini e cole a chave em Configurações.")
            return
        ult = d.get("ULTIMA_RESPOSTA", "")
        texto = ult[17:].strip() if len(ult) > 17 and ult[2:3] == "/" else ult.strip()
        if not texto:
            messagebox.showinfo("FY Soluções", "Esse candidato ainda não mandou mensagem.")
            return
        cand, seg = motor.cfg_do_candidato(self.app.cfg, d)
        detalhes = textos.preencher(textos.vaga_detalhes(), cand, d["NOME"])

        def pede():
            return gemini_ia.sugerir(cand, seg, d["NOME"], [{"dir": "in", "texto": texto}], detalhes)

        def mostra(r):
            if not r:
                messagebox.showwarning("FY Soluções", f"A IA não respondeu: {gemini_ia.ultimo_erro() or 'sem resposta'}.")
                return
            self.txt_msg.delete("1.0", "end")
            self.txt_msg.insert("1.0", r["resposta"])
            self.var_msg.set("Escolha...")
        self.app._em_thread(pede, mostra)

    def _escolher_imagem(self):
        if self.imagem_msg:  # segundo clique: tira a imagem
            self.imagem_msg = ""
            self.lbl_img.config(text="")
            return
        arq = filedialog.askopenfilename(title="Imagem para mandar",
                                         filetypes=[("Imagens", "*.jpg *.jpeg *.png *.webp"), ("Todos", "*.*")])
        if not arq:
            return
        if os.path.getsize(arq) > 15 * 1024 * 1024:
            messagebox.showwarning("FY Soluções", "Imagem grande demais (máximo 15 MB).")
            return
        self.imagem_msg = arq
        self.lbl_img.config(text=f"🖼 Vai junto: {os.path.basename(arq)}   (clique em 🖼 Imagem... de novo para tirar)")

    def _enviar_msg(self):
        d = self._um_selecionado()
        if not d:
            return
        texto = self.txt_msg.get("1.0", "end").strip()
        imagem = self.imagem_msg
        if not texto and not imagem:
            messagebox.showinfo("FY Soluções", "Escolha uma mensagem pronta, escreva a mensagem ou escolha uma imagem.")
            return
        tel = telefone.normalizar(d["TELEFONE"], self.app.cfg["ddd_padrao"])
        if not tel:
            messagebox.showwarning("FY Soluções", "Telefone inválido.")
            return
        ap = motor.memoria_atual().get(tel).get("aparelho") or d.get("APARELHO", "")
        wa = self.app._wa_do_item({"aparelho": ap})
        if not wa:
            return
        nome = d["NOME"] or telefone.bonito(tel)
        if not messagebox.askyesno("FY Soluções", f"Enviar para {nome} pelo {wa.nome}?\n\n{texto[:400]}"
                                   + (f"\n\n🖼 + {len(imagem) if isinstance(imagem, list) else 1} imagem(ns)"
                                      if imagem else "")):
            return
        convite = self.var_msg.get() == self.CONVITE
        if convite:
            outra = motor.outra_linha_com_convite(self.app.planilha, self.app.cfg, d)
            st = (d.get("STATUS") or "").upper()
            if outra or st not in ("", "NOVO", "ERRO"):
                onde = (f"na linha {outra['_linha']} ({NOMES_STATUS.get(outra['STATUS'].upper(), outra['STATUS'])})"
                        if outra else f"nesta linha ({NOMES_STATUS.get(st, st)})")
                if not messagebox.askyesno("FY Soluções", f"⚠ Número repetido: {nome} já recebeu convite {onde}.\n\n"
                                                          "Mandar o convite DE NOVO mesmo assim?"):
                    return

        def faz():
            motor.responder_manual(wa, tel, texto, self.app.log, imagem=imagem)
            if convite and d.get("STATUS", "").upper() in ("", "NOVO", "ERRO"):
                self.app.planilha.atualizar(d["_linha"], STATUS="ENVIADO", ENVIADO_EM=pl.agora(), APARELHO=wa.nome,
                                            DATA_ENTREVISTA=d.get("DATA_ENTREVISTA") or self.app.cfg.get("data", ""),
                                            OBS="Convite mandado por você (aba Controle)")

        def fim(_):
            self.txt_msg.delete("1.0", "end")
            self.var_msg.set("Escolha...")
            self.imagem_msg = ""
            self.lbl_img.config(text="")
            self.carregar()
        self.app._em_thread(faz, fim)

    # ---------- dados ----------
    def carregar(self):
        def busca():
            return self.app.planilha.linhas(forcar=True)

        def mostra(linhas):
            self.linhas = linhas
            datas = sorted({d["DATA_ENTREVISTA"] for d in linhas if d["DATA_ENTREVISTA"]},
                           key=lambda x: (x[6:10], x[3:5], x[0:2]))
            self.cb_data.configure(values=["Todas"] + datas)
            self._mostrar()
        self.app._em_thread(busca, mostra)

    def _filtradas(self) -> list[dict]:
        st = self.var_status.get()
        data = self.var_data.get()
        busca = self.var_busca.get().strip().lower()
        dig = "".join(c for c in busca if c.isdigit())
        saida = []
        for d in self.linhas:
            s = d["STATUS"].upper()
            if st == "Na fila (ainda não enviado)" and s not in ("", "NOVO"):
                continue
            if st not in ("Todos", "Na fila (ainda não enviado)") and s != st:
                continue
            if data != "Todas" and d["DATA_ENTREVISTA"] != data:
                continue
            if busca:
                alvo = " ".join(str(v) for k, v in d.items() if k != "_linha").lower()
                if busca not in alvo and not (len(dig) >= 4 and dig in "".join(c for c in d["TELEFONE"] if c.isdigit())):
                    continue
            saida.append(d)
        col, rev = self._ordem
        if col == "veio":
            saida.sort(key=self._veio, reverse=rev)
        elif col:
            chave = {"nome": "NOME", "tel": "TELEFONE", "status": "STATUS", "enviado": "ENVIADO_EM",
                     "entrevista": "DATA_ENTREVISTA", "aparelho": "APARELHO", "ultima": "ULTIMA_RESPOSTA", "obs": "OBS"}[col]
            if chave in ("ENVIADO_EM", "DATA_ENTREVISTA", "ULTIMA_RESPOSTA"):
                saida.sort(key=lambda d: (d[chave][6:10], d[chave][3:5], d[chave][0:2], d[chave][10:]), reverse=rev)
            else:
                saida.sort(key=lambda d: d[chave].lower(), reverse=rev)
        return saida

    def _mostrar(self):
        try:
            self.tv.delete(*self.tv.get_children())
        except tk.TclError:
            return
        for d in self._filtradas():
            s = d["STATUS"].upper()
            self.tv.insert("", "end", iid=str(d["_linha"]), tags=(s,), values=(
                d["NOME"], telefone.bonito(d["TELEFONE"]), NOMES_STATUS.get(s, s), d["ENVIADO_EM"],
                d["DATA_ENTREVISTA"], self._veio(d), d["APARELHO"], d["ULTIMA_RESPOSTA"], d["OBS"]))
        # presenças confirmadas por data de entrevista (as próximas primeiro)
        hoje = time.strftime("%Y%m%d")
        conf = {}
        for d in self.linhas:
            if d["STATUS"].upper() == "CONFIRMADO" and d["DATA_ENTREVISTA"]:
                conf[d["DATA_ENTREVISTA"]] = conf.get(d["DATA_ENTREVISTA"], 0) + 1
        futuras = sorted((k for k in conf if (k[6:10] + k[3:5] + k[0:2]) >= hoje),
                         key=lambda x: (x[6:10], x[3:5], x[0:2]))
        if futuras:
            self.lbl_presencas.config(text="✅ Presenças confirmadas: " + "   ·   ".join(
                f"{k}: {conf[k]}" for k in futuras[:4]) + f"      (mostrando {len(self.tv.get_children())} linhas)")
        else:
            self.lbl_presencas.config(text=f"Nenhuma presença confirmada para as próximas entrevistas."
                                           f"      (mostrando {len(self.tv.get_children())} linhas)")

    def _ordenar(self, col):
        atual, rev = self._ordem
        self._ordem = (col, not rev if atual == col else False)
        self._mostrar()

    def _sel(self) -> list[int]:
        linhas = [int(i) for i in self.tv.selection()]
        if not linhas:
            messagebox.showinfo("FY Soluções", "Selecione uma ou mais linhas na tabela.")
        return linhas

    def _por_linha(self, ln) -> dict:
        return next((d for d in self.linhas if d["_linha"] == ln), {})

    # ---------- ações ----------
    def _aplicar(self, d: dict, status: str, data: str = "", nome: str | None = None, obs: str | None = None):
        """Grava o novo status na planilha e avisa o bot (memória) para não responder quem você assumiu."""
        campos = {"STATUS": status}
        if status in ("ENVIADO", "CONFIRMADO", "REAGENDAR", "ATENDIDO") and not d.get("ENVIADO_EM"):
            campos["ENVIADO_EM"] = pl.agora()
        if data:
            campos["DATA_ENTREVISTA"] = data
        if nome is not None:
            campos["NOME"] = nome
        if obs is not None:
            campos["OBS"] = obs
        self.app.planilha.atualizar(d["_linha"], **campos)
        tel = telefone.normalizar(d["TELEFONE"], self.app.cfg["ddd_padrao"])
        if tel and status in SILENCIAR:
            motor.memoria_atual().gravar(tel, responder_em=0, msg_estado="manual",
                                         msg_obs=f"Você marcou {NOMES_STATUS.get(status, status)}")

    def _marcar(self, status):
        linhas = self._sel()
        if not linhas:
            return
        regs = [self._por_linha(ln) for ln in linhas]
        if status == "" and not messagebox.askyesno(
                "FY Soluções", f"Voltar {len(regs)} número(s) para a fila? Eles vão receber o convite DE NOVO."):
            return

        def faz():
            for d in regs:
                if d:
                    self._aplicar(d, status, obs="" if status == "" else None)
            self.app.log(f"✍ Controle: {len(regs)} número(s) marcado(s) como "
                         f"{NOMES_STATUS.get(status, status) or 'na fila'}")
        self.app._em_thread(faz, lambda _: self._depois())

    def _tel(self, d: dict) -> str:
        return telefone.normalizar(d.get("TELEFONE", ""), self.app.cfg["ddd_padrao"])

    def _veio(self, d: dict) -> str:
        return {"VEIO": "🙋 veio", "FALTOU": "🚫 faltou"}.get(self.app.presencas.valor(self._tel(d)), "")

    def _presenca(self, valor: str):
        """Veio/Faltou na entrevista (também aparece e pode ser marcado no dashboard do RH)."""
        linhas = self._sel()
        if not linhas:
            return
        n = sum(self.app.presencas.marcar(self._tel(self._por_linha(ln)), valor) for ln in linhas)
        self.app.log(f"✍ Controle: {n} pessoa(s) marcada(s) como "
                     f"{ {'VEIO': 'veio', 'FALTOU': 'faltou'}.get(valor, 'presença desmarcada') }")
        if getattr(self.app, "nuvem", None) is not None:
            self.app.nuvem.agora_ja()
        self._mostrar()

    def _depois(self):
        self.carregar()
        try:
            self.app._carregar_atender()
            self.app._atualizar_resumo_uma_vez()
        except Exception:  # noqa: BLE001
            pass

    def _editar(self):
        linhas = self._sel()
        if not linhas:
            return
        d = self._por_linha(linhas[0])
        if not d:
            return
        jan = tk.Toplevel(self.app)
        jan.title("Editar candidato")
        jan.transient(self.app)
        jan.grab_set()
        fr = ttk.Frame(jan, padding=14)
        fr.pack(fill="both", expand=True)
        ttk.Label(fr, text=telefone.bonito(d["TELEFONE"]), font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        v_nome = tk.StringVar(value=d["NOME"])
        v_st = tk.StringVar(value=d["STATUS"].upper() or "NOVO")
        v_data = tk.StringVar(value=d["DATA_ENTREVISTA"])
        v_obs = tk.StringVar(value=d["OBS"])
        for i, (rot, w) in enumerate((
                ("Nome", ttk.Entry(fr, textvariable=v_nome, width=36)),
                ("Situação", ttk.Combobox(fr, textvariable=v_st, values=STATUS_EDITAVEIS, state="readonly", width=34)),
                ("Entrevista (dd/mm/aaaa)", ttk.Entry(fr, textvariable=v_data, width=36)),
                ("Obs", ttk.Entry(fr, textvariable=v_obs, width=36))), start=1):
            ttk.Label(fr, text=rot).grid(row=i, column=0, sticky="w", pady=3)
            w.grid(row=i, column=1, sticky="we", pady=3)
        ttk.Label(fr, text=f"Convite em: {d['ENVIADO_EM'] or '-'}   ·   Aparelho: {d['APARELHO'] or '-'}\n"
                           f"Última mensagem: {d['ULTIMA_RESPOSTA'] or '-'}", style="Cinza.TLabel",
                  wraplength=380).grid(row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))

        def salvar():
            data = v_data.get().strip()
            if data and not entrevista.ler_data(data):
                messagebox.showerror("FY Soluções", "Data inválida. Use dd/mm/aaaa (ex.: 03/12/2026).", parent=jan)
                return
            st = v_st.get().strip().upper()
            st = "" if st == "NOVO" else st
            jan.destroy()
            self.app._em_thread(lambda: self._aplicar(d, st, data=data, nome=v_nome.get().strip(),
                                                      obs=v_obs.get().strip()), lambda _: self._depois())
        bb = ttk.Frame(fr)
        bb.grid(row=6, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(bb, text="Cancelar", style="Claro.TButton", command=jan.destroy).pack(side="right")
        ttk.Button(bb, text="💾 Salvar", command=salvar).pack(side="right", padx=6)

    def _lancar(self):
        bruto = self.txt_nums.get("1.0", "end")
        tels = []
        for t in telefone.achar_telefones(bruto) or [p for p in bruto.replace(",", "\n").split() if p.strip()]:
            n = telefone.normalizar(t, self.app.cfg["ddd_padrao"])
            if n and n not in tels:
                tels.append(n)
        if not tels:
            messagebox.showinfo("FY Soluções", "Cole pelo menos um número de celular.")
            return
        status = self.var_lanc_status.get()
        data = self.var_lanc_data.get().strip()
        if data and not entrevista.ler_data(data):
            messagebox.showerror("FY Soluções", "Data da entrevista inválida. Use dd/mm/aaaa.")
            return
        if not messagebox.askyesno("FY Soluções", f"Marcar {len(tels)} número(s) como "
                                                  f"{NOMES_STATUS.get(status, status)}"
                                                  + (f" (entrevista {data})" if data else "") + "?"):
            return

        def faz():
            planilha = self.app.planilha
            novos = planilha.adicionar([{"telefone": t, "origem": "Lançado à mão"} for t in tels])[0]
            por_tel = {telefone.normalizar(d["TELEFONE"], self.app.cfg["ddd_padrao"]): d
                       for d in planilha.linhas(forcar=True)}
            feitos = 0
            for t in tels:
                d = por_tel.get(t)
                if d:
                    self._aplicar(d, status, data=data, obs="Lançado à mão")
                    feitos += 1
            self.app.log(f"✍ Controle: {feitos} número(s) lançado(s) à mão como {NOMES_STATUS.get(status, status)}"
                         + (f" ({novos} novo(s) na planilha)" if novos else ""))
            return feitos

        def fim(_):
            self.txt_nums.delete("1.0", "end")
            self._depois()
        self.app._em_thread(faz, fim)

    def _exportar(self):
        linhas = self._filtradas()
        if not linhas:
            messagebox.showinfo("FY Soluções", "Nada para exportar com esse filtro.")
            return
        nome = "presencas" if self.var_status.get() == "CONFIRMADO" else "candidatos"
        arq = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                           initialfile=f"{nome}_{time.strftime('%Y-%m-%d')}.xlsx")
        if not arq:
            return
        try:
            from openpyxl import Workbook
            wb = Workbook()
            ws = wb.active
            ws.append(["Nome", "Telefone", "Situação", "Convite em", "Entrevista", "Aparelho", "Última mensagem", "Obs"])
            for d in linhas:
                s = d["STATUS"].upper()
                ws.append([d["NOME"], telefone.bonito(d["TELEFONE"]), NOMES_STATUS.get(s, s), d["ENVIADO_EM"],
                           d["DATA_ENTREVISTA"], d["APARELHO"], d["ULTIMA_RESPOSTA"], d["OBS"]])
            wb.save(arq)
            messagebox.showinfo("FY Soluções", f"{len(linhas)} linha(s) exportada(s) para:\n{arq}")
        except OSError as e:
            messagebox.showerror("FY Soluções", f"Não consegui salvar: {e}")

