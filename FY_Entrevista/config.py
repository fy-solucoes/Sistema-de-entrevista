"""Configurações do FY Entrevista (arquivo config_entrevista.json ao lado do programa)."""
import json
import sys
from pathlib import Path

if getattr(sys, "frozen", False):  # rodando como .exe (PyInstaller)
    PASTA = Path(sys.executable).resolve().parent
else:
    PASTA = Path(__file__).resolve().parent

ARQUIVO = PASTA / "config_entrevista.json"
PASTA_TEXTOS = PASTA / "textos"
PASTA_RELATORIOS = PASTA / "relatorios"

PADRAO = {
    # Entrevista
    "data_automatica": True,           # calcula sozinho a próxima data pelos dias abaixo
    "dias_entrevista": {"terca": "14:30", "quinta": "14:30"},
    "antecedencia_dias": 1,            # 1 = convida no mínimo para amanhã
    "feriados": [],                    # dd/mm/aaaa sem entrevista (botão Feriado na aba Controle)
    "imagem_convite": "",              # imagem mandada junto com o convite ('' = sem imagem)
    "lembrete_ativo": False,           # lembrete da véspera (e do dia) para quem tem entrevista
    "lembrete_hora": "10:00",
    "lembrete_sem_resposta": True,     # também lembra quem recebeu convite e não respondeu
    "lembrete_hoje": False,            # lembrete na manhã da entrevista (só confirmados)
    "gemini_ativo": False,             # IA do Google responde o que o bot não entendeu
    "gemini_chave": "",
    "gemini_modelo": "gemini-flash-latest",
    "data": "",                        # usada só se data_automatica = False
    "hora": "14:30",
    "endereco": "Rua do Riachuelo, 105 – Ed. Condomínio Círculo Católico, 10º andar, sala 1099",
    "empresa": "FY Soluções",
    "recrutador": "Eduardo",
    "vaga": "Televendas da Vivo",
    # Planilha (Excel local, criada sozinha)
    "arquivo_planilha": "candidatos/candidatos.xlsx",
    # Aparelhos (cada um é um número de WhatsApp com seu próprio login salvo)
    "aparelhos": [{"nome": "Aparelho 1", "limite_dia": 30}],
    "limite_dia": 30,                  # padrão para aparelho novo (o número já caiu com ~50 novas no dia)
    # Proteções do envio
    "intervalo_min": 60,               # segundos entre um envio e outro (sorteado)
    "intervalo_max": 150,
    "pausa_a_cada": 10,                # depois de X envios, faz uma pausa longa
    "pausa_min": 600,                  # segundos (10 min)
    "pausa_max": 1200,                 # segundos (20 min)
    "horario_envio": "08:00-19:00",    # fora desse horário o envio não roda
    "espalhar_no_dia": True,           # distribui a cota do dia pelo horário (1 convite a cada X min), como uma pessoa
    "verificar_antes": True,           # antes de enviar, confere se os convites das últimas 48 h saíram mesmo
    "dias_sem_repetir": 15,            # não manda convite se já houver convite na conversa nesses dias
    # Automação (app rodando sozinho no PC)
    "piloto_ativo": False,             # piloto (e bot) só ligam quando você manda
    "piloto_conectar": True,           # conecta os aparelhos ao abrir e reabre o Chrome se fechar
    "piloto_enviar": True,             # envia a fila sozinho no horário (recomeça depois de queda)
    "piloto_bot": True,                # liga a resposta automática sozinho
    "bandeja": False,                  # True: fechar a janela deixa rodando perto do relógio
    "site_ativo": False,               # site para acompanhar o envio de outro PC da mesma rede
    "site_porta": 8787,
    "site_senha": "",                  # gerada na primeira vez que liga o site
    "nuvem_ativo": False,              # manda o resumo para o dashboard do RH (Supabase) a cada 5 min
    "nuvem_url": "",                   # https://xxxx.supabase.co
    "nuvem_chave": "",                 # chave publishable do projeto
    "nuvem_senha": "",                 # senha de sincronização (gerada no app; não vai no backup)
    "nuvem_segredo": "",               # segredo do id dos candidatos (gerado sozinho; nunca muda)
    "aviso_fila_min": 10,              # avisa quando a fila tiver menos que isso
    "iniciar_windows": False,          # (gravado no Windows; aqui só espelha)
    "ddd_padrao": "81",                # usado quando o telefone vem sem DDD
    "ufs_aceitas": ["PE"],             # candidatos de outros estados vão para "Revisar" (vazio = todos)
    # Bot
    "bot_intervalo_verificacao": 8,    # segundos entre cada olhada nas conversas
    "bot_tentativas_antes_atendente": 2,
    "bot_espera_min": 20,              # espera 20 a 40 s antes de responder (rápido, mas não instantâneo)
    "bot_espera_max": 40,
    "bot_dias_vigiando": 15,           # vigia por X dias os números que receberam convite
}


