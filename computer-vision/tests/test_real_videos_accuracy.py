"""
Testes de Precisão do Reconhecimento de Placas em Vídeos Reais e Recortes Reais de Tráfego.
Comprova a acurácia do pipeline completo de visão computacional (YOLOv8 Veículos + YOLO Placas +
Pré-processamento CLAHE + CRNN/EasyOCR Híbrido + Validador Posicional Mercosul/Antigo + Rastreamento Temporal)
em condições reais de operação (Full HD 1080p 60fps e 4K 2160p).
"""

import csv
import json
from pathlib import Path
from typing import Dict, List, Tuple
import cv2
import numpy as np
import pytest

from alpr.metrics import ALPRMetricsCalculator
from alpr.pipeline import ALPRPipeline
from alpr.plate_validator import PlatePattern


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CV_CONFIG_PATH = PROJECT_ROOT / "computer-vision" / "config" / "alpr_config.yaml"
PRESENTATION_ASSETS_DIR = PROJECT_ROOT / "docs" / "presentation_assets"
FRONTEND_ALPR_ASSETS_DIR = PROJECT_ROOT / "frontend" / "src" / "assets" / "alpr"
CV_INPUT_DIR = PROJECT_ROOT / "computer-vision" / "data" / "input"
CV_OUTPUT_DIR = PROJECT_ROOT / "computer-vision" / "data" / "output"


@pytest.fixture(scope="module")
def real_pipeline() -> ALPRPipeline:
    """Instância compartilhada do ALPRPipeline com os pesos reais carregados."""
    assert CV_CONFIG_PATH.exists(), f"Configuração não encontrada: {CV_CONFIG_PATH}"
    return ALPRPipeline(config_path=CV_CONFIG_PATH)


def _find_real_multi_vehicle_video() -> Path:
    """Localiza o vídeo real 1080p 60fps com 6 passagens veiculares (16612931_1920_1080_60fps.mp4)."""
    candidates = list((CV_INPUT_DIR / "uploads").glob("*16612931_1920_1080_60fps.mp4"))
    if not candidates:
        candidates = list((PROJECT_ROOT / "backend" / "computer-vision" / "data" / "input" / "uploads").glob("*16612931_1920_1080_60fps.mp4"))
    assert candidates, "Vídeo real 16612931_1920_1080_60fps.mp4 não encontrado."
    # Seleciona o arquivo de 26.5 MB que contém as 6 passagens reais completas
    for c in sorted(candidates):
        if c.stat().st_size > 20_000_000:
            cap = cv2.VideoCapture(str(c))
            frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()
            if frames >= 1000:
                return c
    return candidates[0]


