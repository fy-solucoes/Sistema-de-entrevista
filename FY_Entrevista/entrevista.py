"""Calendário das entrevistas: dias fixos da semana (padrão terça e quinta).

A data do convite é calculada sozinha toda vez que o envio começa: o próximo dia de
entrevista a partir de amanhã (com antecedência mínima configurável).
"""
from datetime import date, datetime, timedelta

DIAS = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"]
NOME_DIA = {
    "segunda": "segunda-feira", "terca": "terça-feira", "quarta": "quarta-feira",
    "quinta": "quinta-feira", "sexta": "sexta-feira", "sabado": "sábado", "domingo": "domingo",
}


def _chave(nome: str) -> str:
    n = nome.strip().lower().replace("ç", "c").replace("á", "a").replace("-feira", "")
    for d in DIAS:
        if n.startswith(d[:3]):
            return d
    raise ValueError(f"Dia da semana desconhecido: {nome}")


def ler_dias(texto_ou_dict) -> dict[str, str]:
    """'terca=09:00, quinta=14:00'  ->  {'terca': '09:00', 'quinta': '14:00'}"""
    if isinstance(texto_ou_dict, dict):
        return {_chave(k): v for k, v in texto_ou_dict.items()}
    saida = {}
    for parte in str(texto_ou_dict).split(","):
        if not parte.strip():
            continue
        dia, _, hora = parte.partition("=")
        saida[_chave(dia)] = (hora or "09:00").strip()
    if not saida:
        raise ValueError("Informe pelo menos um dia de entrevista (ex.: terca=09:00, quinta=09:00).")
    return saida


def dias_para_texto(dias: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in dias.items())


def feriados(cfg: dict) -> set[date]:
    """Datas sem entrevista (feriados marcados pelo botão Feriado da aba Controle)."""
    return {d for d in (ler_data(str(x)) for x in (cfg.get("feriados") or [])) if d}


def proximas(cfg: dict, hoje: date | None = None, quantas: int = 2) -> list[tuple[date, str]]:
    """Próximas datas de entrevista [(data, hora)] a partir de hoje + antecedência."""
    hoje = hoje or date.today()
    dias = ler_dias(cfg.get("dias_entrevista", {"terca": "09:00", "quinta": "09:00"}))
    antecedencia = int(cfg.get("antecedencia_dias", 1))
    livres_nao = feriados(cfg)
    d = hoje + timedelta(days=antecedencia)
    saida = []
    for _ in range(60):
        chave = DIAS[d.weekday()]
        if chave in dias and d not in livres_nao:
            saida.append((d, dias[chave]))
            if len(saida) >= quantas:
                break
        d += timedelta(days=1)
    return saida


def fmt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def ler_data(s: str) -> date | None:
    try:
        return datetime.strptime((s or "").strip()[:10], "%d/%m/%Y").date()
    except ValueError:
        return None


def dados_da_data(cfg: dict, d: date) -> dict:
    """Valores para os textos: data, hora, dia_semana."""
    dias = ler_dias(cfg.get("dias_entrevista", {}))
    chave = DIAS[d.weekday()]
    return {"data": fmt(d), "hora": dias.get(chave, cfg.get("hora", "09:00")), "dia_semana": NOME_DIA[chave]}


def atualizar_cfg(cfg: dict, hoje: date | None = None) -> dict:
    """Grava em cfg a data/hora/dia da PRÓXIMA entrevista (se data automática estiver ligada)."""
    if cfg.get("data_automatica", True):
        d, _ = proximas(cfg, hoje, 1)[0]
        cfg.update(dados_da_data(cfg, d))
    else:
        d = ler_data(cfg.get("data", ""))
        if d:
            cfg.update(dados_da_data(cfg, d))
        else:
            cfg["dia_semana"] = ""
    return cfg


def seguinte(cfg: dict, depois_de: date) -> date:
    """Próximo dia de entrevista depois de uma data (para quem pede outra data)."""
    dias = ler_dias(cfg.get("dias_entrevista", {}))
    fora = feriados(cfg)
    d = depois_de + timedelta(days=1)
    for _ in range(60):
        if DIAS[d.weekday()] in dias and d not in fora:
            return d
        d += timedelta(days=1)
    return depois_de


PLURAL = {"segunda": "segundas", "terca": "terças", "quarta": "quartas", "quinta": "quintas",
          "sexta": "sextas", "sabado": "sábados", "domingo": "domingos"}


def dias_texto(cfg: dict, fmt_hora=lambda h: h) -> str:
    """{'terca': '14:30', 'quinta': '14:30'} -> 'às terças e quintas-feiras, às 14h30'"""
    try:
        dias = ler_dias(cfg.get("dias_entrevista", {}))
    except ValueError:
        return ""
    ordem = [d for d in DIAS if d in dias]
    if not ordem:
        return ""
    nomes = [PLURAL[d] for d in ordem]
    if ordem[-1] not in ("sabado", "domingo"):
        nomes[-1] += "-feiras"
    lista = nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]
    horas = {dias[d] for d in ordem}
    if len(horas) == 1:
        return f"às {lista}, às {fmt_hora(horas.pop())}"
    return "às " + ", ".join(f"{PLURAL[d]} às {fmt_hora(dias[d])}" for d in ordem)
