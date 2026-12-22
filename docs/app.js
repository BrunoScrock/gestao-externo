/* Demonstração estática para GitHub Pages — Lucide Icons + UX de micro-interações.
   Sem backend, sem dados reais, sem assinatura com validade jurídica. */
(function () {
  'use strict';

  const conteudo = document.getElementById('conteudo');
  const alerta = document.getElementById('alerta');
  const stepper = document.getElementById('stepper');
  const resumo = document.getElementById('resumo-etapas');
  const toasts = document.getElementById('toasts');

  const SIGNATARIO = {
    nome: 'Maria Aparecida da Silva',
    cpf: '52998224725',
    setor: 'CGTI',
    email: 'maria.pessoal@exemplo.com',
    codigo: 'demo-8f2c-4a91-b103-77e5c920d1a4'
  };

  const ETAPAS = [
    { n: 1, rotulo: 'Primeiro acesso', icone: 'key-round' },
    { n: 2, rotulo: 'Conferência', icone: 'user-check' },
    { n: 3, rotulo: 'Leitura', icone: 'book-open-text' },
    { n: 4, rotulo: 'Assinatura', icone: 'pen-line' },
    { n: 5, rotulo: 'Conclusão', icone: 'circle-check-big' }
  ];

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
  let aceites = new Map();
  let assinaturas = new Map();
  let demoAssinatura = true;
  let correcaoAberta = false;
  let conclusaoPayload = null;
  let integridadeOk = false;

  function icone(nome, classe) {
    return '<i data-lucide="' + nome + '"' + (classe ? ' class="' + classe + '"' : '') + '></i>';
  }
  function paint(root) {
    if (window.lucide) window.lucide.createIcons({ root: root || document });
  }
  function el(tag, classe, texto) {
    const n = document.createElement(tag);
    if (classe) n.className = classe;
    if (texto !== undefined && texto !== null) n.textContent = texto;
    return n;
  }
  function html(tag, classe, conteudoHtml) {
    const n = document.createElement(tag);
    if (classe) n.className = classe;
    n.innerHTML = conteudoHtml; // Somente markup fixo gerado por icone()
    return n;
  }
  function msg(texto, tipo) {
    alerta.textContent = '';
    alerta.className = 'msg' + (texto ? ' is-' + tipo : '');
    if (texto) {
      const mapa = { error: 'circle-alert', ok: 'circle-check-big', info: 'info', warn: 'triangle-alert' };
      alerta.appendChild(html('span', '', icone(mapa[tipo] || 'info')));
      alerta.appendChild(document.createTextNode(texto));
      paint(alerta);
    }
  }
  function toast(texto, tipo) {
    while (toasts.children.length >= 2) toasts.firstElementChild.remove();
    const t = el('div', 'toast ' + (tipo || 'info'));
    const mapa = { ok: 'circle-check-big', error: 'circle-alert', info: 'info' };
    t.appendChild(html('span', '', icone(mapa[tipo] || 'info')));
    t.appendChild(document.createTextNode(texto));
    toasts.appendChild(t);
    paint(t);
    setTimeout(function () { t.classList.add('out'); setTimeout(function () { t.remove(); }, 240); }, 3800);
  }
  function cardHead(iconeNome, titulo, subtitulo) {
    const h = el('div', 'card-head');
    h.appendChild(html('div', 'card-icon', icone(iconeNome)));
    const w = el('div');
    w.appendChild(el('h2', 'card-title', titulo));
    if (subtitulo) w.appendChild(el('p', 'card-sub', subtitulo));
    h.appendChild(w);
    return h;
  }
  function card(iconeNome, titulo, subtitulo) {
    const c = el('section', 'card');
    c.appendChild(cardHead(iconeNome, titulo, subtitulo));
    paint(c);
    return c;
  }
  function aviso(iconeNome, titulo, texto) {
    const a = el('div', 'aviso');
    a.appendChild(html('span', '', icone(iconeNome)));
    const w = el('div');
    w.appendChild(el('strong', '', titulo));
    w.appendChild(document.createTextNode(texto));
    a.appendChild(w);
    paint(a);
    return a;
  }
  function espera(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  async function sha256(texto) {
    if (window.crypto && window.crypto.subtle && window.TextEncoder) {
      const buf = await window.crypto.subtle.digest('SHA-256', new TextEncoder().encode(texto));
      return Array.from(new Uint8Array(buf)).map(function (b) { return b.toString(16).padStart(2, '0'); }).join('');
    }
    let h = 2166136261;
    for (let i = 0; i < texto.length; i++) { h ^= texto.charCodeAt(i); h = Math.imul(h, 16777619); }
    return ('0000000000000000000000000000000' + (h >>> 0).toString(16)).slice(-32) + '-fallback-local';
  }
  function uuidDemo() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      const r = Math.random() * 16 | 0;
      return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
    });
  }
  function baixarJson(nome, objeto) {
    const blob = new Blob([JSON.stringify(objeto, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = nome;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  }

  /* Botão com largura/altura bloqueadas e spinner sobreposto em caixa fixa:
     nenhuma mudança de rótulo ou ícone altera as dimensões durante o carregamento. */
  function btn(label, iconeNome, variante, aoClicar, rotuloCarregando) {
    const b = el('button', 'btn btn-' + (variante || 'primary'));
    b.type = 'button';
    b.dataset.rotulo = label;
    const icBox = html('span', 'btn-ic',
      icone(iconeNome, 'i-btn') + icone('loader-circle', 'i-spin'));
    const txt = el('span', 'btn-label', label);
    b.appendChild(icBox);
    b.appendChild(txt);
    conteudo.appendChild(b); // medir no layout real antes de fixar
    paint(b);
    const largura = Math.ceil(b.getBoundingClientRect().width);
    const altura = Math.ceil(b.getBoundingClientRect().height);
    b.style.minWidth = largura + 'px';
    b.style.minHeight = altura + 'px';
    b.dataset.baseWidth = String(largura);
    b.remove();
    b.onclick = async function () {
      if (b.disabled) return;
      b.disabled = true;
      b.classList.add('is-loading');
      txt.textContent = rotuloCarregando || label;
      try {
        await espera(430 + Math.floor(Math.random() * 260));
        await aoClicar();
      } catch (e) {
        toast(e.message || 'Não foi possível concluir a operação.', 'error');
      } finally {
        b.disabled = false;
        b.classList.remove('is-loading');
        txt.textContent = label;
      }
    };
    return b;
  }

  function renderNavegacao() {
    stepper.textContent = '';
    resumo.textContent = '';
    ETAPAS.forEach(function (e) {
      const feita = e.n < etapa;
      const atual = e.n === etapa;
      const s = el('div', 'step' + (feita ? ' is-done' : atual ? ' is-active' : ''));
      s.appendChild(html('div', 'step-dot', icone(feita ? 'check' : e.icone)));
      s.appendChild(el('span', '', e.rotulo));
      stepper.appendChild(s);

      const li = el('li', feita ? 'done' : atual ? 'current' : '');
      li.appendChild(html('span', '', icone(feita ? 'circle-check-big' : atual ? 'circle-dot' : 'circle')));
      li.appendChild(document.createTextNode(e.rotulo));
      resumo.appendChild(li);
    });
    paint(stepper);
    paint(resumo);
  }

  function render() {
    renderNavegacao();
    conteudo.textContent = '';
    if (etapa === 1) return telaAcesso();
    if (etapa === 2) return telaConferencia();
    if (etapa === 3 || etapa === 4) return telaDocumentos();
    return telaConclusao();
  }

  function telaAcesso() {
    const c = card('key-round', 'Primeiro acesso', 'Valide a chave individual enviada ao seu e-mail externo pelo RH');
    c.appendChild(html('span', 'pill', icone('lock-keyhole') + ' Convite individual · Uso único'));
    c.appendChild(el('p', 'lead', 'No fluxo real, este link é enviado ao e-mail pessoal e a chave é consumida automaticamente na primeira validação, criando uma sessão segura vinculada ao seu pré-cadastro.'));

    const lbl = html('label', 'field-label', icone('key-round') + ' Chave de acesso');
    const wrap = el('div', 'input-wrap');
    wrap.appendChild(html('span', '', icone('key-round')));
    const input = el('input');
    input.type = 'text';
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.placeholder = 'Cole aqui a chave do seu convite';
    wrap.appendChild(input);
    c.appendChild(lbl);
    c.appendChild(wrap);
    c.appendChild(html('p', 'hint', icone('info') + ' Se você abriu o link do e-mail, a chave é preenchida automaticamente.'));

    const acoes = el('div', 'acoes');
    acoes.appendChild(btn('Validar chave e continuar', 'arrow-right', 'primary', function () {
      if (input.value.trim().length < 32) {
        msg('Informe uma chave de demonstração com pelo menos 32 caracteres ou use o preenchimento automático.', 'error');
        input.focus();
        return;
      }
      msg('');
      toast('Chave validada e sessão de primeiro acesso iniciada.', 'ok');
      etapa = 2;
      render();
    }, 'Validando chave...'));
    acoes.appendChild(btn('Preencher chave de demonstração', 'sparkles', 'secondary', function () {
      input.value = 'demo-token-abcdefghijklmnopqrstuvwxyz-0123456789';
      msg('');
      input.focus();
    }, 'Preenchendo...'));
    c.appendChild(acoes);
    c.appendChild(aviso('shield-check', 'Aviso de segurança e privacidade (LGPD)',
      'A chave é individual, de uso único e possui prazo limitado. Nunca compartilhe este link. Seus dados são tratados exclusivamente para a conferência cadastral e a assinatura dos documentos institucionais, com registro de auditoria. Não há cadastro público neste ambiente.'));
    conteudo.appendChild(c);
    paint(conteudo);
  }

  function kvItem(iconeNome, rotulo, valor) {
    const item = el('div', 'kv-item');
    item.appendChild(html('div', 'kv-ic', icone(iconeNome)));
    const w = el('div');
    w.appendChild(el('div', 'kv-k', rotulo));
    w.appendChild(el('div', 'kv-v', valor));
    item.appendChild(w);
    return item;
  }

  function telaConferencia() {
    const c = card('user-check', 'Conferência dos dados', 'Confira todas as informações registradas previamente pelo RH antes de prosseguir');
    const grid = el('div', 'kv-grid');
    grid.appendChild(kvItem('user', 'Nome completo', SIGNATARIO.nome));
    grid.appendChild(kvItem('fingerprint', 'CPF', '529.982.247-25'));
    grid.appendChild(kvItem('building-2', 'Setor de lotação', 'CGTI — Coordenadoria de Gestão Estratégica e TI'));
    grid.appendChild(kvItem('mail', 'E-mail externo (pessoal)', SIGNATARIO.email));
    c.appendChild(grid);

    const acoes = el('div', 'acoes');
    acoes.appendChild(btn('Confirmar dados e continuar', 'check-circle-2', 'primary', function () {
      msg('');
      toast('Dados confirmados. Documentos liberados para leitura.', 'ok');
      etapa = 3;
      render();
    }, 'Confirmando dados...'));
    acoes.appendChild(btn('Identifiquei inconsistência', 'message-square-warning', 'danger', function () {
      correcaoAberta = !correcaoAberta;
      render();
    }, 'Abrindo solicitação...'));
    c.appendChild(acoes);

    if (correcaoAberta) {
      const box = el('div', 'aviso');
      box.style.marginTop = '16px';
      box.appendChild(html('span', '', icone('send')));
      const w = el('div');
      w.appendChild(el('strong', '', 'Solicitação de correção ao RH'));
      w.appendChild(document.createTextNode(' Descreva a inconsistência. No ambiente real, a pendência bloqueia a assinatura, encerra a sessão e exige a reemissão de um novo convite após a análise do RH.'));
      const ta = el('textarea');
      ta.placeholder = 'Ex.: O setor de lotação informado não corresponde ao meu setor atual...';
      ta.style.marginTop = '10px';
      w.appendChild(ta);
      box.appendChild(w);
      c.appendChild(box);
      const linha = el('div', 'acoes');
      linha.appendChild(btn('Enviar solicitação ao RH', 'send', 'danger', function () {
        if (ta.value.trim().length < 10) {
          toast('Descreva a inconsistência com pelo menos 10 caracteres.', 'error');
          return;
        }
        toast('Solicitação registrada e enviada ao RH (simulação).', 'info');
        correcaoAberta = false;
      }, 'Enviando solicitação...'));
      c.appendChild(linha);
    }
    conteudo.appendChild(c);
    paint(conteudo);
  }

  function switchDemoAssinatura() {
    const row = el('div', 'switch-row');
    const txt = el('div', 'sw-text');
    txt.appendChild(html('span', '', icone('flask-conical')));
    const w = el('div');
    w.appendChild(el('strong', '', 'Assinatura de demonstração ativa'));
    w.appendChild(el('small', '', 'Gera comprovante com SHA-256 e UUID para análise das etapas. Sem validade jurídica; em produção a modalidade A_DEFINIR bloqueia a assinatura.'));
    txt.appendChild(w);
    row.appendChild(txt);
    const sw = el('label', 'switch');
    const input = el('input');
    input.type = 'checkbox';
    input.checked = demoAssinatura;
    input.setAttribute('aria-label', 'Ativar assinatura de demonstração');
    input.onchange = function () {
      demoAssinatura = input.checked;
      toast(demoAssinatura ? 'Assinatura de demonstração habilitada.' : 'Assinatura bloqueada (A_DEFINIR).', demoAssinatura ? 'ok' : 'info');
      render();
    };
    sw.appendChild(input);
    sw.appendChild(html('span', 'switch-track', ''));
    row.appendChild(sw);
    paint(row);
    return row;
  }

  function receiptBox(rec) {
    const box = el('div', 'receipt');
    const head = el('div', 'receipt-head');
    head.appendChild(html('span', '', icone('badge-check')));
    head.appendChild(document.createTextNode(' Comprovante de assinatura (demonstração)'));
    box.appendChild(head);
    const grid = el('div', 'receipt-grid');
    function row(k, v) {
      const r = el('div', 'receipt-row');
      r.appendChild(el('span', '', k));
      r.appendChild(el('code', '', v));
      grid.appendChild(r);
    }
    row('Modalidade', rec.modalidade);
    row('Data/hora (UTC)', rec.assinada_em);
    row('UUID de verificação', rec.uuid_verificacao);
    row('SHA-256 do documento', rec.sha256_documento);
    row('Identificador do recibo', rec.id);
    row('CPF vinculado (hash)', rec.cpf_hash.slice(0, 32) + '...');
    box.appendChild(grid);
    const warn = el('div', 'receipt-warn');
    warn.appendChild(html('span', '', icone('triangle-alert')));
    warn.appendChild(document.createTextNode('Registro local de demonstração: não equivale a assinatura ICP-Brasil nem a assinatura qualificada exigida pela PGE/PR.'));
    box.appendChild(warn);
    const acoes = el('div', 'acoes');
    acoes.style.marginTop = '10px';
    acoes.appendChild(btn('Baixar comprovante (JSON)', 'download', 'secondary', function () {
      baixarJson('comprovante-demo-' + rec.uuid_verificacao.slice(0, 8) + '.json', rec);
      toast('Comprovante de demonstração baixado.', 'ok');
    }, 'Gerando arquivo...'));
    box.appendChild(acoes);
    paint(box);
    return box;
  }

  function telaDocumentos() {
    const c = card('file-text', 'Leitura, aceite e assinatura', 'Etapas 3 e 4 · Consulte o conteúdo integral de cada documento obrigatório');
    c.appendChild(aviso('shield-alert', 'Modalidade exigida pela PGE/PR: A_DEFINIR',
      ' Em produção, a assinatura permanece bloqueada até a homologação formal da modalidade jurídica. Ative a chave abaixo apenas para analisar todas as etapas desta demonstração. O registro de aceite nunca substitui a assinatura eletrônica.'));
    c.appendChild(switchDemoAssinatura());

    if (!otpOk) {
      const otpCard = el('div', 'doc');
      const head = el('div', 'doc-head');
      const hm = el('div', 'doc-head-main');
      hm.appendChild(html('div', 'doc-head-icon', icone('mail-check')));
      const ht = el('div');
      ht.appendChild(el('div', 'doc-title', 'Verificação de identidade'));
      ht.appendChild(el('div', 'doc-meta', 'Código de 6 dígitos enviado ao e-mail externo'));
      hm.appendChild(ht);
      head.appendChild(hm);
      head.appendChild(html('span', 'tag warn', icone('clock') + ' Pendente'));
      otpCard.appendChild(head);
      const body = el('div', 'doc-body');
      body.style.maxHeight = 'none';
      const envio = el('div', 'acoes');
      envio.style.marginTop = '0';
      envio.appendChild(btn('Enviar código de demonstração', 'mail', 'secondary', function () {
        otp = String(Math.floor(100000 + Math.random() * 900000));
        msg('Código de demonstração: ' + otp + '. Na aplicação real, é enviado ao e-mail externo cadastrado pelo RH.', 'info');
      }, 'Enviando código...'));
      const wrap = el('div', 'input-wrap');
      wrap.style.marginTop = '12px';
      wrap.appendChild(html('span', '', icone('shield-check')));
      const input = el('input');
      input.type = 'text'; input.inputMode = 'numeric'; input.maxLength = 6;
      input.placeholder = 'Digite o código de 6 dígitos';
      wrap.appendChild(input);
      body.appendChild(envio);
      body.appendChild(wrap);
      const verificar = el('div', 'acoes');
      verificar.appendChild(btn('Confirmar identidade', 'fingerprint', 'primary', function () {
        if (!otp || input.value.trim() !== otp) {
          msg('Código inválido ou não solicitado. Clique em "Enviar código de demonstração".', 'error');
          return;
        }
        msg('');
        toast('Identidade confirmada na demonstração.', 'ok');
        otpOk = true;
        render();
      }, 'Verificando código...'));
      body.appendChild(verificar);
      otpCard.appendChild(body);
      c.appendChild(otpCard);
    } else {
      const ok = el('div', 'msg is-ok');
      ok.appendChild(html('span', '', icone('badge-check')));
      ok.appendChild(document.createTextNode(' Identidade confirmada por código de segurança enviado ao e-mail externo.'));
      c.appendChild(ok);
    }

    DOCUMENTOS.forEach(function (doc) {
      const rec = assinaturas.get(doc.codigo);
      const bloco = el('div', 'doc');
      const head = el('div', 'doc-head');
      const hm = el('div', 'doc-head-main');
      hm.appendChild(html('div', 'doc-head-icon', icone(rec ? 'file-check-2' : 'file-text')));
      const ht = el('div');
      ht.appendChild(el('div', 'doc-title', doc.titulo));
      ht.appendChild(el('div', 'doc-meta', 'v1.0 · ' + doc.codigo));
      hm.appendChild(ht);
      head.appendChild(hm);
      head.appendChild(html('span', 'tag ' + (rec ? 'ok' : 'warn'),
        icone(rec ? 'circle-check-big' : 'clock') + (rec ? ' Assinado (demonstração)' : ' Aguardando assinatura')));
      bloco.appendChild(head);
      bloco.appendChild(el('div', 'doc-body', doc.texto));

      const footer = el('div', 'doc-footer');
      if (!aceites.has(doc.codigo)) {
        const lbl = el('label', 'checkbox-row');
        const chk = el('input');
        chk.type = 'checkbox';
        lbl.appendChild(chk);
        lbl.appendChild(document.createTextNode('Li integralmente o documento versão 1.0 e registro meu aceite (ato de leitura, não assinatura).'));
        footer.appendChild(lbl);
        const btnAceite = btn('Registrar leitura e aceite', 'check', 'secondary', function () {
          aceites.set(doc.codigo, new Date().toISOString());
          toast('Leitura e aceite registrados — não é assinatura.', 'ok');
          render();
        }, 'Registrando aceite...');
        btnAceite.disabled = true;
        chk.onchange = function () { btnAceite.disabled = !chk.checked; };
        footer.appendChild(btnAceite);
      } else {
        footer.appendChild(html('span', 'tag ok', icone('eye') + ' Leitura e aceite registrados'));
      }
      if (!rec) {
        const btnAssinar = btn('Assinar eletronicamente', 'pen-line', 'primary', async function () {
          if (!demoAssinatura) {
            msg('Assinatura bloqueada (503): a modalidade jurídica ainda não foi definida pela PGE/PR. Habilite a assinatura de demonstração acima para analisar as etapas.', 'error');
            toast('Assinatura bloqueada pela modalidade A_DEFINIR.', 'error');
            return;
          }
          const agora = new Date().toISOString();
          const uuid = uuidDemo();
          const payload = [doc.codigo, doc.titulo, '1.0', SIGNATARIO.nome, SIGNATARIO.cpf,
            SIGNATARIO.setor, SIGNATARIO.email, agora, uuid].join('|');
          const shaDoc = await sha256(payload);
          const novoRec = {
            tipo: 'DEMONSTRACAO_LOCAL_SEM_VALIDADE_JURIDICA',
            id: 'demo-rec-' + uuid.slice(0, 8),
            modalidade: 'DEMOSTRACAO_SIMULADA_NAO_ICP_BRASIL',
            provedor: 'static-github-pages',
            codigo_modelo: doc.codigo,
            titulo: doc.titulo,
            versao: '1.0',
            sha256_conteudo: await sha256(doc.texto),
            sha256_documento: shaDoc,
            uuid_verificacao: uuid,
            assinada_em: agora,
            cpf_hash: await sha256(SIGNATARIO.cpf + ':demo'),
            signatario: { nome: SIGNATARIO.nome, cpf_parcial: '***.982.247-**', setor: SIGNATARIO.setor },
            codigo_pre_cadastro: SIGNATARIO.codigo
          };
          assinaturas.set(doc.codigo, novoRec);
          etapa = 4;
          msg('');
          toast('Assinatura de demonstração concluída para ' + doc.titulo + '.', 'ok');
          render();
        }, 'Assinando documento...');
        btnAssinar.disabled = !aceites.has(doc.codigo) || !otpOk;
        footer.appendChild(btnAssinar);
      } else {
        footer.appendChild(html('span', 'tag ok', icone('file-check-2') + ' Comprovante emitido abaixo'));
      }
      bloco.appendChild(footer);
      c.appendChild(bloco);
      if (rec) c.appendChild(receiptBox(rec));
    });

    const total = DOCUMENTOS.length;
    if (assinaturas.size === total) {
      const enviar = el('div', 'acoes');
      enviar.appendChild(btn('Concluir e encaminhar ao Gestão de Lotação',
        'send', 'emerald', async function () {
          conclusaoPayload = {
            codigo: SIGNATARIO.codigo,
            nome: SIGNATARIO.nome,
            cpf: SIGNATARIO.cpf,
            setor_sigla: SIGNATARIO.setor,
            email_externo: SIGNATARIO.email,
            status: 'DOCUMENTOS_ENCAMINHADOS',
            concluido_em: new Date().toISOString(),
            documentos: Array.from(assinaturas.values()).map(function (r) {
              return { codigo_modelo: r.codigo_modelo, titulo: r.titulo, versao: r.versao,
                modalidade: r.modalidade, sha256_documento: r.sha256_documento,
                uuid_verificacao: r.uuid_verificacao, assinada_em: r.assinada_em };
            }),
            auditoria: [
              { evento: 'PRIMEIRO_ACESSO_CONCLUIDO', resultado: 'SUCESSO' },
              { evento: 'DADOS_CONFIRMADOS', resultado: 'SUCESSO' },
              { evento: 'FATOR_EXTRA_VERIFICADO', resultado: 'SUCESSO' },
              { evento: 'ACEITE_REGISTRADO_NAO_E_ASSINATURA', resultado: 'SUCESSO' },
              { evento: 'DOCUMENTO_ASSINADO_DEMONSTRACAO', resultado: 'SUCESSO' },
              { evento: 'DOCUMENTOS_RECEBIDOS_CONFERENCIA_ASSINATURA', resultado: 'SUCESSO' }
            ]
          };
          etapa = 5;
          msg('');
          toast('Documentos encaminhados ao Gestão de Lotação (simulação).', 'ok');
          render();
        }, 'Encaminhando documentos...'));
      c.appendChild(enviar);
    }
    conteudo.appendChild(c);
    paint(conteudo);
  }

  function telaConclusao() {
    const c = card('circle-check-big', 'Conclusão do processo', 'Etapa 5 · Encaminhamento ao Gestão de Lotação');
    const ok = el('div', 'msg is-ok');
    ok.appendChild(html('span', '', icone('check-circle-2')));
    ok.appendChild(document.createTextNode(' Todas as etapas obrigatórias foram concluídas na demonstração e o payload foi entregue ao Gestão de Lotação (simulado).'));
    c.appendChild(ok);
    c.appendChild(el('p', 'lead', 'Os administradores do Gestão de Lotação recebem a notificação, conferem documentos e auditoria e então prosseguem com a criação da conta institucional e a liberação dos acessos conforme o setor e as atribuições. A assinatura dos termos não libera acessos automaticamente.'));

    c.appendChild(aviso('triangle-alert', 'Atenção jurídica',
      ' Os comprovantes gerados aqui são exclusivamente de demonstração de interface, sem validade jurídica. Em produção, a assinatura só é concluída pelo provedor homologado pela PGE/PR (ICP-Brasil, gov.br ou plataforma institucional).'));

    const tituloLista = html('h3', 'side-title', icone('file-check-2') + ' Documentos assinados (' + assinaturas.size + ')');
    tituloLista.style.marginTop = '18px';
    c.appendChild(tituloLista);
    const lista = el('ul', 'timeline');
    assinaturas.forEach(function (r) {
      const li = el('li');
      li.appendChild(html('span', '', icone('circle-check-big')));
      li.appendChild(document.createTextNode(r.titulo + ' · v' + r.versao + ' · SHA-256 ' + r.sha256_documento.slice(0, 16) + '...'));
      lista.appendChild(li);
    });
    c.appendChild(lista);

    const acoes1 = el('div', 'acoes');
    acoes1.appendChild(btn('Verificar integridade (simulado)', 'shield-check', 'secondary', async function () {
      let todosOk = true;
      for (const r of assinaturas.values()) {
        const recalculo = await sha256([r.codigo_modelo, r.titulo, r.versao, SIGNATARIO.nome,
          SIGNATARIO.cpf, SIGNATARIO.setor, SIGNATARIO.email, r.assinada_em,
          r.uuid_verificacao].join('|'));
        if (recalculo !== r.sha256_documento) todosOk = false;
      }
      integridadeOk = todosOk;
      toast(todosOk ? 'Integridade confirmada para os ' + assinaturas.size + ' documentos.' : 'Divergência de hash detectada.', todosOk ? 'ok' : 'error');
      render();
    }, 'Verificando hashes...'));
    acoes1.appendChild(btn('Baixar pacote de comprovantes (JSON)', 'download', 'primary', function () {
      baixarJson('comprovantes-demonstracao.json', {
        aviso: 'DEMONSTRACAO SEM VALIDADE JURIDICA',
        payload_entregue_ao_principal: conclusaoPayload,
        comprovantes: Array.from(assinaturas.values())
      });
      toast('Pacote de comprovantes baixado.', 'ok');
    }, 'Preparando pacote...'));
    c.appendChild(acoes1);

    if (integridadeOk) {
      const okInt = el('div', 'msg is-ok');
      okInt.appendChild(html('span', '', icone('shield-check')));
      okInt.appendChild(document.createTextNode(' Integridade dos documentos confirmada pela reconferência SHA-256.'));
      c.appendChild(okInt);
    }

    const box = el('div', 'aviso');
    box.appendChild(html('span', '', icone('braces')));
    const w = el('div');
    w.appendChild(el('strong', '', 'Payload entregue ao Gestão de Lotação (outbox S2S simulado)'));
    w.appendChild(el('pre', 'code-box', JSON.stringify(conclusaoPayload, null, 2)));
    box.appendChild(w);
    c.appendChild(box);

    const acoes2 = el('div', 'acoes');
    acoes2.appendChild(btn('Reiniciar demonstração', 'rotate-ccw', 'secondary', function () {
      reiniciar();
    }, 'Reiniciando...'));
    c.appendChild(acoes2);
    conteudo.appendChild(c);
    paint(conteudo);
  }

  function reiniciar() {
    etapa = 1; otp = null; otpOk = false; aceites = new Map();
    assinaturas = new Map(); demoAssinatura = true;
    conclusaoPayload = null; integridadeOk = false; correcaoAberta = false;
    msg('');
    render();
    toast('Demonstração reiniciada.', 'info');
  }

  document.getElementById('btn-reiniciar').onclick = reiniciar;

  paint(document);
  render();
})();
