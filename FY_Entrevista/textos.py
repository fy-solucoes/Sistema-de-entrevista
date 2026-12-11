"""Textos editáveis: convites (com variações) e respostas do bot.

Ficam na pasta textos/ ao lado do programa e são criados na primeira execução:
    textos/convites.txt     variações do convite, separadas por uma linha com ---
    textos/respostas.json   respostas automáticas do bot
    textos/vaga_detalhes.txt  o que o bot responde na opção 3

Marcadores: {nome} {dia_semana} {Dia_semana} {data} {hora} {endereco} {empresa} {recrutador} {vaga}
            {beneficios} (= vaga_detalhes.txt) {dias_texto} (ex.: às terças e quintas-feiras, às 14h30)
"""
import json
import re
import random

import config

MENU_ANTIGO = (
    "Responda com o número:\n"
    "1 - Confirmo presença\n"
    "2 - Preciso de outra data\n"
    "3 - Quero mais informações sobre a vaga\n"
    "4 - Falar com uma pessoa\n"
    "(Se não quiser receber mensagens, responda SAIR)"
)

MENU = (
    "Responda com o número:\n"
    "1 - Confirmo presença\n"
    "2 - Preciso de outra data\n"
    "3 - Quero mais informações sobre a vaga\n"
    "(Se não quiser receber mensagens, responda SAIR)"
)

# Convite oficial da FY Soluções + duas variações com as mesmas informações
# (variar o texto ajuda a não ser marcado como spam pelo WhatsApp).
CONVITES_PADRAO = [
    "Oi, tudo bem por aí? 👋\n\n"
    "Aqui é o {recrutador}, recrutador da {empresa}!\n\n"
    "Passando para convidar você para uma entrevista para a vaga de {vaga}. "
    "Encontramos seu cadastro e queremos apresentar todos os detalhes da oportunidade.\n\n"
    "📅 {Dia_semana}, dia {data}\n"
    "⏰ Às {hora}\n"
    "📍 {endereco}.\n\n"
    "Quando chegar, é só falar com o recrutador {recrutador} e levar seu currículo atualizado.\n\n"
    "{beneficios}\n\n"
    "Se não conseguir comparecer nesse dia, também realizamos entrevistas {dias_texto}.\n\n"
    "Esperamos você para conversar melhor sobre essa oportunidade! 😊\n\n"
    + MENU + "\n\nSe já recebeu a mensagem, desconsidere.",

    "Olá, {nome}! Tudo bem? 😊\n\n"
    "Sou o {recrutador}, recrutador da {empresa}. Vimos seu cadastro e queremos "
    "te convidar para uma entrevista para a vaga de {vaga}.\n\n"
    "📅 {Dia_semana}, {data}\n"
    "⏰ {hora}\n"
    "📍 {endereco}\n\n"
    "Leve seu currículo atualizado e fale com o recrutador {recrutador}.\n\n"
    "{beneficios}\n\n"
    "Não pode nesse dia? As entrevistas também acontecem {dias_texto}.\n\n"
    + MENU + "\n\nSe já recebeu a mensagem, desconsidere.",

    "Oi, {nome}, tudo certo? 👋\n\n"
    "{recrutador} aqui, recrutador da {empresa}. Temos uma vaga de {vaga} "
    "e gostaríamos de conhecer você pessoalmente!\n\n"
    "Entrevista:\n"
    "📅 {Dia_semana}, dia {data}, às {hora}\n"
    "📍 {endereco}\n"
    "Fale com o recrutador {recrutador} e leve o currículo atualizado.\n\n"
    "{beneficios}\n\n"
    "Também fazemos entrevistas {dias_texto}, caso essa data não dê.\n\n"
    + MENU + "\n\nSe já recebeu a mensagem, desconsidere.",
]

