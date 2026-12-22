/* Demonstração estática para GitHub Pages — sem backend, sem dados reais, sem assinatura jurídica. */
(function () {
  'use strict';
  const conteudo = document.getElementById('conteudo');
  const alerta = document.getElementById('alerta');
  const etapas = document.querySelectorAll('.progress-step');

  const DOCUMENTOS = [
    { codigo: 'DECLARACAO_VERACIDADE_DADOS', titulo: 'Declaração de Veracidade dos Dados Cadastrais',
      texto: 'Declaro, sob as penas da lei, que as informações pessoais e funcionais apresentadas neste processo de pré-cadastro são verdadeiras e conferem com a documentação oficial, comprometendo-me a comunicar imediatamente ao RH qualquer alteração que venha a ocorrer. [Texto de demonstração — substituir pelo modelo oficial aprovado pela PGE/PR.]' },
    { codigo: 'TERMO_CONFIDENCIALIDADE', titulo: 'Termo de Confidencialidade e Proteção de Dados',
      texto: 'Comprometo-me a manter sigilo sobre informações institucionais, dados pessoais e documentos a que venha a ter acesso em razão do vínculo com a PGE/PR, em conformidade com a Lei nº 13.709/2018 (LGPD) e a legislação aplicável. [Texto de demonstração.]' },
    { codigo: 'TERMO_SEGURANCA_INFORMACAO', titulo: 'Termo de Aceite das Políticas de Segurança da Informação',
      texto: 'Declaro ter ciência das políticas de segurança da informação da PGE/PR, comprometendo-me a utilizar os sistemas institucionais exclusivamente para o exercício das minhas atribuições, não compartilhar credenciais e observar as diretrizes de autenticação e sigilo funcional. [Texto de demonstração.]' }
  ];

  let etapa = 1;
  let otp = null;
  let otpOk = false;
  let aceites = new Set();
  let assinados = new Set();
  let correcaoAberta = false;

  function el(tag, classe, texto) {
    const n = document.createElement(tag);
    if (classe) n.className = classe;
    if (texto !== undefined && texto !== null) n.textContent = texto;
    return n;
  }
  function msg(texto, tipo) {
    alerta.textContent = texto || '';
    alerta.className = texto ? ('msg is-' + tipo) : 'msg';
  }
  function card(titulo) {
    const c = el('section', 'card');
    c.appendChild(el('h2', '', titulo));
    return c;
  }
  function kv(k, v) {
    const r = el('div', 'kv-row');
    r.appendChild(el('span', 'k', k));
    r.appendChild(el('span', 'v', v));
    return r;
  }
  function atualizarProgresso() {
    etapas.forEach(function (n) {
      const p = Number(n.getAttribute('data-step'));
      n.classList.toggle('is-done', p < etapa);
      n.classList.toggle('is-active', p === etapa);
    });
  }
  function gerarOtp() {
    return String(Math.floor(100000 + Math.random() * 900000));
  }

  function render() {
    atualizarProgresso();
    conteudo.textContent = '';
    if (etapa === 1) return telaAcesso();
    if (etapa === 2) return telaConferencia();
    if (etapa === 3 || etapa === 4) return telaDocumentos();
    return telaConclusao();
  }

  function telaAcesso() {
    const c = card('Etapa 1 · Validação da chave de acesso (simulada)');
    c.appendChild(el('span', 'pill', 'Convite individual · Uso único'));
    c.appendChild(el('p', 'lead', 'No ambiente real, este link é enviado ao e-mail externo cadastrado pelo RH e consome a chave na primeira validação.'));
    const input = el('input');
    input.type = 'text';
    input.placeholder = 'Cole aqui a chave de acesso (demonstração)';
    c.appendChild(input);
    const acoes = el('div', 'acoes');
    const btn = el('button', 'btn-primary', 'Validar chave e continuar');
    btn.type = 'button';
    btn.onclick = function () {
      if (input.value.trim().length < 32) {
        msg('Informe uma chave de demonstração com pelo menos 32 caracteres.', 'error');
        return;
      }
      msg('');
      etapa = 2;
      render();
    };
    const btnAuto = el('button', 'btn-secondary', 'Preencher chave de demonstração');
    btnAuto.type = 'button';
    btnAuto.onclick = function () {
      input.value = 'demo-token-abcdefghijklmnopqrstuvwxyz-0123456789';
      btn.focus();
    };
    acoes.appendChild(btn);
    acoes.appendChild(btnAuto);
    c.appendChild(acoes);
    const aviso = el('div', 'aviso');
    aviso.style.marginTop = '14px';
    aviso.textContent = 'Aviso de segurança e privacidade (LGPD): a chave é individual, de uso único e possui prazo limitado. Não compartilhe o link recebido por e-mail. Não há cadastro público neste ambiente.';
    c.appendChild(aviso);
    conteudo.appendChild(c);
  }

  function telaConferencia() {
    const c = card('Etapa 2 · Confira seus dados cadastrais');
    c.appendChild(el('p', 'lead', 'Dados fictícios de demonstração, registrados previamente pelo RH.'));
    const dados = el('div', 'kv');
    dados.appendChild(kv('Nome completo', 'Maria Aparecida da Silva'));
    dados.appendChild(kv('CPF', '529.982.247-25'));
    dados.appendChild(kv('Setor de lotação', 'CGTI — Coordenadoria de Gestão Estratégica e TI'));
    dados.appendChild(kv('E-mail externo (pessoal)', 'maria.pessoal@exemplo.com'));
    c.appendChild(dados);
    const acoes = el('div', 'acoes');
    const ok = el('button', 'btn-primary', 'Confirmar dados e continuar');
    ok.type = 'button';
    ok.onclick = function () { msg(''); etapa = 3; render(); };
    const cor = el('button', 'btn-danger', 'Solicitar correção ao RH');
    cor.type = 'button';
    cor.onclick = function () { correcaoAberta = !correcaoAberta; render(); };
    acoes.appendChild(ok);
    acoes.appendChild(cor);
    c.appendChild(acoes);
    if (correcaoAberta) {
      const box = el('div', 'aviso');
      box.style.marginTop = '14px';
      box.appendChild(el('strong', '', 'Solicitação de correção (simulada)'));
      box.appendChild(el('p', '', 'No ambiente real, a pendência é registrada, o RH é notificado, a sessão é encerrada e a assinatura permanece bloqueada até a reemissão de uma nova chave.'));
      c.appendChild(box);
    }
    conteudo.appendChild(c);
  }

  function telaDocumentos() {
    const c = card('Etapa 3 e 4 · Leitura, aceite e assinatura eletrônica');
    c.appendChild(el('p', 'lead', 'O registro de aceite é evidência de leitura e NÃO constitui assinatura eletrônica com validade jurídica.'));
    const prov = el('div', 'aviso');
    prov.appendChild(el('strong', '', 'Modalidade ativa: A_DEFINIR (aguardando homologação pela PGE/PR). '));
    prov.appendChild(document.createTextNode('Neste modo, a assinatura é bloqueada para não simular validade jurídica.'));
    c.appendChild(prov);

    if (!otpOk) {
      const otpCard = el('div', 'doc');
      const head = el('div', 'doc-head');
      head.appendChild(el('div', 'doc-title', 'Verificação de identidade (código enviado ao e-mail externo)'));
      head.appendChild(el('span', 'tag warn', 'Pendente'));
      otpCard.appendChild(head);
      const body = el('div', 'doc-body');
      const btnEnviar = el('button', 'btn-secondary', 'Enviar código de demonstração');
      btnEnviar.type = 'button';
      btnEnviar.onclick = function () {
        otp = gerarOtp();
        msg('Código de demonstração gerado: ' + otp + ' (na aplicação real é enviado ao e-mail externo).', 'info');
      };
      const input = el('input');
      input.type = 'text';
      input.inputMode = 'numeric';
      input.maxLength = 6;
      input.placeholder = 'Código de 6 dígitos';
      const btnVerificar = el('button', 'btn-primary', 'Confirmar código');
      btnVerificar.type = 'button';
      btnVerificar.onclick = function () {
        if (!otp || input.value.trim() !== otp) {
          msg('Código inválido. Clique em "Enviar código de demonstração".', 'error');
          return;
        }
        otpOk = true;
        msg('Identidade confirmada na demonstração.', 'ok');
        render();
      };
      body.appendChild(btnEnviar);
      body.appendChild(input);
      const w = el('div', 'acoes');
      w.appendChild(btnVerificar);
      body.appendChild(w);
      otpCard.appendChild(body);
      c.appendChild(otpCard);
    }

    DOCUMENTOS.forEach(function (doc) {
      const bloco = el('div', 'doc');
      const head = el('div', 'doc-head');
      const t = el('div');
      t.appendChild(el('div', 'doc-title', doc.titulo));
      t.appendChild(el('div', 'doc-meta', 'Versão 1.0 · ' + doc.codigo));
      head.appendChild(t);
      head.appendChild(el('span', 'tag' + (assinados.has(doc.codigo) ? ' ok' : ' warn'),
        assinados.has(doc.codigo) ? 'Assinado (simulado)' : 'Aguardando assinatura'));
      bloco.appendChild(head);
      bloco.appendChild(el('div', 'doc-body', doc.texto));
      const acoes = el('div', 'acoes');
      acoes.style.padding = '12px 14px';
      if (!aceites.has(doc.codigo)) {
        const lbl = el('label', 'checkbox-row');
        const chk = el('input');
        chk.type = 'checkbox';
        lbl.appendChild(chk);
        lbl.appendChild(document.createTextNode('Li integralmente o documento e registro meu aceite (ato de leitura, não assinatura).'));
        const btnAceite = el('button', 'btn-secondary', 'Registrar leitura e aceite');
        btnAceite.type = 'button';
        btnAceite.disabled = true;
        chk.onchange = function () { btnAceite.disabled = !chk.checked; };
        btnAceite.onclick = function () { aceites.add(doc.codigo); msg('Aceite registrado (não é assinatura).', 'ok'); render(); };
        acoes.appendChild(lbl);
        acoes.appendChild(btnAceite);
      } else {
        acoes.appendChild(el('span', 'tag ok', 'Leitura/aceite registrado'));
      }
      const btnAssinar = el('button', 'btn-primary', 'Assinar eletronicamente');
      btnAssinar.type = 'button';
      btnAssinar.disabled = !aceites.has(doc.codigo) || !otpOk;
      btnAssinar.onclick = function () {
        msg('Assinatura bloqueada (503): a modalidade ainda não foi definida pela PGE/PR. Nenhum documento é marcado como juridicamente assinado.', 'error');
      };
      acoes.appendChild(btnAssinar);
      bloco.appendChild(acoes);
      c.appendChild(bloco);
    });
    conteudo.appendChild(c);
  }

  function telaConclusao() {
    const c = card('Etapa 5 · Confirmação e conclusão');
    c.appendChild(el('div', 'msg is-ok', 'Fluxo de demonstração: no ambiente real, após a assinatura na modalidade homologada pela PGE/PR, os PDFs selados com SHA-256 são encaminhados automaticamente ao Gestão de Lotação.'));
    c.appendChild(el('p', 'lead', 'Os administradores do Gestão de Lotação recebem a notificação e prosseguem com a criação da conta institucional e liberação de acessos. A assinatura dos termos não libera acessos automaticamente.'));
    const box = el('div', 'aviso');
    box.appendChild(el('strong', '', 'Exemplo de payload do outbox S2S (simulado):'));
    box.appendChild(el('pre', '', JSON.stringify({
      codigo: 'uuid-do-pre-cadastro', status: 'DOCUMENTOS_ENCAMINHADOS',
      documentos: [{ codigo_modelo: 'TERMO_CONFIDENCIALIDADE', versao: '1.0', sha256_documento: '<64 hex>' }]
    }, null, 2)));
    c.appendChild(box);
    conteudo.appendChild(c);
  }

  document.getElementById('btn-reiniciar').onclick = function () {
    etapa = 1; otp = null; otpOk = false; aceites = new Set(); assinados = new Set();
    correcaoAberta = false; msg(''); render();
  };

  render();
})();
