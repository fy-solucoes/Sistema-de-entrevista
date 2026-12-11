"""Nuvem do dashboard do RH (Supabase): a cada ~5 min manda só o que mudou na planilha.

O que sobe (mínimo para os gráficos do Eduardo):
  id = HMAC do telefone (nunca o telefone), primeiro nome, 4 últimos dígitos, origem, status, aparelho,
  data do convite, se respondeu, data da entrevista; estado dos aparelhos e histórico de quedas;
  presença (Veio/Faltou).
O que NUNCA sobe: telefone inteiro, texto de conversa, OBS, perfil do WhatsApp.

Fala com o Supabase por urllib (sem biblioteca nova), chamando só a função ent_sincronizar
com a senha de sincronização. Sem internet ou com erro: anota a situação e tenta na próxima volta,
nunca atrapalha o envio nem o bot.

Presença (Veio/Faltou) pode ser marcada no app (aba Controle) ou no dashboard: vale a mais recente.
Fica em candidatos/presenca.json (por telefone, só no PC).
"""
import hashlib
import hmac
import json
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

import config
import telefone

INTERVALO = 300            # segundos entre uma sincronização e outra
LOTE = 500                 # candidatos por chamada
RESPONDEU = {"CONFIRMADO", "REAGENDAR", "ATENDER", "ATENDIDO", "SEM_INTERESSE"}
NAO_SOBE = {"", "NOVO", "REMOVIDO", "REPETIDO"}   # fila e removidos não interessam ao dashboard
VALORES = ("VEIO", "FALTOU", "")


# ---------------- conversões ----------------
def id_candidato(tel: str, segredo: str) -> str:
    """32 hex do HMAC-SHA256: o mesmo telefone dá sempre o mesmo id, mas não dá para voltar ao número."""
    return hmac.new(segredo.encode(), tel.encode(), hashlib.sha256).hexdigest()[:32]


def para_iso(txt: str) -> str | None:
    """'10/12/2026 14:30' (hora do PC) -> '2026-12-10T14:30:00-03:00'."""
    txt = (txt or "").strip()
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(txt, fmt).astimezone().isoformat(timespec="seconds")
        except ValueError:
            continue
    return None


def para_data(txt: str) -> str | None:
    """'10/12/2026' (ou com hora) -> '2026-12-10'."""
    try:
        return datetime.strptime((txt or "").strip()[:10], "%d/%m/%Y").strftime("%Y-%m-%d")
    except ValueError:
        return None


def primeiro_nome(nome: str) -> str:
    p = (nome or "").strip().split()
    return p[0].title()[:40] if p else ""


def origem(txt: str) -> str:
    try:
        import aba_relatorio
        return aba_relatorio.nome_origem(txt)
    except Exception:  # noqa: BLE001
        return (txt or "").strip()[:40]


def registro(d: dict, cfg: dict, segredo: str) -> dict | None:
    """Linha da planilha -> registro mínimo para a nuvem (ou None se não deve subir)."""
    status = (d.get("STATUS") or "").strip().upper()
    tel = telefone.normalizar(d.get("TELEFONE", ""), cfg.get("ddd_padrao", "81"))
    if not tel or status in NAO_SOBE:
        return None
    return {
        "id": id_candidato(tel, segredo),
        "primeiro_nome": primeiro_nome(d.get("NOME", "")),
        "fone_final": tel[-4:],
        "origem": origem(d.get("ORIGEM", "")),
        "status": status,
        "aparelho": (d.get("APARELHO") or "").strip(),
        "enviado_em": para_iso(d.get("ENVIADO_EM", "")),
        "respondeu": status in RESPONDEU,
        "data_entrevista": para_data(d.get("DATA_ENTREVISTA", "")),
    }