CONVITES_ANTIGOS = [  # textos de fábrica até 09/12/2026
    "Oi, tudo bem por aí? 👋\n\n"
    "Aqui é o {recrutador}, da equipe de Departamento Pessoal da {empresa}!\n\n"
    "Passando para convidar você para uma entrevista sobre a vaga de {vaga}. "
    "Encontramos seu cadastro e queremos apresentar todos os detalhes da oportunidade.\n\n"
    "📅 {Dia_semana}, dia {data}\n"
    "⏰ Às {hora}\n"
    "📍 {endereco}.\n\n"
    "É só procurar por {recrutador} quando chegar e levar seu currículo atualizado.\n\n"
    "{beneficios}\n\n"
    "Se não conseguir comparecer nesse dia, também realizamos entrevistas {dias_texto}.\n\n"
    "Esperamos você para conversar melhor sobre essa oportunidade! 😊\n\n"
    + MENU_ANTIGO + "\n\nSe já recebeu a mensagem, desconsidere.",

    "Olá, {nome}! Tudo bem? 😊\n\n"
    "Sou o {recrutador}, do Departamento Pessoal da {empresa}. Vimos seu cadastro e queremos "
    "te convidar para uma entrevista para a vaga de {vaga}.\n\n"
    "📅 {Dia_semana}, {data}\n"
    "⏰ {hora}\n"
    "📍 {endereco}\n\n"
    "Leve seu currículo atualizado e procure por {recrutador} na recepção.\n\n"
    "{beneficios}\n\n"
    "Não pode nesse dia? As entrevistas também acontecem {dias_texto}.\n\n"
    + MENU_ANTIGO + "\n\nSe já recebeu a mensagem, desconsidere.",

    "Oi, {nome}, tudo certo? 👋\n\n"
    "{recrutador} aqui, da {empresa} (Departamento Pessoal). Temos uma oportunidade de {vaga} "
    "e gostaríamos de conhecer você pessoalmente!\n\n"
    "Entrevista:\n"
    "📅 {Dia_semana}, dia {data}, às {hora}\n"
    "📍 {endereco}\n"
    "Procure por {recrutador} e leve o currículo atualizado.\n\n"
    "{beneficios}\n\n"
    "Também fazemos entrevistas {dias_texto}, caso essa data não dê.\n\n"
    + MENU_ANTIGO + "\n\nSe já recebeu a mensagem, desconsidere.",
]

INDIQUE_AMIGO_PADRAO = (
    "👥 Conhece alguém que também está procurando emprego? Indique um amigo! "
    "É só encaminhar esta mensagem ou mandar aqui o nome e o WhatsApp da pessoa. 🙌"
)

RESPOSTAS_PADRAO = {
    "indique_amigo": INDIQUE_AMIGO_PADRAO,
    "indicacao_recebida": "Muito obrigado pela indicação, {nome}! 🙌 Vamos mandar o convite para a entrevista "
                          "para quem você indicou também.",
    "confirmado": "Perfeito, {nome}! Sua presença está confirmada ✅\n\n"
                  "📅 {Dia_semana}, dia {data}\n⏰ Às {hora}\n📍 {endereco}\n\n"
                  "Quando chegar, fale com o recrutador {recrutador} e leve seu currículo atualizado. Até lá! 😊",
    "reagendar": "Sem problema, {nome}! 😊 As entrevistas acontecem somente {dias_texto}.\n\n"
                 "A próxima data disponível é {dia_semana}, dia {data}, às {hora}, no mesmo endereço: {endereco}.\n\n"
                 "Responda 1 para confirmar nessa data. Se também não puder, responda 2 que te passo a data seguinte.",
    "reagendar_de_novo": "Anotado, {nome}. As entrevistas são somente {dias_texto}. "
                         "Nossa equipe vai falar com você para combinar a melhor data.",
    "aviso_feriado": "Olá, {nome}! Um aviso importante: dia {data_antiga} é feriado, então a entrevista "
                     "foi remarcada para {dia_semana}, dia {data}, às {hora}.\n📍 {endereco}\n\n"
                     "Responda 1 para confirmar nessa nova data. Se não puder, responda 2 que te passo outra data.",
    "sem_interesse": "Tudo bem, {nome}. Não enviaremos mais mensagens. Boa sorte! 🍀",
    "endereco": "📍 A entrevista é na {endereco}.\n📅 {Dia_semana}, dia {data}, às {hora}.\n"
                "Quando chegar, fale com o recrutador {recrutador}.",
    "horario": "📅 A entrevista é na {dia_semana}, dia {data}, às {hora}.\n📍 {endereco}",
    "documentos": "É só levar seu currículo atualizado e, quando chegar, falar com o recrutador {recrutador}. 😉",
    "agradecimento": "Por nada, {nome}! Te esperamos na {dia_semana}, {data}, às {hora}. 😊",
    "nao_entendi": "Desculpe, não entendi. " + MENU,
    "atendente": "Vou passar sua mensagem para alguém da nossa equipe, que vai te responder em breve. 🙂",
}

