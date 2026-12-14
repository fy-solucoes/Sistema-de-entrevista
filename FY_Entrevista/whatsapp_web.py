"""WhatsApp Web via Selenium (Chrome).

Cada aparelho (número de WhatsApp) tem seu próprio Chrome e o login fica salvo em
perfil_whatsapp/<nome do aparelho>/ (lê o QR Code uma vez só por aparelho).
Todas as ações passam por um único lock: o envio de convites e o bot usam o mesmo navegador
e nunca mexem nele ao mesmo tempo.

Se o WhatsApp mudar a página e algo parar de funcionar, os seletores estão todos em SEL.
"""
import re
import threading
import time
import urllib.parse

import config

SEL = {
    "logado": "#pane-side",
    "logado_qualquer": "#pane-side, #side, #main, footer div[contenteditable='true']",
    "qr": "canvas[aria-label], div[data-ref] canvas",
    "caixa_texto": "#main footer div[contenteditable='true'], footer div[contenteditable='true'], #main div[contenteditable='true'][role='textbox']",
    "dialogo": "div[role='dialog'], div[data-animate-modal-popup='true']",
    "lista_conversas": "#pane-side div[role='listitem'], #pane-side div[role='row']",
    "nao_lida": "span[aria-label*='não lida'], span[aria-label*='nao lida'], span[aria-label*='unread']",
    "titulo_na_lista": "span[title]",
    "msg_com_remetente": "#main [data-pre-plain-text]",
}

# Lê as mensagens da conversa aberta. O WhatsApp Web não marca mais "message-in"/"message-out":
# a direção vem do remetente em data-pre-plain-text ("[15:51, 27/11/2026] +55 81 9992-7862: "),
# comparado com o título da conversa, e da marca "Você:" / "tail-out" nas nossas mensagens.
JS_MENSAGENS = r"""
const header = document.querySelector('#main header');
const titulo = header ? header.innerText.split(/\r?\n/)[0].trim() : '';
const dig = s => (s || '').replace(/\D/g, '');
const tDig = dig(titulo);
// trecho citado (quando o candidato "responde" o convite arrastando): não conta para direção nem para texto
const CITADO = '[aria-label*="itada" i], [aria-label*="uoted" i], [data-testid*="quoted"], .quoted-mention';
const foraDaCitacao = el => !(el.parentElement && el.parentElement.closest(CITADO));
return [...document.querySelectorAll('#main div[role="row"]')].map(r => {
  const pre = [...r.querySelectorAll('[data-pre-plain-text]')].find(foraDaCitacao) || null;
  const labels = [...r.querySelectorAll('[aria-label]')].filter(foraDaCitacao).map(e => (e.getAttribute('aria-label') || '').trim());
  const icons = [...r.querySelectorAll('[data-icon]')].filter(foraDaCitacao).map(e => e.getAttribute('data-icon') || '');
  const remet = pre ? pre.getAttribute('data-pre-plain-text').replace(/^\[[^\]]*\]\s*/, '').replace(/:\s*$/, '').trim() : '';
  let dir;
  if (pre) {
    // o remetente da PRÓPRIA mensagem decide: é o número/nome do título da conversa = candidato
    const ehEle = (tDig.length >= 8 && dig(remet) === tDig) || (remet && remet === titulo);
    dir = ehEle ? 'in' : 'out';
  } else {
    // sem remetente (áudio, figurinha, foto sem legenda): usa as marcas visuais
    const souEu = labels.some(l => /^(você|you):?$/i.test(l)) || icons.includes('tail-out');
    const ehEle = labels.some(l => l.replace(/:$/, '') === titulo) || icons.includes('tail-in');
    dir = souEu ? 'out' : (ehEle ? 'in' : '?');
  }
  // cartão de contato (vCard): tem o botão "Conversar"/"Mensagem" e não tem texto selecionável
  const botoes = [...r.querySelectorAll('button, div[role="button"]')].filter(foraDaCitacao)
    .map(b => (b.innerText || b.getAttribute('aria-label') || '').trim());
  const contato = botoes.some(t => /^(conversar|mensagem|enviar mensagem|message|ver todos|view all|adicionar contato|add contact)$/i.test(t))
    || icons.some(i => /vcard|contact/i.test(i));
  const spans = [...r.querySelectorAll('span.selectable-text')]
    .filter(sp => !sp.parentElement.closest('span.selectable-text') && foraDaCitacao(sp));
  return {
    dir: dir,
    quando: pre ? (pre.getAttribute('data-pre-plain-text').match(/^\[([^\]]*)\]/) || ['', ''])[1] : '',
    chave: (pre ? pre.getAttribute('data-pre-plain-text') : '') + '|' + (r.querySelector('[data-id]') || {getAttribute: () => ''}).getAttribute('data-id'),
    texto: spans.map(sp => sp.innerText).join(' ').trim(),
    erro: labels.some(l => /erro|error/i.test(l)),
    pendente: labels.some(l => /pendente|pending/i.test(l)) || icons.includes('msg-time'),
    contato: contato,
    contato_txt: contato ? (r.innerText || '').slice(0, 300) : '',
  };
});
"""

