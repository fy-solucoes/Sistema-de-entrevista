"""Coisas do Windows: internet, notificação, iniciar com o Windows, backup.

Tudo aqui é "à prova de falha": se algo do Windows não funcionar, o programa segue sem quebrar.
"""
import json
import os
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import config

NOME_APP = "FY Entrevista"
CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
SEM_JANELA = 0x08000000  # CREATE_NO_WINDOW


# ---------------- internet ----------------
_prova_online = {"t": 0.0}


def marcar_online():
    """Uma mensagem acabou de sair pelo WhatsApp: prova de que há internet (vale 2 min)."""
    _prova_online["t"] = time.time()


def internet_ok(timeout: float = 4.0) -> bool:
    """True se dá para falar com o WhatsApp (ou, no mínimo, com a internet).
    Funciona também em rede com proxy/firewall (empresa), onde a conexão direta é bloqueada
    mas o Chrome navega normalmente."""
    agora = time.time()
    if agora - _prova_online["t"] < 120 or agora - _prova_online.get("teste", 0) < 20:
        return True
    for host, porta in (("web.whatsapp.com", 443), ("8.8.8.8", 53), ("1.1.1.1", 53)):
        try:
            with socket.create_connection((host, porta), timeout=timeout):
                _prova_online["teste"] = time.time()
                return True
        except OSError:
            continue
    # rede com proxy: pergunta pelo mesmo caminho que o Windows/Chrome usa
    try:
        import urllib.request
        req = urllib.request.Request("https://web.whatsapp.com/", method="HEAD",
                                     headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout + 2):
            _prova_online["teste"] = time.time()
            return True
    except urllib.error.HTTPError:
        _prova_online["teste"] = time.time()
        return True  # o servidor respondeu (mesmo com erro HTTP): há internet
    except Exception:  # noqa: BLE001
        pass
    return False


# ---------------- notificação do Windows ----------------
_ultimas: dict[str, float] = {}

_PS_TOAST = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$t = [System.Security.SecurityElement]::Escape($env:FY_TITULO)
$m = [System.Security.SecurityElement]::Escape($env:FY_TEXTO)
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$t</text><text>$m</text></binding></visual></toast>")
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
"""


def notificar(titulo: str, texto: str, chave: str | None = None, intervalo_min: float = 0) -> bool:
    """Mostra uma notificação do Windows (canto da tela). Com `chave` + `intervalo_min`, não repete a
    mesma notificação antes desse tempo. Devolve True se mandou."""
    agora = time.time()
    if chave and intervalo_min and agora - _ultimas.get(chave, 0) < intervalo_min * 60:
        return False
    if chave:
        _ultimas[chave] = agora
    if sys.platform != "win32":
        return False
    try:
        env = dict(os.environ, FY_TITULO=titulo[:120], FY_TEXTO=texto[:400])
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", _PS_TOAST],
                         env=env, creationflags=SEM_JANELA, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# ---------------- iniciar com o Windows ----------------
def comando_iniciar() -> str:
    """Comando que o Windows roda ao ligar: o .exe (ou o Python, rodando pelo código) em modo minimizado."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimizado'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" "{config.PASTA / "main.py"}" --minimizado'


def iniciar_com_windows(ativar: bool) -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0, winreg.KEY_SET_VALUE) as k:
            if ativar:
                winreg.SetValueEx(k, NOME_APP, 0, winreg.REG_SZ, comando_iniciar())
            else:
                try:
                    winreg.DeleteValue(k, NOME_APP)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def inicia_com_windows() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN) as k:
            valor, _ = winreg.QueryValueEx(k, NOME_APP)
            return bool(valor)
    except OSError:
        return False


# ---------------- backup ----------------
# O que vai no backup: tudo que é da empresa. NÃO vai o login do WhatsApp (perfil_whatsapp): em outro PC lê-se o QR.
ITENS_BACKUP = ("candidatos", "textos", "relatorios", "config_entrevista.json")


def fazer_backup(destino: str | Path) -> Path:
    destino = Path(destino)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for item in ITENS_BACKUP:
            p = config.PASTA / item
            if p.is_file() and p.name == config.ARQUIVO.name:
                try:  # chave da IA, senha do site e acesso à nuvem não vão no backup
                    dados = json.loads(p.read_text(encoding="utf-8"))
                    for segredo in ("gemini_chave", "site_senha", "nuvem_senha", "nuvem_chave"):
                        dados.pop(segredo, None)
                    z.writestr(item, json.dumps(dados, ensure_ascii=False, indent=2))
                except (OSError, ValueError):
                    pass
            elif p.is_file():
                z.write(p, item)
            elif p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file() and not f.name.endswith(".tmp"):
                        z.write(f, f.relative_to(config.PASTA).as_posix())
    return destino


def restaurar_backup(origem: str | Path) -> list[str]:
    """Extrai o backup na pasta do programa. Só aceita os itens conhecidos (nada fora da pasta)."""
    restaurados = []
    with zipfile.ZipFile(origem) as z:
        for nome in z.namelist():
            raiz = nome.split("/")[0]
            if raiz not in ITENS_BACKUP or ".." in Path(nome).parts or Path(nome).is_absolute():
                continue
            alvo = config.PASTA / nome
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with z.open(nome) as src, open(alvo, "wb") as dst:
                dst.write(src.read())
            restaurados.append(nome)
    return restaurados


def apagar_prints_antigos() -> int:
    """Apaga os prints de tela que as versões antigas salvavam quando o WhatsApp desconectava
    (relatorios/desconectado_*.png). Não mexe em mais nada. Devolve quantos apagou."""
    n = 0
    try:
        for arq in config.PASTA_RELATORIOS.glob("desconectado_*.png"):
            try:
                arq.unlink()
                n += 1
            except OSError:
                pass
    except OSError:
        pass
    return n
