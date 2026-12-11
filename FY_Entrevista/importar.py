"""Extração de candidatos: planilha (só a coluna Numero é obrigatória), lista de números colada,
ou página de candidatos do InfoJobs e do Indeed (área da empresa).

Duas formas:
  1. Colar o texto da página de candidatos (Ctrl+A, Ctrl+C na página -> Ctrl+V no programa).
     Funciona com InfoJobs e Indeed: o leitor procura telefones e pega o nome logo acima.
  2. Abrir o arquivo exportado (CSV ou XLSX). O Indeed tem "Exportar candidatos" na lista;
     o InfoJobs permite baixar a lista em Excel. As colunas de nome/telefone/cidade são
     reconhecidas pelo título.

Cada candidato devolvido é {'nome', 'telefone', 'origem', 'cidade', 'motivo'}.
'motivo' vazio = pode entrar na lista; preenchido = vai para "Revisar" (não é adicionado).
"""
import csv
import io
import re
import unicodedata
from pathlib import Path

import telefone

RE_UF_FIM = re.compile(r"[-/,]\s*([A-Z]{2})\s*$")
PALAVRAS_RUIDO = {
    "inscrito", "inscrita", "candidatura", "adequacao", "adequação", "telefone", "celular",
    "e-mail", "email", "cidade", "ver", "curriculo", "currículo", "perfil", "mensagem",
    "status", "aprovado", "reprovado", "novo", "candidatos", "vaga", "filtrar", "ordenar",
    "selecionar", "experiencia", "experiência", "anos", "meses", "salario", "salário",
    "pretensao", "pretensão", "indeed", "infojobs", "visualizado", "entrevista", "contato",
}
CANCELADO = re.compile(r"candidatura cancelada|retirou a candidatura|withdrawn|desistiu", re.I)


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def nome_bonito(nome: str) -> str:
    minusc = {"da", "de", "do", "das", "dos", "e"}
    partes = [p for p in re.split(r"\s+", nome.strip()) if p]
    return " ".join(p.lower() if p.lower() in minusc and i else p.capitalize() for i, p in enumerate(partes))


def parece_nome(linha: str) -> bool:
    s = linha.strip()
    if not 4 <= len(s) <= 60 or any(ch.isdigit() for ch in s) or ":" in s or "@" in s:
        return False
    palavras = s.split()
    if not 2 <= len(palavras) <= 7:
        return False
    if any(_sem_acento(p.lower()).strip(".,") in {_sem_acento(r) for r in PALAVRAS_RUIDO} for p in palavras):
        return False
    letras = sum(ch.isalpha() or ch in " '-." for ch in s)
    return letras / len(s) > 0.95


def _uf(linha: str) -> str:
    m = RE_UF_FIM.search(linha.strip())
    return m.group(1) if m else ""


def _avaliar(c: dict, ufs_aceitas: list[str]) -> dict:
    motivos = []
    if not c["telefone"]:
        motivos.append("sem telefone")
    if c.get("cancelado"):
        motivos.append("candidatura cancelada")
    uf = _uf(c.get("cidade", "")) if c.get("cidade") else ""
    if ufs_aceitas and uf and uf not in ufs_aceitas:
        motivos.append(f"mora fora ({c['cidade']}); a entrevista é presencial")
    c["motivo"] = "; ".join(motivos)
    c.pop("cancelado", None)
    return c


