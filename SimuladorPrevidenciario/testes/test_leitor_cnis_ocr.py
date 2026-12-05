from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pymupdf

import leitor_cnis


def _box(x: float, y: float, width: float = 80, height: float = 18):
    return [
        [x, y],
        [x + width, y],
        [x + width, y + height],
        [x, y + height],
    ]


def test_formata_ocr_agrupando_linhas_e_rejeitando_confianca_baixa() -> None:
    result = SimpleNamespace(
        txts=("Extrato", "CNIS", "01/2020", "1.500,00", "ruído"),
        scores=(0.99, 0.98, 0.97, 0.72, 0.31),
        boxes=(
            _box(100, 10),
            _box(10, 10),
            _box(10, 80),
            _box(120, 80),
            _box(10, 130),
        ),
    )

    text, rejected = leitor_cnis._format_ocr_output(result, page_number=3)

    assert text.splitlines() == ["CNIS Extrato", "01/2020"]
    assert len(rejected) == 2
    assert rejected[0] == {
        "pagina": 3,
        "texto": "1.500,00",
        "confianca": 0.72,
    }
    assert rejected[1]["texto"] == "ruído"
    assert rejected[1]["confianca"] == 0.31


def test_pdf_digital_nao_invoca_ocr(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "cnis-digital.pdf"
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text(
        (40, 50),
        "EXTRATO PREVIDENCIARIO CNIS " + ("TEXTO PESQUISAVEL " * 12),
    )
    document.save(pdf_path)
    document.close()

    def fail_if_called():
        raise AssertionError("OCR não deveria ser chamado para página com texto suficiente")

    monkeypatch.setattr(leitor_cnis, "_create_ocr_engine", fail_if_called)

    text, pages, warnings, ocr_pages, requested_pages, rejected = leitor_cnis._extract_pdf_text_details(pdf_path)

    assert pages == 1
    assert "EXTRATO PREVIDENCIARIO CNIS" in text
    assert ocr_pages == []
    assert requested_pages == []
    assert rejected == []
    assert not any("OCR local executado" in warning for warning in warnings)


def test_pdf_digitalizado_usa_ocr_e_registra_linhas_rejeitadas(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "cnis-digitalizado.pdf"
    document = pymupdf.open()
    document.new_page()
    document.save(pdf_path)
    document.close()

    monkeypatch.setattr(leitor_cnis, "_create_ocr_engine", lambda: object())

    def fake_ocr(page, engine, page_number):
        assert page_number == 1
        return (
            "EXTRATO PREVIDENCIARIO CNIS\n"
            "RELACOES PREVIDENCIARIAS REMUNERACOES E CONTRIBUICOES\n"
            "01/2020",
            [{
                "pagina": 1,
                "texto": "1.500,00",
                "confianca": 0.71,
            }],
        )

    monkeypatch.setattr(leitor_cnis, "_run_page_ocr", fake_ocr)

    text, pages, warnings, ocr_pages, requested_pages, rejected = leitor_cnis._extract_pdf_text_details(pdf_path)

    assert pages == 1
    assert "01/2020" in text
    assert "1.500,00" not in text
    assert ocr_pages == [1]
    assert requested_pages == [1]
    assert rejected[0]["confianca"] == 0.71
    assert any("confiança máxima MÉDIA" in warning for warning in warnings)
    assert any("não foram usadas na extração estruturada" in warning for warning in warnings)

def test_engine_ocr_configura_reconhecimento_em_portugues(monkeypatch) -> None:
    import sys

    calls = {}
    class FakeRapidOCR:
        def __init__(self, params):
            calls["params"] = params

    fake_module = SimpleNamespace(
        RapidOCR=FakeRapidOCR,
        ModelType=SimpleNamespace(SMALL="small-model"),
        OCRVersion=SimpleNamespace(PPOCRV6="pp-ocr-v6"),
    )
    monkeypatch.setitem(sys.modules, "rapidocr", fake_module)

    engine = leitor_cnis._create_ocr_engine()

    assert isinstance(engine, FakeRapidOCR)
    assert calls["params"]["Rec.lang_type"] == "pt"
    assert calls["params"]["Det.lang_type"] == "pt"
    assert calls["params"]["Rec.model_type"] == "small-model"

def test_rapidocr_local_carrega_modelos_e_executa_inferencia() -> None:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1400, 320), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=64)
    draw.text((35, 90), "EXTRATO CNIS 01/2020", fill="black", font=font)

    engine = leitor_cnis._create_ocr_engine()
    result = engine(image)

    assert result is not None
    assert hasattr(result, "txts")
    assert hasattr(result, "scores")

    # Não basta inicializar o motor: esta regressão exige reconhecimento real
    # das palavras de controle desenhadas na imagem sintética em português.
    recognized_text = " ".join(str(text) for text in (result.txts or [])).upper()
    assert "EXTRATO" in recognized_text, (
        f"O OCR carregou, mas não reconheceu a palavra de controle EXTRATO: {recognized_text!r}"
    )
    assert "CNIS" in recognized_text, (
        f"O OCR carregou, mas não reconheceu a sigla de controle CNIS: {recognized_text!r}"
    )