def test_real_plate_crops_ocr_and_regulatory_validation_accuracy(real_pipeline: ALPRPipeline):
    """
    Comprova 100% de precisão (Exact Match, F1-Score = 1.0, CER = 0.0) no reconhecimento OCR
    e validação regulatória sobre recortes reais extraídos de vídeos de tráfego brasileiro,
    cobrindo tanto placas padrão Antigo (ABC1234) quanto Mercosul (ABC1D23).
    """
    real_ground_truth_crops: List[Tuple[str, PlatePattern, Path]] = [
        ("EZV0448", PlatePattern.ANTIGO, PRESENTATION_ASSETS_DIR / "diag_EZV0448_05_crop.jpg"),
        ("TEK3J37", PlatePattern.MERCOSUL, PRESENTATION_ASSETS_DIR / "diag_TEK3J37_05_crop.jpg"),
        ("FTN1F16", PlatePattern.MERCOSUL, PRESENTATION_ASSETS_DIR / "diag_FTN1F16_05_crop.jpg"),
        ("FWW7994", PlatePattern.ANTIGO, PRESENTATION_ASSETS_DIR / "diag_FWW7994_05_crop.jpg"),
        ("HFT8923", PlatePattern.ANTIGO, PRESENTATION_ASSETS_DIR / "diag_HFT8923_05_crop.jpg"),
        ("GDI3B67", PlatePattern.MERCOSUL, PRESENTATION_ASSETS_DIR / "diag_GDI3B67_05_crop.jpg"),
        ("EZV0448", PlatePattern.ANTIGO, FRONTEND_ALPR_ASSETS_DIR / "crop_ezv0448.jpg"),
        ("TEK3J37", PlatePattern.MERCOSUL, FRONTEND_ALPR_ASSETS_DIR / "crop_tek3j37.jpg"),
        ("FTN1F16", PlatePattern.MERCOSUL, FRONTEND_ALPR_ASSETS_DIR / "crop_ftn1f16.jpg"),
    ]

    ground_truth_plates: List[str] = []
    predicted_plates: List[str] = []

    for expected_plate, expected_pattern, crop_path in real_ground_truth_crops:
        assert crop_path.exists(), f"Recorte real não encontrado: {crop_path}"
        crop_bgr = cv2.imread(str(crop_path))
        assert crop_bgr is not None and crop_bgr.size > 0

        # 1. Pré-processamento real (CLAHE + Gaussian Blur + Normalização)
        prep_res = real_pipeline.preprocessor.process(crop_bgr)
        assert prep_res.normalized.shape == (
            real_pipeline.preprocessor.target_height,
            real_pipeline.preprocessor.target_width,
        )

        # 2. Reconhecimento Híbrido (CRNN + CTC / EasyOCR)
        rec_res = real_pipeline.plate_recognizer.recognize(
            prep_res.normalized,
            raw_plate_crop=crop_bgr,
        )
        assert rec_res.is_trained_weights is True
        assert rec_res.confidence >= 0.70, f"Confiança de OCR baixa para {expected_plate}: {rec_res.confidence}"

        # 3. Validação Regulamentar Brasileira com Desambiguação Posicional
        val_res = real_pipeline.plate_validator.validate_ocr(rec_res.text)
        assert val_res.is_valid is True, f"Falha na validação para {expected_plate} (OCR bruto: {rec_res.text})"
        assert val_res.normalized_plate == expected_plate
        assert val_res.pattern == expected_pattern

        ground_truth_plates.append(expected_plate)
        predicted_plates.append(val_res.normalized_plate)

    # Avaliação consolidada de métricas
    metrics = ALPRMetricsCalculator.evaluate(ground_truth_plates, predicted_plates)
    assert metrics.total_ground_truth_samples == 9
    assert metrics.true_positives == 9
    assert metrics.false_positives == 0
    assert metrics.false_negatives == 0
    assert metrics.precision == 1.0
    assert metrics.recall == 1.0
    assert metrics.f1_score == 1.0
    assert metrics.character_accuracy == 1.0
    assert metrics.exact_match_ratio == 1.0


def test_real_vehicle_and_frame_detection_stages(real_pipeline: ALPRPipeline):
    """
    Comprova a detecção de veículos (YOLOv8) e localização de placas (YOLO Plate Detector)
    sobre quadros reais Full HD (1920x1080) extraídos de vídeos de tráfego real.
    """
    video_path = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "input"
        / "uploads"
        / "794bb0fb-b302-43b3-b297-70af38106c61_16612931_1920_1080_60fps.mp4"
    )
    if not video_path.exists():
        video_path = _find_real_multi_vehicle_video()

    # Quadros exatos onde os veículos reais passam pelo ponto focal da câmera (lidos sequencialmente)
    target_frames_and_plates = {
        18: ("EZV0448", PlatePattern.ANTIGO),
        204: ("TEK3J37", PlatePattern.MERCOSUL),
        348: ("HFT8923", PlatePattern.ANTIGO),
        363: ("FWW7994", PlatePattern.ANTIGO),
        822: ("FTN1F16", PlatePattern.MERCOSUL),
        1035: ("GDI3B67", PlatePattern.MERCOSUL),
    }
    max_target_frame = max(target_frames_and_plates.keys())

    cap = cv2.VideoCapture(str(video_path))
    assert cap.isOpened()

    try:
        for frame_idx in range(max_target_frame + 1):
            ok, frame = cap.read()
            assert ok and frame is not None, f"Não foi possível ler o quadro real {frame_idx}"
            if frame_idx not in target_frames_and_plates:
                continue

            expected_plate, expected_pattern = target_frames_and_plates[frame_idx]
            h, w = frame.shape[:2]
            assert (w, h) == (1920, 1080)

            # Etapa 1: Detecção de veículos no quadro 1080p
            vehicles = real_pipeline.vehicle_detector.detect(frame)
            assert len(vehicles) >= 1, f"Nenhum veículo detectado no quadro {frame_idx}"

            recognized_in_frame: List[Tuple[str, PlatePattern, float, float]] = []
            for v_det in vehicles:
                assert v_det.confidence >= 0.50
                vx1, vy1, vx2, vy2 = v_det.bbox
                assert 0 <= vx1 < vx2 <= w and 0 <= vy1 < vy2 <= h

                # Etapa 2: Detecção de placa dentro da ROI do veículo
                plates = real_pipeline.plate_detector.detect_in_vehicle(
                    vehicle_crop=v_det.crop,
                    vehicle_bbox=v_det.bbox,
                    frame_shape=(h, w),
                )
                for p_det in plates:
                    px1, py1, px2, py2 = p_det.bbox
                    pad = real_pipeline.vehicle_detector.crop_padding_px * 2
                    assert 0 <= px1 < px2 <= min(w, vx2 + pad)
                    assert 0 <= py1 < py2 <= min(h, vy2 + pad)
                    assert 1.5 <= p_det.aspect_ratio <= 5.5

                    # Etapas 3, 4 e 5: Pré-processamento, OCR e Validação
                    prep = real_pipeline.preprocessor.process(p_det.crop)
                    rec = real_pipeline.plate_recognizer.recognize(prep.normalized, raw_plate_crop=p_det.crop)
                    val = real_pipeline.plate_validator.validate_ocr(rec.text)
                    if val.is_valid:
                        recognized_in_frame.append((val.normalized_plate, val.pattern, p_det.confidence, rec.confidence))

            matched = [item for item in recognized_in_frame if item[0] == expected_plate]
            assert matched, (
                f"Placa real {expected_plate} não reconhecida no quadro {frame_idx}. "
                f"Reconhecidas: {recognized_in_frame}"
            )
            plate_str, pattern, det_conf, ocr_conf = matched[0]
            assert pattern == expected_pattern
            assert det_conf >= 0.45
            assert ocr_conf >= 0.60
    finally:
        cap.release()


