"""Níveis prontos de velocidade do envio e do bot + estimativa de quanto tempo o envio leva.

Mais rápido = termina antes, mas aumenta o risco de o WhatsApp bloquear o número.
"""

# Envio: intervalo entre mensagens (s) + pausa longa a cada X envios (s)
NIVEIS_ENVIO = {
    "seguro":       {"rotulo": "🐢 Seguro (mais lento, menor risco)", "intervalo_min": 90, "intervalo_max": 180,
                     "pausa_a_cada": 8, "pausa_min": 900, "pausa_max": 1500},
    "normal":       {"rotulo": "✅ Normal (recomendado)", "intervalo_min": 60, "intervalo_max": 150,
                     "pausa_a_cada": 10, "pausa_min": 600, "pausa_max": 1200},
    "rapido":       {"rotulo": "⚡ Rápido (risco maior)", "intervalo_min": 30, "intervalo_max": 60,
                     "pausa_a_cada": 15, "pausa_min": 300, "pausa_max": 600},
    "muito_rapido": {"rotulo": "🚀 Muito rápido (risco alto de bloqueio)", "intervalo_min": 15, "intervalo_max": 30,
                     "pausa_a_cada": 20, "pausa_min": 180, "pausa_max": 300},
}
CAMPOS_ENVIO = ("intervalo_min", "intervalo_max", "pausa_a_cada", "pausa_min", "pausa_max")

# Bot: quanto tempo espera antes de responder (s)
NIVEIS_BOT = {
    "na_hora": {"rotulo": "Na hora (20 a 40 s)", "bot_espera_min": 20, "bot_espera_max": 40},
    "1_2":     {"rotulo": "1 a 2 minutos", "bot_espera_min": 60, "bot_espera_max": 120},
    "3_5":     {"rotulo": "3 a 5 minutos (parece mais humano)", "bot_espera_min": 180, "bot_espera_max": 300},
}
CAMPOS_BOT = ("bot_espera_min", "bot_espera_max")

SEG_POR_ENVIO = 20  # abrir a conversa, colar, conferir e confirmar leva ~15–25 s


def nivel_atual(cfg: dict, niveis: dict, campos: tuple) -> str:
    """Qual nível pronto bate com a configuração; 'personalizado' se nenhum."""
    for nome, n in niveis.items():
        if all(int(cfg.get(c, -1)) == n[c] for c in campos):
            return nome
    return "personalizado"


def aplicar(cfg: dict, niveis: dict, nome: str) -> dict:
    """Copia os valores do nível para cfg (devolve cfg)."""
    for k, v in niveis[nome].items():
        if k != "rotulo":
            cfg[k] = v
    return cfg


def estimar_segundos(n: int, cfg: dict) -> float:
    """Tempo aproximado para enviar n convites com essa configuração (um aparelho ou revezando)."""
    if n <= 0:
        return 0
    media_intervalo = (float(cfg["intervalo_min"]) + float(cfg["intervalo_max"])) / 2
    media_pausa = (float(cfg["pausa_min"]) + float(cfg["pausa_max"])) / 2
    a_cada = int(cfg.get("pausa_a_cada") or 0)
    pausas = (n - 1) // a_cada if a_cada else 0
    intervalos = (n - 1) - pausas  # entre um envio e o próximo: ou intervalo ou pausa longa
    return n * SEG_POR_ENVIO + intervalos * media_intervalo + pausas * media_pausa


def fmt_duracao(seg: float) -> str:
    m = int(round(seg / 60))
    if m < 1:
        return "menos de 1 min"
    if m < 60:
        return f"{m} min"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min" if m else f"{h} h"


def por_hora(cfg: dict) -> int:
    """Quantos convites cabem em 1 hora com essa configuração."""
    n = 1
    while estimar_segundos(n + 1, cfg) <= 3600 and n < 1000:
        n += 1
    return n


def resumo_24h(cfg: dict, limite_total: int) -> str:
    """Como fica o dia no modo 'espalhar': quantos convites, de quanto em quanto tempo, e o resto das 24 h."""
    try:
        ini, fim = [x.strip() for x in str(cfg.get("horario_envio", "08:00-19:00")).split("-")]
        hi, mi = map(int, ini.split(":"))
        hf, mf = map(int, fim.split(":"))
        janela = max(0, (hf * 60 + mf) - (hi * 60 + mi))  # minutos
    except ValueError:
        return "⚠ Horário inválido (use 08:00-19:00)."
    n_ap = max(1, len(cfg.get("aparelhos", [])) or 1)
    if not limite_total or not janela:
        return "⚠ Sem limite diário ou sem horário de envio."
    cada = janela / limite_total          # minutos entre convites (todos os aparelhos)
    por_ap = cada * n_ap                  # minutos entre convites no MESMO aparelho
    return (f"🕐 24 h: {limite_total} convites/dia ({n_ap} aparelho(s)) espalhados em {janela // 60} h {janela % 60:02d} min "
            f"({ini}–{fim}) ≈ 1 convite a cada {cada:.0f} min (cada número manda 1 a cada ~{por_ap:.0f} min). "
            f"Fora desse horário: nenhum convite, mas o bot responde quem escrever, a qualquer hora. "
            f"Responder candidato tem prioridade: o convite seguinte espera.")
