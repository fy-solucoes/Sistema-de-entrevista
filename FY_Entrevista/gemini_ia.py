"""Gemini (IA do Google) como reforço do bot: só entra quando o bot de regras NÃO entendeu a mensagem.

Usa a API REST do Gemini direto (sem biblioteca nova). Precisa de uma chave grátis criada em
https://aistudio.google.com/apikey, colada em Configurações → 🤖 IA GEMINI.

Privacidade: só vão para o Google as últimas mensagens da conversa e o primeiro nome do candidato
(nunca o telefone nem a planilha).

A IA devolve JSON {"acao": ..., "resposta": ...}. A ação vira o STATUS da planilha pelas mesmas regras do bot:
    confirmar -> CONFIRMADO   outra_data -> REAGENDAR   sem_interesse -> SEM_INTERESSE
    pessoa    -> ATENDER      responder  -> só responde (dúvida)
Qualquer falha (sem internet, chave errada, resposta estranha) devolve None e o bot segue como antes.
"""
import json
import time
import urllib.error
import urllib.request

URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
MODELO_PADRAO = "gemini-flash-latest"
MODELOS_RESERVA = ("gemini-2.5-flash", "gemini-2.5-flash-lite")
ACOES = ("confirmar", "outra_data", "sem_interesse", "pessoa", "responder")

ESQUEMA = {
    "type": "OBJECT",
    "properties": {
        "acao": {"type": "STRING", "enum": list(ACOES)},
        "resposta": {"type": "STRING"},
    },
    "required": ["acao", "resposta"],
}

INSTRUCOES = """Você é a assistente de recrutamento da {empresa}, respondendo candidatos pelo WhatsApp em português do Brasil.
O candidato recebeu um convite para entrevista de emprego.

DADOS (use somente estes, nunca invente nada):
- Vaga: {vaga}
- Entrevista marcada: {dia_semana}, {data}, às {hora}
- Endereço: {endereco}
- Procurar por: {recrutador}
- As entrevistas acontecem somente {dias_texto}. Se não puder, a próxima data é {data_seguinte}.
- Detalhes da vaga: {detalhes}

REGRAS:
- Resposta curta (no máximo 4 linhas), simpática, sem inventar salário, benefício, endereço ou data.
- Se o candidato confirma que vai: acao "confirmar".
- Se não pode nessa data ou pede outro dia: acao "outra_data" (ofereça {data_seguinte}).
- Se não quer mais / pede para parar: acao "sem_interesse".
- Se pede para falar com uma pessoa, reclama, ou você não tem a informação: acao "pessoa"
  e diga que alguém da equipe vai responder em breve.
- Dúvida que os DADOS respondem: acao "responder" com a resposta e termine perguntando se confirma presença
  (responder 1 para confirmar ou 2 para outra data).
- Nunca peça documentos pessoais, CPF, dinheiro ou dados bancários.
- Chame o candidato pelo primeiro nome ({nome}) se houver."""


def ativo(cfg: dict) -> bool:
    return bool(cfg.get("gemini_ativo")) and bool((cfg.get("gemini_chave") or "").strip())


def _montar(cfg: dict, cfg_seguinte: dict, nome: str, conversa: list[dict], detalhes: str) -> dict:
    import entrevista
    import textos
    dados = {
        "empresa": cfg.get("empresa", "FY Soluções"), "vaga": cfg.get("vaga", ""),
        "dia_semana": cfg.get("dia_semana", ""), "data": cfg.get("data", ""),
        "hora": textos.hora_bonita(cfg.get("hora", "")), "endereco": cfg.get("endereco", ""),
        "recrutador": cfg.get("recrutador", ""), "dias_texto": entrevista.dias_texto(cfg, textos.hora_bonita),
        "data_seguinte": f"{cfg_seguinte.get('dia_semana', '')}, {cfg_seguinte.get('data', '')}",
        "detalhes": " ".join(detalhes.split())[:900], "nome": (nome or "").split()[0].capitalize() if nome else "",
    }
    linhas = []
    for m in conversa[-12:]:
        quem = "Candidato" if m.get("dir") == "in" else "Nós"
        t = " ".join((m.get("texto") or "").split())[:500]
        if t:
            linhas.append(f"{quem}: {t}")
    return {
        "systemInstruction": {"parts": [{"text": INSTRUCOES.format(**dados)}]},
        "contents": [{"role": "user", "parts": [{"text": "Conversa (a última é a que precisa de resposta):\n"
                                                         + "\n".join(linhas)}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 600,
                             "responseMimeType": "application/json", "responseSchema": ESQUEMA},
    }


def _chamar(chave: str, modelo: str, corpo: dict, tempo: float) -> dict:
    req = urllib.request.Request(
        URL.format(modelo=modelo), data=json.dumps(corpo).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": chave})
    with urllib.request.urlopen(req, timeout=tempo) as r:
        return json.loads(r.read().decode("utf-8"))


def _ler(resp: dict) -> dict | None:
    try:
        texto = resp["candidates"][0]["content"]["parts"][0]["text"]
        dados = json.loads(texto)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        return None
    acao = str(dados.get("acao", "")).strip().lower()
    resposta = str(dados.get("resposta", "")).strip()
    if acao not in ACOES or not resposta:
        return None
    return {"acao": acao, "resposta": resposta[:1200]}


_ultimo_erro = {"msg": "", "em": 0.0}


def ultimo_erro() -> str:
    return _ultimo_erro["msg"] if time.time() - _ultimo_erro["em"] < 3600 else ""


def sugerir(cfg: dict, cfg_seguinte: dict, nome: str, conversa: list[dict], detalhes: str = "",
            tempo: float = 25) -> dict | None:
    """{'acao', 'resposta'} ou None (desligado/falhou)."""
    if not ativo(cfg) or not any((m.get("texto") or "").strip() for m in conversa):
        return None
    chave = cfg["gemini_chave"].strip()
    corpo = _montar(cfg, cfg_seguinte, nome, conversa, detalhes)
    modelos = [cfg.get("gemini_modelo") or MODELO_PADRAO] + [m for m in MODELOS_RESERVA
                                                            if m != cfg.get("gemini_modelo")]
    for modelo in modelos:
        try:
            r = _ler(_chamar(chave, modelo, corpo, tempo))
            if r:
                _ultimo_erro["msg"] = ""
                return r
            _ultimo_erro.update(msg="resposta da IA em formato inesperado", em=time.time())
            return None
        except urllib.error.HTTPError as e:
            _ultimo_erro.update(msg=f"Gemini HTTP {e.code}", em=time.time())
            if e.code == 404:
                continue  # modelo não existe mais: tenta o próximo
            return None  # 400/401/403 chave errada, 429 limite: não insiste
        except Exception as e:  # noqa: BLE001 - sem internet, tempo esgotado...
            _ultimo_erro.update(msg=f"Gemini sem resposta ({type(e).__name__})", em=time.time())
            return None
    return None


def testar(cfg: dict) -> str:
    """Para o botão 'Testar': devolve uma frase dizendo se funcionou."""
    c = dict(cfg, gemini_ativo=True)
    r = sugerir(c, c, "Maria", [{"dir": "in", "texto": "qual o endereço da entrevista?"}], tempo=30)
    if r:
        return f"✅ Gemini funcionando. Exemplo de resposta:\n\n{r['resposta']}"
    return f"❌ Não funcionou: {ultimo_erro() or 'sem resposta'}. Confira a chave e a internet."