# Conversas visíveis na lista lateral, com uma "assinatura" (hora + prévia da última mensagem):
# se a assinatura muda, chegou ou saiu mensagem nova naquela conversa.
JS_LISTA = r"""
return [...document.querySelectorAll('#pane-side div[role="listitem"], #pane-side div[role="row"]')].map(it => {
  const spans = [...it.querySelectorAll('span[title]')];
  const titulo = spans.length ? spans[0].getAttribute('title') : it.innerText.split(/\r?\n/)[0];
  const previa = spans.length > 1 ? spans[spans.length - 1].getAttribute('title') : '';
  const linhas = it.innerText.split(/\r?\n/);
  const hora = linhas.find(l => /^\d{1,2}:\d{2}$|^ontem$|^yesterday$|feira$|^\d{2}\/\d{2}\/\d{4}$|^(sábado|domingo)$/i.test(l.trim())) || '';
  const naoLida = [...it.querySelectorAll('[aria-label]')].some(e => /não lida|nao lida|unread/i.test(e.getAttribute('aria-label') || ''));
  const nossa = !!it.querySelector('[data-icon*="check"], [data-icon*="msg-time"], [data-icon*="status-time"]');
  const rascunho = /(^|\n)\s*(rascunho|draft)\s*:/i.test(it.innerText || '');
  return {el: it, titulo: titulo || '', assinatura: hora + '|' + previa, nao_lida: naoLida, nossa: nossa && !rascunho,
          rascunho: rascunho};
});
"""


# Situação da página: conectado, pedindo QR (deslogado — às vezes por banimento), aviso de banimento.
JS_ESTADO = r"""
if (document.querySelector('#pane-side, #side, #main')) return 'conectado';
const txt = (document.body ? document.body.innerText : '').toLowerCase();
if (/banid|banned|suspens|não pode mais usar|can no longer use|account is not allowed/.test(txt)) return 'banido';
if (document.querySelector('canvas[aria-label], div[data-ref], [data-testid="qrcode"]')
    || /escaneie|scan|qr code|usar o whatsapp no seu computador|conectar com número|log in with phone/.test(txt)) return 'qr';
return 'carregando';
"""


def _lista(imagem) -> list[str]:
    """'' / 'a.jpg' / ['a.jpg', 'b.png'] -> lista de caminhos."""
    if not imagem:
        return []
    return [imagem] if isinstance(imagem, str) else [i for i in imagem if i]


class ErroWhatsApp(Exception):
    pass


def _quando_para_data(q: str) -> str:
    """'17:56, 29/11/2026' (como o WhatsApp marca a mensagem) -> '29/11/2026 17:56'. '' se não entender."""
    m = re.search(r"(\d{1,2}):(\d{2}).*?(\d{1,2})/(\d{1,2})/(\d{2,4})", q or "")
    if not m:
        return ""
    h, mi, d, me, a = m.groups()
    if len(a) == 2:
        a = "20" + a
    return f"{int(d):02d}/{int(me):02d}/{a} {int(h):02d}:{mi}"


def pasta_perfil(nome: str):
    seguro = re.sub(r"[^A-Za-z0-9_-]+", "_", nome).strip("_") or "aparelho"
    return config.PASTA / "perfil_whatsapp" / seguro