def assinatura(reg: dict) -> str:
    return hashlib.sha1(json.dumps(reg, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def mudados(regs: list[dict], enviados: dict) -> list[dict]:
    """Só os registros novos ou diferentes do que já subiu."""
    return [r for r in regs if enviados.get(r["id"]) != assinatura(r)]


def nova_senha() -> str:
    return secrets.token_urlsafe(24)


# ---------------- arquivos JSON pequenos ----------------
def _ler(nome: str) -> dict:
    try:
        return json.loads(config.caminho(nome).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar(nome: str, dados: dict):
    arq = config.caminho(nome)
    try:
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(arq)
    except OSError:
        pass


class Presencas:
    """Veio/Faltou por telefone normalizado. {'tel': {'valor', 'marcado_em', 'subiu'}}"""
    ARQ = "candidatos/presenca.json"

    def __init__(self):
        self._lock = threading.Lock()
        self.dados: dict = _ler(self.ARQ)

    def valor(self, tel: str) -> str:
        return self.dados.get(tel, {}).get("valor", "")

    def marcar(self, tel: str, valor: str, quando: str | None = None, subiu: bool = False) -> bool:
        if not tel or valor not in VALORES:
            return False
        with self._lock:
            self.dados[tel] = {"valor": valor, "subiu": subiu,
                               "marcado_em": quando or datetime.now().astimezone().isoformat(timespec="seconds")}
            _gravar(self.ARQ, self.dados)
        return True

    def pendentes(self, segredo: str) -> list[dict]:
        return [{"id": id_candidato(t, segredo), "valor": v["valor"], "marcado_em": v["marcado_em"]}
                for t, v in self.dados.items() if not v.get("subiu")]

    def marcar_subidas(self, ids: set, segredo: str):
        with self._lock:
            for t, v in self.dados.items():
                if id_candidato(t, segredo) in ids:
                    v["subiu"] = True
            _gravar(self.ARQ, self.dados)

    def aplicar_remotas(self, remotas: list[dict], tel_por_id: dict) -> int:
        """Presenças marcadas no dashboard: valem se forem mais novas que a do PC."""
        n = 0
        for r in remotas or []:
            tel = tel_por_id.get(r.get("id"))
            valor = r.get("valor") or ""
            if not tel or valor not in VALORES:
                continue
            local = self.dados.get(tel)
            if local and _instante(local.get("marcado_em")) >= _instante(r.get("marcado_em")):
                continue
            self.marcar(tel, valor, r.get("marcado_em"), subiu=True)
            n += 1
        return n


def _instante(iso: str | None) -> float:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


# ---------------- HTTP ----------------
class ErroNuvem(Exception):
    pass


def chamar(url: str, chave: str, corpo: dict, timeout: float = 20) -> dict:
    """POST {url}/rest/v1/rpc/ent_sincronizar. Levanta ErroNuvem com mensagem curta."""
    alvo = url.rstrip("/") + "/rest/v1/rpc/ent_sincronizar"
    if not alvo.startswith("https://"):
        raise ErroNuvem("o endereço do Supabase precisa começar com https://")
    req = urllib.request.Request(alvo, data=json.dumps(corpo).encode(), method="POST", headers={
        "apikey": chave, "Authorization": f"Bearer {chave}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("message", "")
        except Exception:  # noqa: BLE001
            msg = ""
        if "senha" in msg:
            raise ErroNuvem("senha de sincronização recusada (confira em Configurações)") from None
        raise ErroNuvem(f"o Supabase respondeu {e.code} {msg[:120]}".strip()) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ErroNuvem(f"sem conexão com a nuvem ({getattr(e, 'reason', e)})") from None
    except ValueError:
        raise ErroNuvem("resposta estranha da nuvem") from None


# ---------------- montar o pacote ----------------
def aparelhos_e_quedas(cfg: dict, linhas: list[dict]) -> tuple[list, list]:
    hist = _ler("candidatos/piloto.json").get("aparelhos", {})
    hoje = datetime.now().strftime("%d/%m/%Y")
    aps, quedas = [], []
    for a in cfg.get("aparelhos", []):
        nome = a.get("nome", "")
        reg = hist.get(nome, {})
        aps.append({"nome": nome, "estado": reg.get("estado", ""), "desde": para_iso(reg.get("desde", "")),
                    "limite_dia": int(a.get("limite_dia", cfg.get("limite_dia", 30)) or 0),
                    "enviados_hoje": sum(1 for d in linhas if d["APARELHO"] == nome
                                         and d["ENVIADO_EM"].startswith(hoje)
                                         and d["STATUS"].upper() != "SEM_WHATSAPP")})
    for nome, reg in hist.items():
        for q in reg.get("quedas", []):
            ini = para_iso(q.get("inicio", ""))
            if ini:
                quedas.append({"aparelho": nome, "inicio": ini, "fim": para_iso(q.get("fim", "")),
                               "motivo": q.get("motivo", ""), "envios_no_dia": q.get("enviados_no_dia")})
    return aps, quedas


class Sincronizador(threading.Thread):
    """Roda em segundo plano enquanto a nuvem estiver ligada. `app` precisa de cfg, planilha, presencas, log."""
    ARQ = "candidatos/nuvem.json"   # assinatura do que já subiu (para mandar só o que mudou)

    def __init__(self, app, intervalo: float = INTERVALO):
        super().__init__(daemon=True)
        self.app = app
        self.intervalo = intervalo
        self.parar = threading.Event()
        self.acordar = threading.Event()
        self.situacao = "Ligando..."
        self.ultima_ok = ""
        self._erro_avisado = ""

    def desligar(self):
        self.parar.set()
        self.acordar.set()

    def agora_ja(self):
        """Sincroniza na próxima chance (ex.: depois de marcar Veio/Faltou)."""
        self.acordar.set()

    def run(self):
        self.parar.wait(5)  # deixa o app terminar de abrir
        while not self.parar.is_set():
            self.uma_vez()
            self.acordar.wait(self.intervalo)
            self.acordar.clear()

    def uma_vez(self) -> bool:
        try:
            n = self._sincronizar()
        except ErroNuvem as e:
            self._falhou(str(e))
            return False
        except Exception as e:  # noqa: BLE001  (nunca derruba o app)
            self._falhou(" ".join(str(e).split())[:160] or e.__class__.__name__)
            return False
        self.ultima_ok = time.strftime("%d/%m %H:%M")
        self.situacao = f"✓ Nuvem atualizada às {time.strftime('%H:%M')}" + (f" ({n} mudança(s))" if n else "")
        if self._erro_avisado:
            self._erro_avisado = ""
            self._log("☁ Nuvem do dashboard voltou a sincronizar.")
        return True

    def _falhou(self, msg: str):
        self.situacao = f"⚠ Nuvem: {msg}" + (f" · última ok {self.ultima_ok}" if self.ultima_ok else "")
        if msg != self._erro_avisado:  # não enche o log com o mesmo erro a cada 5 min
            self._erro_avisado = msg
            self._log(f"☁ Nuvem do dashboard: {msg}. Tento de novo em alguns minutos.")

    def _log(self, msg: str):
        try:
            self.app.log(msg)
        except Exception:  # noqa: BLE001
            pass

    def _sincronizar(self) -> int:
        cfg = self.app.cfg
        url, chave, senha, segredo = (cfg.get(k, "").strip() for k in
                                      ("nuvem_url", "nuvem_chave", "nuvem_senha", "nuvem_segredo"))
        if not (url and chave and senha and segredo):
            raise ErroNuvem("preencha endereço, chave e senha em Configurações")
        linhas = self.app.planilha.linhas(forcar=True)
        regs, tel_por_id = [], {}
        for d in linhas:
            r = registro(d, cfg, segredo)
            if r:
                regs.append(r)
                tel_por_id[r["id"]] = telefone.normalizar(d["TELEFONE"], cfg.get("ddd_padrao", "81"))
        estado = _ler(self.ARQ)
        if estado.get("url") != url:  # projeto novo: manda tudo de novo
            estado = {"url": url, "enviados": {}, "desde": None}
        enviados = estado.setdefault("enviados", {})
        novos = mudados(regs, enviados)
        aps, quedas = aparelhos_e_quedas(cfg, linhas)
        pres = [p for p in self.app.presencas.pendentes(segredo) if p["id"] in tel_por_id]
        lotes = [novos[i:i + LOTE] for i in range(0, len(novos), LOTE)] or [[]]
        resp = {}
        for i, lote in enumerate(lotes):
            corpo = {"p_senha": senha, "p_candidatos": lote, "p_desde": estado.get("desde"),
                     "p_versao": "FY Entrevista",
                     "p_aparelhos": aps if i == 0 else [], "p_quedas": quedas if i == 0 else [],
                     "p_presencas": pres if i == 0 else []}
            resp = chamar(url, chave, corpo)
            for r in lote:
                enviados[r["id"]] = assinatura(r)
            if i == 0:
                self.app.presencas.marcar_subidas({p["id"] for p in pres}, segredo)
                if self.app.presencas.aplicar_remotas(resp.get("presencas", []), tel_por_id):
                    self._log("☁ Presenças marcadas no dashboard chegaram no PC.")
            _gravar(self.ARQ, estado)
        estado["desde"] = resp.get("agora") or estado.get("desde")
        _gravar(self.ARQ, estado)
        return len(novos) + len(pres)


def testar(cfg: dict) -> str:
    """Botão Testar das Configurações: só confere a senha (manda pacote vazio)."""
    try:
        chamar(cfg.get("nuvem_url", "").strip(), cfg.get("nuvem_chave", "").strip(),
               {"p_senha": cfg.get("nuvem_senha", "").strip()}, timeout=15)
    except ErroNuvem as e:
        return f"Não deu certo: {e}."
    return "Tudo certo! O app consegue mandar os dados para o dashboard."

