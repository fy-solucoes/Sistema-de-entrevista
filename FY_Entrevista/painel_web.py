"""Site de acompanhamento: abre no navegador de OUTRO PC (ou celular) da mesma rede e mostra, ao vivo,
o envio de convites e o bot — números, aparelhos e o log. Só mostra, não comanda nada.

Segurança: pede usuário/senha (usuário "fy", senha em Configurações). Os telefones aparecem mascarados
(só os 4 últimos dígitos). Não manda nada para a internet: o servidor roda só neste PC, na rede local."""
import base64
import hmac
import json
import re
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

USUARIO = "fy"
RE_FONE = re.compile(r"(?:\+?55[\s-]?)?\(?\d{2}\)?[\s-]?9?\s?\d{4}[\s-]?\d{4}")


def mascarar(texto: str) -> str:
    """'(81) 98542-0866' -> '•••0866': quem olha o site acompanha sem ver o número inteiro."""
    def troca(m):
        dig = re.sub(r"\D", "", m.group(0))
        return "•••" + dig[-4:] if len(dig) >= 8 else m.group(0)
    return RE_FONE.sub(troca, texto or "")


def nova_senha() -> str:
    return f"{secrets.randbelow(10 ** 6):06d}"


def ip_local() -> str:
    """IP deste PC na rede (para montar o link). Não manda nada: só pergunta ao Windows a rota."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


PAGINA = """<!doctype html>
<html lang="pt-br"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FY Entrevista — acompanhamento</title>
<style>
:root{--lar:#FF7A1A;--lar2:#FFE7D6;--preto:#141414;--cinza:#666;--verde:#1B7F3B;--verm:#C0392B}
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,Arial,sans-serif;background:#f6f6f6;color:var(--preto)}
header{background:var(--preto);color:#fff;padding:12px 16px;display:flex;align-items:center;gap:12px;
 border-bottom:4px solid var(--lar)}
.logo{background:var(--lar);font-weight:800;padding:4px 8px;font-size:20px}
h1{font-size:18px;margin:0}#hora{margin-left:auto;font-size:13px;color:#bbb}
main{padding:16px;max-width:1100px;margin:auto}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.card{background:#fff;border-left:5px solid var(--lar);padding:10px 12px}
.card b{display:block;font-size:30px;color:var(--lar)}.card span{font-size:13px;color:var(--cinza)}
h2{font-size:15px;margin:18px 0 8px}
.ap{background:#fff;padding:8px 12px;margin-bottom:6px;display:flex;justify-content:space-between;gap:8px}
.on{color:var(--verde);font-weight:700}.off{color:var(--verm);font-weight:700}
#estado{background:var(--lar2);padding:10px 12px;font-size:14px}
#log{background:#111;color:#eee;font:13px Consolas,monospace;padding:10px;height:420px;overflow:auto;white-space:pre-wrap}
#log .ok{color:#7CDB8A}#log .er{color:#FF8A80}#log .bot{color:#FFC48C}
.erro{color:var(--verm);font-size:13px}
</style></head><body>
<header><span class="logo">FY</span><h1>Acompanhamento do envio</h1><span id="hora">carregando…</span></header>
<main>
<div class="cards" id="cards"></div>
<h2>Agora</h2><div id="estado">…</div>
<h2>Aparelhos</h2><div id="aps"></div>
<h2>O que está acontecendo (atualiza sozinho)</h2><div id="log"></div>
<p class="erro" id="erro"></p>
</main>
<script>
const CARDS=[["hoje","Convites enviados hoje"],["confirmados_hoje","Confirmaram hoje"],["fila","Na fila"],
 ["esperando","Esperando resposta do bot"],["atender","Precisam de você"],["confirmados","Confirmados (total)"],
 ["infojobs_hoje","InfoJobs hoje"],["indeed_hoje","Indeed hoje"],["planilha_hoje","Planilha hoje"],["indicados_hoje","Indicações na fila"]];
function esc(t){return String(t).replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]))}
async function tique(){
 try{
  const r=await fetch("estado.json",{cache:"no-store"}); if(!r.ok) throw new Error("HTTP "+r.status);
  const d=await r.json();
  document.getElementById("cards").innerHTML=CARDS.map(([k,t])=>`<div class="card"><b>${d.numeros[k]??"—"}</b><span>${t}</span></div>`).join("");
  document.getElementById("estado").textContent=d.estado;
  document.getElementById("aps").innerHTML=d.aparelhos.map(a=>`<div class="ap"><span>${esc(a.nome)}</span>`+
   `<span class="${a.aberto?"on":"off"}">${a.aberto?"WhatsApp aberto":"fechado"}</span>`+
   `<span>${a.hoje} enviados hoje</span></div>`).join("")||"<div class='ap'>Nenhum aparelho</div>";
  const box=document.getElementById("log"); const fim=box.scrollTop+box.clientHeight>=box.scrollHeight-20;
  box.innerHTML=d.log.map(l=>{const c=/✓|✅/.test(l)?"ok":/⚠|✗|erro|ERRO/.test(l)?"er":/💬|⏳|🔎/.test(l)?"bot":"";
   return `<div class="${c}">${esc(l)}</div>`}).join("");
  if(fim) box.scrollTop=box.scrollHeight;
  document.getElementById("hora").textContent="Atualizado "+d.hora;
  document.getElementById("erro").textContent="";
 }catch(e){document.getElementById("erro").textContent="Sem contato com o PC do envio ("+e.message+"). Tentando de novo…"}
}
tique(); setInterval(tique,5000);
</script></body></html>"""


class SitePainel:
    """Servidor do site. `fonte()` devolve o dict do estado (chamado a cada pedido, em outra thread)."""

    def __init__(self, fonte, porta: int, senha: str):
        self.fonte, self.porta, self.senha = fonte, int(porta), str(senha)
        self.servidor = None

    def ligar(self):
        site = self

        class Pedido(BaseHTTPRequestHandler):
            def log_message(self, *a):  # sem console no .exe
                pass

            def _autorizado(self) -> bool:
                cab = self.headers.get("Authorization", "")
                if not cab.startswith("Basic "):
                    return False
                try:
                    usuario, _, senha = base64.b64decode(cab[6:]).decode("utf-8").partition(":")
                except (ValueError, UnicodeDecodeError):
                    return False
                return hmac.compare_digest(usuario.lower(), USUARIO) and hmac.compare_digest(senha, site.senha)

            def _responder(self, codigo, corpo: bytes, tipo: str):
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):  # noqa: N802
                if not self._autorizado():
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Basic realm="FY Entrevista", charset="UTF-8"')
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                caminho = self.path.split("?")[0]
                if caminho in ("/", "/index.html"):
                    self._responder(200, PAGINA.encode("utf-8"), "text/html; charset=utf-8")
                elif caminho == "/estado.json":
                    try:
                        dados = site.fonte()
                    except Exception as e:  # noqa: BLE001
                        dados = {"erro": str(e), "numeros": {}, "aparelhos": [], "log": [], "estado": "—", "hora": ""}
                    self._responder(200, json.dumps(dados, ensure_ascii=False).encode("utf-8"),
                                    "application/json; charset=utf-8")
                else:
                    self._responder(404, b"", "text/plain")

        self.servidor = ThreadingHTTPServer(("0.0.0.0", self.porta), Pedido)
        self.servidor.daemon_threads = True
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        return self

    def desligar(self):
        if self.servidor is not None:
            try:
                self.servidor.shutdown()
                self.servidor.server_close()
            except Exception:  # noqa: BLE001
                pass
            self.servidor = None

    def link(self) -> str:
        return f"http://{ip_local()}:{self.porta}"