def test_pdf_misto_com_texto_parcial_e_imagem_de_fundo_tambem_usa_ocr(tmp_path: Path, monkeypatch) -> None:
    from io import BytesIO
    from PIL import Image

    pdf_path = tmp_path / "cnis-misto.pdf"
    buffer = BytesIO()
    Image.new("RGB", (600, 800), "white").save(buffer, format="PNG")

    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=buffer.getvalue())
    page.insert_text(
        (35, 50),
        "EXTRATO PREVIDENCIARIO CNIS " + ("TEXTO PARCIAL EXTRAIDO " * 8),
    )
    document.save(pdf_path)
    document.close()

    calls = []
    monkeypatch.setattr(leitor_cnis, "_create_ocr_engine", lambda: object())

    def fake_ocr(page, engine, page_number):
        calls.append(page_number)
        return "RELACOES PREVIDENCIARIAS 01/2020", []

    monkeypatch.setattr(leitor_cnis, "_run_page_ocr", fake_ocr)

    text, pages, warnings, ocr_pages, requested_pages, rejected = leitor_cnis._extract_pdf_text_details(pdf_path)

    assert pages == 1
    assert len(text.replace(" ", "")) >= 80
    assert calls == [1]
    assert ocr_pages == [1]
    assert requested_pages == [1]
    assert "01/2020" in text
    assert rejected == []
    assert any("área relevante" in warning for warning in warnings)

def test_dados_de_pagina_ocr_nunca_recebem_confianca_alta(tmp_path: Path, monkeypatch) -> None:
    pdf_path = tmp_path / "cnis-ocr-confianca.pdf"
    document = pymupdf.open()
    document.new_page()
    document.save(pdf_path)
    document.close()

    extracted = (
        "EXTRATO PREVIDENCIARIO CNIS\\n"
        "CONTRIBUICOES - SEQ. 1\\n"
        "Competência Data Pgto. Valor da Contribuição Salário de Contribuição\\n"
        "01/2020 15/02/2020 200,00 1.500,00"
    )
    monkeypatch.setattr(
        leitor_cnis,
        "_extract_pdf_text_details",
        lambda _path: (extracted, 1, [], [1], [1], []),
    )

    result = leitor_cnis.read_cnis(pdf_path)

    assert len(result.remuneracoes) == 1
    assert result.remuneracoes[0].salario_contribuicao_centavos == 150000
    assert result.remuneracoes[0].confianca == "MEDIA"
    assert result.paginas_ocr == [1]
    assert result.paginas_ocr_solicitadas == [1]
    assert result.to_dict()["paginas_ocr"] == [1]
    assert result.to_dict()["paginas_ocr_solicitadas"] == [1]

def test_pdf_misto_registra_ocr_solicitado_quando_motor_falha(tmp_path: Path, monkeypatch) -> None:
    from io import BytesIO
    from PIL import Image

    pdf_path = tmp_path / "cnis-misto-ocr-falhou.pdf"
    buffer = BytesIO()
    Image.new("RGB", (600, 800), "white").save(buffer, format="PNG")

    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=buffer.getvalue())
    page.insert_text(
        (35, 50),
        "EXTRATO PREVIDENCIARIO CNIS " + ("TEXTO PARCIAL EXTRAIDO " * 8),
    )
    document.save(pdf_path)
    document.close()

    def fail_engine():
        raise leitor_cnis.CNISReaderError("O mecanismo OCR local não está instalado.")

    monkeypatch.setattr(leitor_cnis, "_create_ocr_engine", fail_engine)

    text, pages, warnings, ocr_pages, requested_pages, rejected = (
        leitor_cnis._extract_pdf_text_details(pdf_path)
    )

    assert "EXTRATO PREVIDENCIARIO CNIS" in text
    assert pages == 1
    assert ocr_pages == []
    assert requested_pages == [1]
    assert rejected == []
    assert any("OCR local não está instalado" in warning for warning in warnings)
