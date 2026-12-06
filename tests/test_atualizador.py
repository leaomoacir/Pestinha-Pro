"""
Testes unitários do módulo de atualização (pestinha.sense.atualizador).
"""

import json
from pathlib import Path

from pestinha.sense.atualizador import (
    baixar_instalador,
    comparar_versoes,
    extrair_numeros_versao,
    checar_atualizacao,
    iniciar_instalador_e_fechar,
)


def test_extrair_numeros_versao():
    assert extrair_numeros_versao("2.0.0") == (2, 0, 0)
    assert extrair_numeros_versao("v2.1.5") == (2, 1, 5)
    assert extrair_numeros_versao("3.1") == (3, 1, 0)
    assert extrair_numeros_versao("v4") == (4, 0, 0)
    assert extrair_numeros_versao("") == (0, 0, 0)


def test_comparar_versoes():
    # Menor (atualização disponível)
    assert comparar_versoes("2.0.0", "2.1.0") == -1
    assert comparar_versoes("2.0.0", "2.0.1") == -1
    assert comparar_versoes("1.9.9", "2.0.0") == -1
    assert comparar_versoes("v2.0.0", "v2.0.1") == -1

    # Igual
    assert comparar_versoes("2.0.0", "2.0.0") == 0
    assert comparar_versoes("v2.0.0", "2.0.0") == 0
    assert comparar_versoes("2.0", "2.0.0") == 0

    # Maior
    assert comparar_versoes("2.1.0", "2.0.0") == 1
    assert comparar_versoes("3.0.0", "2.9.9") == 1


def test_checar_atualizacao_offline_falha_graciosamente():
    # URL inválida não quebra nem gera exceção
    info = checar_atualizacao(timeout=0.2, url_custom="http://127.0.0.1:59999/invalido.json")
    assert info["sucesso"] is False
    assert info["atualizacao_disponivel"] is False
    assert info["erro"] is not None


def test_checar_atualizacao_com_arquivo_local(tmp_path):
    arquivo_json = tmp_path / "versao.json"
    dados = {
        "versao": "99.0.0",
        "data": "2026-11-25",
        "titulo": "Versão do Futuro",
        "novidades": "Super novidades",
        "url_instalador": "https://exemplo.com/setup.exe",
        "url_pagina": "https://exemplo.com",
    }
    arquivo_json.write_text(json.dumps(dados), encoding="utf-8")

    # file:// URL funciona com urllib
    url_local = arquivo_json.as_uri()
    info = checar_atualizacao(timeout=1.0, url_custom=url_local)
    assert info["sucesso"] is True
    assert info["atualizacao_disponivel"] is True
    assert info["versao_nova"] == "99.0.0"
    assert info["titulo"] == "Versão do Futuro"


def test_baixar_instalador_e_cancelamento(tmp_path):
    assert baixar_instalador(None) is None

    origem = tmp_path / "instalador_fake.exe"
    origem.write_bytes(b"MZ" + b"0" * 2048)

    progresso = []
    destino = baixar_instalador(origem.as_uri(), callback_progresso=lambda a, t: progresso.append((a, t)))
    assert destino is not None
    assert destino.exists()
    assert destino.stat().st_size == 2050
    destino.unlink(missing_ok=True)

    # Cancelamento imediato deve retornar None sem deixar arquivo .part
    cancelado = baixar_instalador(origem.as_uri(), deve_cancelar=lambda: True)
    assert cancelado is None


def test_iniciar_instalador_inexistente(tmp_path):
    assert iniciar_instalador_e_fechar(tmp_path / "nao_existe.exe") is False
