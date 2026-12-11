"""Normalização de telefones brasileiros para o formato 55DDDNÚMERO."""
import re

_RE_TEL = re.compile(r"(?:\+?55[\s.-]?)?\(?\b(\d{2})\)?[\s.-]?(9?\d{4})[\s.-]?(\d{4})\b")


def normalizar(texto: str, ddd_padrao: str = "11") -> str:
    """Devolve '55' + DDD + número (12 ou 13 dígitos) ou '' se não parecer celular/fixo BR."""
    d = re.sub(r"\D", "", texto or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    if d.startswith("0") and len(d) in (11, 12):  # 0 + DDD + número
        d = d[1:]
    if len(d) in (8, 9):
        d = ddd_padrao + d
    if len(d) not in (10, 11):
        return ""
    ddd, num = d[:2], d[2:]
    if ddd[0] == "0" or ddd[1] == "0":
        return ""
    if len(num) == 8 and num[0] in "6789":  # celular antigo sem o 9
        num = "9" + num
    return "55" + ddd + num


_RE_BLOCO = re.compile(r"\+?\(?\d[\d \t().\-]{6,22}\d")   # sequência de dígitos com separadores
_RE_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")


def eh_celular(tel: str) -> bool:
    """55 + DDD + 9 + 8 dígitos (só celular recebe o convite pelo WhatsApp)."""
    return len(tel) == 13 and tel[4] == "9"


def achar_telefones(texto: str, ddd_padrao: str = "11") -> list[str]:
    """Todos os CELULARES de um texto, na ordem, sem repetir. Aceita 81999991111, 5581999991111,
    +55 81 99999-1111, (81) 99999-1111, 081 99999 1111, 99999-1111 (usa o DDD padrão)..."""
    texto = _RE_CPF.sub(" ", texto or "")
    vistos, saida = set(), []

    def guarda(t):
        if t and eh_celular(t) and t not in vistos:
            vistos.add(t)
            saida.append(t)

    for m in _RE_BLOCO.finditer(texto):
        bloco = m.group()
        t = normalizar(bloco, ddd_padrao)
        if t and eh_celular(t):
            guarda(t)
            continue
        # vários números grudados no mesmo bloco ("81999991111 81988882222"): tenta pedaço por pedaço
        for parte in re.split(r"\s+", bloco.strip()):
            guarda(normalizar(parte, ddd_padrao))
        for m2 in _RE_TEL.finditer(bloco):  # formatos com espaço no meio: "81 99999 1111"
            guarda(normalizar("".join(m2.groups()), ddd_padrao))
    return saida


def bonito(tel: str) -> str:
    """5511987654321 -> (11) 98765-4321"""
    if len(tel) >= 12 and tel.startswith("55"):
        ddd, n = tel[2:4], tel[4:]
        return f"({ddd}) {n[:-4]}-{n[-4:]}"
    return tel
