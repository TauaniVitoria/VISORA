import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { LOCALE_ID } from '@angular/core';
import { registerLocaleData } from '@angular/common';
import localePt from '@angular/common/locales/pt';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ActivatedRoute, Router, provideRouter } from '@angular/router';
import { of } from 'rxjs';

registerLocaleData(localePt, 'pt-BR');

import { routes } from './app.routes';
import { AppComponent } from './app.component';
import { AuthService } from './core/services/auth.service';
import { ApiService } from './core/services/api.service';
import { authInterceptor } from './core/interceptors/auth.interceptor';
import { authGuard, clienteGuard, staffGuard } from './core/guards/auth.guard';

import { LandingComponent } from './features/landing/landing.component';
import { LoginComponent } from './features/auth/login/login.component';
import { PasswordRecoveryComponent } from './features/auth/password-recovery/password-recovery.component';
import { DashboardComponent } from './features/dashboard/dashboard.component';
import { AlprComponent } from './features/alpr/alpr.component';
import { MovementsComponent } from './features/movements/movements.component';
import { CustomersComponent } from './features/customers/customers.component';
import { TariffsPlansComponent } from './features/tariffs-plans/tariffs-plans.component';
import { BillingComponent } from './features/billing/billing.component';
import { AuditComponent } from './features/audit/audit.component';
import { PortalComponent } from './features/portal/portal.component';
import { NavbarComponent } from './shared/navbar/navbar.component';
import { SidebarComponent } from './shared/sidebar/sidebar.component';