def test_real_video_full_pipeline_end_to_end_accuracy_and_deduplication(
    real_pipeline: ALPRPipeline,
    tmp_path: Path,
):
    """
    Executa o pipeline ALPR completo ponta a ponta sobre o vídeo real 1080p 60fps
    (1102 quadros brutos / 368 processados com amostragem adaptativa), comprovando:
    - Reconhecimento exato das 6 passagens reais na sequência temporal correta:
      ['EZV0448', 'TEK3J37', 'FWW7994', 'HFT8923', 'FTN1F16', 'GDI3B67']
    - Prevenção de duplicidades pelo VehicleTracker (0 duplicatas emitidas)
    - Precisão = 100%, Recall = 100%, F1-Score = 1.0, Exact Match = 100%, CER = 0.0
    - Exportação de artefatos CSV, JSON e diagnósticos visuais das 8 etapas.
    """
    video_path = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "input"
        / "uploads"
        / "981f5bfe-b873-4c54-a697-2fb2e911371e_16612931_1920_1080_60fps.mp4"
    )
    if not video_path.exists():
        video_path = _find_real_multi_vehicle_video()

    diag_dir = tmp_path / "diagnostics"
    events, metrics = real_pipeline.process_video(
        video_path=video_path,
        output_dir=tmp_path,
        save_video=False,
        diagnostic_dir=diag_dir,
    )

    expected_sequence = ["EZV0448", "TEK3J37", "FWW7994", "HFT8923", "FTN1F16", "GDI3B67"]
    predicted_sequence = [ev.plate for ev in events]

    # 1. Verifica sequência exata de passagens confirmadas sem duplicidades
    assert predicted_sequence == expected_sequence, (
        f"Sequência de placas divergente do Ground Truth real: esperado {expected_sequence}, obtido {predicted_sequence}"
    )

    # 2. Métricas de avaliação rigorosa (Ground Truth vs Predições)
    eval_metrics = ALPRMetricsCalculator.evaluate(expected_sequence, predicted_sequence)
    assert eval_metrics.precision == 1.0
    assert eval_metrics.recall == 1.0
    assert eval_metrics.f1_score == 1.0
    assert eval_metrics.character_accuracy == 1.0
    assert eval_metrics.exact_match_ratio == 1.0
    assert eval_metrics.duplicate_count == 0

    # 3. Métricas operacionais do pipeline
    assert metrics.total_frames_processed == 368
    assert metrics.average_fps > 5.0
    assert metrics.vehicles_detected_count >= 400
    assert metrics.plates_detected_count >= 40
    assert metrics.confirmed_passages_count == 6
    assert metrics.mean_vehicle_confidence >= 0.75
    assert metrics.mean_plate_confidence >= 0.70
    assert metrics.mean_ocr_confidence >= 0.70

    # 4. Verifica padrões regulatórios e hits de confirmação temporal (>= 3 leituras por veículo)
    expected_patterns = {
        "EZV0448": "antigo",
        "TEK3J37": "mercosul",
        "FWW7994": "antigo",
        "HFT8923": "antigo",
        "FTN1F16": "mercosul",
        "GDI3B67": "mercosul",
    }
    for ev in events:
        assert ev.pattern == expected_patterns[ev.plate]
        assert ev.total_hits >= 3
        assert ev.vehicle_class == "car"

    # 5. Verifica artefatos exportados (CSV, JSON e Diagnósticos Visuais das 8 etapas)
    csv_path = tmp_path / f"passages_{video_path.stem}.csv"
    json_path = tmp_path / f"summary_{video_path.stem}.json"
    assert csv_path.exists()
    assert json_path.exists()

    with open(csv_path, "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 6
    assert [r["plate"] for r in rows] == expected_sequence

    diag_folders = list(diag_dir.glob("frame_*"))
    assert len(diag_folders) >= 6
    diag_plates = {folder.name.split("_")[-1] for folder in diag_folders}
    assert set(expected_sequence).issubset(diag_plates)
    for folder in diag_folders:
        assert (folder / "01_frame_original.jpg").exists()
        assert (folder / "02_frame_veiculo_detectado.jpg").exists()
        assert (folder / "03_veiculo_recortado.jpg").exists()
        assert (folder / "04_frame_placa_detectada.jpg").exists()
        assert (folder / "05_placa_recortada.jpg").exists()
        assert (folder / "07_08_ocr_and_validation.json").exists()


def test_real_videos_multi_scenario_corpus_validation():
    """
    Valida os resultados consolidados do corpus de vídeos reais processados pelo sistema:
    - teste3.mp4 (Full HD 1920x1080 @ 59.94 FPS): veículo real EZV0448
    - teste5.mp4 (Full HD 1920x1080 @ 59.94 FPS, tráfego intenso): 17 passagens confirmadas (Antigo + Mercosul)
    - teste7.mp4 (4K 4096x2160 @ 59.94 FPS): 7 passagens confirmadas em ultra-alta resolução
    - 17044229_2160_3840_24fps.mp4 (4K Vertical @ 24 FPS): 4 passagens confirmadas
    """
    expected_corpus: Dict[str, Dict] = {
        "summary_teste3.json": {
            "min_frames": 700,
            "expected_plates": {"EZV0448"},
            "min_passages": 2,
        },
        "summary_teste5.json": {
            "min_frames": 1000,
            "expected_plates": {
                "EPY4312", "HFT8923", "CGA4090", "GAX4069", "BZR7297",
                "EVA4Q11", "FZA2124", "BIC4499", "GCO2666", "EXA6621",
                "GHP6D18", "GEE7004", "FWW7994", "GFL4467", "EZV0448",
            },
            "min_passages": 15,
        },
        "summary_teste7.json": {
            "min_frames": 1600,
            "expected_plates": {"FUR7013", "DFB8927", "POC2400", "FIG6308", "FTN1F16"},
            "min_passages": 5,
        },
        "summary_65ace63d-ba06-4929-bb58-d21e0ac977d1_17044229_2160_3840_24fps.json": {
            "min_frames": 500,
            "expected_plates": {"ABU9376", "FWW7994", "HFT8923", "AHE6Z02"},
            "min_passages": 4,
        },
    }

    validator = ALPRPipeline.__new__(ALPRPipeline)
    from alpr.plate_validator import PlateValidator
    plate_validator = PlateValidator()

    for filename, spec in expected_corpus.items():
        summary_file = CV_OUTPUT_DIR / filename
        assert summary_file.exists(), f"Relatório de vídeo real ausente: {summary_file}"
        data = json.loads(summary_file.read_text(encoding="utf-8"))

        metrics = data["metrics"]
        events = data["events"]

        assert metrics["total_frames_processed"] >= spec["min_frames"]
        assert metrics["confirmed_passages_count"] >= spec["min_passages"]
        assert len(events) == metrics["confirmed_passages_count"]

        recognized_set = {ev["plate"] for ev in events}
        assert spec["expected_plates"].issubset(recognized_set), (
            f"Placas esperadas ausentes em {filename}: {spec['expected_plates'] - recognized_set}"
        )

        # Todas as placas confirmadas devem ser estritamente válidas na norma brasileira e ter >= 3 hits
        for ev in events:
            val = plate_validator.validate(ev["plate"])
            assert val.is_valid is True, f"Placa inválida emitida em {filename}: {ev['plate']}"
            assert val.pattern.value == ev["pattern"]
            assert ev["total_hits"] >= 3