def de_texto(texto: str, origem: str, ddd_padrao: str = "81", ufs_aceitas=None) -> list[dict]:
    """Lê o texto colado: página de candidatos (InfoJobs/Indeed) OU uma lista simples de números
    (um por linha, ou separados por vírgula/espaço, como vem do Excel)."""
    ufs_aceitas = ufs_aceitas or []
    linhas = [l.rstrip() for l in (texto or "").splitlines()]
    cheias = [l.strip() for l in linhas if l.strip()]
    so_numeros = [l for l in cheias if re.fullmatch(r"[\d\s()+.,;\-/]+", l) and telefone.achar_telefones(l, ddd_padrao)]
    if cheias and len(so_numeros) >= 0.6 * len(cheias):  # é uma lista de números
        return _deduplicar([{"nome": "", "telefone": t, "origem": origem, "cidade": "", "motivo": ""}
                            for l in so_numeros for t in telefone.achar_telefones(l, ddd_padrao)])
    candidatos: list[dict] = []
    atual = None  # candidato cujo nome já apareceu e ainda espera telefone/cidade

    for linha in linhas:
        s = linha.strip()
        if not s:
            continue
        if parece_nome(s) and not _uf(s):
            if atual and not atual["telefone"]:
                candidatos.append(atual)  # ficou sem telefone: vai para revisar
            atual = {"nome": nome_bonito(s), "telefone": "", "origem": origem, "cidade": "", "cancelado": False}
            continue
        if atual is None:
            continue
        if CANCELADO.search(s):
            atual["cancelado"] = True
        if _uf(s) and not atual["cidade"] and not telefone.achar_telefones(s, ddd_padrao):
            atual["cidade"] = s
        tels = telefone.achar_telefones(s, ddd_padrao)
        if tels and not atual["telefone"]:
            atual["telefone"] = tels[0]
            candidatos.append(atual)
            # o mesmo candidato pode ter cidade/cancelamento depois do telefone: mantém referência
            continue
    if atual and not atual["telefone"] and atual not in candidatos:
        candidatos.append(atual)
    return _deduplicar([_avaliar(c, ufs_aceitas) for c in candidatos])


def _achar_coluna(cabecalho: list[str], *chaves) -> int:
    norm = [_sem_acento(c or "").lower().strip() for c in cabecalho]
    for chave in chaves:
        for i, c in enumerate(norm):
            if chave in c:
                return i
    return -1


def _celula(c) -> str:
    """Excel guarda 81999991111 como número (às vezes 81999991111.0): vira texto sem o '.0'."""
    if c is None:
        return ""
    if isinstance(c, float) and c.is_integer():
        return str(int(c))
    return str(c)


def de_tabela(linhas: list[list[str]], origem: str, ddd_padrao: str = "81", ufs_aceitas=None) -> list[dict]:
    """Só a coluna do número é obrigatória (título 'Numero', 'Telefone', 'Celular', 'WhatsApp'...).
    Nome e cidade são opcionais. Sem nenhum título reconhecido, pega todo telefone que achar."""
    linhas = [[_celula(c) for c in row] for row in linhas if row]
    if not linhas:
        return []
    cab = linhas[0]
    i_tel = _achar_coluna(cab, "numero", "telefone", "celular", "whatsapp", "phone", "fone", "contato", "cel")
    if i_tel < 0:  # sem cabeçalho: qualquer telefone em qualquer célula
        texto = "\n".join(" ".join(r) for r in linhas)
        return _deduplicar([{"nome": "", "telefone": t, "origem": origem, "cidade": "", "motivo": ""}
                            for t in telefone.achar_telefones(texto, ddd_padrao)])
    i_nome = _achar_coluna(cab, "nome", "name", "candidato")
    i_cid = _achar_coluna(cab, "cidade", "localiza", "location", "city")
    i_st = _achar_coluna(cab, "status", "situa")
    saida = []
    for row in linhas[1:]:
        get = lambda i: row[i].strip() if 0 <= i < len(row) else ""  # noqa: E731
        if not get(i_tel):
            continue
        tels = telefone.achar_telefones(get(i_tel), ddd_padrao) or [telefone.normalizar(get(i_tel), ddd_padrao)]
        c = {
            "nome": nome_bonito(get(i_nome)) if i_nome >= 0 else "",
            "telefone": tels[0] if tels and tels[0] else "",
            "origem": origem,
            "cidade": get(i_cid),
            "cancelado": bool(CANCELADO.search(get(i_st))),
        }
        saida.append(_avaliar(c, ufs_aceitas or []))
    return _deduplicar(saida)


def de_arquivo(caminho: str, origem: str, ddd_padrao: str = "81", ufs_aceitas=None) -> list[dict]:
    p = Path(caminho)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        linhas = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
    else:
        bruto = p.read_bytes()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                txt = bruto.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialeto = csv.Sniffer().sniff(txt[:4096], delimiters=",;\t")
        except csv.Error:
            dialeto = csv.excel
        linhas = list(csv.reader(io.StringIO(txt), dialeto))
    return de_tabela(linhas, origem, ddd_padrao, ufs_aceitas)


def _deduplicar(cands: list[dict]) -> list[dict]:
    vistos, saida = set(), []
    for c in cands:
        if c["telefone"]:
            if c["telefone"] in vistos:
                continue
            vistos.add(c["telefone"])
        saida.append(c)
    return saida