# {beneficios} no convite e resposta da opção 3
VAGA_PADRAO = (
    "A vaga conta com:\n"
    "💰 Salário fixo de R$ 1.631,00\n"
    "🚌 Vale-transporte\n"
    "🍽️ Vale-refeição\n"
    "🏆 Premiações por desempenho\n\n"
    "O horário de trabalho é de segunda a sexta, das 09h20 às 17h32, com atividades de vendas "
    "e prospecção para a Vivo."
)


def _garantir():
    config.PASTA_TEXTOS.mkdir(exist_ok=True)
    conv = config.PASTA_TEXTOS / "convites.txt"
    if not conv.exists():
        conv.write_text("\n---\n".join(CONVITES_PADRAO), encoding="utf-8")
    resp = config.PASTA_TEXTOS / "respostas.json"
    if not resp.exists():
        resp.write_text(json.dumps(RESPOSTAS_PADRAO, ensure_ascii=False, indent=2), encoding="utf-8")
    vaga = config.PASTA_TEXTOS / "vaga_detalhes.txt"
    if not vaga.exists():
        vaga.write_text(VAGA_PADRAO, encoding="utf-8")


_LINHA_OPCAO_4 = re.compile(r"\n[ \t]*4\s*[-–.)]\s*Falar com uma pessoa[^\n]*")


def sem_opcao_4(t: str) -> str:
    """Tira a linha '4 - Falar com uma pessoa' (opção removida em 09/12/2026)."""
    return _LINHA_OPCAO_4.sub("", t)


def convites() -> list[str]:
    _garantir()
    arq = config.PASTA_TEXTOS / "convites.txt"
    bruto = arq.read_text(encoding="utf-8")
    if bruto.strip() == "\n---\n".join(CONVITES_ANTIGOS).strip():
        bruto = "\n---\n".join(CONVITES_PADRAO)  # ainda era o texto de fábrica: troca pelo novo
        arq.write_text(bruto, encoding="utf-8")
    elif _LINHA_OPCAO_4.search(bruto):
        bruto = sem_opcao_4(bruto)  # texto mudado por você: só tira a opção 4
        arq.write_text(bruto, encoding="utf-8")
    partes = [p.strip() for p in bruto.split("\n---\n") if p.strip()]
    return partes or CONVITES_PADRAO


RESPOSTAS_ANTIGAS = {
    "reagendar": "Sem problema, {nome}! A próxima entrevista é na {dia_semana}, dia {data}, às {hora}, "
                 "no mesmo endereço: {endereco}.\n\nResponda 1 para confirmar nessa data. "
                 "Se também não puder, nossa equipe fala com você.",
    "reagendar_de_novo": "Anotado, {nome}. Nossa equipe vai entrar em contato para combinar outra data.",

    # até 09/12/2026 (antes de "fale com o recrutador" e sem a opção 4)
    "confirmado": "Perfeito, {nome}! Sua presença está confirmada ✅\n\n📅 {Dia_semana}, dia {data}\n⏰ Às {hora}\n📍 {endereco}\n\nProcure por {recrutador} quando chegar e leve seu currículo atualizado. Até lá! 😊",
    "endereco": "📍 A entrevista é na {endereco}.\n📅 {Dia_semana}, dia {data}, às {hora}.\nProcure por {recrutador} quando chegar.",
    "documentos": "É só levar seu currículo atualizado e procurar por {recrutador} quando chegar. 😉",
    "nao_entendi": "Desculpe, não entendi. Responda com o número:\n1 - Confirmo presença\n2 - Preciso de outra data\n3 - Quero mais informações sobre a vaga\n4 - Falar com uma pessoa\n(Se não quiser receber mensagens, responda SAIR)",
}


