"""FY Entrevista — convites de entrevista pelo WhatsApp + atendimento automático (sem IA).

Abas:
    Candidatos     colar/abrir candidatos do InfoJobs e Indeed e mandar para a planilha (Excel local)
    Envio          conectar o WhatsApp e enviar os convites para quem ainda não recebeu
    Atendimento    bot que responde os candidatos + lista de quem precisa de uma pessoa
    Configurações  data/hora/endereço da entrevista, planilha, limites
"""
import os
import queue
import re
from collections import deque
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import config
import entrevista
import fotos
import gemini_ia
import importar
import motor
import piloto
import sistema
import sync_nuvem
import planilha as pl
import tema
import velocidade
import telefone
import textos
from aba_controle import AbaControle
from aba_relatorio import AbaRelatorio
import aba_relatorio
import painel_web
from painel_log import PainelLog
from whatsapp_web import ErroWhatsApp, WhatsApp

LARANJA = tema.LARANJA


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("FY Soluções — Convites de entrevista")
        larg, alt = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1300, larg - 40)}x{min(880, alt - 80)}+10+10")
        if larg < 1400 or alt < 900:
            try:
                self.state("zoomed")  # tela pequena: abre maximizado para caber tudo
            except tk.TclError:
                pass
        self.minsize(900, 620)
        tema.aplicar(self)
        self.resumo = tema.cabecalho(self)
        self.cfg = config.carregar()
        try:
            fotos.migrar_imagem_convite(self.cfg)  # imagem única das versões antigas -> galeria de Fotos
        except Exception:  # noqa: BLE001
            pass
        entrevista.atualizar_cfg(self.cfg)  # já abre com a próxima terça/quinta
        textos.convites()  # cria a pasta textos/ na primeira vez
        self.fila_log: queue.Queue[str] = queue.Queue()
        threading.Thread(target=sistema.apagar_prints_antigos, daemon=True).start()  # prints das versões antigas
        self.aparelhos: dict[str, WhatsApp] = {
            a["nome"]: WhatsApp(a["nome"], log=self.log) for a in self.cfg.get("aparelhos", [])
        }
        self.planilha = pl.Planilha(self.cfg)
        self.envio: motor.Envio | None = None
        self.atend: motor.Atendimento | None = None
        self.previa: list[dict] = []
        self.envio_parado_a_mao = False   # você clicou em Parar: o piloto não recomeça sozinho
        self.piloto: piloto.Piloto | None = None
        self.bandeja = None
        self._saindo = False
        self.log_recente: deque[str] = deque(maxlen=150)  # para o site de acompanhamento
        self.site: painel_web.SitePainel | None = None
        self._cache_site: dict = {"t": 0.0, "dados": None}
        self.presencas = sync_nuvem.Presencas()   # Veio/Faltou (aba Controle e dashboard do RH)
        self.nuvem: sync_nuvem.Sincronizador | None = None
        if not self.cfg.get("nuvem_segredo"):  # segredo do id dos candidatos: criado uma vez, nunca muda
            self.cfg["nuvem_segredo"] = sync_nuvem.nova_senha()
            config.salvar(self.cfg)

        # faixa de avisos (fila vazia, aparelho caiu...): aparece embaixo do cabeçalho
        self.faixa = tk.Frame(self, bg=tema.LARANJA_CLARO)
        self.lbl_faixa = tk.Label(self.faixa, text="", bg=tema.LARANJA_CLARO, fg=tema.PRETO,
                                  font=(tema.FONTE, 10, "bold"), anchor="w", justify="left", wraplength=1000)
        self.lbl_faixa.pack(side="left", fill="x", expand=True, padx=12, pady=6)
        tk.Button(self.faixa, text="✕", bg=tema.LARANJA_CLARO, relief="flat", bd=0,
                  command=self.faixa.pack_forget).pack(side="right", padx=8)

        # ✋ MODO MANUAL: bot/envio/piloto param de mexer no WhatsApp enquanto você escreve
        self.barra_manual = tk.Frame(self, bg=tema.CINZA_CLARO)
        self.barra_manual.pack(fill="x")
        self.lbl_manual = tk.Label(self.barra_manual, text="", bg=tema.CINZA_CLARO, fg=tema.PRETO,
                                   font=(tema.FONTE, 10, "bold"), anchor="w")
        self.lbl_manual.pack(side="left", fill="x", expand=True, padx=12, pady=4)
        self.btn_manual = tk.Button(self.barra_manual, text="✋ Modo manual (vou usar o WhatsApp)",
                                    bg=tema.PRETO, fg=tema.BRANCO, relief="flat", padx=12, pady=4,
                                    font=(tema.FONTE, 10, "bold"), cursor="hand2", command=self._alternar_manual)
        self.btn_manual.pack(side="right", padx=10, pady=4)
        self._manual_desde = 0.0

        abas = ttk.Notebook(self)
        abas.pack(fill="both", expand=True, padx=10, pady=10)
        self.abas = abas
        self._aba_envio(abas)
        self._aba_candidatos(abas)
        self._aba_atendimento(abas)
        self.controle = AbaControle(self, abas)
        self.relatorio = AbaRelatorio(self, abas)
        self._aba_mensagens(abas)
        self._aba_config(abas)
        abas.bind("<<NotebookTabChanged>>", lambda e: self._ao_trocar_aba())
        self.protocol("WM_DELETE_WINDOW", self._fechar_janela)
        self.after(200, self._bombear_log)
        self.after(500, self._atualizar_resumo)
        self.after(800, self._criar_bandeja)
        self.after(1500, self._ligar_site)
        self.after(3000, self._ligar_nuvem)
        self.after(4000, lambda: self._mostrar_nuvem(True))
        if self.cfg.get("piloto_ativo", False):
            self.after(2500, self._ligar_piloto)

    # ================= piloto automático =================
    def _ligar_piloto(self):
        if self.piloto and self.piloto.is_alive():
            return
        self.piloto = piloto.Piloto(self)
        self.piloto.start()

    def _desligar_piloto(self):
        if self.piloto:
            self.piloto.desligar()
            self.piloto = None

    def _alternar_piloto(self):
        ligado = bool(self.var_piloto.get())
        self.cfg["piloto_ativo"] = ligado
        config.salvar(self.cfg)
        if ligado:
            self.envio_parado_a_mao = False
            self._ligar_piloto()
        else:
            self._desligar_piloto()
            self.log("🤖 Piloto automático desligado. Envio e bot só quando você mandar.")

    # chamados pelo piloto (de outra thread): sempre passam pelo after() do Tk
    def iniciar_bot(self):
        self.after(0, self._iniciar_bot_silencioso)

    def iniciar_envio_auto(self):
        self.after(0, self._iniciar_envio_silencioso)

    def mostrar_aviso(self, texto):
        def mostra():
            self.lbl_faixa.config(text="🔔 " + texto)
            if not self.faixa.winfo_ismapped():
                self.faixa.pack(fill="x", before=self.abas)
        self.after(0, mostra)

    def _iniciar_bot_silencioso(self):
        if self.atend and self.atend.is_alive():
            return
        self.atend = motor.Atendimento(self.cfg, self.planilha, list(self.aparelhos.values()), self.log,
                                       ao_mudar=lambda: self.after(0, self._carregar_atender))
        self.atend.start()
        self.lbl_bot.config(text="Bot: ligado", foreground="#1B7F3B")

    def _iniciar_envio_silencioso(self):
        if self.envio and self.envio.is_alive():
            return
        self._atualizar_quadro()
        self.envio = motor.Envio(self.cfg, self.planilha, list(self.aparelhos.values()), self.log,
                                 ao_terminar=lambda: self.after(0, self._depois_do_envio))
        self.envio.start()

    def _ver_quedas(self):
        if not self.piloto:
            p = piloto.Piloto(self)  # só para ler o histórico
        else:
            p = self.piloto
        linhas = []
        for nome in self.aparelhos:
            for q in p.quedas(nome)[-10:]:
                fim = q.get("fim") or "ainda desconectado"
                env = q.get("enviados_no_dia")
                linhas.append(f"{nome}: caiu {q['inicio']} → voltou {fim}  ·  {q['motivo']}"
                              + (f"  ·  tinha enviado {env} no dia" if env is not None else ""))
        messagebox.showinfo("Quedas dos aparelhos", "\n".join(linhas) if linhas else "Nenhuma queda registrada.")

    # ================= bandeja (ícone perto do relógio) =================
    def _criar_bandeja(self):
        try:
            import pystray
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            return
        img = Image.new("RGBA", (64, 64), tema.LARANJA)
        d = ImageDraw.Draw(img)
        try:
            fonte = ImageFont.truetype("arialbd.ttf", 30)
        except OSError:
            fonte = ImageFont.load_default()
        d.text((32, 33), "FY", fill="white", font=fonte, anchor="mm")
        menu = pystray.Menu(
            pystray.MenuItem("Abrir FY Entrevista", lambda: self.after(0, self._mostrar_janela), default=True),
            pystray.MenuItem("Sair de vez (para envio e bot)", lambda: self.after(0, self._sair)),
        )
        self.bandeja = pystray.Icon("FY Entrevista", img, "FY Entrevista — rodando", menu)
        threading.Thread(target=self.bandeja.run, daemon=True).start()

    def _mostrar_janela(self):
        self.deiconify()
        if self.state() == "iconic":
            self.state("normal")
        self.lift()
        self.attributes("-topmost", True)  # o Windows não deixa roubar o foco: fica na frente por um instante
        self.after(400, lambda: self.attributes("-topmost", False))
        self.focus_force()

    def _fechar_janela(self):
        """O X da janela: se 'continuar rodando perto do relógio' estiver ligado, só esconde."""
        if self.cfg.get("bandeja", False) and self.bandeja is not None:
            self.withdraw()
            if not getattr(self, "_avisou_bandeja", False):
                self._avisou_bandeja = True
                sistema.notificar("FY Entrevista continua rodando",
                                  "Ele está perto do relógio. Para sair de vez: clique com o botão direito no ícone FY.")
            return
        self._sair()

    def _ao_trocar_aba(self):
        try:
            nome = self.abas.tab(self.abas.select(), "text").strip()
        except tk.TclError:
            return
        if nome == "Controle":
            self.controle.carregar()
        elif nome == "Relatório":
            self.relatorio.carregar()
        elif nome == "Atendimento":
            self._carregar_atender()

    def _atualizar_resumo_uma_vez(self):
        self._atualizar_resumo(agendar=False)

    def _atualizar_resumo(self, agendar=True):
        def busca():
            linhas = self.planilha.linhas(forcar=True)
            st = [d["STATUS"].upper() for d in linhas]
            return {
                "fila": sum(1 for d in linhas if d["TELEFONE"] and d["STATUS"].upper() not in pl.NAO_ENVIAR),
                "hoje": self.planilha.enviados_hoje(),
                "confirmados": st.count("CONFIRMADO"),
                "atender": st.count("ATENDER") + st.count("REAGENDAR"),
            }

        def mostra(r):
            for k, v in r.items():
                self.resumo[k].config(text=str(v))

        def corre():
            try:
                r = busca()
                self.after(0, lambda: mostra(r))
            except Exception:  # noqa: BLE001 - planilha aberta no Excel etc.: tenta de novo depois
                pass
        threading.Thread(target=corre, daemon=True).start()
        if agendar:
            self.after(20000, self._atualizar_resumo)

    # ================= utilidades =================
    def log(self, msg: str):
        linha = f"{time.strftime('%H:%M:%S')} {msg}"
        self.fila_log.put(linha)
        self.log_recente.append(linha)
        try:  # tudo também vai para relatorios/log_AAAA-MM-DD.txt (para descobrir o que houve depois)
            config.PASTA_RELATORIOS.mkdir(exist_ok=True)
            with (config.PASTA_RELATORIOS / f"log_{time.strftime('%Y-%m-%d')}.txt").open("a", encoding="utf-8") as fh:
                fh.write(linha + "\n")
        except OSError:
            pass
        if "→ ATENDER" in msg:
            self.after(0, self._avisar_atender)

    # ================= site de acompanhamento (outro PC da mesma rede) =================
    def _ligar_nuvem(self):
        """Liga/desliga a sincronização com o dashboard do RH conforme Configurações."""
        if self.nuvem is not None:
            self.nuvem.desligar()
            self.nuvem = None
        c = self.cfg
        if c.get("nuvem_ativo") and c.get("nuvem_url") and c.get("nuvem_chave") and c.get("nuvem_senha"):
            self.nuvem = sync_nuvem.Sincronizador(self)
            self.nuvem.start()
        self._mostrar_nuvem()

    def _mostrar_nuvem(self, repetir=False):
        try:
            if self.nuvem is not None:
                txt = self.nuvem.situacao
            elif self.cfg.get("nuvem_ativo"):
                txt = "Preencha endereço, chave e senha e salve."
            else:
                txt = "Desligado."
            self.lbl_nuvem.config(text=txt)
        except (AttributeError, tk.TclError):
            pass
        if repetir and not self._saindo:
            self.after(15000, lambda: self._mostrar_nuvem(True))

    def _ligar_site(self):
        """Liga/desliga o site conforme Configurações. Pode ser chamado de novo depois de salvar."""
        if self.site is not None and (not self.cfg.get("site_ativo") or self.site.porta != int(self.cfg["site_porta"])
                                      or self.site.senha != self.cfg.get("site_senha")):
            self.site.desligar()
            self.site = None
        if not self.cfg.get("site_ativo") or self.site is not None:
            self._mostrar_link_site()
            return
        if not self.cfg.get("site_senha"):
            self.cfg["site_senha"] = painel_web.nova_senha()
            config.salvar(self.cfg)
        try:
            self.site = painel_web.SitePainel(self._estado_site, self.cfg["site_porta"], self.cfg["site_senha"]).ligar()
            self.log(f"🌐 Site de acompanhamento ligado: {self.site.link()} (usuário fy, senha em Configurações)")
        except OSError as e:
            self.site = None
            self.log(f"⚠ Não consegui ligar o site de acompanhamento na porta {self.cfg['site_porta']} ({e}).")
        self._mostrar_link_site()

    def _mostrar_link_site(self):
        lbl = getattr(self, "lbl_site", None)
        if lbl is None:
            return
        if self.site is not None:
            lbl.config(text=f"Abra no outro PC/celular: {self.site.link()}\nUsuário: fy    Senha: {self.cfg['site_senha']}")
        else:
            lbl.config(text="Desligado." if not self.cfg.get("site_ativo") else "Não ligou (veja o log).")

    def _estado_site(self) -> dict:
        """Chamado pelo site (outra thread). Lê a planilha no máximo a cada 10 s."""
        agora = time.time()
        if self._cache_site["dados"] is None or agora - self._cache_site["t"] > 10:
            linhas = self.planilha.linhas(forcar=True)
            hoje = time.strftime("%d/%m/%Y")
            por_origem = aba_relatorio.contar(linhas, "Hoje")
            st = [d["STATUS"].upper() for d in linhas]
            self._cache_site["dados"] = {
                "fila": sum(1 for d in linhas if d["TELEFONE"] and d["STATUS"].upper() not in pl.NAO_ENVIAR),
                "hoje": self.planilha.enviados_hoje(),
                "confirmados": st.count("CONFIRMADO"),
                "confirmados_hoje": sum(1 for d in linhas if d["STATUS"].upper() == "CONFIRMADO"
                                        and d["ULTIMA_RESPOSTA"].startswith(hoje)),
                "atender": st.count("ATENDER"),
                "infojobs_hoje": por_origem["InfoJobs"]["enviados"],
                "indeed_hoje": por_origem["Indeed"]["enviados"],
                "planilha_hoje": por_origem["Planilha"]["enviados"],
                "indicados_hoje": sum(1 for d in linhas if d["ORIGEM"].lower().startswith("indica")
                                      and d["OBS"].startswith("Indicado") and d["STATUS"].upper() in ("", "NOVO")),
                "_por_aparelho": {n: self.planilha.enviados_hoje(n) for n in self.aparelhos},
            }
            self._cache_site["t"] = agora
        dados = dict(self._cache_site["dados"])
        por_ap = dados.pop("_por_aparelho")
        bot_on = bool(self.atend and self.atend.is_alive())
        dados["esperando"] = len(self.atend.esperando()) if bot_on else 0
        partes = []
        if self.envio and self.envio.is_alive():
            partes.append(f"Envio: {self.envio.estado}")
        else:
            partes.append("Envio parado")
        partes.append("Bot ligado" if bot_on else "Bot desligado")
        if bot_on and self.atend.progresso:
            partes.append(self.atend.progresso)
        return {
            "hora": time.strftime("%H:%M:%S"),
            "numeros": dados,
            "estado": painel_web.mascarar("  ·  ".join(partes)),
            "aparelhos": [{"nome": n, "aberto": bool(wa.driver), "hoje": por_ap.get(n, 0)}
                          for n, wa in self.aparelhos.items()],
            "log": [painel_web.mascarar(l) for l in list(self.log_recente)[-120:]],
        }

    def _avisar_atender(self):
        """Alguém precisa de uma pessoa: apita e pisca o título da janela."""
        try:
            self.bell()
            self.title("🔔 Candidato esperando atendimento — FY Soluções")
            self.after(8000, lambda: self.title("FY Soluções — Convites de entrevista"))
        except tk.TclError:
            pass

    def _bombear_log(self):
        while not self.fila_log.empty():
            msg = self.fila_log.get_nowait()
            for painel in (self.log_envio, self.log_atend):
                try:
                    painel.adicionar(msg)
                except tk.TclError:
                    pass
        self.after(300, self._bombear_log)

    def _em_thread(self, func, ao_fim=None):
        def corre():
            try:
                r = func()
                if ao_fim:
                    self.after(0, lambda: ao_fim(r))
            except (pl.ErroPlanilha, ErroWhatsApp, ValueError) as e:
                # o Python apaga "e" ao sair do except: guarda o texto antes
                msg = str(e)
                self._erro_tela(msg)
            except Exception as e:  # noqa: BLE001
                msg = f"Erro inesperado: {e}"
                self.log(f"⚠ {msg}")
                self._erro_tela(msg)
        threading.Thread(target=corre, daemon=True).start()

    def _erro_tela(self, msg):
        try:
            self.after(0, lambda m=msg: messagebox.showerror("FY Soluções", m))
        except (tk.TclError, RuntimeError):
            pass

    # ================= Candidatos (fila de envio) =================
    def _aba_candidatos(self, abas):
        f = tema.aba_rolavel(abas, "  Candidatos  ")

        card = ttk.Frame(f, style="Card.TFrame", padding=12)
        card.pack(fill="x")
        ttk.Label(card, text="COLOQUE OS NÚMEROS NA FILA", style="Sub.TLabel",
                  font=(tema.FONTE, 9, "bold")).pack(anchor="w")
        linha = ttk.Frame(card, style="Card.TFrame")
        linha.pack(fill="x", pady=(6, 4))
        ttk.Button(linha, text="📂  Importar planilha (Excel / CSV)", command=self._abrir_arquivo).pack(side="left")
        ttk.Label(linha, text="   origem:", style="Sub.TLabel").pack(side="left")
        self.origem = tk.StringVar(value="Planilha")
        ttk.Combobox(linha, textvariable=self.origem, values=["Planilha", "InfoJobs", "Indeed", "Indicação", "Outro"], width=10,
                     state="readonly").pack(side="left", padx=4)
        ttk.Label(card, text="Ou cole aqui (Ctrl+V) uma lista de números, colunas do Excel ou a página de candidatos do "
                             "InfoJobs/Indeed — entra direto na fila:", style="Sub.TLabel").pack(anchor="w", pady=(6, 2))
        self.txt_colar = tema.caixa_texto(card, 4)
        self.txt_colar.pack(fill="x")
        self.txt_colar.bind("<<Paste>>", lambda e: self.after(200, self._adicionar_colado))
        self.lbl_import = ttk.Label(card, text="", style="Sub.TLabel", font=(tema.FONTE, 10, "bold"))
        self.lbl_import.pack(anchor="w", pady=(6, 0))

        topo = ttk.Frame(f)
        topo.pack(fill="x", pady=(10, 4))
        self.lbl_fila = ttk.Label(topo, text="Fila de envio", style="Titulo.TLabel")
        self.lbl_fila.pack(side="left")
        ttk.Button(topo, text="Enviar convites agora", command=self._enviar).pack(side="right")
        ttk.Button(topo, text="Limpar fila", style="Preto.TButton", command=self._limpar_fila).pack(side="right", padx=6)
        ttk.Button(topo, text="Remover selecionados", style="Claro.TButton",
                   command=self._remover_selecionados).pack(side="right")
        ttk.Button(topo, text="🧹 Tirar repetidos", style="Claro.TButton",
                   command=self._tirar_repetidos).pack(side="right", padx=6)

        cols = ("telefone", "nome", "origem", "aparelho")
        self.tv_fila = ttk.Treeview(f, columns=cols, show="headings", selectmode="extended")
        for c, t, w in zip(cols, ("Número", "Nome (opcional)", "Origem", "Vai pelo aparelho"), (180, 300, 130, 170)):
            self.tv_fila.heading(c, text=t)
            self.tv_fila.column(c, width=w, anchor="w")
        self.tv_fila.pack(fill="both", expand=True)
        self.tv_fila.bind("<Delete>", lambda e: self._remover_selecionados())
        self._linhas_fila: dict[str, int] = {}
        self.after(800, self._carregar_fila)

    def _carregar_fila(self):
        def mostra(fila):
            self.tv_fila.delete(*self.tv_fila.get_children())
            self._linhas_fila.clear()
            for d in fila:
                iid = self.tv_fila.insert("", "end", values=(telefone.bonito(d["TELEFONE"]), d["NOME"], d["ORIGEM"],
                                                             d["APARELHO"] or "(divide ao enviar)"))
                self._linhas_fila[iid] = d["_linha"]
            self.lbl_fila.config(text=f"Fila de envio: {len(fila)} número(s)")
            self._atualizar_estimativa()
        self._em_thread(self.planilha.fila, mostra)

    def _colocar_na_fila(self, cands):
        ok = [c for c in cands if not c["motivo"]]
        fora = [c for c in cands if c["motivo"]]
        if not ok:
            self.lbl_import.config(text="Nenhum celular encontrado." + (f"  ({len(fora)} ignorados)" if fora else ""))
            return

        def fim(r):
            add, rep = r
            partes = [f"✓ {add} número(s) entraram na fila"]
            if rep:
                partes.append(f"{rep} já estavam na planilha")
            if fora:
                partes.append(f"{len(fora)} ignorados (fora do estado / cancelados)")
            self.lbl_import.config(text="  ·  ".join(partes))
            self._carregar_fila()
            self._atualizar_resumo_uma_vez()
        self._em_thread(lambda: self.planilha.adicionar(ok), fim)

    def _adicionar_colado(self):
        txt = self.txt_colar.get("1.0", "end").strip()
        if not txt:
            return
        origem = self.origem.get() if self.origem.get() != "Planilha" else "Lista"
        cands = importar.de_texto(txt, origem, self.cfg["ddd_padrao"], self.cfg.get("ufs_aceitas"))
        self.txt_colar.delete("1.0", "end")
        self._colocar_na_fila(cands)

    def _abrir_arquivo(self):
        arq = filedialog.askopenfilename(filetypes=[("Planilhas", "*.xlsx *.xlsm *.csv"), ("Todos", "*.*")])
        if not arq:
            return
        try:
            cands = importar.de_arquivo(arq, self.origem.get(), self.cfg["ddd_padrao"], self.cfg.get("ufs_aceitas"))
        except Exception as e:  # noqa: BLE001 - arquivo aberto no Excel, formato estranho...
            messagebox.showerror("FY Soluções", f"Não consegui ler o arquivo.\n{e}")
            return
        self._colocar_na_fila(cands)

    def _remover_selecionados(self):
        linhas = [self._linhas_fila[i] for i in self.tv_fila.selection() if i in self._linhas_fila]
        if not linhas:
            return
        self._em_thread(lambda: self.planilha.remover(linhas), lambda n: self._carregar_fila())

    def _tirar_repetidos(self):
        def tirar():
            rep = self.planilha.repetidos_na_fila()
            return self.planilha.remover([d["_linha"] for d in rep], "REPETIDO", "Número repetido") if rep else 0

        def fim(n):
            self._carregar_fila()
            messagebox.showinfo("FY Soluções", f"{n} número(s) repetido(s) tirado(s) da fila." if n
                                else "Nenhum repetido na fila.")
        self._em_thread(tirar, fim)

    def _limpar_fila(self):
        if not self._linhas_fila:
            return
        if not messagebox.askyesno("FY Soluções", f"Tirar os {len(self._linhas_fila)} números da fila?\n"
                                                  "(quem já recebeu convite não é apagado)"):
            return
        linhas = list(self._linhas_fila.values())
        self._em_thread(lambda: self.planilha.remover(linhas), lambda n: self._carregar_fila())

    # ================= Envio =================
    def _aba_envio(self, abas):
        f = tema.aba_rolavel(abas, "  Envio  ")
        pil = ttk.Frame(f, style="Card.TFrame", padding=(12, 8))
        pil.pack(fill="x", pady=(0, 8))
        self.var_piloto = tk.BooleanVar(value=bool(self.cfg.get("piloto_ativo", False)))
        ttk.Checkbutton(pil, text="🤖 Piloto automático (conecta, envia e responde sozinho)", variable=self.var_piloto,
                        command=self._alternar_piloto).pack(side="left")
        ttk.Button(pil, text="Histórico de quedas", style="Claro.TButton", command=self._ver_quedas).pack(side="right")
        self.lbl_piloto = ttk.Label(f, text="", style="Cinza.TLabel")
        self.lbl_piloto.pack(anchor="w", pady=(0, 6))
        quadro = ttk.Frame(f, style="Card.TFrame", padding=12)
        quadro.pack(fill="x")
        ttk.Label(quadro, text="PRÓXIMA ENTREVISTA  ·  data automática (vai nas mensagens)", style="Sub.TLabel",
                  font=(tema.FONTE, 9, "bold")).pack(anchor="w")
        self.lbl_entrevista = ttk.Label(quadro, style="Destaque.TLabel")
        self.lbl_entrevista.pack(anchor="w", pady=(2, 0))
        self.lbl_local = ttk.Label(quadro, style="Sub.TLabel")
        self.lbl_local.pack(anchor="w")
        self.lbl_protecao = ttk.Label(quadro, style="Sub.TLabel", font=(tema.FONTE, 9))
        self.lbl_protecao.pack(anchor="w", pady=(4, 0))
        self._atualizar_quadro()

        ap = ttk.LabelFrame(f, text="APARELHOS (cada um é um número de WhatsApp)", padding=8)
        ap.pack(fill="x", pady=8)
        cols = ("nome", "situacao", "hoje", "limite")
        self.tv_ap = ttk.Treeview(ap, columns=cols, show="headings", height=4, selectmode="browse")
        for c, t, w in zip(cols, ("Aparelho", "Situação", "Enviados hoje", "Limite/dia"), (200, 160, 110, 90)):
            self.tv_ap.heading(c, text=t)
            self.tv_ap.column(c, width=w, anchor="w")
        self.tv_ap.pack(side="left", fill="x", expand=True)
        bts = ttk.Frame(ap)
        bts.pack(side="left", padx=8)
        ttk.Button(bts, text="Conectar todos", command=self._conectar_todos).pack(fill="x")
        ttk.Button(bts, text="Conectar selecionado", command=self._conectar_sel).pack(fill="x", pady=2)
        ttk.Button(bts, text="+ Novo aparelho", command=self._novo_aparelho).pack(fill="x")
        ttk.Button(bts, text="Mudar limite", command=self._mudar_limite).pack(fill="x", pady=2)
        ttk.Button(bts, text="Remover", command=self._remover_aparelho).pack(fill="x")

        bt = ttk.Frame(f)
        bt.pack(fill="x", pady=(0, 8))
        self.bt_enviar = ttk.Button(bt, text="▶ Enviar convites", command=self._enviar)
        self.bt_enviar.pack(side="left")
        self.bt_pausar = ttk.Button(bt, text="⏸ Pausar", style="Claro.TButton", command=self._pausar_continuar)
        self.bt_pausar.pack(side="left", padx=(6, 0))
        ttk.Button(bt, text="⏭ Pular espera", style="Claro.TButton", command=self._pular_espera).pack(side="left", padx=6)
        ttk.Button(bt, text="⏹ Parar envio", style="Preto.TButton", command=self._parar_envio).pack(side="left")
        ttk.Button(bt, text="Ver exemplo do convite", style="Claro.TButton", command=self._exemplo).pack(side="right")
        ttk.Button(bt, text="🔎 Verificar envios anteriores", style="Claro.TButton",
                   command=self._verificar_anteriores).pack(side="right", padx=6)
        self.lbl_status_envio = ttk.Label(f, text="Envio parado.", style="Titulo.TLabel")
        self.lbl_status_envio.pack(anchor="w", pady=(0, 6))
        self.after(1000, self._tique_envio)
        self.log_envio = PainelLog(f, "Tudo")
        self.log_envio.pack(fill="both", expand=True)
        self._atualizar_aparelhos()

    def _atualizar_quadro(self):
        c = self.cfg
        entrevista.atualizar_cfg(c)
        auto = "" if c.get("data_automatica", True) else "  (data fixa)"
        self.lbl_entrevista.config(
            text=f"{c['dia_semana'].capitalize()}, {c['data']} às {textos.hora_bonita(c['hora'])}{auto}  —  {c['vaga']}")
        self.lbl_local.config(text=f"📍 {c['endereco']}   ·   falar com o recrutador {c['recrutador']}")
        self.lbl_protecao.config(
            text=f"Proteções: envia das {c['horario_envio']} · {c['intervalo_min']}–{c['intervalo_max']} s entre mensagens · "
                 f"pausa de {int(c['pausa_min']) // 60}–{int(c['pausa_max']) // 60} min a cada {c['pausa_a_cada']} envios")

    ROTULO_ESTADO = {
        "conectado": "🟢 conectado", "ocupado": "📤 conectado (enviando/respondendo)",
        "qr": "🟠 precisa ler o QR Code", "banido": "🔴 aviso de banimento", "carregando": "⏳ carregando...",
        "fechado": "⚪ desconectado (Chrome fechado)",
    }

    def _atualizar_aparelhos(self):
        """Atualiza a lista de aparelhos. Tudo que pode demorar roda fora da tela (não trava)."""
        if getattr(self, "_atualizando_ap", False):
            return
        self._atualizando_ap = True

        def busca():
            estados = {}
            for n, wa in list(self.aparelhos.items()):
                try:
                    estados[n] = wa.estado()
                except Exception:  # noqa: BLE001
                    estados[n] = "carregando"
            try:
                hoje = {n: self.planilha.enviados_hoje(n) for n in self.aparelhos}
            except Exception:  # noqa: BLE001 - Excel aberto: mostra '-'
                hoje = {}
            return estados, hoje

        def mostra(r):
            estados, hoje = r
            sel = self.tv_ap.selection()
            self.tv_ap.delete(*self.tv_ap.get_children())
            for nome in self.aparelhos:
                self.tv_ap.insert("", "end", iid=nome, values=(
                    nome, self.ROTULO_ESTADO.get(estados.get(nome, ""), "⏳ carregando..."),
                    hoje.get(nome, "-"), motor.limite_do_aparelho(self.cfg, nome)))
            for s in sel:
                if self.tv_ap.exists(s):
                    self.tv_ap.selection_add(s)

        def corre():
            try:
                r = busca()
                self.after(0, lambda: mostra(r))
            except Exception:  # noqa: BLE001 - nunca mostra erro por causa da atualização automática
                pass
            finally:
                self._atualizando_ap = False
        threading.Thread(target=corre, daemon=True).start()

    def _conectar(self, nomes):
        for nome in nomes:
            wa = self.aparelhos[nome]
            if wa.conectado(esperar=0):
                continue
            self.log(f"[{nome}] Abrindo o Chrome deste aparelho... (QR Code só na primeira vez)")
            self._em_thread(wa.abrir, lambda _: self._atualizar_aparelhos())

    def _conectar_todos(self):
        self._conectar(list(self.aparelhos))

    def _conectar_sel(self):
        sel = self.tv_ap.selection()
        if sel:
            self._conectar(list(sel))

    def _salvar_aparelhos(self):
        config.salvar(self.cfg)
        self._atualizar_aparelhos()

    def _novo_aparelho(self):
        from tkinter import simpledialog
        nome = simpledialog.askstring("Novo aparelho", "Nome do aparelho (ex.: Celular RH 2):", parent=self)
        if not nome or not nome.strip():
            return
        nome = nome.strip()
        if nome in self.aparelhos:
            messagebox.showerror("FY Soluções", "Já existe um aparelho com esse nome.")
            return
        lim = simpledialog.askinteger(
            "Limite por dia", "Quantos convites por dia neste número?\n(número novo: comece com 10 a 15 e aumente aos poucos)",
            parent=self, initialvalue=15, minvalue=1, maxvalue=200)
        if not lim:
            return
        self.cfg.setdefault("aparelhos", []).append({"nome": nome, "limite_dia": lim})
        self.aparelhos[nome] = WhatsApp(nome, log=self.log)
        self._salvar_aparelhos()
        self._conectar([nome])

    def _mudar_limite(self):
        from tkinter import simpledialog
        sel = self.tv_ap.selection()
        if not sel:
            return
        nome = sel[0]
        lim = simpledialog.askinteger("Limite por dia", f"Novo limite diário para {nome}:", parent=self,
                                      initialvalue=motor.limite_do_aparelho(self.cfg, nome), minvalue=1, maxvalue=200)
        if lim:
            for a in self.cfg["aparelhos"]:
                if a["nome"] == nome:
                    a["limite_dia"] = lim
            self._salvar_aparelhos()

    def _remover_aparelho(self):
        sel = self.tv_ap.selection()
        if not sel:
            return
        nome = sel[0]
        if not messagebox.askyesno("FY Soluções", f"Remover {nome} da lista? (o login salvo continua na pasta perfil_whatsapp)"):
            return
        threading.Thread(target=self.aparelhos.pop(nome).fechar, daemon=True).start()
        self.cfg["aparelhos"] = [a for a in self.cfg["aparelhos"] if a["nome"] != nome]
        self._salvar_aparelhos()

    def _conectados(self):
        return [wa for wa in self.aparelhos.values() if wa.conectado(esperar=0)]

    def _exemplo(self):
        self._atualizar_quadro()
        messagebox.showinfo("Exemplo do convite", textos.sortear_convite(self.cfg, "Maria Silva"))

    def _enviar(self):
        self.envio_parado_a_mao = False
        if self.envio and self.envio.is_alive():
            messagebox.showinfo("FY Soluções", "O envio já está rodando.")
            return
        conectados = self._conectados()
        if not conectados:
            messagebox.showwarning("FY Soluções", "Conecte pelo menos um aparelho primeiro.")
            return
        self._atualizar_quadro()
        if not motor.dentro_do_horario(self.cfg):
            messagebox.showwarning("FY Soluções", f"Fora do horário de envio ({self.cfg['horario_envio']}).")
            return
        total = sum(motor.limite_do_aparelho(self.cfg, wa.nome) for wa in conectados)
        if not messagebox.askyesno(
                "FY Entrevista",
                f"Enviar convites para {self.cfg['dia_semana']}, {self.cfg['data']} às {self.cfg['hora']}?\n"
                f"{len(conectados)} aparelho(s) conectado(s), até {total} convites hoje."):
            return

        def inicia(_):
            self.envio = motor.Envio(self.cfg, self.planilha, list(self.aparelhos.values()), self.log,
                                     ao_terminar=lambda: self.after(0, self._depois_do_envio))
            self.envio.start()
        self._em_thread(self.planilha.conectar, inicia)

    def _depois_do_envio(self):
        self._atualizar_aparelhos()
        self._carregar_fila()
        self._atualizar_resumo_uma_vez()

    def _parar_envio(self):
        self.envio_parado_a_mao = True  # o piloto não recomeça sozinho até você clicar em Enviar de novo
        if self.envio and self.envio.is_alive():
            self.envio.continuar()
            self.envio.parar.set()
            self.log("Parando o envio depois da mensagem atual... (o piloto automático não recomeça sozinho "
                     "até você clicar em ▶ Enviar convites)")

    def _verificar_anteriores(self):
        if self.envio and self.envio.is_alive():
            messagebox.showinfo("FY Soluções", "O envio já confere sozinho quando começa. Espere ele terminar.")
            return
        conectados = self._conectados()
        if not conectados:
            messagebox.showwarning("FY Soluções", "Conecte o aparelho que enviou os convites primeiro.")
            return
        self.log("🔎 Conferindo se os convites das últimas 48 h foram mesmo enviados...")

        def faz():
            return motor.verificar_anteriores(self.cfg, self.planilha, list(self.aparelhos.values()), self.log)

        def fim(r):
            self.log(f"🔎 Conferência: {r['conferidos']} conferido(s), {r['ok']} ok, {r['reenviar']} voltaram para a fila, "
                     f"{r['rascunhos']} rascunho(s) apagado(s)"
                     + (f", {r['pulados']} ficaram para depois (aparelho desconectado)" if r["pulados"] else ""))
            self._carregar_fila()
            self._atualizar_resumo_uma_vez()
            if r["reenviar"]:
                messagebox.showinfo("FY Soluções", f"{r['reenviar']} número(s) voltaram para a fila. "
                                                   "Clique em Enviar convites para reenviar.")
        self._em_thread(faz, fim)

    def _pausar_continuar(self):
        if not (self.envio and self.envio.is_alive()):
            return
        if self.envio.pausado:
            self.envio.continuar()
        else:
            self.envio.pausar()

    def _pular_espera(self):
        if self.envio and self.envio.is_alive():
            self.envio.pular_espera()

    def _tique_envio(self):
        """Atualiza a linha de status do envio (contagem regressiva) a cada segundo e,
        a cada 10 s, a situação dos aparelhos."""
        self._tiques = getattr(self, "_tiques", 0) + 1
        if self._tiques % 10 == 0:
            self._atualizar_aparelhos()
        try:
            e = self.envio
            if e and e.is_alive():
                txt = f"{e.estado}  ·  {e.enviados}/{e.total} enviados"
                if e.proximo_em:
                    falta = max(0, int(e.proximo_em - time.time()))
                    txt += f"  ·  próximo em {falta // 60}:{falta % 60:02d}"
                self.lbl_status_envio.config(text=txt)
                self.bt_pausar.config(text="▶ Continuar" if e.pausado else "⏸ Pausar")
            else:
                parado = "Envio parado"
                if self.piloto and self.piloto.is_alive():
                    parado += (" pela equipe (clique ▶ Enviar convites para o piloto voltar a enviar)."
                               if self.envio_parado_a_mao else " — o piloto começa sozinho quando houver fila no horário.")
                self.lbl_status_envio.config(text=parado)
                self.bt_pausar.config(text="⏸ Pausar")
            if self.piloto and self.piloto.is_alive():
                self.lbl_piloto.config(text="🤖 " + self.piloto.situacao)
            else:
                self.lbl_piloto.config(text="🤖 Piloto automático desligado: envio e bot só quando você mandar.")
        finally:
            self.after(1000, self._tique_envio)

    # ================= Atendimento =================
    def _aba_atendimento(self, abas):
        f = tema.aba_rolavel(abas, "  Atendimento  ")
        bt = ttk.Frame(f)
        bt.pack(fill="x")
        ttk.Button(bt, text="Ligar resposta automática", command=self._ligar_bot).pack(side="left")
        ttk.Button(bt, text="Desligar", style="Preto.TButton", command=self._desligar_bot).pack(side="left", padx=6)
        self.lbl_bot = ttk.Label(bt, text="Bot: desligado", foreground="#B00020")
        self.lbl_bot.pack(side="right")
        ttk.Button(bt, text="🔎 Conferir todas as conversas agora", style="Claro.TButton",
                   command=self._conferir_todas).pack(side="left", padx=(12, 0))
        self.lbl_conferencia = ttk.Label(f, text="", foreground="#6A1B9A")
        self.lbl_conferencia.pack(anchor="w", pady=(6, 0))

        # ----- Caixa de respostas -----
        cab = ttk.Frame(f)
        cab.pack(fill="x", pady=(6, 2))
        ttk.Label(cab, text="📥 CAIXA DE RESPOSTAS", foreground=LARANJA,
                  font=("Segoe UI", 10, "bold")).pack(side="left")
        self.var_caixa = tk.StringVar(value="voce")
        for valor, texto in (("voce", "Precisam de você"), ("bot", "Com o bot"), ("tudo", "Tudo (3 dias)")):
            ttk.Radiobutton(cab, text=texto, value=valor, variable=self.var_caixa,
                            command=self._carregar_atender).pack(side="left", padx=(10, 0))
        self.lbl_resumo = ttk.Label(cab, text="", font=("Segoe UI", 9, "bold"))
        self.lbl_resumo.pack(side="right")

        cols = ("quando", "quem", "aparelho", "msg", "situacao")
        corpo = ttk.Frame(f)
        corpo.pack(fill="x")
        self.tv_atender = ttk.Treeview(corpo, columns=cols, show="headings", height=7, selectmode="extended")
        for c, t, w in zip(cols, ("Quando", "Candidato", "Aparelho", "O que ele escreveu", "Situação"),
                           (95, 140, 85, 290, 280)):
            self.tv_atender.heading(c, text=t)
            self.tv_atender.column(c, width=w, anchor="w", stretch=(c in ("msg", "situacao")))
        sb = ttk.Scrollbar(corpo, orient="vertical", command=self.tv_atender.yview)
        self.tv_atender.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tv_atender.pack(side="left", fill="x", expand=True)
        self.tv_atender.tag_configure("voce", background="#FFE3E3")
        self.tv_atender.tag_configure("falhou_tentando", background="#FFF1D6")
        self.tv_atender.tag_configure("esperando", background="#FFF8E8")
        self.tv_atender.bind("<Double-1>", lambda e: self._abrir_conversa_caixa())

        b2 = ttk.Frame(f)
        b2.pack(fill="x", pady=(4, 0))
        ttk.Button(b2, text="💬 Abrir conversa no WhatsApp", command=self._abrir_conversa_caixa).pack(side="left")
        ttk.Button(b2, text="✍ Já respondi pelo celular", style="Claro.TButton",
                   command=self._dispensar_caixa).pack(side="left", padx=6)
        b3 = ttk.Frame(f)
        b3.pack(fill="x", pady=(4, 0))
        ttk.Button(b3, text="✅ Presença confirmada", style="Claro.TButton",
                   command=lambda: self._marcar("CONFIRMADO")).pack(side="left")
        ttk.Button(b3, text="↩ Devolver ao bot", style="Claro.TButton",
                   command=lambda: self._marcar("ENVIADO")).pack(side="left", padx=6)
        ttk.Button(b3, text="🔕 Bot não fala mais", style="Claro.TButton",
                   command=lambda: self._marcar("ATENDIDO")).pack(side="left")
        ttk.Button(b3, text="❌ Sem interesse", style="Claro.TButton",
                   command=lambda: self._marcar("SEM_INTERESSE")).pack(side="left", padx=6)

        # ----- responder daqui -----
        rp = ttk.Frame(f)
        rp.pack(fill="x", pady=(6, 0))
        ttk.Label(rp, text="Responder daqui:").pack(side="left")
        self.var_pronta = tk.StringVar(value="Resposta pronta...")
        prontas = ["Informações da vaga (3)"] + list(self.NOMES_RESPOSTAS.values())
        cb = ttk.Combobox(rp, textvariable=self.var_pronta, values=prontas, state="readonly", width=30)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._usar_pronta())
        self.txt_resp = tk.Text(rp, height=3, wrap="word", font=("Segoe UI", 10), relief="solid", bd=1)
        self.txt_resp.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ttk.Button(rp, text="📤 Enviar", command=self._responder_caixa).pack(side="left")

        self.log_atend = PainelLog(f, "Respostas do bot", altura=6)
        self.log_atend.pack(fill="both", expand=True, pady=(6, 0))
        self._itens_caixa: dict[str, dict] = {}
        self.after(3000, self._tique_esperando)

    def _ligar_bot(self):
        if self.atend and self.atend.is_alive():
            return
        if not self._conectados():
            messagebox.showwarning("FY Soluções", "Conecte o WhatsApp primeiro (aba Envio).")
            return

        def inicia(_):
            self.atend = motor.Atendimento(self.cfg, self.planilha, list(self.aparelhos.values()), self.log,
                                           ao_mudar=lambda: self.after(0, self._carregar_atender))
            self.atend.start()
            self.lbl_bot.config(text="Bot: ligado", foreground="#1B7F3B")
            self._carregar_atender()
        self._em_thread(self.planilha.conectar, inicia)

    def _conferir_todas(self):
        if not (self.atend and self.atend.is_alive()):
            messagebox.showinfo("FY Soluções", "Ligue a resposta automática primeiro: a conferência é feita pelo bot.")
            return
        self.atend.pedir_varredura()
        self.log("🔎 Conferência pedida: o bot vai abrir todas as conversas de quem recebeu convite e responder "
                 "quem ficou sem resposta.")

    def _tique_esperando(self):
        """Atualiza a Caixa de respostas e o andamento da conferência a cada 5 s (busca fora da tela)."""
        at = self.atend if (self.atend and self.atend.is_alive()) else None
        try:
            if at:
                txt = f"⏳ {at.progresso}" if at.progresso else (
                    f"Última conferência: {at.ultima_varredura}" if at.ultima_varredura else "")
                self.lbl_conferencia.config(text=txt)
            self._carregar_atender(silencioso=True)
            self.after(5000, self._tique_esperando)
        except tk.TclError:
            pass

    def _desligar_bot(self):
        if self.atend:
            self.atend.parar.set()
        self.lbl_bot.config(text="Bot: desligado", foreground="#B00020")

    def _carregar_atender(self, silencioso=False):
        """Carrega a Caixa de respostas (fora da tela) e mostra conforme o filtro."""
        if getattr(self, "_carregando_caixa", False):
            return
        self._carregando_caixa = True
        filtro = self.var_caixa.get()

        def corre():
            try:
                itens = motor.caixa_de_respostas(self.planilha, self.cfg)
                self.after(0, lambda: mostra(itens))
            except Exception as e:  # noqa: BLE001
                if not silencioso:
                    self._erro_tela(f"Não consegui carregar a Caixa de respostas: {e}")
            finally:
                self._carregando_caixa = False

        def mostra(itens):
            try:
                sel = set(self.tv_atender.selection())
                topo = self.tv_atender.yview()[0]
                self.tv_atender.delete(*self.tv_atender.get_children())
                self._itens_caixa.clear()
                n_voce = sum(1 for x in itens if x["estado"] in motor.PRECISA_VOCE)
                n_bot = sum(1 for x in itens if x["estado"] == "esperando")
                agora = time.time()
                for x in itens:
                    if filtro == "voce" and x["estado"] not in motor.PRECISA_VOCE:
                        continue
                    if filtro == "bot" and x["estado"] not in ("esperando", "respondido", "falhou_tentando"):
                        continue
                    quando = time.strftime("%d/%m %H:%M", time.localtime(x["em"])) if x["em"] else "-"
                    sit = motor.ROTULO_CAIXA.get(x["estado"], x["estado"])
                    if x["estado"] == "esperando" and x["quando_responde"]:
                        falta = x["quando_responde"] - agora
                        sit += " agora" if falta <= 5 else (
                            f" em {falta:.0f} s" if falta < 90 else f" em {falta / 60:.0f} min")
                    if x["obs"] and x["estado"] != "esperando":
                        sit += f" — {x['obs']}"
                    iid = x["tel"]
                    if self.tv_atender.exists(iid):
                        continue
                    self.tv_atender.insert("", "end", iid=iid, tags=(x["estado"],), values=(
                        quando, x["nome"] or telefone.bonito(x["tel"]), x["aparelho"] or "-",
                        (x["texto"] or "").replace("\n", " ")[:200], sit))
                    self._itens_caixa[iid] = x
                for s in sel:
                    if self.tv_atender.exists(s):
                        self.tv_atender.selection_add(s)
                self.tv_atender.yview_moveto(topo)
                self.lbl_resumo.config(text=f"👤 {n_voce} precisam de você   ⏳ {n_bot} com o bot",
                                       foreground="#B00020" if n_voce else "#1B7F3B")
            except tk.TclError:
                pass
        threading.Thread(target=corre, daemon=True).start()

    # ---------- ações da Caixa de respostas ----------
    def _caixa_sel(self, um=False) -> list[dict]:
        itens = [self._itens_caixa[i] for i in self.tv_atender.selection() if i in self._itens_caixa]
        if not itens:
            messagebox.showinfo("FY Soluções", "Selecione um candidato na Caixa de respostas.")
        return itens[:1] if um else itens

    def _wa_do_item(self, x, avisar=True):
        wa = self.aparelhos.get(x.get("aparelho") or "")
        if wa is None or not wa.driver:
            wa = next((w for w in self.aparelhos.values() if w.driver), None)
        if wa is None and avisar:
            messagebox.showwarning("FY Soluções", "Nenhum WhatsApp aberto. Conecte na aba Envio.")
        return wa

    def _usar_pronta(self):
        itens = self._caixa_sel(um=True)
        if not itens:
            return
        x = itens[0]
        cand, seg = motor.cfg_do_candidato(self.cfg, {"DATA_ENTREVISTA": x.get("data_entrevista", "")})
        escolha = self.var_pronta.get()
        try:
            if escolha.startswith("Informações da vaga"):
                texto = textos.preencher(textos.vaga_detalhes(), cand, x["nome"])
            else:
                chave = next(k for k, v in self.NOMES_RESPOSTAS.items() if v == escolha)
                texto = textos.preencher(textos.respostas()[chave], seg if chave == "reagendar" else cand, x["nome"])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("FY Soluções", f"Não consegui montar a resposta: {e}")
            return
        self.txt_resp.delete("1.0", "end")
        self.txt_resp.insert("1.0", texto)

    def _responder_caixa(self):
        itens = self._caixa_sel(um=True)
        if not itens:
            return
        texto = self.txt_resp.get("1.0", "end").strip()
        if not texto:
            messagebox.showinfo("FY Soluções", "Escreva a resposta (ou escolha uma resposta pronta).")
            return
        x = itens[0]
        wa = self._wa_do_item(x)
        if not wa:
            return
        nome = x["nome"] or telefone.bonito(x["tel"])
        if not messagebox.askyesno("FY Soluções", f"Enviar para {nome} pelo {wa.nome}?\n\n{texto[:400]}"):
            return

        def fim(_):
            self.txt_resp.delete("1.0", "end")
            self._carregar_atender()
        self._em_thread(lambda: motor.responder_manual(wa, x["tel"], texto, self.log), fim)

    def _abrir_conversa_caixa(self):
        itens = self._caixa_sel(um=True)
        if not itens:
            return
        wa = self._wa_do_item(itens[0])
        if wa:
            self._em_thread(lambda: motor.abrir_no_chrome(wa, itens[0]["tel"]))

    def _dispensar_caixa(self):
        itens = self._caixa_sel()
        if not itens:
            return

        def faz():
            for x in itens:
                wa = self._wa_do_item(x, avisar=False)
                if wa is not None:
                    motor.dispensar(wa, x["tel"], self.log)
                else:
                    motor.memoria_atual().gravar(x["tel"], responder_em=0, msg_estado="manual",
                                                 msg_obs="Marcado como respondido por você")
        self._em_thread(faz, lambda _: self._carregar_atender())

    def _marcar(self, status):
        itens = self._caixa_sel()
        if not itens:
            return
        obs = {"CONFIRMADO": "Presença confirmada por você", "ATENDIDO": "Você assumiu: o bot não fala mais",
               "SEM_INTERESSE": "Sem interesse", "ENVIADO": "Devolvido ao bot"}[status]

        def faz():
            mem = motor.memoria_atual()
            for x in itens:
                if x.get("linha"):
                    self.planilha.atualizar(x["linha"], STATUS=status, OBS=obs)
                if status == "ENVIADO":
                    mem.gravar(x["tel"], msg_estado="ok_sem_resposta", msg_obs=obs, erros=0, falhas=0)
                else:
                    mem.gravar(x["tel"], responder_em=0, msg_estado="manual", msg_obs=obs)
            self.log(f"✍ {len(itens)} candidato(s) marcado(s) como {status} por você")
        self._em_thread(faz, lambda _: self._carregar_atender())

    # ================= Mensagens =================
    NOMES_RESPOSTAS = {
        "confirmado": "Quando confirma (1)",
        "reagendar": "Quando pede outra data (2) — já oferece a próxima",
        "reagendar_de_novo": "Quando não pode na 2ª data também",
        "sem_interesse": "Quando responde SAIR / sem interesse",
        "endereco": "Pergunta o endereço",
        "horario": "Pergunta dia/horário",
        "documentos": "Pergunta o que levar",
        "agradecimento": "Agradece depois de confirmar",
        "nao_entendi": "Não entendeu a mensagem",
        "atendente": "Passa para uma pessoa (ATENDER)",
        "indique_amigo": "Indique um amigo (vai no convite e na confirmação; apague para desligar)",
        "lembrete_vespera": "🔔 Lembrete da véspera (confirmados)",
        "lembrete_sem_resposta": "🔔 Lembrete da véspera (quem não respondeu)",
        "lembrete_hoje": "🔔 Lembrete no dia da entrevista",
        "aviso_feriado": "🎉 Aviso de feriado (botão Feriado da aba Controle)",
    }

    def _aba_mensagens(self, abas):
        f = tema.aba_rolavel(abas, "  Mensagens  ")
        ttk.Label(f, text="Marcadores: {nome} {Dia_semana} {dia_semana} {data} {hora} {endereco} {empresa} "
                          "{recrutador} {vaga} {beneficios} {dias_texto}", style="Cinza.TLabel").pack(anchor="w")
        corpo = ttk.Frame(f)
        corpo.pack(fill="both", expand=True, pady=6)
        esq = ttk.Frame(corpo)
        esq.pack(side="left", fill="both", expand=True)
        dir_ = ttk.Frame(corpo)
        dir_.pack(side="left", fill="both", expand=True, padx=(12, 0))

        # --- convite (variações) ---
        topo = ttk.Frame(esq)
        topo.pack(fill="x")
        ttk.Label(topo, text="Convite", style="Titulo.TLabel").pack(side="left")
        self.var_versao = tk.StringVar()
        self.cb_versao = ttk.Combobox(topo, textvariable=self.var_versao, state="readonly", width=14)
        self.cb_versao.pack(side="left", padx=8)
        self.cb_versao.bind("<<ComboboxSelected>>", lambda e: self._mostrar_versao())
        ttk.Button(topo, text="+ Versão", style="Claro.TButton", command=self._nova_versao).pack(side="left")
        ttk.Button(topo, text="Excluir versão", style="Claro.TButton", command=self._excluir_versao).pack(side="left", padx=4)
        ttk.Label(esq, text="Várias versões são sorteadas a cada envio (ajuda a não ser bloqueado). "
                            "Mantenha as linhas 1 - 2 - 3 no fim.", style="Cinza.TLabel", wraplength=480).pack(anchor="w")
        self.txt_convite = tema.caixa_texto(esq, 16)
        self.txt_convite.pack(fill="both", expand=True, pady=4)
        fimg = ttk.Frame(esq)
        fimg.pack(fill="x", pady=(0, 4))
        ttk.Button(fimg, text="🖼 Fotos da entrevista...", style="Claro.TButton",
                   command=self._abrir_fotos).pack(side="left")
        self.lbl_img_convite = ttk.Label(fimg, text="", style="Cinza.TLabel", wraplength=420, justify="left")
        self.lbl_img_convite.pack(side="left", padx=8)
        self._mostrar_img_convite()
        ttk.Label(esq, text="Benefícios / detalhes da vaga  ({beneficios} e resposta da opção 3)",
                  style="Titulo.TLabel").pack(anchor="w", pady=(6, 0))
        self.txt_vaga = tema.caixa_texto(esq, 7)
        self.txt_vaga.pack(fill="x", pady=4)

        # --- respostas do bot ---
        ttk.Label(dir_, text="Respostas automáticas", style="Titulo.TLabel").pack(anchor="w")
        self.var_resp = tk.StringVar()
        cb = ttk.Combobox(dir_, textvariable=self.var_resp, state="readonly",
                          values=list(self.NOMES_RESPOSTAS.values()), width=50)
        cb.pack(anchor="w", pady=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self._mostrar_resposta())
        self.txt_resp = tema.caixa_texto(dir_, 8)
        self.txt_resp.pack(fill="x")
        ttk.Label(dir_, text="Pré-visualização (candidata: Maria Silva)", style="Titulo.TLabel").pack(anchor="w", pady=(10, 0))
        self.txt_previa = tema.caixa_log(dir_)
        self.txt_previa.pack(fill="both", expand=True, pady=4)

        bt = ttk.Frame(f)
        bt.pack(fill="x")
        ttk.Button(bt, text="Salvar mensagens", command=self._salvar_mensagens).pack(side="left")
        ttk.Button(bt, text="Pré-visualizar convite", style="Preto.TButton",
                   command=lambda: self._previa(self.txt_convite.get("1.0", "end").strip())).pack(side="left", padx=6)
        ttk.Button(bt, text="Pré-visualizar resposta", style="Claro.TButton",
                   command=lambda: self._previa(self.txt_resp.get("1.0", "end").strip())).pack(side="left")
        self._carregar_mensagens()

    def _mostrar_img_convite(self):
        uso = fotos.uso()
        nomes = {f["id"]: f["nome"] for f in fotos.listar()}
        partes = [f"{fotos.CHAVES[k]}: {', '.join(nomes.get(i, '?') for i in ids)}" for k, ids in uso.items()
                  if k in fotos.CHAVES]
        self.lbl_img_convite.config(text=" · ".join(partes) if partes else "Nenhuma foto escolhida (só texto)")

    def _abrir_fotos(self):
        jan = fotos.abrir_janela(self)
        jan.bind("<Destroy>", lambda e: self._mostrar_img_convite() if e.widget is jan else None, add="+")

    def _carregar_mensagens(self):
        self.versoes = textos.convites()
        self.respostas_edit = textos.respostas()
        self._versao_atual = 0
        self._resp_atual = None
        self.cb_versao["values"] = [f"Versão {i + 1}" for i in range(len(self.versoes))]
        self.cb_versao.current(0)
        self._mostrar_versao(guardar=False)
        self.txt_vaga.delete("1.0", "end")
        self.txt_vaga.insert("1.0", textos.vaga_detalhes())
        self.var_resp.set(self.NOMES_RESPOSTAS["confirmado"])
        self._mostrar_resposta(guardar=False)

    def _guardar_edicoes(self):
        if 0 <= self._versao_atual < len(self.versoes):
            self.versoes[self._versao_atual] = self.txt_convite.get("1.0", "end").strip()
        if self._resp_atual:
            self.respostas_edit[self._resp_atual] = self.txt_resp.get("1.0", "end").strip()

    def _mostrar_versao(self, guardar=True):
        if guardar:
            self._guardar_edicoes()
        self._versao_atual = max(0, self.cb_versao.current())
        self.txt_convite.delete("1.0", "end")
        self.txt_convite.insert("1.0", self.versoes[self._versao_atual])
        self._previa(self.versoes[self._versao_atual])

    def _nova_versao(self):
        self._guardar_edicoes()
        self.versoes.append(self.versoes[self._versao_atual])
        self.cb_versao["values"] = [f"Versão {i + 1}" for i in range(len(self.versoes))]
        self.cb_versao.current(len(self.versoes) - 1)
        self._mostrar_versao(guardar=False)

    def _excluir_versao(self):
        if len(self.versoes) <= 1:
            messagebox.showinfo("FY Soluções", "Precisa ter pelo menos uma versão do convite.")
            return
        if not messagebox.askyesno("FY Soluções", f"Excluir a versão {self._versao_atual + 1}?"):
            return
        self.versoes.pop(self._versao_atual)
        self.cb_versao["values"] = [f"Versão {i + 1}" for i in range(len(self.versoes))]
        self.cb_versao.current(0)
        self._mostrar_versao(guardar=False)

    def _mostrar_resposta(self, guardar=True):
        if guardar:
            self._guardar_edicoes()
        nome = self.var_resp.get()
        chave = next(k for k, v in self.NOMES_RESPOSTAS.items() if v == nome)
        self._resp_atual = chave
        self.txt_resp.delete("1.0", "end")
        self.txt_resp.insert("1.0", self.respostas_edit.get(chave, ""))
        self._previa(self.respostas_edit.get(chave, ""))

    def _previa(self, texto):
        entrevista.atualizar_cfg(self.cfg)
        try:
            pronto = textos.preencher(texto, self.cfg, "Maria Silva")
        except (ValueError, IndexError) as e:
            pronto = f"⚠ Texto com chave {{ }} mal fechada: {e}"
        self.txt_previa.configure(state="normal")
        self.txt_previa.delete("1.0", "end")
        self.txt_previa.insert("1.0", pronto)
        self.txt_previa.configure(state="disabled")

    def _salvar_mensagens(self):
        self._guardar_edicoes()
        sem_menu = [i + 1 for i, v in enumerate(self.versoes) if "1 -" not in v or "2 -" not in v]
        if sem_menu and not messagebox.askyesno(
                "FY Soluções", f"A(s) versão(ões) {sem_menu} não têm as opções 1 - / 2 - . O bot entende melhor "
                               "quando o candidato responde pelo número. Salvar mesmo assim?"):
            return
        textos.salvar(self.versoes, self.respostas_edit, self.txt_vaga.get("1.0", "end").strip())
        messagebox.showinfo("FY Soluções", "Mensagens salvas. Os próximos envios já usam o texto novo.")

    # ================= Configurações =================
    TEXTOS_CFG = [  # (chave, rótulo) dos campos de texto do bloco Entrevista
        ("empresa", "Empresa"), ("vaga", "Vaga"), ("endereco", "Endereço"), ("recrutador", "Procurar por (recrutador)"),
    ]

    def _aba_config(self, abas):
        f = ttk.Frame(abas, padding=10)
        abas.add(f, text="  Configurações  ")
        self.vars_cfg: dict[str, tk.Variable] = {}
        # barra de salvar SEMPRE visível no topo (em tela pequena o rodapé some)
        barra = ttk.Frame(f, style="Card.TFrame", padding=(10, 6))
        barra.pack(fill="x", pady=(0, 8))
        ttk.Button(barra, text="💾  Salvar configurações  (Ctrl+S)", command=self._salvar_cfg).pack(side="left")
        self.lbl_salvo = ttk.Label(barra, text="", style="Sub.TLabel", font=(tema.FONTE, 10, "bold"))
        self.lbl_salvo.pack(side="left", padx=12)
        ttk.Button(barra, text="Abrir pasta de textos", style="Claro.TButton",
                   command=lambda: os.startfile(config.PASTA_TEXTOS)).pack(side="right")
        ttk.Button(barra, text="Abrir planilha de candidatos", style="Claro.TButton",
                   command=self._abrir_planilha).pack(side="right", padx=8)
        self.bind_all("<Control-s>", lambda e: self._salvar_cfg())
        self.bind_all("<Control-S>", lambda e: self._salvar_cfg())
        # área com barra de rolagem (em tela pequena nada fica escondido)
        rolagem = tk.Canvas(f, bg=tema.BRANCO, highlightthickness=0)
        barra_rol = ttk.Scrollbar(f, orient="vertical", command=rolagem.yview)
        rolagem.configure(yscrollcommand=barra_rol.set)
        barra_rol.pack(side="right", fill="y")
        rolagem.pack(side="left", fill="both", expand=True)
        colunas = ttk.Frame(rolagem)
        janela_rol = rolagem.create_window((0, 0), window=colunas, anchor="nw")
        colunas.bind("<Configure>", lambda e: rolagem.configure(scrollregion=rolagem.bbox("all")))
        rolagem.bind("<Configure>", lambda e: rolagem.itemconfigure(janela_rol, width=e.width))

        def _roda(e):
            if str(self.abas.select()) == str(f):  # só rola quando a aba Configurações está aberta
                rolagem.yview_scroll(int(-e.delta / 120), "units")
        self.bind_all("<MouseWheel>", _roda, add="+")
        colunas.columnconfigure(0, weight=1, uniform="col")
        colunas.columnconfigure(1, weight=1, uniform="col")
        esq = ttk.Frame(colunas)
        esq.grid(row=0, column=0, sticky="nsew")
        dir_ = ttk.Frame(colunas)
        dir_.grid(row=0, column=1, sticky="nsew", padx=(12, 0))

        def campo(pai, chave, rotulo, linha, largura=24, valor=None):
            ttk.Label(pai, text=rotulo).grid(row=linha, column=0, sticky="w", pady=3)
            var = tk.StringVar(value=str(self.cfg.get(chave, "") if valor is None else valor))
            ttk.Entry(pai, textvariable=var, width=largura).grid(row=linha, column=1, sticky="we", pady=3, padx=(8, 0))
            self.vars_cfg[chave] = var
            return var

        def numero(pai, chave, rotulo, linha, de, ate, passo=1, divisor=1, sufixo=""):
            ttk.Label(pai, text=rotulo).grid(row=linha, column=0, sticky="w", pady=3)
            var = tk.StringVar(value=str(int(self.cfg.get(chave, 0)) // divisor))
            sp = ttk.Spinbox(pai, from_=de, to=ate, increment=passo, textvariable=var, width=8)
            sp.grid(row=linha, column=1, sticky="w", pady=3, padx=(8, 0))
            if sufixo:
                ttk.Label(pai, text=sufixo, style="Cinza.TLabel").grid(row=linha, column=2, sticky="w", padx=4)
            var._divisor = divisor  # noqa: SLF001 - minutos na tela, segundos na configuração
            self.vars_cfg[chave] = var
            return var

        # ----- Entrevista -----
        b1 = ttk.LabelFrame(esq, text="ENTREVISTA", padding=10)
        b1.pack(fill="x")
        for i, (k, rot) in enumerate(self.TEXTOS_CFG):
            campo(b1, k, rot, i)
        campo(b1, "dias_entrevista", "Dias e horários", 4,
              valor=entrevista.dias_para_texto(entrevista.ler_dias(self.cfg.get("dias_entrevista", {}))))
        ttk.Label(b1, text="ex.: terca=14:30, quinta=14:30", style="Cinza.TLabel").grid(row=5, column=1, sticky="w", padx=8)
        numero(b1, "antecedencia_dias", "Convidar com antecedência de", 6, 0, 14, sufixo="dia(s)")
        self.var_auto = tk.BooleanVar(value=bool(self.cfg.get("data_automatica", True)))
        ttk.Checkbutton(b1, text="Data automática (próxima terça/quinta)", variable=self.var_auto,
                        command=self._alternar_data_fixa).grid(row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.ent_data = None
        campo(b1, "data", "Data fixa (dd/mm/aaaa)", 8, largura=14,
              valor="" if self.cfg.get("data_automatica", True) else self.cfg.get("data", ""))
        self.ent_data = b1.grid_slaves(row=8, column=1)[0]
        b1.columnconfigure(1, weight=1)
        self._alternar_data_fixa()

        # ----- Bot -----
        b3 = ttk.LabelFrame(esq, text="RESPOSTA AUTOMÁTICA (BOT)", padding=10)
        b3.pack(fill="x", pady=(10, 0))
        self.var_nivel_bot = tk.StringVar(value=velocidade.nivel_atual(self.cfg, velocidade.NIVEIS_BOT, velocidade.CAMPOS_BOT))
        ttk.Label(b3, text="Responder o candidato em:").grid(row=0, column=0, columnspan=3, sticky="w")
        linha = 1
        for nome, n in velocidade.NIVEIS_BOT.items():
            ttk.Radiobutton(b3, text=n["rotulo"], value=nome, variable=self.var_nivel_bot,
                            command=lambda: self._aplicar_nivel_bot()).grid(row=linha, column=0, columnspan=3, sticky="w")
            linha += 1
        ttk.Radiobutton(b3, text="Personalizado:", value="personalizado", variable=self.var_nivel_bot).grid(
            row=linha, column=0, columnspan=3, sticky="w")
        linha += 1
        numero(b3, "bot_espera_min", "   espera mínima", linha, 0, 3600, 10, sufixo="segundos")
        numero(b3, "bot_espera_max", "   espera máxima", linha + 1, 0, 3600, 10, sufixo="segundos")
        numero(b3, "bot_tentativas_antes_atendente", "Não entendeu → equipe depois de", linha + 2, 1, 5, sufixo="mensagem(ns)")
        numero(b3, "bot_dias_vigiando", "Acompanhar os convidados por", linha + 3, 1, 60, sufixo="dias")
        for k in velocidade.CAMPOS_BOT:
            self.vars_cfg[k].trace_add("write", lambda *a: self.var_nivel_bot.set(
                self._nivel_da_tela(velocidade.NIVEIS_BOT, velocidade.CAMPOS_BOT)))

        # ----- Velocidade do envio -----
        b2 = ttk.LabelFrame(dir_, text="VELOCIDADE DO ENVIO", padding=10)
        b2.pack(fill="x")
        self.var_nivel_envio = tk.StringVar(
            value=velocidade.nivel_atual(self.cfg, velocidade.NIVEIS_ENVIO, velocidade.CAMPOS_ENVIO))
        linha = 0
        for nome, n in velocidade.NIVEIS_ENVIO.items():
            ttk.Radiobutton(b2, text=n["rotulo"], value=nome, variable=self.var_nivel_envio,
                            command=lambda: self._aplicar_nivel_envio()).grid(row=linha, column=0, columnspan=3, sticky="w")
            linha += 1
        ttk.Radiobutton(b2, text="Personalizado:", value="personalizado", variable=self.var_nivel_envio).grid(
            row=linha, column=0, columnspan=3, sticky="w")
        linha += 1
        numero(b2, "intervalo_min", "   entre mensagens, de", linha, 5, 3600, 5, sufixo="segundos")
        numero(b2, "intervalo_max", "   até", linha + 1, 5, 3600, 5, sufixo="segundos")
        numero(b2, "pausa_a_cada", "   pausa longa a cada", linha + 2, 0, 200, sufixo="envios (0 = sem pausa)")
        numero(b2, "pausa_min", "   pausa longa de", linha + 3, 0, 180, divisor=60, sufixo="minutos")
        numero(b2, "pausa_max", "   até", linha + 4, 0, 180, divisor=60, sufixo="minutos")
        campo(b2, "horario_envio", "Só enviar das", linha + 5, largura=14)
        ttk.Label(b2, text="ex.: 08:00-19:00", style="Cinza.TLabel").grid(row=linha + 5, column=2, sticky="w", padx=4)
        self.var_espalhar = tk.BooleanVar(value=bool(self.cfg.get("espalhar_no_dia", True)))
        ttk.Checkbutton(b2, text="🧑 Espalhar os convites do dia pelo horário, como uma pessoa (recomendado)",
                        variable=self.var_espalhar, command=lambda: self._atualizar_estimativa()).grid(
            row=linha + 6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.lbl_estimativa = ttk.Label(b2, text="", style="Destaque.TLabel", wraplength=470, justify="left")
        self.lbl_estimativa.grid(row=linha + 7, column=0, columnspan=3, sticky="we", pady=(10, 0), ipadx=6, ipady=4)
        for k in velocidade.CAMPOS_ENVIO:
            self.vars_cfg[k].trace_add("write", lambda *a: self._ao_mudar_velocidade())

        # ----- Avançado -----
        b4 = ttk.LabelFrame(dir_, text="AVANÇADO", padding=10)
        b4.pack(fill="x", pady=(10, 0))
        campo(b4, "arquivo_planilha", "Planilha de candidatos", 0, largura=30)
        campo(b4, "ddd_padrao", "DDD padrão", 1, largura=6)
        self.var_verificar = tk.BooleanVar(value=bool(self.cfg.get("verificar_antes", True)))
        ttk.Checkbutton(b4, text="Antes de enviar, conferir se os convites anteriores saíram mesmo",
                        variable=self.var_verificar).grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        campo(b4, "ufs_aceitas", "Estados aceitos", 2, largura=12, valor=",".join(self.cfg.get("ufs_aceitas", [])))
        ttk.Label(b4, text="ex.: PE,PB (vazio = todos)", style="Cinza.TLabel").grid(row=2, column=2, sticky="w", padx=4)
        b4.columnconfigure(1, weight=1)

        # ----- Automação (app rodando sozinho no PC) -----
        b5 = ttk.LabelFrame(dir_, text="AUTOMAÇÃO (O APP RODANDO SOZINHO NO PC)", padding=10)
        b5.pack(fill="x", pady=(10, 0))
        self.vars_bool = {}

        def caixa(chave, texto, linha, valor=None):
            v = tk.BooleanVar(value=bool(self.cfg.get(chave, True) if valor is None else valor))
            ttk.Checkbutton(b5, text=texto, variable=v).grid(row=linha, column=0, columnspan=3, sticky="w", pady=1)
            self.vars_bool[chave] = v
            return v
        caixa("iniciar_windows", "Abrir sozinho quando o computador ligar", 0, valor=sistema.inicia_com_windows())
        caixa("piloto_conectar", "Conectar os aparelhos ao abrir (e reabrir o Chrome se fechar)", 1)
        caixa("piloto_enviar", "Enviar a fila sozinho no horário (recomeça depois de queda/banimento)", 2)
        caixa("piloto_bot", "Ligar a resposta automática sozinho", 3)
        caixa("bandeja", "Ao fechar a janela, continuar rodando perto do relógio", 4)
        numero(b5, "aviso_fila_min", "Avisar quando a fila tiver menos de", 5, 0, 500, sufixo="números")
        bb = ttk.Frame(b5)
        bb.grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(bb, text="💾 Fazer backup", style="Claro.TButton", command=self._fazer_backup).pack(side="left")
        ttk.Button(bb, text="📥 Restaurar backup", style="Claro.TButton", command=self._restaurar_backup).pack(
            side="left", padx=6)
        ttk.Label(b5, text="Backup = planilha, textos, configurações e relatórios. Use para levar para outro PC.",
                  style="Cinza.TLabel", wraplength=440).grid(row=7, column=0, columnspan=3, sticky="w", pady=(4, 0))

        # ----- site para acompanhar de outro PC -----
        b6 = ttk.LabelFrame(dir_, text="🌐 ACOMPANHAR DE OUTRO PC (NAVEGADOR, MESMA REDE)", padding=10)
        b6.pack(fill="x", pady=(10, 0))
        v_site = tk.BooleanVar(value=bool(self.cfg.get("site_ativo", False)))
        ttk.Checkbutton(b6, text="Ligar o site de acompanhamento (só mostra, não comanda)",
                        variable=v_site).pack(anchor="w")
        self.vars_bool["site_ativo"] = v_site
        self.lbl_site = ttk.Label(b6, text="", font=(tema.FONTE, 10, "bold"), foreground=tema.LARANJA_ESCURO,
                                  wraplength=440, justify="left")
        self.lbl_site.pack(anchor="w", pady=(4, 0))
        ttk.Label(b6, text="O outro PC precisa estar na mesma rede (mesmo Wi-Fi/escritório). Na primeira vez o "
                           "Windows pode perguntar sobre o firewall: clique em Permitir (rede privada). "
                           "Os telefones aparecem só com os 4 últimos números.",
                  style="Cinza.TLabel", wraplength=440, justify="left").pack(anchor="w", pady=(4, 0))
        self._mostrar_link_site()

        # ----- Nuvem: dashboard do RH -----
        b9 = ttk.LabelFrame(dir_, text="☁ NUVEM (DASHBOARD DO RH NO NAVEGADOR)", padding=10)
        b9.pack(fill="x", pady=(10, 0))
        v_nv = tk.BooleanVar(value=bool(self.cfg.get("nuvem_ativo", False)))
        ttk.Checkbutton(b9, text="Mandar o resumo para o dashboard a cada 5 min", variable=v_nv).grid(
            row=0, column=0, columnspan=3, sticky="w")
        self.vars_bool["nuvem_ativo"] = v_nv
        for i, (k, rot, mostra) in enumerate((("nuvem_url", "Endereço (https://...supabase.co):", ""),
                                               ("nuvem_chave", "Chave publishable:", "•"),
                                               ("nuvem_senha", "Senha de sincronização:", "•")), start=1):
            ttk.Label(b9, text=rot).grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=self.cfg.get(k, ""))
            ttk.Entry(b9, textvariable=v, width=34, show=mostra).grid(row=i, column=1, sticky="we", pady=3, padx=(8, 0))
            self.vars_cfg[k] = v

        def gerar_senha():
            if self.vars_cfg["nuvem_senha"].get().strip() and not messagebox.askyesno(
                    "FY Soluções", "Já existe uma senha. Gerar outra? A antiga para de funcionar quando você "
                                   "gravar a nova no Supabase."):
                return
            nova = sync_nuvem.nova_senha()
            self.vars_cfg["nuvem_senha"].set(nova)
            self.clipboard_clear()
            self.clipboard_append(nova)
            messagebox.showinfo("FY Soluções", "Senha nova gerada e COPIADA.\n\nCole no arquivo 02-senha-e-acesso.sql "
                                               "(no lugar de COLE_AQUI...), rode no Supabase e depois clique em "
                                               "Salvar configurações aqui.")

        def testar_nuvem():
            c = {k: self.vars_cfg[k].get() for k in ("nuvem_url", "nuvem_chave", "nuvem_senha")}
            if not all(v.strip() for v in c.values()):
                messagebox.showinfo("FY Soluções", "Preencha endereço, chave e senha primeiro.")
                return
            self._em_thread(lambda: sync_nuvem.testar(c), lambda r: messagebox.showinfo("FY Soluções", r))
        ttk.Button(b9, text="Gerar senha", style="Claro.TButton", command=gerar_senha).grid(row=3, column=2, padx=6)
        ttk.Button(b9, text="Testar", style="Claro.TButton", command=testar_nuvem).grid(row=1, column=2, padx=6)
        self.lbl_nuvem = ttk.Label(b9, text="", style="Cinza.TLabel", wraplength=440, justify="left")
        self.lbl_nuvem.grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Label(b9, text="Sobe só primeiro nome, 4 últimos números do telefone, origem, situação, datas e "
                           "aparelho. Nunca o telefone inteiro nem as conversas. Sem internet, o app guarda e "
                           "manda quando voltar.",
                  style="Cinza.TLabel", wraplength=440, justify="left").grid(row=5, column=0, columnspan=3,
                                                                             sticky="w", pady=(4, 0))

        # ----- Lembrete da véspera -----
        b8 = ttk.LabelFrame(dir_, text="🔔 LEMBRETE DA VÉSPERA (COM O BOT LIGADO)", padding=10)
        b8.pack(fill="x", pady=(10, 0))
        for i, (chave, rotulo) in enumerate((
                ("lembrete_ativo", "Mandar lembrete no dia anterior para quem confirmou"),
                ("lembrete_sem_resposta", "Também para quem recebeu o convite e não respondeu"),
                ("lembrete_hoje", "Lembrete também na manhã da entrevista (confirmados)"))):
            v = tk.BooleanVar(value=bool(self.cfg.get(chave, chave == "lembrete_sem_resposta")))
            ttk.Checkbutton(b8, text=rotulo, variable=v).grid(row=i, column=0, columnspan=2, sticky="w")
            self.vars_bool[chave] = v
        campo(b8, "lembrete_hora", "A partir das (HH:MM):", 3, largura=8)
        ttk.Label(b8, text="Ex.: na quarta lembra quem tem entrevista na quinta. Um lembrete por pessoa, nunca repete, "
                           "pula feriados. Textos na aba Mensagens (🔔).",
                  style="Cinza.TLabel", wraplength=440, justify="left").grid(row=4, column=0, columnspan=2,
                                                                             sticky="w", pady=(4, 0))

        # ----- IA Gemini (reforço do bot) -----
        b7 = ttk.LabelFrame(dir_, text="🤖 IA GEMINI (RESPONDE QUANDO O BOT NÃO ENTENDE)", padding=10)
        b7.pack(fill="x", pady=(10, 0))
        v_ia = tk.BooleanVar(value=bool(self.cfg.get("gemini_ativo", False)))
        ttk.Checkbutton(b7, text="Ligar a IA Gemini", variable=v_ia).grid(row=0, column=0, columnspan=3, sticky="w")
        self.vars_bool["gemini_ativo"] = v_ia
        ttk.Label(b7, text="Chave da API:").grid(row=1, column=0, sticky="w", pady=3)
        v_chave = tk.StringVar(value=self.cfg.get("gemini_chave", ""))
        ttk.Entry(b7, textvariable=v_chave, width=34, show="•").grid(row=1, column=1, sticky="we", pady=3, padx=(8, 0))
        self.vars_cfg["gemini_chave"] = v_chave
        ttk.Label(b7, text="Modelo:").grid(row=2, column=0, sticky="w", pady=3)
        v_mod = tk.StringVar(value=self.cfg.get("gemini_modelo", "gemini-flash-latest"))
        ttk.Entry(b7, textvariable=v_mod, width=24).grid(row=2, column=1, sticky="w", pady=3, padx=(8, 0))
        self.vars_cfg["gemini_modelo"] = v_mod

        def testar_ia():
            c = dict(self.cfg, gemini_chave=v_chave.get().strip(), gemini_modelo=v_mod.get().strip())
            if not c["gemini_chave"]:
                messagebox.showinfo("FY Soluções", "Cole a chave da API primeiro.")
                return
            entrevista.atualizar_cfg(c)
            self._em_thread(lambda: gemini_ia.testar(c), lambda r: messagebox.showinfo("FY Soluções", r))
        ttk.Button(b7, text="Testar", style="Claro.TButton", command=testar_ia).grid(row=1, column=2, padx=6)
        ttk.Label(b7, text="Chave grátis em aistudio.google.com/apikey (entre com uma conta Google → Create API key). "
                           "Só entra quando o bot de regras não entende: confirmação, outra data e sair continuam "
                           "com os textos do programa. Vão para o Google só as últimas mensagens da conversa e o "
                           "primeiro nome (nunca o telefone).",
                  style="Cinza.TLabel", wraplength=440, justify="left").grid(row=3, column=0, columnspan=3,
                                                                             sticky="w", pady=(4, 0))

        self._atualizar_estimativa()
        # qualquer mudança na tela acende o aviso de "não salvo"
        for var in list(self.vars_cfg.values()) + list(self.vars_bool.values()) + [
                self.var_auto, self.var_nivel_envio, self.var_nivel_bot, self.var_verificar, self.var_espalhar]:
            var.trace_add("write", lambda *a: self.lbl_salvo.config(text="● Há alterações não salvas"))
        self.lbl_salvo.config(text="✓ Configurações salvas")

    def _fazer_backup(self):
        arq = filedialog.asksaveasfilename(defaultextension=".zip", initialfile=f"backup_fy_{time.strftime('%Y-%m-%d')}.zip",
                                           filetypes=[("Backup", "*.zip")])
        if not arq:
            return
        try:
            sistema.fazer_backup(arq)
            messagebox.showinfo("FY Soluções", f"Backup salvo em:\n{arq}\n\nNo outro PC: instale o programa e use "
                                               "'Restaurar backup'. O WhatsApp pede o QR Code de novo (é por segurança).")
        except OSError as e:
            messagebox.showerror("FY Soluções", f"Não consegui salvar o backup: {e}")

    def _restaurar_backup(self):
        arq = filedialog.askopenfilename(filetypes=[("Backup", "*.zip")])
        if not arq:
            return
        if not messagebox.askyesno("FY Soluções", "Restaurar o backup SUBSTITUI a planilha, os textos e as "
                                                  "configurações deste PC. Continuar?"):
            return
        try:
            itens = sistema.restaurar_backup(arq)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("FY Soluções", f"Não consegui restaurar: {e}")
            return
        messagebox.showinfo("FY Soluções", f"{len(itens)} arquivo(s) restaurado(s). Feche e abra o programa de novo.")

    def _alternar_data_fixa(self):
        if self.ent_data is not None:
            self.ent_data.configure(state="disabled" if self.var_auto.get() else "normal")

    def _valores_tela(self, campos) -> dict | None:
        try:
            return {k: int(float(self.vars_cfg[k].get() or 0)) * getattr(self.vars_cfg[k], "_divisor", 1)
                    for k in campos}
        except ValueError:
            return None

    def _nivel_da_tela(self, niveis, campos) -> str:
        v = self._valores_tela(campos)
        return velocidade.nivel_atual(v, niveis, campos) if v else "personalizado"

    def _por_na_tela(self, niveis, nome):
        self._aplicando = True
        for k, v in niveis[nome].items():
            if k in self.vars_cfg:
                self.vars_cfg[k].set(str(v // getattr(self.vars_cfg[k], "_divisor", 1)))
        self._aplicando = False

    def _aplicar_nivel_envio(self):
        nome = self.var_nivel_envio.get()
        if nome in velocidade.NIVEIS_ENVIO:
            self._por_na_tela(velocidade.NIVEIS_ENVIO, nome)
            self.var_nivel_envio.set(nome)
        self._atualizar_estimativa()

    def _aplicar_nivel_bot(self):
        nome = self.var_nivel_bot.get()
        if nome in velocidade.NIVEIS_BOT:
            self._por_na_tela(velocidade.NIVEIS_BOT, nome)
            self.var_nivel_bot.set(nome)

    def _ao_mudar_velocidade(self):
        if not getattr(self, "_aplicando", False):
            self.var_nivel_envio.set(self._nivel_da_tela(velocidade.NIVEIS_ENVIO, velocidade.CAMPOS_ENVIO))
        self._atualizar_estimativa()

    def _atualizar_estimativa(self):
        if not hasattr(self, "lbl_estimativa"):
            return
        v = self._valores_tela(velocidade.CAMPOS_ENVIO)
        if not v:
            self.lbl_estimativa.config(text="⚠ Use só números nos tempos.")
            return
        fila = len(getattr(self, "_linhas_fila", {}) or {})
        limite = sum(motor.limite_do_aparelho(self.cfg, a["nome"]) for a in self.cfg.get("aparelhos", []))
        if getattr(self, "var_espalhar", None) is not None and self.var_espalhar.get():
            horario = self.vars_cfg["horario_envio"].get() if "horario_envio" in self.vars_cfg else self.cfg.get("horario_envio")
            self.lbl_estimativa.config(text=velocidade.resumo_24h(dict(self.cfg, horario_envio=horario), limite))
            return
        partes = [f"≈ {velocidade.por_hora(v)} convites por hora"]
        for n in (10, 30):
            partes.append(f"{n} convites ≈ {velocidade.fmt_duracao(velocidade.estimar_segundos(n, v))}")
        if fila:
            hoje = min(fila, limite) if limite else fila
            partes.append(f"fila atual ({fila}): hoje saem {hoje} em ≈ {velocidade.fmt_duracao(velocidade.estimar_segundos(hoje, v))}")
        aviso = ""
        if self.var_nivel_envio.get() in ("rapido", "muito_rapido") or v["intervalo_min"] < 30:
            aviso = "\n⚠ Quanto mais rápido, maior o risco de o WhatsApp bloquear o número."
        self.lbl_estimativa.config(text="  ·  ".join(partes) + aviso)

    def _abrir_planilha(self):
        try:
            self.planilha.conectar()  # cria o arquivo se ainda não existir
        except pl.ErroPlanilha as e:
            messagebox.showerror("FY Soluções", str(e))
            return
        messagebox.showinfo("FY Soluções", "Lembre de FECHAR o Excel antes de enviar ou ligar o atendimento.")
        os.startfile(self.planilha.arquivo)

    def _salvar_cfg(self):
        novo = dict(self.cfg)
        numeros = ("intervalo_min", "intervalo_max", "bot_tentativas_antes_atendente", "antecedencia_dias", "aviso_fila_min",
                   "pausa_a_cada", "pausa_min", "pausa_max", "bot_espera_min", "bot_espera_max", "bot_dias_vigiando")
        for k, var in self.vars_cfg.items():
            v = str(var.get()).strip()
            if k in numeros:
                try:
                    v = int(float(v)) * getattr(var, "_divisor", 1)
                except ValueError:
                    messagebox.showerror("FY Soluções", f"'{v}' não é um número válido.")
                    return
            elif k == "ufs_aceitas":
                v = [u.strip().upper() for u in v.split(",") if u.strip()]
            elif k == "dias_entrevista":
                try:
                    v = entrevista.ler_dias(v)
                except ValueError as e:
                    messagebox.showerror("FY Soluções", str(e))
                    return
            novo[k] = v
        novo["data_automatica"] = bool(self.var_auto.get())
        novo["verificar_antes"] = bool(self.var_verificar.get())
        novo["espalhar_no_dia"] = bool(self.var_espalhar.get())
        for chave, var in self.vars_bool.items():
            novo[chave] = bool(var.get())
        if not sistema.iniciar_com_windows(novo["iniciar_windows"]):
            messagebox.showwarning("FY Soluções", "Não consegui mudar o 'abrir quando o computador ligar'.")
        novo["velocidade"] = self.var_nivel_envio.get()
        if novo["intervalo_min"] > novo["intervalo_max"] or novo["pausa_min"] > novo["pausa_max"] \
                or novo["bot_espera_min"] > novo["bot_espera_max"]:
            messagebox.showerror("FY Soluções", "O tempo mínimo não pode ser maior que o máximo.")
            return
        if not novo["data_automatica"] and not entrevista.ler_data(novo["data"]):
            messagebox.showerror("FY Soluções", "Sem data automática, informe a data fixa (dd/mm/aaaa).")
            return
        if not re.fullmatch(r"\d{1,2}:\d{2}", str(novo.get("lembrete_hora", "10:00")).strip()):
            messagebox.showerror("FY Soluções", "Hora do lembrete no formato 10:00.")
            return
        horario_ok = novo["horario_envio"].count("-") == 1 and all(
            ":" in x for x in novo["horario_envio"].split("-"))
        if not horario_ok:
            messagebox.showerror("FY Soluções", "Horário de envio no formato 08:00-19:00.")
            return
        mudou_planilha = novo["arquivo_planilha"] != self.cfg.get("arquivo_planilha")
        self.cfg.clear()
        self.cfg.update(novo)  # mesmo dict: Envio/Atendimento já enxergam o novo valor
        config.salvar(self.cfg)
        self._ligar_site()
        self._ligar_nuvem()
        if mudou_planilha:
            self.planilha = pl.Planilha(self.cfg)
        self._atualizar_quadro()
        self._atualizar_estimativa()
        import time as _t
        self.lbl_salvo.config(text=f"✓ Configurações salvas às {_t.strftime('%H:%M')} — valem a partir do próximo envio")

    # ================= sair =================
    def _alternar_manual(self):
        """Liga/desliga o modo manual. Ligado: nada automático toca no WhatsApp Web."""
        if motor.MANUAL.is_set():
            motor.MANUAL.clear()
            self._manual_desde = 0.0
            self.barra_manual.config(bg=tema.CINZA_CLARO)
            self.lbl_manual.config(text="", bg=tema.CINZA_CLARO, fg=tema.PRETO)
            self.btn_manual.config(text="✋ Modo manual (vou usar o WhatsApp)", bg=tema.PRETO)
            self.log("🤖 Modo manual desligado: o bot volta e confere todas as conversas (pega o que chegou nesse tempo).")
            if self.piloto:
                self.piloto.acordar.set()
            return
        motor.MANUAL.set()
        self._manual_desde = time.time()
        self.barra_manual.config(bg="#C62828")
        self.lbl_manual.config(text="✋ MODO MANUAL — bot, envio e piloto PARADOS. Use o WhatsApp à vontade. "
                                    "Clique em Voltar ao automático quando terminar.", bg="#C62828", fg=tema.BRANCO)
        self.btn_manual.config(text="▶ Voltar ao automático", bg=tema.LARANJA)
        self.log("✋ Modo manual ligado: nada automático mexe no WhatsApp até você clicar em Voltar ao automático.")
        self.after(30 * 60 * 1000, self._lembrar_manual)

    def _lembrar_manual(self):
        """Modo manual esquecido ligado = candidatos sem resposta: avisa a cada 30 min."""
        if not motor.MANUAL.is_set() or not self._manual_desde:
            return
        minutos = int((time.time() - self._manual_desde) / 60)
        try:
            sistema.notificar("FY Entrevista: modo manual ainda ligado",
                              f"Há {minutos} min o bot está parado. Volte ao automático quando terminar.")
        except Exception:  # noqa: BLE001
            pass
        self.log(f"⚠ Modo manual ligado há {minutos} min: o bot não está respondendo ninguém.")
        self.after(30 * 60 * 1000, self._lembrar_manual)

    def _sair(self):
        if self._saindo:
            return
        self._mostrar_janela()
        if self.envio and self.envio.is_alive():
            if not messagebox.askyesno("FY Soluções", "O envio está rodando. Sair de vez mesmo assim?\n"
                                                      "(o envio e o bot param até você abrir o programa de novo)"):
                return
        self._saindo = True
        self._desligar_piloto()
        if self.nuvem is not None:
            self.nuvem.desligar()
        if self.envio:
            self.envio.continuar()
            self.envio.parar.set()
        if self.atend:
            self.atend.parar.set()
        fechando = [threading.Thread(target=wa.fechar, daemon=True) for wa in self.aparelhos.values()]
        for t in fechando:
            t.start()
        for t in fechando:  # espera o Chrome fechar direito (senão o perfil fica travado na próxima vez)
            t.join(10)
        if self.bandeja is not None:
            try:
                self.bandeja.stop()
            except Exception:  # noqa: BLE001
                pass
        if self.site is not None:
            self.site.desligar()
        self.destroy()


_trava_instancia = None


def ja_esta_aberto() -> bool:
    """Só um FY Entrevista por vez no PC (dois Chromes no mesmo aparelho brigam)."""
    global _trava_instancia
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 47613))
        s.listen(1)
        _trava_instancia = s
        return False
    except OSError:
        # já tem um aberto (talvez escondido perto do relógio, por ter ligado com o Windows): pede para ele aparecer
        try:
            with socket.create_connection(("127.0.0.1", 47613), timeout=3) as c:
                c.sendall(b"MOSTRAR")
        except OSError:
            pass
        return True


def ouvir_pedido_de_mostrar(app) -> None:
    """Quem abre o atalho de novo manda 'MOSTRAR': a janela escondida volta para a frente."""
    def laco():
        while _trava_instancia is not None:
            try:
                con, _ = _trava_instancia.accept()
                with con:
                    con.settimeout(3)
                    if con.recv(16).startswith(b"MOSTRAR"):
                        app.after(0, app._mostrar_janela)
            except OSError:
                time.sleep(1)
    threading.Thread(target=laco, daemon=True).start()


if __name__ == "__main__":
    import sys
    # .exe sem console: sem saída padrão o Selenium/chromedriver falha. Dá uma saída "vazia".
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if ja_esta_aberto():
        sys.exit(0)  # o que já estava aberto recebeu "MOSTRAR" e apareceu na tela
    app = App()
    ouvir_pedido_de_mostrar(app)
    if "--minimizado" in sys.argv:
        app.iconify()

        def esconder():
            # ligou junto com o Windows: fica só perto do relógio — mas só se o ícone existir (senão some de vez)
            if app.bandeja is not None:
                app.withdraw()
                sistema.notificar("FY Entrevista ligou e está trabalhando",
                                  "Para abrir: clique no atalho FY Entrevista de novo ou no ícone FY perto do relógio.")
        app.after(2500, esconder)
    app.mainloop()
