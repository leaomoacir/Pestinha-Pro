"""
ATUALIZADOR - Verificação e download de novas versões do Pestinha Pro.

Permite que quem instalou o executável receba novidades e correções
sem precisar de conta no GitHub nem entender de Git.

- Totalmente não-bloqueante (executa em thread de fundo).
- Tolerante a falhas: se estiver offline, falha silenciosamente sem travar o pet.
- Preserva todas as memórias do usuário intactas.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from .. import __version__
from ..log import log

URL_VERSAO_JSON = "https://raw.githubusercontent.com/leaomoacir/Pestinha-Pro/main/versao.json"
URL_RELEASES_API = "https://api.github.com/repos/leaomoacir/Pestinha-Pro/releases/latest"
TIMEOUT_PADRAO = 4.0
CABECALHOS_PADRAO = {
    "User-Agent": f"Pestinha-Pro/{__version__} (Desktop Pet)"
}


def extrair_numeros_versao(texto_versao):
    """Extrai uma tupla de inteiros a partir de uma string de versão (ex.: 'v2.1.0' -> (2, 1, 0))."""
    limpo = re.sub(r"^[^\d]*", "", str(texto_versao or "")).strip()
    partes = []
    for pedaco in limpo.split("."):
        nums = re.findall(r"\d+", pedaco)
        partes.append(int(nums[0]) if nums else 0)
    while len(partes) < 3:
        partes.append(0)
    return tuple(partes[:3])


def comparar_versoes(v_atual, v_remota):
    """
    Compara duas versões semânticas.
    Retorna:
         1 se v_atual > v_remota
        -1 se v_atual < v_remota (atualização disponível)
         0 se forem iguais
    """
    t_atual = extrair_numeros_versao(v_atual)
    t_remota = extrair_numeros_versao(v_remota)
    if t_atual < t_remota:
        return -1
    elif t_atual > t_remota:
        return 1
    return 0


def checar_atualizacao(timeout=TIMEOUT_PADRAO, url_custom=None):
    """
    Verifica se há uma versão mais nova disponível no repositório.
    Devolve um dicionário com o resultado completo sem levantar exceções.
    """
    versao_atual = __version__
    url_alvo = url_custom or URL_VERSAO_JSON

    dados = None
    erro_msg = None

    # 1. Tenta obter o JSON de versão direto do raw (rápido e sem limite de requisição)
    try:
        req = urllib.request.Request(url_alvo, headers=CABECALHOS_PADRAO)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status in (200, None):
                dados = json.loads(resp.read().decode("utf-8"))
    except Exception as err:
        erro_msg = str(err)
        log(f"[atualizador] Falha ao consultar {url_alvo}: {err}")

    # 2. Fallback: se falhou e não era url custom, tenta a API de Releases do GitHub
    if not dados and not url_custom:
        try:
            req = urllib.request.Request(URL_RELEASES_API, headers=CABECALHOS_PADRAO)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    api_data = json.loads(resp.read().decode("utf-8"))
                    url_inst = None
                    for asset in api_data.get("assets", []):
                        if asset.get("name", "").endswith(".exe"):
                            url_inst = asset.get("browser_download_url")
                            break
                    dados = {
                        "versao": api_data.get("tag_name", "0.0.0"),
                        "titulo": api_data.get("name", ""),
                        "novidades": api_data.get("body", ""),
                        "url_instalador": url_inst,
                        "url_pagina": api_data.get("html_url", ""),
                    }
        except Exception as err:
            erro_msg = str(err)
            log(f"[atualizador] Fallback Releases API também falhou: {err}")

    if not dados:
        return {
            "sucesso": False,
            "atualizacao_disponivel": False,
            "versao_atual": versao_atual,
            "versao_nova": versao_atual,
            "titulo": "",
            "novidades": "",
            "url_instalador": None,
            "url_pagina": "https://github.com/leaomoacir/Pestinha-Pro/releases",
            "erro": erro_msg,
        }

    versao_remota = str(dados.get("versao", versao_atual)).strip().lstrip("v")
    tem_novidade = comparar_versoes(versao_atual, versao_remota) < 0

    return {
        "sucesso": True,
        "atualizacao_disponivel": tem_novidade,
        "versao_atual": versao_atual,
        "versao_nova": versao_remota,
        "titulo": dados.get("titulo", f"Pestinha Pro {versao_remota}"),
        "novidades": dados.get("novidades", "").strip(),
        "url_instalador": dados.get("url_instalador"),
        "url_pagina": dados.get("url_pagina", "https://github.com/leaomoacir/Pestinha-Pro/releases"),
        "erro": None,
    }


def baixar_instalador(url_download, callback_progresso=None, timeout=60.0, deve_cancelar=None):
    """
    Baixa o arquivo do instalador para a pasta temporária do usuário.
    Usa arquivo .part temporário para evitar instalador corrompido se interrompido.
    callback_progresso(baixados, total) é chamado periodicamente se fornecido.
    deve_cancelar() pode retornar True para interromper o download.
    Devolve o caminho Path do arquivo baixado com sucesso, ou None se falhou/cancelado.
    """
    if not url_download:
        return None

    destino = Path(tempfile.gettempdir()) / "Pestinha-Pro-Instalador-Update.exe"
    parcial = Path(tempfile.gettempdir()) / "Pestinha-Pro-Instalador-Update.exe.part"
    try:
        req = urllib.request.Request(url_download, headers=CABECALHOS_PADRAO)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total_bytes = int(resp.headers.get("Content-Length", 0))
            baixados = 0
            bloco_tam = 64 * 1024  # 64 KB

            with open(parcial, "wb") as f_out:
                while True:
                    if deve_cancelar and deve_cancelar():
                        log("[atualizador] Download cancelado pelo usuário.")
                        raise InterruptedError("Download cancelado")
                    pedaco = resp.read(bloco_tam)
                    if not pedaco:
                        break
                    f_out.write(pedaco)
                    baixados += len(pedaco)
                    if callback_progresso and total_bytes > 0:
                        try:
                            callback_progresso(baixados, total_bytes)
                        except Exception:
                            pass

        if parcial.exists() and parcial.stat().st_size > 1024:
            parcial.replace(destino)
            log(f"[atualizador] Instalador baixado com sucesso em {destino} ({destino.stat().st_size} bytes)")
            return destino
        parcial.unlink(missing_ok=True)
        return None
    except Exception as err:
        parcial.unlink(missing_ok=True)
        if not isinstance(err, InterruptedError):
            log(f"[atualizador] Erro ao baixar instalador: {err}")
        return None


def iniciar_instalador_e_fechar(caminho_instalador):
    """
    Inicia o instalador baixado de forma desanexada e sinaliza para fechar o app.
    Devolve True se conseguiu disparar o processo.
    """
    caminho = Path(caminho_instalador)
    if not caminho.exists():
        return False
    try:
        # Inicia o instalador do Inno Setup em processo independente
        kwargs = {"close_fds": True}
        if sys.platform == "win32":
            detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            kwargs["creationflags"] = detached | new_group
        subprocess.Popen([str(caminho)], **kwargs)
        return True
    except Exception as err:
        log(f"[atualizador] Erro ao iniciar instalador: {err}")
        return False