# Nuvem do dashboard do RH (projeto Supabase fy-entrevista-rh): o app já sai conectado.
# A chave publishable é pública por natureza; a senha só deixa MANDAR dados (ler exige o login do RH).
NUVEM_EMBUTIDA = {
    "nuvem_url": "https://navbtfbnpsthggjlpsan.supabase.co",
    "nuvem_chave": "sb_publishable_UI5zHgTKhH9yXx1MiPDeCw_ugvWn-23",
    "nuvem_senha": "6M40hPlxJXczBG9GappLS_ZzCewTEdGD",
}


def carregar() -> dict:
    cfg = dict(PADRAO)
    if ARQUIVO.exists():
        try:
            cfg.update(json.loads(ARQUIVO.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            pass
    # nuvem: o que estiver vazio vem do programa (também depois de restaurar backup, que não leva chave/senha)
    if cfg.get("nuvem_url", "").rstrip("/") == "https://qnvernpnlllubwrebcir.supabase.co":
        # projeto antigo, que nunca recebeu as tabelas: troca pelo novo
        cfg["nuvem_url"] = cfg["nuvem_chave"] = ""
    for k, v in NUVEM_EMBUTIDA.items():
        if not cfg.get(k):
            cfg[k] = v
    if not cfg.get("_nuvem_embutida"):
        cfg["nuvem_ativo"] = True  # liga uma vez; depois vale o que estiver na tela
        cfg["_nuvem_embutida"] = True
    if not cfg.get("_bot_rapido"):
        # versões antigas vinham com 3 a 5 min: candidato desistia esperando. Passa uma vez para o novo padrão.
        if int(cfg.get("bot_espera_min", 0)) >= 180:
            cfg["bot_espera_min"], cfg["bot_espera_max"] = PADRAO["bot_espera_min"], PADRAO["bot_espera_max"]
        cfg["_bot_rapido"] = True
    if not cfg.get("_convite_vivo_1099"):
        # pedido de 09/12/2026: convite diz que é televendas da Vivo, sala 1099, falar com o recrutador Eduardo
        vaga = str(cfg.get("vaga", "")).strip()
        if not vaga or (vaga.lower().endswith("televendas") and "vivo" not in vaga.lower()):
            cfg["vaga"] = PADRAO["vaga"]  # só o texto de fábrica antigo ("Vendedor Interno – Televendas")
        end = str(cfg.get("endereco", "")).strip().rstrip(".")
        if not end:
            cfg["endereco"] = PADRAO["endereco"]
        elif "sala" not in end.lower():
            cfg["endereco"] = end + ", sala 1099"  # endereço sem sala: acrescenta (sala sua fica)
        cfg["recrutador"] = "Eduardo"  # pedido explícito: falar com o recrutador Eduardo
        cfg["_convite_vivo_1099"] = True
    if not cfg.get("_sem_auto_v1"):
        # pedido de 11/12/2026: nada liga sozinho ao abrir, e fechar a janela fecha de verdade (para o bot)
        cfg["piloto_ativo"] = False
        cfg["bandeja"] = False
        cfg["_sem_auto_v1"] = True
    return cfg


def salvar(cfg: dict) -> None:
    ARQUIVO.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def caminho(nome: str) -> Path:
    p = Path(nome)
    return p if p.is_absolute() else PASTA / p