def respostas() -> dict:
    _garantir()
    try:
        dados = json.loads((config.PASTA_TEXTOS / "respostas.json").read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        dados = {}
    # textos que vinham de fábrica em versões antigas: trocados pelos novos (texto mudado por você fica)
    for chave, antigo in RESPOSTAS_ANTIGAS.items():
        if dados.get(chave, "").strip() == antigo:
            dados.pop(chave)
    dados = {k: sem_opcao_4(v) if isinstance(v, str) else v for k, v in dados.items()}  # opção 4 saiu
    import lembrete  # aqui dentro: lembrete importa textos
    return {**RESPOSTAS_PADRAO, **lembrete.textos_padrao(), **dados}


def vaga_detalhes() -> str:
    _garantir()
    return (config.PASTA_TEXTOS / "vaga_detalhes.txt").read_text(encoding="utf-8").strip()


class _Seguro(dict):
    def __missing__(self, chave):
        return "{" + chave + "}"


def hora_bonita(h: str) -> str:
    """'14:30' -> '14h30', '09:00' -> '9h'"""
    h = (h or "").strip()
    if ":" not in h:
        return h
    hh, mm = h.split(":", 1)
    hh = str(int(hh)) if hh.isdigit() else hh
    return f"{hh}h" if mm in ("00", "") else f"{hh}h{mm}"


def preencher(texto: str, cfg: dict, nome: str = "", _beneficios=True) -> str:
    import entrevista
    primeiro = (nome or "").split()[0].capitalize() if (nome or "").strip() else ""
    dia = cfg.get("dia_semana", "")
    valores = _Seguro(
        nome=primeiro,
        data=cfg.get("data", ""), hora=hora_bonita(cfg.get("hora", "")),
        dia_semana=dia, Dia_semana=dia[:1].upper() + dia[1:],
        endereco=cfg.get("endereco", ""), empresa=cfg.get("empresa", "FY Soluções"),
        recrutador=cfg.get("recrutador", ""), vaga=cfg.get("vaga", ""),
        dias_texto=entrevista.dias_texto(cfg, hora_bonita),
    )
    if _beneficios and "{beneficios}" in texto:
        valores["beneficios"] = preencher(vaga_detalhes(), cfg, nome, _beneficios=False)
    pronto = texto.format_map(valores)
    if not primeiro:
        pronto = sem_nome(pronto)
    return pronto


def sem_nome(t: str) -> str:
    """Arruma a pontuação quando o candidato não tem nome: 'Olá, !' -> 'Olá!', 'Oi, , tudo' -> 'Oi, tudo'."""
    t = re.sub(r",[ \t]*([!?.])", r"\1", t)       # "Olá, !"  "Tudo bem, ."
    t = re.sub(r",[ \t]*,", ",", t)               # "Oi, , tudo certo?"
    t = re.sub(r"[ \t]+([!?.,])", r"\1", t)        # espaço antes de pontuação
    return t


def com_indicacao(texto: str, cfg: dict, nome: str = "", antes_do_menu: bool = True) -> str:
    """Põe o 'Indique um amigo' (aba Mensagens; vazio = desligado) na mensagem. No convite entra antes do menu 1-4."""
    extra = (respostas().get("indique_amigo") or "").strip()
    if not extra:
        return texto
    extra = preencher(extra, cfg, nome)
    if extra in texto:
        return texto
    i = texto.find("Responda com o número") if antes_do_menu else -1
    if i > 0:
        return texto[:i] + extra + "\n\n" + texto[i:]
    return texto.rstrip() + "\n\n" + extra


def sortear_convite(cfg: dict, nome: str) -> str:
    return com_indicacao(preencher(random.choice(convites()), cfg, nome), cfg, nome)


def salvar(convites_lista: list[str], respostas_dict: dict, vaga: str):
    _garantir()
    (config.PASTA_TEXTOS / "convites.txt").write_text("\n---\n".join(c.strip() for c in convites_lista if c.strip()),
                                                     encoding="utf-8")
    (config.PASTA_TEXTOS / "respostas.json").write_text(json.dumps(respostas_dict, ensure_ascii=False, indent=2),
                                                       encoding="utf-8")
    (config.PASTA_TEXTOS / "vaga_detalhes.txt").write_text(vaga.strip(), encoding="utf-8")