class WhatsApp:
    def __init__(self, nome="Aparelho 1", log=print):
        self.nome = nome
        self.log = lambda msg: log(f"[{nome}] {msg}")
        self.driver = None
        self.lock = threading.RLock()
        self._aberta_por = ""      # número da conversa aberta pelo link (vale mesmo se o topo mostrar um NOME)
        self.rascunhos_deixados: set[str] = set()  # números onde sobrou texto na caixa ao sair
        self._colado = ""          # último texto que NÓS colamos (para nunca deixar como rascunho)
        self._imagens_ok: set = set()  # (tel, imagem) já enviadas nesta sessão: não repete

    # ---------- navegador ----------
    def abrir(self, esperar_login_seg=180):
        """Abre o Chrome do aparelho e espera conectar (até esperar_login_seg; 0 = não espera)."""
        self._lancar()
        if not esperar_login_seg:
            return
        if not self._esperar(SEL["logado"], esperar_login_seg):
            raise ErroWhatsApp("O WhatsApp Web não conectou a tempo (QR Code não lido?).")
        self.log("WhatsApp conectado.")

    def _matar_chrome_do_perfil(self):
        """Fecha um Chrome que ficou aberto com o perfil DESTE aparelho (app fechado de mau jeito).
        Sem isso o Chrome novo não abre ('user data directory is already in use')."""
        perfil = str(pasta_perfil(self.nome))
        try:
            import subprocess
            cmd = ("Get-CimInstance Win32_Process -Filter \"name='chrome.exe' or name='chromedriver.exe'\" | "
                   "Where-Object { $_.CommandLine -like ('*' + $env:FY_PERFIL + '*') } | "
                   "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], timeout=20,
                           env=dict(__import__("os").environ, FY_PERFIL=perfil), creationflags=0x08000000,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            pass

    def _lancar(self):
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options

        with self.lock:
            if self.driver:
                try:
                    _ = self.driver.current_url  # Chrome ainda vivo?
                    return
                except Exception:  # noqa: BLE001 - a janela foi fechada: abre de novo
                    self.driver = None
            self._matar_chrome_do_perfil()
            opts = Options()
            perfil = pasta_perfil(self.nome)
            perfil.mkdir(parents=True, exist_ok=True)
            opts.add_argument(f"--user-data-dir={perfil}")
            opts.add_argument("--profile-directory=Default")
            opts.add_argument("--disable-notifications")
            opts.add_argument("--lang=pt-BR")
            # janela fixa e larga: lista de conversas + conversa aberta sempre visíveis lado a lado
            opts.add_argument("--window-size=1280,900")
            opts.add_argument("--window-position=60,40")
            # não deixa o Chrome "dormir" a aba quando a janela fica atrás de outras
            opts.add_argument("--disable-background-timer-throttling")
            opts.add_argument("--disable-backgrounding-occluded-windows")
            opts.add_argument("--disable-renderer-backgrounding")
            opts.add_experimental_option("excludeSwitches", ["enable-automation"])
            try:
                import subprocess
                from selenium.webdriver.chrome.service import Service
                # No .exe sem console não existe saída padrão: o chromedriver precisa de saída "vazia"
                # e de rodar sem abrir janela preta.
                servico = Service(log_output=subprocess.DEVNULL)
                servico.creation_flags = 0x08000000  # CREATE_NO_WINDOW
                self.driver = webdriver.Chrome(options=opts, service=servico)
            except Exception as e:  # noqa: BLE001
                detalhe = " ".join(str(e).split())[:500]
                raise ErroWhatsApp(
                    "Não consegui abrir o Chrome. Ele está instalado? Feche outras janelas do "
                    f"FY Entrevista e tente de novo. Detalhe: {detalhe}"
                ) from e
            self.driver.get("https://web.whatsapp.com/")
            self.log("Abrindo o WhatsApp Web... se aparecer o QR Code, leia com o celular.")

    def recarregar(self):
        """Recarrega o WhatsApp Web (QR Code novo quando o anterior venceu)."""
        if not self.lock.acquire(timeout=5):
            return
        try:
            if self.driver:
                self.driver.get("https://web.whatsapp.com/")
        except Exception:  # noqa: BLE001
            pass
        finally:
            self.lock.release()

    def estado(self) -> str:
        """'conectado' | 'qr' (pedindo QR: desconectado, talvez banido) | 'banido' (aviso na tela) |
        'carregando' | 'fechado' | 'ocupado' (enviando agora: não interrompe)."""
        if not self.driver:
            return "fechado"
        if not self.lock.acquire(timeout=2):
            return "ocupado"
        try:
            r = self.driver.execute_script(JS_ESTADO)
            return r or "carregando"
        except Exception:  # noqa: BLE001 - Chrome fechado ou travado
            try:
                _ = self.driver.current_url
                return "carregando"
            except Exception:  # noqa: BLE001
                self.driver = None
                return "fechado"
        finally:
            self.lock.release()

    def fechar(self):
        with self.lock:
            if self.driver:
                try:
                    self.driver.quit()
                finally:
                    self.driver = None

    def _logado_agora(self) -> bool:
        try:
            return bool(self.driver.find_elements("css selector", SEL["logado_qualquer"]))
        except Exception:  # noqa: BLE001 - janela fechada / sessão perdida
            return False

    def conectado(self, esperar: float = 60) -> bool:
        """True se o WhatsApp Web está logado. Espera até `esperar` segundos antes de dizer que não:
        logo depois do QR Code (e em recarregamentos) a página some por alguns segundos.
        Não trava: se o aparelho está ocupado enviando/respondendo, ele está conectado."""
        if not self.driver:
            return False
        if not self.lock.acquire(timeout=max(1.0, min(esperar, 5.0))):
            return True  # ocupado agora (enviando/respondendo) = conectado
        try:
            if not self.driver:
                return False
            fim = time.time() + esperar
            while True:
                if self._logado_agora():
                    return True
                try:
                    if self.driver.find_elements("css selector", SEL["qr"]):
                        break  # pediu QR de novo: deslogou de verdade
                except Exception:  # noqa: BLE001 - Chrome fechado
                    self.driver = None
                    return False
                if time.time() >= fim:
                    break
                time.sleep(1)
            return False  # sem print da tela: a queda fica no log e no Histórico de quedas
        finally:
            self.lock.release()

    # ---------- utilidades ----------
    def _esperar(self, css, seg) -> bool:
        fim = time.time() + seg
        while time.time() < fim:
            try:
                if self.driver.find_elements("css selector", css):
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.5)
        return False

    def _texto_dialogo(self) -> str:
        try:
            return " ".join(e.text for e in self.driver.find_elements("css selector", SEL["dialogo"]))
        except Exception:  # noqa: BLE001
            return ""

    # ---------- caixa de mensagem ----------
    def _caixa(self):
        return self.driver.find_element("css selector", SEL["caixa_texto"])

    def _texto_caixa(self) -> str:
        try:
            el = self._caixa()
        except Exception:  # noqa: BLE001
            return ""
        try:
            t = self.driver.execute_script("return arguments[0].innerText || arguments[0].textContent || ''", el) or ""
        except Exception:  # noqa: BLE001
            t = ""
        if not t.strip():
            try:
                t = el.text or ""
            except Exception:  # noqa: BLE001
                t = ""
        return t.replace("\u200b", "").replace("\ufeff", "")

    def _limpar_caixa(self, forcar: bool = False):
        """Apaga o que estiver escrito (nunca deixa rascunho para trás).
        forcar=True apaga mesmo se a leitura da caixa vier vazia (leitura pode falhar)."""
        from selenium.webdriver.common.keys import Keys
        for i in range(4):
            if not self._texto_caixa().strip() and not (forcar and i == 0):
                return
            try:
                caixa = self._caixa()
                caixa.click()
                caixa.send_keys(Keys.CONTROL, "a")
                caixa.send_keys(Keys.BACKSPACE)
                if self._texto_caixa().strip():
                    caixa.send_keys(Keys.CONTROL, "a")
                    caixa.send_keys(Keys.DELETE)
            except Exception:  # noqa: BLE001
                try:
                    self.driver.execute_script(
                        "const el=arguments[0]; el.focus(); document.execCommand('selectAll', false, null);"
                        "document.execCommand('delete', false, null);", self._caixa())
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(0.5)

    def _nao_deixar_rascunho(self):
        """Antes de sair de uma conversa: se o que está na caixa é texto que NÓS colamos e não saiu, apaga.
        (O WhatsApp guarda como rascunho o que fica escrito quando se troca de conversa.)"""
        try:
            texto = self._texto_caixa()
        except Exception:  # noqa: BLE001
            texto = ""
        na_caixa = self._assinatura_texto(texto)
        colado = self._assinatura_texto(self._colado)
        try:
            if colado and (not na_caixa or na_caixa in colado or colado in na_caixa):
                # colamos texto aqui e ele não saiu (ou a leitura falhou): apaga sempre antes de sair
                self._limpar_caixa(forcar=True)
                if self._texto_caixa().strip():
                    self._limpar_caixa()
                na_caixa = self._assinatura_texto(self._texto_caixa())
            if na_caixa and self._aberta_por:
                # sobrou texto na caixa: avisa o motor para resolver esse rascunho já, sem esperar a volta
                self.rascunhos_deixados.add(self._aberta_por)
        except Exception:  # noqa: BLE001
            pass
        self._colado = ""

    def texto_na_caixa(self) -> str:
        """O que está escrito na caixa da conversa aberta (rascunho)."""
        with self.lock:
            return self._texto_caixa()

    def enviar_o_que_esta_na_caixa(self):
        """Envia o rascunho que está na caixa da conversa aberta e confirma que saiu."""
        with self.lock:
            anterior = self._ultima_nossa()
            chave_antes = anterior["chave"] if anterior else ""
            self._clicar_enviar()
            fim = time.time() + 8
            while time.time() < fim and self._texto_caixa().strip():
                time.sleep(0.4)
            if self._texto_caixa().strip():
                raise ErroWhatsApp("O rascunho não saiu (o WhatsApp não aceitou o Enviar).")
            self._esperar_envio(chave_antes)

    def apagar_rascunho(self):
        with self.lock:
            self._limpar_caixa()
            if self._texto_caixa().strip():
                raise ErroWhatsApp("Não consegui apagar o rascunho.")

    @staticmethod
    def _assinatura_texto(t: str) -> str:
        """Só letras e números: compara o que foi colado com o que devia ter sido (ignora emoji/espaços)."""
        return re.sub(r"[\W_]+", "", t or "").lower()

    def _colar(self, texto: str):
        caixa = self._caixa()
        caixa.click()
        self.driver.execute_script(
            """
            const el = arguments[0], txt = arguments[1];
            el.focus();
            const dt = new DataTransfer();
            dt.setData('text/plain', txt);
            el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
            """,
            caixa, texto,
        )
        time.sleep(0.8)

    def _clicar_enviar(self):
        """Clica no botão Enviar (só existe com texto na caixa). Sem ele, aperta Enter."""
        from selenium.webdriver.common.keys import Keys
        ok = self.driver.execute_script(r"""
            const f = document.querySelector('footer');
            if (!f) return false;
            const bs = [...f.querySelectorAll('button, [role=button]')];
            let b = bs.find(x => /^(enviar|send)$/i.test((x.getAttribute('aria-label') || '').trim()));
            if (!b) b = bs.find(x => /(enviar|send)/i.test(x.getAttribute('aria-label') || '')
                                     && !/(áudio|audio|voz|voice|gravar|record)/i.test(x.getAttribute('aria-label') || ''));
            if (!b) {
                const ic = f.querySelector('[data-icon="send"], [data-icon="wds-ic-send-filled"], [data-icon*="send"]');
                if (ic) b = ic.closest('button, [role=button]') || ic;
            }
            if (!b) return false;
            b.click();
            return true;
        """)
        if not ok:
            try:
                caixa = self._caixa()
                caixa.click()
                caixa.send_keys(Keys.ENTER)
            except Exception:  # noqa: BLE001
                from selenium.webdriver.common.action_chains import ActionChains
                ActionChains(self.driver).send_keys(Keys.ENTER).perform()

    def _colar_e_enviar(self, texto: str):
        """Cola o texto, confere que entrou inteiro, clica Enviar e confirma que a mensagem saiu.
        Em qualquer falha apaga o texto da caixa (não deixa rascunho) e levanta ErroWhatsApp."""
        esperado = self._assinatura_texto(texto)
        try:
            anterior = self._ultima_nossa()
            chave_antes = anterior["chave"] if anterior else ""
            self._colado = texto
            # 1) colar e conferir (até 3 vezes)
            for _ in range(3):
                self._limpar_caixa()
                self._colar(texto)
                colado = self._assinatura_texto(self._texto_caixa())
                if colado and (colado == esperado or len(colado) >= 0.95 * len(esperado)):
                    break
            else:
                raise ErroWhatsApp("O texto não entrou inteiro na caixa de mensagem.")
            # 2) enviar e conferir que a caixa esvaziou (até 3 vezes)
            for _ in range(3):
                self._clicar_enviar()
                fim = time.time() + 6
                while time.time() < fim and self._texto_caixa().strip():
                    time.sleep(0.4)
                if not self._texto_caixa().strip():
                    break
            else:
                raise ErroWhatsApp("O WhatsApp não aceitou o Enviar (a mensagem ficou na caixa).")
            self._colado = ""  # saiu da caixa: não é mais rascunho
            # 3) a mensagem nova apareceu na conversa e saiu do reloginho
            self._esperar_envio(chave_antes)
        except ErroWhatsApp:
            self._limpar_caixa(forcar=True)
            raise
        except Exception as e:  # noqa: BLE001 - página mudou no meio
            self._limpar_caixa(forcar=True)
            raise ErroWhatsApp(f"Falha ao enviar: {str(e).splitlines()[0][:120] if str(e) else type(e).__name__}") from e

    # ---------- imagem ----------
    JS_BOTAO_PREVIA = r"""
        // botão Enviar da tela de prévia da imagem (fica FORA do rodapé da conversa)
        const ok = b => b && b.offsetParent !== null && !b.closest('footer');
        for (const b of document.querySelectorAll('[role=button], button')) {
            const a = (b.getAttribute('aria-label') || '').trim();
            if (/^(enviar|send)$/i.test(a) && ok(b)) return b;
        }
        for (const i of document.querySelectorAll('[data-icon="send"], [data-icon="wds-ic-send-filled"], [data-icon*="send"]')) {
            const b = i.closest('[role=button], button') || i;
            if (ok(b)) return b;
        }
        return null;
    """

    def _previa_aberta(self) -> bool:
        try:
            return bool(self.driver.execute_script(self.JS_BOTAO_PREVIA))
        except Exception:  # noqa: BLE001
            return False

    def _esperar_previa(self, aberta: bool, seg: float) -> bool:
        fim = time.time() + seg
        while time.time() < fim:
            if self._previa_aberta() == aberta:
                return True
            time.sleep(0.5)
        return False

    def _fechar_previa(self):
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.common.action_chains import ActionChains
        for _ in range(3):
            if not self._previa_aberta():
                return
            try:
                ActionChains(self.driver).send_keys(Keys.ESCAPE).perform()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.8)

    def _colar_imagem(self, dados_b64: str, nome: str, tipo: str):
        caixa = self._caixa()
        caixa.click()
        self.driver.execute_script("""
            const el = arguments[0]; el.focus();
            const bin = atob(arguments[1]); const u = new Uint8Array(bin.length);
            for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
            const f = new File([u], arguments[2], {type: arguments[3]});
            const dt = new DataTransfer(); dt.items.add(f);
            el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
        """, caixa, dados_b64, nome, tipo)

    def _imagem_pelo_clipe(self, caminho: str):
        """Plano B: botão de anexar (clipe/+) e o campo de arquivo de fotos."""
        css_input = "input[type='file'][accept*='image']"
        if not self.driver.find_elements("css selector", css_input):
            self.driver.execute_script(r"""
                const f = document.querySelector('footer'); if (!f) return;
                const b = [...f.querySelectorAll('[role=button], button')].find(x =>
                    /anexar|attach/i.test(x.getAttribute('aria-label') || x.getAttribute('title') || '') ||
                    x.querySelector('[data-icon*="plus"], [data-icon*="clip"], [data-icon*="attach"]'));
                if (b) b.click();
            """)
            time.sleep(1.2)
        campos = self.driver.find_elements("css selector", css_input)
        if not campos:
            raise ErroWhatsApp("Não achei onde anexar a imagem no WhatsApp Web.")
        campos[0].send_keys(caminho)

    def _enviar_imagem(self, caminho: str):
        """Manda uma imagem (sem legenda) na conversa aberta e espera sair do reloginho."""
        import base64
        import mimetypes
        from pathlib import Path
        p = Path(caminho)
        if not p.is_file():
            raise ErroWhatsApp(f"Imagem não encontrada: {p.name}")
        if p.stat().st_size > 15 * 1024 * 1024:
            raise ErroWhatsApp("Imagem grande demais (máximo 15 MB).")
        tipo = mimetypes.guess_type(p.name)[0] or "image/jpeg"
        try:
            self._limpar_caixa()
            self._colar_imagem(base64.b64encode(p.read_bytes()).decode("ascii"), p.name, tipo)
            if not self._esperar_previa(True, 8):
                self._imagem_pelo_clipe(str(p.resolve()))
                if not self._esperar_previa(True, 15):
                    raise ErroWhatsApp("A prévia da imagem não abriu.")
            time.sleep(1.0)
            self.driver.execute_script(f"const b = (() => {{ {self.JS_BOTAO_PREVIA} }})(); if (b) b.click();")
            if not self._esperar_previa(False, 20):
                raise ErroWhatsApp("O WhatsApp não aceitou o Enviar da imagem.")
            # espera a imagem sair do reloginho (últimas mensagens sem ícone de pendente)
            fim = time.time() + 60
            while time.time() < fim:
                pendente = self.driver.execute_script(r"""
                    const rows = [...document.querySelectorAll('#main [role=row]')].slice(-3);
                    return rows.some(r => r.querySelector('[data-icon="msg-time"], [data-icon*="clock"]'));
                """)
                if not pendente:
                    return
                time.sleep(1.0)
            raise ErroWhatsApp("A imagem ficou com o reloginho (sem internet?).")
        except ErroWhatsApp:
            self._fechar_previa()
            raise
        except Exception as e:  # noqa: BLE001
            self._fechar_previa()
            raise ErroWhatsApp(f"Falha ao mandar a imagem: {str(e).splitlines()[0][:100] if str(e) else type(e).__name__}") from e

    def _imagem_antes(self, tel: str, imagem: str):
        """Manda a imagem antes do texto. Se falhar, avisa no log e o texto vai mesmo assim."""
        if not imagem:
            return
        chave = (tel, imagem)
        if chave in self._imagens_ok:
            return  # já foi nesta sessão (ex.: o texto falhou e está tentando de novo)
        try:
            self._enviar_imagem(imagem)
            self._imagens_ok.add(chave)
        except ErroWhatsApp as e:
            self.log(f"🖼 Imagem não foi para {tel} ({e}); mando só o texto.")

    def mensagens_da_aberta(self) -> list[dict]:
        """Mensagens da conversa aberta, em ordem: [{'dir': 'in'|'out'|'?', 'texto', 'erro', 'pendente'}]."""
        return self.driver.execute_script(JS_MENSAGENS) or []

    def _ultima_nossa(self):
        nossas = [m for m in self.mensagens_da_aberta() if m["dir"] == "out"]
        return nossas[-1] if nossas else None

    def _esperar_envio(self, chave_antes: str, seg=30):
        """Espera a NOSSA mensagem nova aparecer na conversa e sair do reloginho."""
        time.sleep(1.0)
        fim = time.time() + seg
        while time.time() < fim:
            ultima = self._ultima_nossa()
            if ultima and ultima["chave"] != chave_antes:  # é a mensagem que acabamos de mandar
                if ultima["erro"]:
                    raise ErroWhatsApp("O WhatsApp não entregou a mensagem (aparece 'Ocorreu um erro').")
                if not ultima["pendente"]:
                    try:
                        import sistema
                        sistema.marcar_online()
                    except Exception:  # noqa: BLE001
                        pass
                    return
            time.sleep(0.7)
        raise ErroWhatsApp("A mensagem não saiu ou ficou com o reloginho (sem internet no celular/PC?).")

    def _abrir_conversa(self, tel: str) -> str:
        """Abre a conversa com o número. Devolve 'ok' ou 'sem_whatsapp'."""
        self._nao_deixar_rascunho()
        self._aberta_por = ""
        self.driver.get(f"https://web.whatsapp.com/send?phone={urllib.parse.quote(tel)}")
        fim = time.time() + 45
        import telefone
        alvo = telefone.normalizar(tel)
        while time.time() < fim:
            if self.driver.find_elements("css selector", SEL["caixa_texto"]):
                # espera até 6 s o topo mostrar o número certo (contato salvo com nome não tem número no topo)
                limite = time.time() + 6
                while time.time() < limite:
                    aberta = telefone.normalizar(self.tel_da_aberta())
                    if not aberta or aberta == alvo:
                        break
                    time.sleep(0.5)
                time.sleep(2.0)  # deixa a página assentar: colar cedo demais perde o texto ou o Enter
                self._aberta_por = alvo
                return "ok"
            d = self._texto_dialogo().lower()
            if "inválido" in d or "invalido" in d or "invalid" in d or "não está no whatsapp" in d:
                return "sem_whatsapp"
            time.sleep(0.7)
        raise ErroWhatsApp("A conversa não abriu (WhatsApp lento ou desconectado).")

    # ---------- ações ----------
    def convite_anterior(self, dias: int = 15) -> str:
        """Na conversa ABERTA: data/hora ('dd/mm/aaaa HH:MM') do último convite de entrevista que NÓS mandamos
        nos últimos `dias` dias, ou '' se não houver. É a proteção final contra convite repetido: vale mesmo se
        a planilha não souber (outra instalação, outro PC, planilha nova, número importado de novo)."""
        self._esperar(SEL["msg_com_remetente"], 4)
        limite = time.time() - dias * 86400
        achado = ""
        for m in self.mensagens_da_aberta():
            if m["dir"] != "out" or not m.get("quando") or m.get("erro"):
                continue  # mensagem com "Ocorreu um erro" não chegou; com reloginho AINDA conta (vai sair)
            texto = (m.get("texto") or "").lower()
            if "entrevista" not in texto and "confirmo presen" not in texto:
                continue
            quando = _quando_para_data(m["quando"])
            try:
                recente = bool(quando) and time.mktime(time.strptime(quando, "%d/%m/%Y %H:%M")) >= limite
            except (ValueError, OverflowError):
                # data em formato que não entendi (ex.: WhatsApp em inglês, mês/dia trocados):
                # na dúvida, considera que JÁ convidou — nunca repetir é mais importante
                recente, quando = True, m["quando"]
            if recente:
                achado = quando  # fica com o mais recente
        return achado

    def enviar(self, tel: str, texto: str, nao_repetir_dias: int = 15, imagem: str | list = "") -> str:
        """Envia o convite. Devolve 'ok', 'sem_whatsapp' ou 'ja_contatado' (já existe convite nosso na conversa
        nos últimos `nao_repetir_dias` dias — NÃO envia; a data fica em self.ultimo_convite_em).
        Levanta ErroWhatsApp."""
        with self.lock:
            if not self.conectado():
                raise ErroWhatsApp("WhatsApp desconectado.")
            r = self._abrir_conversa(tel)
            if r != "ok":
                return r
            self.ultimo_convite_em = ""
            if nao_repetir_dias:
                anterior = self.convite_anterior(nao_repetir_dias)
                if anterior:
                    self.ultimo_convite_em = anterior
                    self._limpar_caixa()
                    return "ja_contatado"
            for img in _lista(imagem):
                self._imagem_antes(tel, img)
            self._colar_e_enviar(texto)
            return "ok"

    def abrir_conversa(self, tel: str) -> str:
        """Abre a conversa pelo número (quando ela não está visível na lista). 'ok' ou 'sem_whatsapp'."""
        with self.lock:
            return self._abrir_conversa(tel)

    def numero_do_contato(self, chave: str, tel_candidato: str) -> str:
        """Cartão de contato que o candidato mandou (mensagem `chave` na conversa ABERTA): clica em "Conversar"
        para o WhatsApp abrir a conversa do indicado e lê o número no topo. Não envia nada.
        Depois volta para a conversa do candidato. Devolve o número ou '' (não deu: a equipe confere)."""
        import telefone
        with self.lock:
            achou = self.driver.execute_script(r"""
const chave = arguments[0];
const rows = [...document.querySelectorAll('#main div[role="row"]')];
const r = rows.find(x => { const p = x.querySelector('[data-pre-plain-text]'); const id = x.querySelector('[data-id]');
  return ((p ? p.getAttribute('data-pre-plain-text') : '') + '|' + (id ? id.getAttribute('data-id') : '')) === chave; });
if (!r) return false;
const b = [...r.querySelectorAll('button, div[role="button"]')]
  .find(x => /^(conversar|mensagem|enviar mensagem|message)$/i.test((x.innerText || x.getAttribute('aria-label') || '').trim()));
if (!b) return false;
b.click(); return true;""", chave)
            if not achou:
                return ""
            alvo = telefone.normalizar(tel_candidato)
            numero = ""
            fim = time.time() + 8
            while time.time() < fim:
                time.sleep(0.6)
                aberto = telefone.normalizar(self.tel_da_aberta())
                if aberto and aberto != alvo:
                    numero = aberto if telefone.eh_celular(aberto) else ""
                    break
            try:  # fecha janela que tenha aberto (ex.: escolher número) e volta para o candidato
                from selenium.webdriver.common.keys import Keys
                self.driver.find_element("tag name", "body").send_keys(Keys.ESCAPE)
            except Exception:  # noqa: BLE001
                pass
            if telefone.normalizar(self.tel_da_aberta()) != alvo:
                self._abrir_conversa(tel_candidato)
            return numero

    def tel_da_aberta(self) -> str:
        """Dígitos do título da conversa aberta (ex.: '558199927862')."""
        titulo = self.driver.execute_script(
            r"const h=document.querySelector('#main header'); return h ? h.innerText.split(/\r?\n/)[0] : ''") or ""
        return re.sub(r"\D", "", titulo)

    def responder_aberta(self, texto: str, tel_esperado: str | None = None, imagem: str | list = ""):
        """Responde na conversa aberta. Com tel_esperado, confere antes se é a conversa certa."""
        with self.lock:
            if tel_esperado:
                import telefone
                aberta = telefone.normalizar(self.tel_da_aberta())
                esperado = telefone.normalizar(tel_esperado)
                # contato salvo com NOME no celular: o topo não tem número; vale se abrimos pelo número dele
                if aberta != esperado and not (not aberta and self._aberta_por == esperado):
                    raise ErroWhatsApp(f"Conversa aberta ({aberta or 'contato com nome'}) não é a do candidato "
                                       f"({tel_esperado}); não respondi.")
            imagens = _lista(imagem)
            for img in imagens:
                if texto.strip():  # resposta com texto: foto que falha só avisa, o texto vai
                    self._imagem_antes(tel_esperado or "", img)
                else:
                    self._enviar_imagem(img)  # só imagem: se falhar, mostra o erro
            if texto.strip():
                self._colar_e_enviar(texto)

    def nao_lidas(self) -> list[tuple[object, str]]:
        """Conversas não lidas da lista lateral: [(elemento, título)]."""
        with self.lock:
            saida = []
            for item in self.driver.find_elements("css selector", SEL["lista_conversas"]):
                try:
                    if not item.find_elements("css selector", SEL["nao_lida"]):
                        continue
                    tit = item.find_elements("css selector", SEL["titulo_na_lista"])
                    titulo = tit[0].get_attribute("title") if tit else item.text.split("\n")[0]
                    saida.append((item, titulo or ""))
                except Exception:  # noqa: BLE001 - lista mudou enquanto lia
                    continue
            return saida

    def conversas_visiveis(self) -> list[dict]:
        """[{'el', 'titulo', 'assinatura', 'nao_lida'}] das conversas visíveis na lista lateral."""
        with self.lock:
            try:
                return self.driver.execute_script(JS_LISTA) or []
            except Exception:  # noqa: BLE001 - lista sendo redesenhada
                return []

    def conversas_todas(self, telas: int = 6) -> list[dict]:
        """Rola a lista lateral (até `telas` telas) e junta as conversas, para achar quem ficou fora de vista.
        Os elementos das telas de baixo somem quando a lista volta ao topo: abra essas pelo número."""
        with self.lock:
            vistas, saida = set(), []
            try:
                self.driver.execute_script("const p=document.querySelector('#pane-side'); if(p) p.scrollTop=0;")
                time.sleep(0.4)
                for _ in range(telas):
                    for c in self.driver.execute_script(JS_LISTA) or []:
                        if c["titulo"] not in vistas:
                            vistas.add(c["titulo"])
                            saida.append(c)
                    fim = self.driver.execute_script(
                        "const p=document.querySelector('#pane-side'); if(!p) return true;"
                        "const antes=p.scrollTop; p.scrollTop=antes+p.clientHeight*0.9; return p.scrollTop===antes;")
                    if fim:
                        break
                    time.sleep(0.5)
            except Exception:  # noqa: BLE001 - página recarregando
                pass
            finally:
                try:
                    self.driver.execute_script("const p=document.querySelector('#pane-side'); if(p) p.scrollTop=0;")
                    time.sleep(0.3)
                except Exception:  # noqa: BLE001
                    pass
            return saida

    def verificar_envio(self, tel: str, data: str) -> dict:
        """Confere se o convite enviado em `data` (dd/mm/aaaa) está mesmo na conversa.
        Devolve {'ok': bool, 'rascunho': bool, 'motivo': str}. Apaga rascunho que encontrar."""
        with self.lock:
            r = self._abrir_conversa(tel)
            if r != "ok":
                return {"ok": False, "rascunho": False, "motivo": "número sem WhatsApp" if r == "sem_whatsapp" else r}
            self._esperar(SEL["msg_com_remetente"], 6)
            time.sleep(0.8)
            rascunho = bool(self._texto_caixa().strip())
            if rascunho:
                self._limpar_caixa()
            nossas = [m for m in self.mensagens_da_aberta() if m["dir"] == "out" and data in (m.get("quando") or "")]
            entregues = [m for m in nossas if not m["erro"] and not m["pendente"]]
            if entregues:
                return {"ok": True, "rascunho": rascunho, "motivo": ""}
            if nossas and nossas[-1]["erro"]:
                motivo = "o WhatsApp mostrou erro na mensagem"
            elif nossas:
                motivo = "a mensagem ficou com o reloginho (não saiu)"
            elif rascunho:
                motivo = "o convite ficou em rascunho"
            else:
                # sem erro, sem reloginho, sem rascunho: só "não achei" — pode ser a conversa que não carregou
                return {"ok": False, "rascunho": False, "certeza": False, "motivo": "não achei o convite na conversa"}
            return {"ok": False, "rascunho": rascunho, "certeza": True, "motivo": motivo}

    def abrir_e_ler(self, tel: str, item=None) -> tuple[list[dict], str]:
        """Abre a conversa (clicando no item da lista, se visível; senão pelo número) e lê as novas."""
        import telefone
        with self.lock:
            if item is not None:
                try:
                    r = self.novas_recebidas(item)
                    # O WhatsApp reaproveita os itens da lista: o clique pode abrir OUTRA conversa.
                    # Só vale se o topo mostra o número certo; senão abre pelo número (sempre certo).
                    if telefone.normalizar(self.tel_da_aberta()) == telefone.normalizar(tel):
                        return r
                except Exception:  # noqa: BLE001 - item sumiu da tela: abre pelo número
                    pass
            if self._abrir_conversa(tel) != "ok":
                return [], ""
            return self.novas_recebidas(None)

    def novas_recebidas(self, item) -> tuple[list[dict], str]:
        """Abre a conversa e devolve (mensagens recebidas depois da nossa última, título da conversa).
        Cada mensagem: {'texto', 'chave'} — a chave identifica a mensagem para não responder duas vezes."""
        with self.lock:
            if item is not None:  # None = a conversa já está aberta
                self._nao_deixar_rascunho()
                self._aberta_por = ""
                item.click()
            if not self._esperar(SEL["msg_com_remetente"], 10):
                return [], ""
            time.sleep(0.8)
            novas = []
            for m in self.mensagens_da_aberta():
                if m["dir"] == "out":
                    novas = []
                elif m["dir"] == "in":
                    novas.append({"texto": m["texto"] or "", "chave": m["chave"],
                                  "contato": bool(m.get("contato")), "contato_txt": m.get("contato_txt") or ""})
            titulo = self.driver.execute_script(
                r"const h=document.querySelector('#main header'); return h ? h.innerText.split(/\r?\n/)[0] : ''") or ""
            return novas, titulo

    def ler_novas_da_aberta(self, item) -> tuple[str, str, int]:
        """Clica na conversa e devolve (telefone do título, texto da última mensagem recebida, quantidade)
        considerando só o que chegou depois da nossa última mensagem. Áudio/figurinha contam na quantidade."""
        with self.lock:
            item.click()
            if not self._esperar(SEL["msg_com_remetente"], 10):
                return "", "", 0
            time.sleep(0.8)
            novas = []
            for m in self.mensagens_da_aberta():
                if m["dir"] == "out":
                    novas = []  # só interessa o que chegou depois da nossa última mensagem
                elif m["dir"] == "in":
                    novas.append(m["texto"] or "")
            titulo = self.driver.execute_script(
                r"const h=document.querySelector('#main header'); return h ? h.innerText.split(/\r?\n/)[0] : ''") or ""
            tel = re.sub(r"\D", "", titulo)
            # decide pela última mensagem com texto (é a intenção mais recente do candidato)
            ultima = next((t for t in reversed(novas) if t.strip()), "")
            return tel, ultima.strip(), len(novas)