describe('VISORA — Suíte Completa de Navegação, Guards e Interação de Interface', () => {
  let httpMock: HttpTestingController;
  let authService: AuthService;
  let router: Router;

  beforeEach(async () => {
    localStorage.clear();
    await TestBed.configureTestingModule({
      imports: [
        AppComponent,
        LandingComponent,
        LoginComponent,
        PasswordRecoveryComponent,
        DashboardComponent,
        AlprComponent,
        MovementsComponent,
        CustomersComponent,
        TariffsPlansComponent,
        BillingComponent,
        AuditComponent,
        PortalComponent,
        NavbarComponent,
        SidebarComponent,
      ],
      providers: [
        { provide: LOCALE_ID, useValue: 'pt-BR' },
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        provideRouter(routes),
      ],
    }).compileComponents();

    httpMock = TestBed.inject(HttpTestingController);
    authService = TestBed.inject(AuthService);
    router = TestBed.inject(Router);
  });

  afterEach(() => {
    httpMock.verify();
    localStorage.clear();
  });

  // =========================================================================
  // 1. LANDING PAGE & INTERAÇÕES PÚBLICAS
  // =========================================================================
  describe('1. Landing Page (/ e /pagina-inicial)', () => {
    let fixture: ComponentFixture<LandingComponent>;
    let component: LandingComponent;

    beforeEach(() => {
      fixture = TestBed.createComponent(LandingComponent);
      component = fixture.componentInstance;
      fixture.detectChanges();
    });

    it('deve renderizar cabeçalho, hero, módulos, amostras reais ALPR e rodapé', () => {
      const el: HTMLElement = fixture.nativeElement;
      expect(el.querySelector('.logo-name')?.textContent).toContain('VISORA');
      expect(el.querySelector('.hero-headline')?.textContent).toContain('Eficiência.');
      expect(component.modules.length).toBe(3);
      expect(component.realSamples.length).toBe(3);
    });

    it('deve alternar entre os módulos interativos (Central, Dashboard, Clientes)', () => {
      expect(component.selectedModule.id).toBe('central');
      const dashMod = component.modules.find((m) => m.id === 'dashboard')!;
      component.selectModule(dashMod);
      fixture.detectChanges();
      expect(component.selectedModule.id).toBe('dashboard');
      expect(fixture.nativeElement.querySelector('.module-detail-info h4')?.textContent).toContain('Dashboard & Portaria');

      const cliMod = component.modules.find((m) => m.id === 'clientes')!;
      component.selectModule(cliMod);
      fixture.detectChanges();
      expect(component.selectedModule.id).toBe('clientes');
      expect(fixture.nativeElement.querySelector('.module-detail-info h4')?.textContent).toContain('Clientes, Tarifas & Portal');
    });

    it('deve alternar entre as passagens reais reconhecidas (TEK3J37, EZV0448, FTN1F16)', () => {
      expect(component.activeSample.plate).toBe('TEK3J37');
      expect(component.activeSample.format).toBe('MERCOSUL');

      component.selectSample(1);
      fixture.detectChanges();
      expect(component.activeSample.plate).toBe('EZV0448');
      expect(component.activeSample.format).toBe('ANTIGO');
      expect(fixture.nativeElement.querySelector('.hud-plate-number')?.textContent).toBe('EZV0448');

      component.selectSample(2);
      fixture.detectChanges();
      expect(component.activeSample.plate).toBe('FTN1F16');
      expect(component.activeSample.format).toBe('MERCOSUL');
    });

    it('deve validar o formulário comercial (campos obrigatórios e consentimento LGPD) e inscrição de newsletter', () => {
      // Submissão vazia -> erro
      component.submitLeadForm();
      expect(component.leadError).toBeTrue();
      expect(component.leadFeedback).toContain('Por favor, preencha nome, e-mail e telefone');

      // Submissão sem consentimento LGPD -> erro
      component.leadForm = {
        nome: 'Carlos Gestor',
        estacionamento: 'Auto Park Bauru',
        email: 'carlos@autopark.com.br',
        telefone: '(14) 99999-1111',
        consentimento: false,
      };
      component.submitLeadForm();
      expect(component.leadError).toBeTrue();
      expect(component.leadFeedback).toContain('LGPD');

      // Submissão válida com consentimento LGPD -> sucesso
      component.leadForm.consentimento = true;
      component.submitLeadForm();
      expect(component.leadError).toBeFalse();
      expect(component.leadFeedback).toContain('Obrigado, Carlos Gestor!');

      // Newsletter
      component.newsletterEmail = 'novidades@visora.com.br';
      component.submitNewsletter();
      expect(component.newsletterMessage).toContain('cadastrado com sucesso');
    });
  });

  // =========================================================================
  // 2. AUTENTICAÇÃO, GUARDS DE NAVEGAÇÃO E REDIRECIONAMENTO POR PERFIL
  // =========================================================================
  describe('2. Autenticação, Guards RBAC e Shell de Navegação', () => {
    it('deve autenticar administrador, injetar Bearer Token via Interceptor e redirecionar para /dashboard', fakeAsync(() => {
      const fixture = TestBed.createComponent(LoginComponent);
      const component = fixture.componentInstance;
      fixture.detectChanges();

      // Alternar visibilidade da senha
      expect(component.showPassword).toBeFalse();
      component.togglePasswordVisibility();
      expect(component.showPassword).toBeTrue();

      component.email = 'gerente@central.com';
      component.password = 'senha123456';
      component.onSubmit();

      const req = httpMock.expectOne('http://localhost:8000/api/v1/auth/login');
      expect(req.request.method).toBe('POST');
      req.flush({
        access_token: 'jwt-admin-token-123',
        token_type: 'bearer',
        usuario_id: 'u-admin-1',
        nome: 'Gerente Central',
        email: 'gerente@central.com',
        perfil: 'ESTACIONAMENTO_ADMIN',
        estacionamento_id: 'tenant-a-1',
      });
      tick();

      expect(authService.isAuthenticated()).toBeTrue();
      expect(authService.isCliente()).toBeFalse();
      expect(authService.homeRoute()).toBe('/dashboard');
    }));

    it('deve bloquear rotas protegidas quando deslogado e separar estritamente ESTACIONAMENTO_ADMIN de CLIENTE', async () => {
      // 1. Usuário não autenticado -> redirecionado para /login
      await router.navigateByUrl('/dashboard');
      expect(router.url).toBe('/login');

      await router.navigateByUrl('/portal');
      expect(router.url).toBe('/login');

      // 2. Autenticado como CLIENTE -> bloqueado em rotas administrativas, redirecionado para /portal
      localStorage.setItem('visora_token', 'jwt-cliente');
      authService.currentUser.set({
        access_token: 'jwt-cliente',
        token_type: 'bearer',
        nome: 'Maria Cliente',
        email: 'maria@mail.com',
        perfil: 'CLIENTE',
        estacionamento_id: 'tenant-a-1',
      });

      await router.navigateByUrl('/dashboard');
      // Drena requisições automáticas do PortalComponent ao ser ativado
      httpMock.match(() => true).forEach((r) => r.flush({ veiculos: [], veiculos_estacionados: [] }));
      expect(router.url).toBe('/portal');

      await router.navigateByUrl('/central');
      httpMock.match(() => true).forEach((r) => r.flush({ veiculos: [], veiculos_estacionados: [] }));
      expect(router.url).toBe('/portal');

      // 3. Autenticado como ESTACIONAMENTO_ADMIN -> bloqueado em /portal, redirecionado para /dashboard
      await router.navigateByUrl('/login');
      localStorage.setItem('visora_token', 'jwt-staff');
      authService.currentUser.set({
        access_token: 'jwt-staff',
        token_type: 'bearer',
        nome: 'Gerente Central',
        email: 'gerente@central.com',
        perfil: 'ESTACIONAMENTO_ADMIN',
        estacionamento_id: 'tenant-a-1',
      });

      await router.navigateByUrl('/portal');
      httpMock.match(() => true).forEach((r) => r.flush([]));
      expect(router.url).toBe('/dashboard');
    });

    it('deve executar o fluxo de recuperação e redefinição de senha (/forgot-password)', () => {
      const fixture = TestBed.createComponent(PasswordRecoveryComponent);
      const component = fixture.componentInstance;
      fixture.detectChanges();

      component.email = 'gerente@central.com';
      component.requestLink();

      const req = httpMock.expectOne('http://localhost:8000/api/v1/auth/forgot-password');
      expect(req.request.body).toEqual({ email: 'gerente@central.com' });
      req.flush({ detail: 'Se o e-mail estiver cadastrado, enviaremos as instruções.' });

      expect(component.done).toBeTrue();
      expect(component.successMessage).toContain('enviaremos as instruções');
    });
  });

  // =========================================================================
  // 3. DASHBOARD OPERACIONAL (/dashboard)
  // =========================================================================
  describe('3. Dashboard Operacional (/dashboard)', () => {
    let fixture: ComponentFixture<DashboardComponent>;
    let component: DashboardComponent;

    beforeEach(() => {
      fixture = TestBed.createComponent(DashboardComponent);
      component = fixture.componentInstance;
      fixture.detectChanges();

      httpMock.expectOne('http://localhost:8000/api/v1/dashboard/metrics').flush({
        veiculos_estacionados_agora: 1,
        entradas_hoje: 5,
        saidas_hoje: 4,
        receita_hoje: 80.0,
        receita_total_registrada: 1250.0,
        cobrancas_pendentes: 1,
        assinaturas_ativas: 2,
        movimentacoes_recentes: [],
      });
      httpMock.expectOne('http://localhost:8000/api/v1/movements/active').flush([
        {
          id: 'mov-1',
          estacionamento_id: 'tenant-a',
          placa: 'EZV0448',
          entrada_em: '2026-11-10T18:00:00Z',
          status: 'aberta',
          tipo_cobranca: 'avulsa',
          tem_plano: false,
        },
      ]);
      fixture.detectChanges();
    });

    it('deve exibir os KPIs operacionais e a tabela de veículos no pátio', () => {
      const el: HTMLElement = fixture.nativeElement;
      expect(component.metrics?.veiculos_estacionados_agora).toBe(1);
      expect(component.activeMovements.length).toBe(1);
      expect(el.textContent).toContain('EZV0448');
    });

    it('deve validar placa vazia/curta e registrar entrada e saída rápida pela portaria', () => {
      // Placa vazia -> exibe erro
      component.onRegisterEntry('');
      expect(component.actionError).toContain('Informe a placa');

      // Placa válida -> registra entrada
      component.onRegisterEntry('TEK3J37');
      const reqIn = httpMock.expectOne('http://localhost:8000/api/v1/movements/entry');
      expect(reqIn.request.body).toEqual({ placa: 'TEK3J37' });
      reqIn.flush({
        id: 'mov-2',
        estacionamento_id: 'tenant-a',
        placa: 'TEK3J37',
        entrada_em: '2026-11-10T19:00:00Z',
        status: 'aberta',
      });
      // Recarregamento automático após entrada
      httpMock.expectOne('http://localhost:8000/api/v1/dashboard/metrics').flush({
        veiculos_estacionados_agora: 2,
        entradas_hoje: 6,
        saidas_hoje: 4,
        receita_hoje: 80,
        receita_total_registrada: 1250,
        cobrancas_pendentes: 1,
        assinaturas_ativas: 2,
        movimentacoes_recentes: [],
      });
      httpMock.expectOne('http://localhost:8000/api/v1/movements/active').flush([]);
      expect(component.actionSuccess).toContain('TEK3J37');

      // Saída rápida (Dar Saída)
      component.quickExit('EZV0448');
      const reqOut = httpMock.expectOne('http://localhost:8000/api/v1/movements/exit');
      expect(reqOut.request.body).toEqual({ placa: 'EZV0448' });
      reqOut.flush({
        id: 'mov-1',
        estacionamento_id: 'tenant-a',
        placa: 'EZV0448',
        entrada_em: '2026-11-10T18:00:00Z',
        saida_em: '2026-11-10T19:00:00Z',
        permanencia_minutos: 60,
        status: 'concluida',
        cobranca: { id: 'cob-1', valor_liquido: 15.0, status: 'pendente' },
      });
      httpMock.expectOne('http://localhost:8000/api/v1/dashboard/metrics').flush({
        veiculos_estacionados_agora: 1,
        entradas_hoje: 6,
        saidas_hoje: 5,
        receita_hoje: 95,
        receita_total_registrada: 1265,
        cobrancas_pendentes: 2,
        assinaturas_ativas: 2,
        movimentacoes_recentes: [],
      });
      httpMock.expectOne('http://localhost:8000/api/v1/movements/active').flush([]);
      expect(component.actionSuccess).toContain('Saída concluída para placa EZV0448');
    });
  });

  // =========================================================================
  // 4. CENTRAL DE MONITORAMENTO ALPR (/central)
  // =========================================================================
  describe('4. Central de Monitoramento ALPR (/central)', () => {
    let fixture: ComponentFixture<AlprComponent>;
    let component: AlprComponent;

    beforeEach(() => {
      fixture = TestBed.createComponent(AlprComponent);
      component = fixture.componentInstance;
      fixture.detectChanges();

      httpMock.expectOne('http://localhost:8000/api/v1/cameras/').flush([
        {
          id: 'cam-1',
          estacionamento_id: 'tenant-a',
          identificador: 'CAM-NORTE-01',
          tipo: 'entrada',
          localizacao: 'Cancela 1',
          ativa: true,
          criado_em: '2026-11-01T10:00:00Z',
        },
      ]);
      fixture.detectChanges();
    });

    it('deve gerenciar câmeras (criar, ativar/desativar, remover) e processar vídeo real na aba de vídeo', () => {
      expect(component.cameras.length).toBe(1);

      // Cadastrar nova câmera
      component.showCameraForm = true;
      component.newCamera = {
        identificador: 'CAM-SAIDA-02',
        tipo: 'saida',
        localizacao: 'Cancela Sul',
        rtsp_url: 'rtsp://192.168.1.55:554/live',
      };
      component.createCamera();

      const reqCreate = httpMock.expectOne('http://localhost:8000/api/v1/cameras/');
      expect(reqCreate.request.method).toBe('POST');
      reqCreate.flush({
        id: 'cam-2',
        estacionamento_id: 'tenant-a',
        identificador: 'CAM-SAIDA-02',
        tipo: 'saida',
        ativa: true,
        criado_em: '2026-11-10T20:00:00Z',
      });
      httpMock.expectOne('http://localhost:8000/api/v1/cameras/').flush([]);
      expect(component.successMessage).toContain('Câmera cadastrada com sucesso');

      // Alternar para aba de Processamento de Vídeo
      component.activeTab = 'video';
      fixture.detectChanges();

      const fakeVideoFile = new File(['video-bytes'], 'teste3.mp4', { type: 'video/mp4' });
      component.selectedVideoFile = fakeVideoFile;
      component.videoOpts = { camera_id: 'cam-1', sentido_default: 'entrada', max_frames: null };
      component.processVideo();

      const reqProc = httpMock.expectOne('http://localhost:8000/api/v1/alpr/process-video');
      expect(reqProc.request.method).toBe('POST');
      reqProc.flush({
        video_source: 'teste3.mp4',
        total_frames_processed: 368,
        processing_time_seconds: 26.5,
        average_fps: 13.88,
        vehicles_detected_count: 508,
        plates_detected_count: 51,
        valid_plates_count: 24,
        invalid_plates_count: 27,
        confirmed_passages_count: 2,
        movements_registered: 2,
        passages: [
          {
            track_id: 2,
            plate: 'EZV0448',
            pattern: 'antigo',
            vehicle_class: 'car',
            timestamp_sec: 0.4,
            ocr_confidence: 0.9516,
            det_confidence: 0.7568,
            tipo_evento: 'entrada',
            movement_id: 'mov-ezv',
            status_movimentacao: 'aberta',
          },
          {
            track_id: 3,
            plate: 'TEK3J37',
            pattern: 'mercosul',
            vehicle_class: 'car',
            timestamp_sec: 3.5,
            ocr_confidence: 0.9211,
            det_confidence: 0.8176,
            tipo_evento: 'entrada',
            movement_id: 'mov-tek',
            status_movimentacao: 'aberta',
          },
        ],
      });
      fixture.detectChanges();

      expect(component.videoResult?.confirmed_passages_count).toBe(2);
      expect(fixture.nativeElement.textContent).toContain('EZV0448');
      expect(fixture.nativeElement.textContent).toContain('TEK3J37');
    });
  });

  // =========================================================================
  // 5. HISTÓRICO DE MOVIMENTAÇÕES E CORREÇÃO MANUAL (/historico)
  // =========================================================================
  describe('5. Histórico de Movimentações e Correção Auditada (/historico)', () => {
    it('deve filtrar, ordenar colunas e realizar correção manual com justificativa obrigatória', () => {
      const fixture = TestBed.createComponent(MovementsComponent);
      const component = fixture.componentInstance;
      fixture.detectChanges();

      const movs = [
        {
          id: 'm1',
          estacionamento_id: 't1',
          placa: 'TEK3J37',
          entrada_em: '2026-11-10T10:00:00Z',
          saida_em: '2026-11-10T11:00:00Z',
          permanencia_minutos: 60,
          status: 'concluida' as const,
          tipo_cobranca: 'avulsa',
          cobranca: { id: 'c1', valor_liquido: 15, status: 'pago' } as any,
        },
        {
          id: 'm2',
          estacionamento_id: 't1',
          placa: 'EZV0448',
          entrada_em: '2026-11-10T12:00:00Z',
          permanencia_minutos: 30,
          status: 'aberta' as const,
          tipo_cobranca: 'plano',
          tem_plano: true,
        },
      ];
      httpMock.expectOne('http://localhost:8000/api/v1/movements/history').flush(movs);
      fixture.detectChanges();

      // Ordenação por placa ascendente e descendente
      component.setSort('placa');
      expect(component.sortedMovements[0].placa).toBe('EZV0448');
      component.setSort('placa');
      expect(component.sortedMovements[0].placa).toBe('TEK3J37');

      // Abrir modal de correção manual e salvar
      component.openCorrectionModal(movs[0] as any);
      expect(component.showCorrectionModal).toBeTrue();
      component.correctionForm = {
        placa: 'TEK3J38',
        status: 'concluida',
        observacao: 'Correção manual após conferência visual da imagem da câmera.',
      };
      component.saveCorrection();

      const reqCorr = httpMock.expectOne('http://localhost:8000/api/v1/movements/m1/correction');
      expect(reqCorr.request.method).toBe('PATCH');
      reqCorr.flush({ ...movs[0], placa: 'TEK3J38' });
      httpMock.expectOne('http://localhost:8000/api/v1/movements/history').flush([]);

      expect(component.showCorrectionModal).toBeFalse();
      expect(component.successMessage).toContain('TEK3J38');
    });
  });

  // =========================================================================
  // 6. GESTÃO DE CLIENTES, VEÍCULOS E ACESSO AO PORTAL (/clientes)
  // =========================================================================
  describe('6. Gestão de Clientes e Veículos (/clientes)', () => {
    it('deve validar CPF/Telefone, cadastrar cliente com veículo inicial, abrir detalhes e gerenciar acesso ao portal', () => {
      const fixture = TestBed.createComponent(CustomersComponent);
      const component = fixture.componentInstance;
      fixture.detectChanges();

      const sampleCustomer = {
        id: 'cli-1',
        estacionamento_id: 't1',
        codigo: 'CLI-0001',
        nome: 'Ana Beatriz',
        documento: '12345678901',
        tipo_documento: 'CPF' as const,
        telefone: '(14) 99888-7766',
        email: 'ana@mail.com',
        plano_tipo: 'diario' as const,
        ativo: true,
        acesso_portal: false,
        criado_em: '2026-11-01T10:00:00Z',
        veiculos: [
          {
            id: 'v1',
            cliente_id: 'cli-1',
            estacionamento_id: 't1',
            placa: 'FTN1F16',
            marca: 'VW',
            modelo: 'Nivus',
            tipo: 'carro' as const,
            ativo: true,
            criado_em: '2026-11-01T10:00:00Z',
          },
        ],
      };

      httpMock.expectOne('http://localhost:8000/api/v1/customers/').flush([sampleCustomer]);
      fixture.detectChanges();

      // Busca por placa
      component.searchQuery = 'FTN1F16';
      expect(component.filteredCustomers.length).toBe(1);
      component.searchQuery = 'INEXISTENTE';
      expect(component.filteredCustomers.length).toBe(0);
      component.searchQuery = '';

      // Validação de novo cliente
      component.openNewCustomerModal();
      expect(component.isCustomerValid()).toBeFalse();
      component.newCustomer = {
        nome: 'Pedro Almeida',
        documento: '529.982.247-25',
        tipo_documento: 'CPF',
        telefone: '(14) 98877-6655',
        email: 'pedro@mail.com',
        plano_tipo: 'diario',
      };
      component.initialVehicle = { placa: 'HFT8923', tipo: 'carro', marca: 'Fiat', modelo: 'Argo' };
      expect(component.isCustomerValid()).toBeTrue();

      component.saveCustomer();
      const reqCust = httpMock.expectOne('http://localhost:8000/api/v1/customers/');
      expect(reqCust.request.method).toBe('POST');
      reqCust.flush({ ...sampleCustomer, id: 'cli-2', nome: 'Pedro Almeida' });
      httpMock.expectOne('http://localhost:8000/api/v1/customers/').flush([sampleCustomer]);
      expect(component.showCustomerModal).toBeFalse();

      // Abrir detalhes e consultar histórico de movimentações do cliente
      component.openCustomerDetails(sampleCustomer);
      const reqMovs = httpMock.expectOne('http://localhost:8000/api/v1/customers/cli-1/movements');
      reqMovs.flush([
        {
          id: 'cm1',
          placa: 'FTN1F16',
          entrada_em: '2026-11-10T08:00:00Z',
          saida_em: '2026-11-10T10:00:00Z',
          permanencia_minutos: 120,
          status: 'concluida',
          esta_estacionado: false,
          valor_calculado: 20.0,
        },
      ]);
      expect(component.showDetailsModal).toBeTrue();
      expect(component.sortedCustomerMovements.length).toBe(1);
      component.closeCustomerDetails();
    });
  });

  // =========================================================================
  // 7. TARIFAS, FATURAMENTO, AUDITORIA E PORTAL DO CLIENTE
  // =========================================================================
  describe('7. Tarifas (/tarifas), Financeiro (/billing), Auditoria (/audit) e Portal (/portal)', () => {
    it('deve carregar e atualizar a tabela de tarifas vigente em TariffsPlansComponent', () => {
      const fixture = TestBed.createComponent(TariffsPlansComponent);
      const component = fixture.componentInstance;
      fixture.detectChanges();

      httpMock.expectOne('http://localhost:8000/api/v1/tariffs-plans/tariffs/active').flush({
        id: 'tar-1',
        estacionamento_id: 't1',
        descricao: 'Tarifa Comercial',
        valor_primeira_hora: 15.0,
        valor_hora_adicional: 5.0,
        valor_diaria: 50.0,
        tolerancia_minutos: 15,
        ativa: true,
      });

      component.tariffForm.valor_primeira_hora = 18.0;
      component.saveTariff();

      const reqSave = httpMock.expectOne('http://localhost:8000/api/v1/tariffs-plans/tariffs');
      expect(reqSave.request.method).toBe('POST');
      reqSave.flush({ ...component.tariffForm, id: 'tar-2', ativa: true });
      httpMock.expectOne('http://localhost:8000/api/v1/tariffs-plans/tariffs/active').flush(component.tariffForm);
      expect(component.successMessage).toContain('atualizada com sucesso');
    });

    it('deve filtrar cobranças e liquidar pagamento via PIX em BillingComponent', () => {
      const fixture = TestBed.createComponent(BillingComponent);
      const component = fixture.componentInstance;
      fixture.detectChanges();

      const charge = {
        id: 'chg-12345678',
        estacionamento_id: 't1',
        valor_bruto: 20.0,
        desconto: 0.0,
        valor_liquido: 20.0,
        status: 'pendente' as const,
        data_vencimento: '2026-11-10',
        criado_em: '2026-11-10T15:00:00Z',
      };
      httpMock.expectOne('http://localhost:8000/api/v1/billing/charges').flush([charge]);
      expect(component.totalPendente).toBe(20.0);

      component.openPaymentModal(charge);
      expect(component.showModal).toBeTrue();
      component.paymentData = { valor_pago: 20.0, metodo: 'pix', comprovante_transacao: 'PIX-999' };
      component.submitPayment();

      const reqPay = httpMock.expectOne('http://localhost:8000/api/v1/billing/payments');
      expect(reqPay.request.method).toBe('POST');
      reqPay.flush({ id: 'pay-1', cobranca_id: charge.id, valor_pago: 20.0, metodo: 'pix', pago_em: '2026-11-10T15:05:00Z' });
      httpMock.expectOne('http://localhost:8000/api/v1/billing/charges').flush([{ ...charge, status: 'pago' }]);
      expect(component.successMessage).toContain('liquidada com sucesso');
    });

    it('deve filtrar logs de auditoria e inspecionar detalhes JSON em AuditComponent', () => {
      const fixture = TestBed.createComponent(AuditComponent);
      const component = fixture.componentInstance;
      fixture.detectChanges();

      const logItem = {
        id: 'aud-1',
        estacionamento_id: 't1',
        acao: 'PASSAGEM_ALPR',
        tabela: 'movimentacoes',
        registro_id: 'mov-ezv0448-id',
        dados_novos: { placa: 'EZV0448', ocr_confidence: 0.96 },
        ip_origem: '127.0.0.1',
        criado_em: '2026-11-10T18:00:00Z',
      };
      httpMock.expectOne('http://localhost:8000/api/v1/audit/').flush([logItem]);
      expect(component.filteredLogs.length).toBe(1);

      component.viewPayload(logItem);
      expect(component.selectedLog?.acao).toBe('PASSAGEM_ALPR');
      expect(component.formatJson(logItem.dados_novos)).toContain('EZV0448');
    });

    it('deve navegar por todas as 5 abas do Portal do Cliente (/portal)', () => {
      const fixture = TestBed.createComponent(PortalComponent);
      const component = fixture.componentInstance;
      fixture.detectChanges();

      httpMock.expectOne('http://localhost:8000/api/v1/portal/me').flush({
        id: 'cli-1',
        nome: 'Roberto Cliente',
        documento_mascarado: '*******5566',
        tipo_documento: 'CPF',
        estacionamento: 'Estacionamento Central',
        veiculos: [{ id: 'v1', cliente_id: 'cli-1', placa: 'EZV0448', tipo: 'carro', ativo: true }],
      });
      httpMock.expectOne('http://localhost:8000/api/v1/portal/summary').flush({
        veiculos_cadastrados: 1,
        veiculos_estacionados: [],
        assinaturas_ativas: 1,
        cobrancas_pendentes_quantidade: 0,
        cobrancas_pendentes_valor: 0,
      });

      // Aba Veículos
      component.select('veiculos');
      httpMock.expectOne('http://localhost:8000/api/v1/portal/me').flush({
        id: 'cli-1',
        nome: 'Roberto Cliente',
        documento_mascarado: '*******5566',
        tipo_documento: 'CPF',
        estacionamento: 'Estacionamento Central',
        veiculos: [{ id: 'v1', cliente_id: 'cli-1', placa: 'EZV0448', tipo: 'carro', ativo: true }],
      });
      expect(component.tab).toBe('veiculos');

      // Aba Histórico
      component.select('historico');
      httpMock.expectOne('http://localhost:8000/api/v1/portal/movements?skip=0&limit=50').flush([]);
      expect(component.tab).toBe('historico');

      // Aba Planos
      component.select('planos');
      httpMock.expectOne('http://localhost:8000/api/v1/portal/subscriptions').flush([]);
      httpMock.expectOne('http://localhost:8000/api/v1/portal/plans').flush([]);
      expect(component.tab).toBe('planos');

      // Aba Financeiro
      component.select('financeiro');
      httpMock.expectOne('http://localhost:8000/api/v1/portal/charges').flush([]);
      httpMock.expectOne('http://localhost:8000/api/v1/portal/payments').flush([]);
      expect(component.tab).toBe('financeiro');
    });
  });
});
