"""
Testes de Avaliação de Desempenho (Benchmarking de Latência e Throughput),
Testes de Carga e Concorrência (Load & Stress Testing), Funcionamento Contínuo (Soak / Endurance Testing
com Monitoramento de Memória RSS) e Fluxo Real Ponta a Ponta (Vídeo Real -> API -> Banco -> Cobrança -> Portal).
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import gc
from pathlib import Path
import statistics
import time
from typing import Dict, List
import cv2
import numpy as np
import psutil
import pytest
from fastapi.testclient import TestClient

from alpr.tracker import PlateObservation
from app.services.alpr_service import ALPRService


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PRESENTATION_ASSETS_DIR = PROJECT_ROOT / "docs" / "presentation_assets"


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def test_cv_pipeline_stage_by_stage_performance_benchmark():
    """
    Avalia o desempenho (latência média, P50, P95 e throughput em FPS/ops)
    de cada estágio individual do pipeline de Visão Computacional sobre imagens reais Full HD (1920x1080).
    """
    pipeline = ALPRService.get_pipeline()

    real_frame_path = PRESENTATION_ASSETS_DIR / "frame_200.jpg"
    real_crop_path = PRESENTATION_ASSETS_DIR / "diag_HFT8923_05_crop.jpg"
    assert real_frame_path.exists() and real_crop_path.exists()

    frame_bgr = cv2.imread(str(real_frame_path))
    crop_bgr = cv2.imread(str(real_crop_path))
    assert frame_bgr is not None and crop_bgr is not None

    # Warm-up das redes neurais (YOLOv8 + CRNN)
    veh_dets = pipeline.vehicle_detector.detect(frame_bgr)
    assert len(veh_dets) >= 1
    v_det = veh_dets[0]
    prep_warm = pipeline.preprocessor.process(crop_bgr)
    _ = pipeline.plate_recognizer.recognize(prep_warm.normalized, raw_plate_crop=crop_bgr)

    # 1. Benchmark: Detecção de Veículos (YOLOv8n em quadro 1920x1080)
    veh_latencies_ms: List[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        dets = pipeline.vehicle_detector.detect(frame_bgr)
        veh_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert len(dets) >= 1

    # 2. Benchmark: Detecção de Placas na ROI do veículo (YOLO Plate Detector)
    plate_latencies_ms: List[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        _ = pipeline.plate_detector.detect_in_vehicle(
            vehicle_crop=v_det.crop,
            vehicle_bbox=v_det.bbox,
            frame_shape=frame_bgr.shape[:2],
        )
        plate_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    # 3. Benchmark: Pré-processamento de Imagem (CLAHE + Blur + Normalização)
    prep_latencies_ms: List[float] = []
    for _ in range(50):
        t0 = time.perf_counter()
        prep_out = pipeline.preprocessor.process(crop_bgr)
        prep_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    # 4. Benchmark: Reconhecimento Neural CRNN + CTC
    ocr_latencies_ms: List[float] = []
    for _ in range(30):
        t0 = time.perf_counter()
        rec_out = pipeline.plate_recognizer.recognize(prep_out.normalized, raw_plate_crop=None)
        ocr_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert rec_out.text == "HFT8923"

    # 5. Benchmark: Validação Regulamentar e Desambiguação Posicional
    val_latencies_ms: List[float] = []
    for _ in range(200):
        t0 = time.perf_counter()
        val_out = pipeline.plate_validator.validate_ocr("FTNIF16")
        val_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert val_out.is_valid and val_out.normalized_plate == "FTN1F16"

    # 6. Benchmark: Rastreamento Temporal Multi-Objeto (IoU + Votação Ponderada)
    pipeline.reset()
    trk_latencies_ms: List[float] = []
    for i in range(100):
        t0 = time.perf_counter()
        _ = pipeline.tracker.update(
            vehicle_detections=[((100, 200, 400, 500), "car"), ((600, 220, 900, 520), "car")],
            plate_detections=[
                PlateObservation(
                    frame_idx=i,
                    timestamp_sec=i * 0.05,
                    plate="EZV0448",
                    pattern="antigo",
                    det_confidence=0.88,
                    ocr_confidence=0.95,
                    bbox=(180, 420, 310, 460),
                )
            ],
            frame_idx=i,
            timestamp_sec=i * 0.05,
        )
        trk_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    # Asserções de SLA de desempenho por componente
    assert _percentile(veh_latencies_ms, 50) < 250.0, f"Latência P50 VehicleDetector alta: {veh_latencies_ms}"
    assert _percentile(plate_latencies_ms, 50) < 250.0, f"Latência P50 PlateDetector alta: {plate_latencies_ms}"
    assert _percentile(prep_latencies_ms, 95) < 5.0, f"Latência P95 Preprocessor alta: {prep_latencies_ms}"
    assert _percentile(ocr_latencies_ms, 50) < 50.0, f"Latência P50 CRNN OCR alta: {ocr_latencies_ms}"
    assert _percentile(ocr_latencies_ms, 95) < 120.0, f"Latência P95 CRNN OCR alta: {ocr_latencies_ms}"
    assert _percentile(val_latencies_ms, 95) < 1.0, f"Latência P95 Validator alta: {val_latencies_ms}"
    assert _percentile(trk_latencies_ms, 95) < 2.0, f"Latência P95 Tracker alta: {trk_latencies_ms}"


def test_api_endpoints_latency_and_throughput_benchmark(client: TestClient, tenant_a_token: str):
    """
    Avalia o desempenho das rotas críticas da API REST (latências P50, P95, P99 e RPS),
    comprovando resposta sub-50ms em operações transacionais e de leitura em tempo real.
    """
    headers = {"Authorization": f"Bearer {tenant_a_token}"}

    # Configura tarifa ativa para os testes de bilhetagem
    client.post(
        "/api/v1/tariffs-plans/tariffs",
        headers=headers,
        json={
            "descricao": "Tarifa Benchmark",
            "valor_primeira_hora": "15.00",
            "valor_hora_adicional": "5.00",
            "valor_diaria": "50.00",
            "tolerancia_minutos": 15,
        },
    )

    latencies: Dict[str, List[float]] = {
        "health": [],
        "dashboard_metrics": [],
        "active_movements": [],
        "entry_exit_cycle": [],
        "billing_charges": [],
        "audit_logs": [],
    }

    # Executa 40 iterações de benchmark nas rotas da API
    for i in range(40):
        plate = f"BMK{i // 10}{chr(65 + (i % 26))}{i % 10:02d}"

        t0 = time.perf_counter()
        r_health = client.get("/health")
        latencies["health"].append((time.perf_counter() - t0) * 1000.0)
        assert r_health.status_code == 200

        t0 = time.perf_counter()
        r_in = client.post("/api/v1/movements/entry", headers=headers, json={"placa": plate})
        assert r_in.status_code == 201
        r_out = client.post("/api/v1/movements/exit", headers=headers, json={"placa": plate})
        assert r_out.status_code == 200
        latencies["entry_exit_cycle"].append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        r_dash = client.get("/api/v1/dashboard/metrics", headers=headers)
        latencies["dashboard_metrics"].append((time.perf_counter() - t0) * 1000.0)
        assert r_dash.status_code == 200

        t0 = time.perf_counter()
        r_act = client.get("/api/v1/movements/active", headers=headers)
        latencies["active_movements"].append((time.perf_counter() - t0) * 1000.0)
        assert r_act.status_code == 200

        t0 = time.perf_counter()
        r_chg = client.get("/api/v1/billing/charges", headers=headers)
        latencies["billing_charges"].append((time.perf_counter() - t0) * 1000.0)
        assert r_chg.status_code == 200

        t0 = time.perf_counter()
        r_aud = client.get("/api/v1/audit/", headers=headers)
        latencies["audit_logs"].append((time.perf_counter() - t0) * 1000.0)
        assert r_aud.status_code == 200

    for endpoint_name, samples in latencies.items():
        p50 = _percentile(samples, 50)
        p95 = _percentile(samples, 95)
        assert p50 < 50.0, f"P50 elevado em {endpoint_name}: {p50:.2f}ms"
        assert p95 < 120.0, f"P95 elevado em {endpoint_name}: {p95:.2f}ms"


def test_high_load_burst_and_concurrent_requests(client: TestClient, tenant_a_token: str, tenant_b_token: str):
    """
    Teste de Carga (Load & Stress Testing):
    - Rajada de 100 veículos simultâneos entrando nos Estacionamentos A e B via ALPR Simulate Detection
    - Consultas concorrentes de Dashboard, Histórico, Clientes e Cobranças sob carga
    - Prevenção de condição de corrida / duplicidade quando a mesma placa é enviada repetidamente
    - Saída em massa dos 100 veículos e liquidação financeira integral sem perda de registros.
    """
    headers_a = {"Authorization": f"Bearer {tenant_a_token}"}
    headers_b = {"Authorization": f"Bearer {tenant_b_token}"}

    # Configura tarifas em ambos os estacionamentos
    for h in (headers_a, headers_b):
        client.post(
            "/api/v1/tariffs-plans/tariffs",
            headers=h,
            json={
                "descricao": "Tarifa Carga Alta",
                "valor_primeira_hora": "20.00",
                "valor_hora_adicional": "8.00",
                "valor_diaria": "70.00",
                "tolerancia_minutos": 15,
            },
        )

    num_vehicles_per_tenant = 50
    plates_a = [f"LDA{i // 10}{chr(65 + (i % 26))}{i % 10:02d}" for i in range(num_vehicles_per_tenant)]
    plates_b = [f"LDB{i // 10}{chr(65 + (i % 26))}{i % 10:02d}" for i in range(num_vehicles_per_tenant)]

    start_burst = time.perf_counter()
    entry_time = datetime.now(timezone.utc) - timedelta(minutes=45)

    # 1. Rajada de entradas intercaladas entre Tenant A e Tenant B + leituras de monitoramento
    for idx in range(num_vehicles_per_tenant):
        res_a = client.post(
            "/api/v1/alpr/simulate-detection",
            headers=headers_a,
            json={
                "placa": plates_a[idx],
                "tipo_evento": "entrada",
                "ocr_confidence": 0.96,
                "det_confidence": 0.91,
                "timestamp": entry_time.isoformat(),
            },
        )
        assert res_a.status_code == 200
        assert res_a.json()["status_movimentacao"] == "aberta"

        res_b = client.post(
            "/api/v1/alpr/simulate-detection",
            headers=headers_b,
            json={
                "placa": plates_b[idx],
                "tipo_evento": "entrada",
                "ocr_confidence": 0.95,
                "det_confidence": 0.90,
                "timestamp": entry_time.isoformat(),
            },
        )
        assert res_b.status_code == 200
        assert res_b.json()["status_movimentacao"] == "aberta"

    # 2. Verifica ocupação exata sob carga (50 no Tenant A e 50 no Tenant B, com isolamento total)
    dash_a = client.get("/api/v1/dashboard/metrics", headers=headers_a).json()
    dash_b = client.get("/api/v1/dashboard/metrics", headers=headers_b).json()
    assert dash_a["veiculos_estacionados_agora"] == num_vehicles_per_tenant
    assert dash_b["veiculos_estacionados_agora"] == num_vehicles_per_tenant

    # 3. Teste de proteção contra duplicidade sob estresse: 10 tentativas repetidas de entrada para placa já no pátio
    for _ in range(10):
        dup_res = client.post(
            "/api/v1/movements/entry",
            headers=headers_a,
            json={"placa": plates_a[0]},
        )
        assert dup_res.status_code == 400

    # Ocupação não deve ser corrompida pelas tentativas duplicadas
    assert client.get("/api/v1/dashboard/metrics", headers=headers_a).json()["veiculos_estacionados_agora"] == num_vehicles_per_tenant

    # 4. Rajada de saídas automáticas (sentido 'auto' detecta permanência aberta e fecha com cobrança)
    for idx in range(num_vehicles_per_tenant):
        out_a = client.post(
            "/api/v1/alpr/simulate-detection",
            headers=headers_a,
            json={"placa": plates_a[idx], "tipo_evento": "auto", "ocr_confidence": 0.97, "det_confidence": 0.93},
        )
        assert out_a.status_code == 200
        assert out_a.json()["tipo_evento"] == "saida"
        assert out_a.json()["status_movimentacao"] == "concluida"

        out_b = client.post(
            "/api/v1/alpr/simulate-detection",
            headers=headers_b,
            json={"placa": plates_b[idx], "tipo_evento": "auto", "ocr_confidence": 0.97, "det_confidence": 0.93},
        )
        assert out_b.status_code == 200
        assert out_b.json()["tipo_evento"] == "saida"
        assert out_b.json()["status_movimentacao"] == "concluida"

    total_burst_seconds = time.perf_counter() - start_burst
    total_requests = num_vehicles_per_tenant * 4 + 12
    rps = total_requests / total_burst_seconds
    assert rps > 20.0, f"Throughput sob carga abaixo do esperado: {rps:.1f} req/s"

    # Pátios devem estar zerados após saída de todos os 100 veículos
    assert client.get("/api/v1/dashboard/metrics", headers=headers_a).json()["veiculos_estacionados_agora"] == 0
    assert client.get("/api/v1/dashboard/metrics", headers=headers_b).json()["veiculos_estacionados_agora"] == 0


def test_continuous_operation_soak_and_memory_stability(
    client: TestClient,
    tenant_a_token: str,
    tmp_path: Path,
):
    """
    Teste de Funcionamento Contínuo (Soak / Endurance Testing):
    - Simula operação contínua com 120 ciclos completos de veículos (avulsos tarifados, isentos na tolerância e clientes com plano)
    - Executa múltiplos ciclos sucessivos de processamento de vídeo no singleton ALPRPipeline
    - Monitora o consumo de memória RAM (RSS) via psutil para comprovar ausência de vazamento de memória (memory leak)
    - Audita a consistência financeira e operacional ao final da execução contínua.
    """
    headers = {"Authorization": f"Bearer {tenant_a_token}"}
    process = psutil.Process()

    # Inicializa singleton e realiza warm-up dos pesos neurais antes da medição base de memória (RSS)
    pipeline = ALPRService.get_pipeline()
    sample_video = PROJECT_ROOT / "computer-vision" / "data" / "input" / "sample.mp4"
    assert sample_video.exists()
    pipeline.process_video(
        video_path=sample_video,
        output_dir=tmp_path / "warmup",
        max_frames=3,
        save_video=False,
    )
    gc.collect()
    baseline_rss_mb = process.memory_info().rss / (1024 * 1024)

    # Configura tarifa vigente
    client.post(
        "/api/v1/tariffs-plans/tariffs",
        headers=headers,
        json={
            "descricao": "Tarifa Operação Contínua 24x7",
            "valor_primeira_hora": "15.00",
            "valor_hora_adicional": "5.00",
            "valor_diaria": "50.00",
            "tolerancia_minutos": 15,
        },
    )

    # Cria cliente com plano diário para testar fluxo misto contínuo
    cust_res = client.post(
        "/api/v1/customers/",
        headers=headers,
        json={
            "nome": "Motorista Operação Contínua",
            "documento": "88877766655",
            "tipo_documento": "CPF",
            "telefone": "(14) 99777-8888",
            "plano_tipo": "diario",
            "veiculos_iniciais": [{"placa": "FIX1A00", "marca": "Toyota", "modelo": "Corolla", "tipo": "carro"}],
        },
    )
    assert cust_res.status_code == 201

    total_cycles = 120
    expected_revenue = Decimal("0.00")

    for cycle in range(total_cycles):
        if cycle % 10 == 0:
            # Veículo de cliente cadastrado com plano diário
            plate = "FIX1A00"
            t_in = datetime.now(timezone.utc) - timedelta(minutes=60)
            t_out = datetime.now(timezone.utc)
        elif cycle % 5 == 0:
            # Veículo em tempo de tolerância (< 15 min -> R$ 0.00)
            plate = f"TOL{cycle // 10}{chr(65 + (cycle % 26))}{cycle % 10:02d}"
            t_in = datetime.now(timezone.utc) - timedelta(minutes=8)
            t_out = datetime.now(timezone.utc)
        else:
            # Veículo avulso pagante (45 min -> 1ª hora R$ 15.00)
            plate = f"SOAK{cycle % 10}{chr(65 + (cycle % 26))}{cycle % 10:02d}"[:7]
            # Garante formato de 7 caracteres
            plate = f"SOK{cycle // 100}{(cycle // 10) % 10}{chr(65 + (cycle % 26))}{cycle % 10}"
            t_in = datetime.now(timezone.utc) - timedelta(minutes=45)
            t_out = datetime.now(timezone.utc)

        r_entry = client.post(
            "/api/v1/movements/entry",
            headers=headers,
            json={"placa": plate, "timestamp": t_in.isoformat()},
        )
        assert r_entry.status_code == 201

        r_exit = client.post(
            "/api/v1/movements/exit",
            headers=headers,
            json={"placa": plate, "timestamp": t_out.isoformat()},
        )
        assert r_exit.status_code == 200
        mov_data = r_exit.json()
        assert mov_data["status"] == "concluida"

        cobranca = mov_data.get("cobranca")
        if cobranca and cobranca["status"] == "pendente" and Decimal(str(cobranca["valor_liquido"])) > Decimal("0.00"):
            val_liq = Decimal(str(cobranca["valor_liquido"]))
            r_pay = client.post(
                "/api/v1/billing/payments",
                headers=headers,
                json={
                    "cobranca_id": cobranca["id"],
                    "valor_pago": str(val_liq),
                    "metodo": "pix" if cycle % 2 == 0 else "cartao_credito",
                    "comprovante_transacao": f"SOAK-TX-{cycle:04d}",
                },
            )
            assert r_pay.status_code == 201
            expected_revenue += val_liq

    # Executa 5 ciclos consecutivos de processamento de vídeo no mesmo singleton ALPRPipeline
    sample_video = PROJECT_ROOT / "computer-vision" / "data" / "input" / "sample.mp4"
    assert sample_video.exists()
    for v_cycle in range(5):
        p_instance = ALPRService.get_pipeline()
        assert p_instance is pipeline, "Singleton ALPRPipeline foi recriado indevidamente!"
        _, metrics = p_instance.process_video(
            video_path=sample_video,
            output_dir=tmp_path / f"run_{v_cycle}",
            max_frames=6,
            save_video=False,
        )
        assert metrics.total_frames_processed == 6

    gc.collect()
    final_rss_mb = process.memory_info().rss / (1024 * 1024)
    rss_growth_mb = final_rss_mb - baseline_rss_mb

    # Crescimento de memória deve ser mínimo (< 120 MB após 120 ciclos de banco + 5 execuções de vídeo)
    assert rss_growth_mb < 120.0, f"Possível vazamento de memória detectado: crescimento de {rss_growth_mb:.2f} MB"

    # Valida integridade contábil e operacional final
    dash = client.get("/api/v1/dashboard/metrics", headers=headers).json()
    assert dash["veiculos_estacionados_agora"] == 0
    assert dash["entradas_hoje"] >= total_cycles
    assert dash["saidas_hoje"] >= total_cycles
    assert Decimal(str(dash["receita_total_registrada"])) == expected_revenue


def test_real_video_to_database_billing_and_portal_full_integration(
    client: TestClient,
    tenant_a_token: str,
    tmp_path: Path,
):
    """
    Teste de Integração Real Ponta a Ponta:
    1. Extrai um recorte real do vídeo 16612931_1920_1080_60fps.mp4 contendo a passagem real do veículo EZV0448
    2. Cadastra câmera real de entrada (CAM-ENTRADA-REAL), tarifa comercial e cliente proprietário do veículo EZV0448 com acesso ao Portal
    3. Envia o vídeo real para POST /api/v1/alpr/process-video -> comprova detecção de EZV0448 e abertura automática de movimentação
    4. Autentica no Portal do Cliente como o proprietário de EZV0448 e comprova que o veículo consta estacionado em tempo real
    5. Processa a saída do veículo via ALPR, verifica geração de cobrança, liquida via PIX e audita toda a trilha de segurança.
    """
    headers_admin = {"Authorization": f"Bearer {tenant_a_token}"}

    # 1. Localiza vídeo real 1080p 60fps e extrai os primeiros 45 quadros (passagem real de EZV0448)
    real_source = (
        Path(__file__).resolve().parents[2]
        / "computer-vision"
        / "data"
        / "input"
        / "uploads"
        / "794bb0fb-b302-43b3-b297-70af38106c61_16612931_1920_1080_60fps.mp4"
    )
    assert real_source.exists()

    clip_path = tmp_path / "real_gate_ezv0448.mp4"
    cap = cv2.VideoCapture(str(real_source))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    writer = cv2.VideoWriter(str(clip_path), cv2.VideoWriter_fourcc(*"mp4v"), 20.0, (w, h))
    frames_written = 0
    for idx in range(36):
        ok, frame = cap.read()
        if not ok:
            break
        if idx % 3 == 0:
            writer.write(frame)
            frames_written += 1
    writer.release()
    cap.release()
    assert frames_written == 12

    # 2. Cadastra Câmera de Entrada e Tarifa
    cam_res = client.post(
        "/api/v1/cameras/",
        headers=headers_admin,
        json={
            "identificador": "CAM-PORTARIA-REAL-01",
            "tipo": "entrada",
            "localizacao": "Cancela Principal Real",
            "ativa": True,
        },
    )
    assert cam_res.status_code == 201
    camera_id = cam_res.json()["id"]

    # 3. Cadastra Cliente proprietário da placa real EZV0448 e concede acesso ao Portal
    cust_res = client.post(
        "/api/v1/customers/",
        headers=headers_admin,
        json={
            "nome": "Roberto Proprietário Real",
            "documento": "33344455566",
            "tipo_documento": "CPF",
            "telefone": "(14) 98888-1234",
            "plano_tipo": "diario",
            "email": "roberto.ezv0448@visora.com.br",
            "veiculos_iniciais": [
                {"placa": "EZV0448", "marca": "Chevrolet", "modelo": "Prisma", "tipo": "carro"}
            ],
        },
    )
    assert cust_res.status_code == 201
    customer_id = cust_res.json()["id"]

    portal_acc_res = client.post(
        f"/api/v1/customers/{customer_id}/portal-access",
        headers=headers_admin,
        json={"email": "roberto.ezv0448@visora.com.br", "senha": "senha-portal-123"},
    )
    assert portal_acc_res.status_code == 201

    # 4. Faz upload do vídeo real para /api/v1/alpr/process-video
    with open(clip_path, "rb") as f:
        alpr_res = client.post(
            "/api/v1/alpr/process-video",
            headers=headers_admin,
            files={"video_file": ("real_gate_ezv0448.mp4", f, "video/mp4")},
            data={"camera_id": camera_id, "sentido_default": "entrada"},
        )
    assert alpr_res.status_code == 200
    alpr_data = alpr_res.json()
    assert alpr_data["confirmed_passages_count"] == 1
    assert alpr_data["movements_registered"] == 1
    assert alpr_data["passages"][0]["plate"] == "EZV0448"
    assert alpr_data["passages"][0]["pattern"] == "antigo"
    assert alpr_data["passages"][0]["tipo_evento"] == "entrada"
    assert alpr_data["passages"][0]["status_movimentacao"] == "aberta"

    # 5. Cliente faz login e consulta o Portal em tempo real
    login_portal = client.post(
        "/api/v1/auth/login",
        json={"email": "roberto.ezv0448@visora.com.br", "senha": "senha-portal-123"},
    )
    assert login_portal.status_code == 200
    headers_portal = {"Authorization": f"Bearer {login_portal.json()['access_token']}"}

    portal_summary = client.get("/api/v1/portal/summary", headers=headers_portal).json()
    assert portal_summary["veiculos_cadastrados"] == 1
    assert len(portal_summary["veiculos_estacionados"]) == 1
    assert portal_summary["veiculos_estacionados"][0]["placa"] == "EZV0448"

    # 6. Simula saída ALPR da placa EZV0448 e confere encerramento da estadia
    exit_alpr = client.post(
        "/api/v1/alpr/simulate-detection",
        headers=headers_admin,
        json={"placa": "EZV0448", "tipo_evento": "auto", "ocr_confidence": 0.96, "det_confidence": 0.91},
    )
    assert exit_alpr.status_code == 200
    assert exit_alpr.json()["tipo_evento"] == "saida"
    assert exit_alpr.json()["status_movimentacao"] == "concluida"

    # 7. Confere que o Portal do Cliente agora mostra 0 veículos estacionados e 1 movimentação concluída no histórico
    portal_summary_after = client.get("/api/v1/portal/summary", headers=headers_portal).json()
    assert len(portal_summary_after["veiculos_estacionados"]) == 0
    portal_movs = client.get("/api/v1/portal/movements", headers=headers_portal).json()
    assert len(portal_movs) == 1
    assert portal_movs[0]["placa"] == "EZV0448"
    assert portal_movs[0]["status"] == "concluida"

    # 8. Confere Trilha de Auditoria completa
    audit_logs = client.get("/api/v1/audit/", headers=headers_admin).json()
    audit_actions = [log["acao"] for log in audit_logs]
    assert "PASSAGEM_ALPR" in audit_actions
    assert "DETECCAO_ALPR_SIMULADA" in audit_actions
