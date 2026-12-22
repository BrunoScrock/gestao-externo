(function () {
  'use strict';
  const conteudo = document.getElementById('conteudo');
  const alerta = document.getElementById('alerta-global');
  const btnSair = document.getElementById('btn-sair');
  let estado = null;
  let exibindoCorrecao = false;

  function el(tag, classe, texto) {
    const n = document.createElement(tag);
    if (classe) n.className = classe;
    if (texto !== undefined && texto !== null) n.textContent = texto;
    return n;
  }

  function aviso(texto, tipo) {
    alerta.textContent = texto || '';
    alerta.className = texto ? ('msg is-' + (tipo || 'info')) : 'msg';
  }

  async function api(caminho, metodo, corpo) {
    const headers = { 'Accept': 'application/json' };
    if (corpo !== undefined) headers['Content-Type'] = 'application/json';
    if (estado && estado.csrf_token) headers['X-CSRF-Token'] = estado.csrf_token;
    const resp = await fetch(caminho, {
      method: metodo || 'GET',
      headers: headers,
      body: corpo !== undefined ? JSON.stringify(corpo) : undefined,
      credentials: 'same-origin'
    });
    let data = {};
    try { data = await resp.json(); } catch (_) {}
    if (resp.status === 401) {
      aviso('Sua sessão expirou. Solicite um novo convite ao RH.', 'error');
      setTimeout(function () { window.location.replace('/'); }, 2500);
      throw new Error(data.message || 'Sessão expirada');
    }
    if (!resp.ok || !data.success) throw new Error(data.message || 'Não foi possível concluir a operação.');
    return data;
  }

  function textoDoHtml(html) {
    const d = new DOMParser().parseFromString(html || '', 'text/html');
    return (d.body.textContent || '').replace(/\s+/g, ' ').trim();
  }

  function marcarEtapas() {
    const st = estado.pre_cadastro.status;
    let atual = 2;
    if (st === 'AGUARDANDO_ASSINATURA' || st === 'ASSINATURA_CONCLUIDA' || st === 'DOCUMENTOS_ENCAMINHADOS') atual = 3;
    if (st === 'ASSINATURA_CONCLUIDA' || st === 'DOCUMENTOS_ENCAMINHADOS') atual = 4;
    if (st === 'DOCUMENTOS_ENCAMINHADOS' || st === 'AGUARDANDO_ADMINISTRACAO') atual = 5;
    document.querySelectorAll('.progress-step').forEach(function (n) {
      const passo = Number(n.getAttribute('data-step'));
      n.classList.toggle('is-done', passo < atual || (passo === 1 && atual >= 2));
      n.classList.toggle('is-active', passo === atual);
    });
  }

  function card(titulo) {
    const c = el('section', 'card');
    c.appendChild(el('h2', '', titulo));
    return c;
  }

  function linhaDados(k, v) {
    const r = el('div', 'kv-row');
    r.appendChild(el('span', 'k', k));
    r.appendChild(el('span', 'v', v));
    return r;
  }

  function formatarCpf(cpf) {
    const c = String(cpf || '');
    return c.length === 11 ? c.slice(0,3) + '.' + c.slice(3,6) + '.' + c.slice(6,9) + '-' + c.slice(9) : c;
  }

  function renderConferencia() {
    const pc = estado.pre_cadastro;
    const c = card('Etapa 2 · Confira seus dados cadastrais');
    c.appendChild(el('p', 'lead', 'Confira atentamente as informações registradas pelo RH antes de prosseguir.'));
    const kv = el('div', 'kv');
    kv.appendChild(linhaDados('Nome completo', pc.nome));
    kv.appendChild(linhaDados('CPF', formatarCpf(pc.cpf)));
    kv.appendChild(linhaDados('Setor de lotação', (pc.setor_sigla || '') + (pc.setor_nome ? ' — ' + pc.setor_nome : '')));
    kv.appendChild(linhaDados('E-mail externo (pessoal)', pc.email_externo));
    c.appendChild(kv);

    const acoes = el('div', 'acoes');
    const btnConfirmar = el('button', 'btn-primary', 'Confirmar dados e continuar');
    btnConfirmar.type = 'button';
    btnConfirmar.addEventListener('click', async function () {
      btnConfirmar.disabled = true;
      try {
        await api('/api/v1/processo/confirmar-dados', 'POST', { confirmar: true });
        aviso('Dados confirmados. Agora leia e assine os documentos obrigatórios.', 'ok');
        await recarregar();
      } catch (e) { aviso(e.message, 'error'); btnConfirmar.disabled = false; }
    });
    acoes.appendChild(btnConfirmar);

    const btnCorrecao = el('button', 'btn-danger', 'Identifiquei inconsistência / Solicitar correção');
    btnCorrecao.type = 'button';
    btnCorrecao.addEventListener('click', function () { exibindoCorrecao = !exibindoCorrecao; render(); });
    acoes.appendChild(btnCorrecao);
    c.appendChild(acoes);

    if (exibindoCorrecao) {
      const box = el('div', 'aviso');
      box.style.marginTop = '14px';
      box.appendChild(el('h3', '', 'Solicitação de correção ao RH'));
      box.appendChild(el('p', '', 'Descreva qual dado está incorreto. O processo ficará bloqueado até que o RH analise e reenvie um novo convite.'));
      const ta = el('textarea');
      ta.placeholder = 'Ex.: O setor de lotação informado não corresponde ao meu setor atual...';
      box.appendChild(ta);
      const btnEnviar = el('button', 'btn-primary', 'Enviar solicitação ao RH');
      btnEnviar.type = 'button';
      btnEnviar.style.marginTop = '10px';
      btnEnviar.addEventListener('click', async function () {
        btnEnviar.disabled = true;
        try {
          const r = await api('/api/v1/processo/solicitar-correcao', 'POST', { justificativa: ta.value.trim() });
          aviso(r.message, 'info');
          setTimeout(function () { window.location.replace('/'); }, 2500);
        } catch (e) { aviso(e.message, 'error'); btnEnviar.disabled = false; }
      });
      box.appendChild(btnEnviar);
      c.appendChild(box);
    }
    return c;
  }

  function renderBloqueioCorrecao() {
    const c = card('Correção de dados em análise');
    const b = el('div', 'aviso', 'Há uma solicitação de correção pendente. Sua sessão foi encerrada e o processo permanecerá bloqueado até que o RH corrija os dados e envie um novo link de primeiro acesso.');
    c.appendChild(b);
    return c;
  }

  function renderOtp() {
    const c = card('Verificação de identidade (código de segurança)');
    c.appendChild(el('p', 'lead', 'Antes da assinatura eletrônica, confirme a posse do e-mail externo cadastrado pelo RH.'));
    const acoes = el('div', 'acoes');
    const btnEnviar = el('button', 'btn-secondary', 'Enviar código para ' + estado.pre_cadastro.email_externo);
    btnEnviar.type = 'button';
    btnEnviar.addEventListener('click', async function () {
      btnEnviar.disabled = true;
      try {
        const r = await api('/api/v1/processo/enviar-otp', 'POST', {});
        aviso(r.message, 'ok');
      } catch (e) { aviso(e.message, 'error'); }
      btnEnviar.disabled = false;
    });
    acoes.appendChild(btnEnviar);

    const input = el('input');
    input.type = 'text';
    input.inputMode = 'numeric';
    input.maxLength = 6;
    input.placeholder = 'Código de 6 dígitos';
    const btnVerificar = el('button', 'btn-primary', 'Confirmar código');
    btnVerificar.type = 'button';
    btnVerificar.addEventListener('click', async function () {
      btnVerificar.disabled = true;
      try {
        const r = await api('/api/v1/processo/verificar-otp', 'POST', { codigo: input.value.trim() });
        aviso(r.message, 'ok');
        await recarregar();
      } catch (e) { aviso(e.message, 'error'); btnVerificar.disabled = false; }
    });
    c.appendChild(acoes);
    const formOtp = el('div');
    formOtp.style.marginTop = '12px';
    formOtp.appendChild(input);
    const wrap = el('div', 'acoes');
    wrap.appendChild(btnVerificar);
    formOtp.appendChild(wrap);
    c.appendChild(formOtp);
    return c;
  }

  function renderDocumentos() {
    const c = card('Etapa 3 e 4 · Leitura, aceite e assinatura eletrônica');
    c.appendChild(el('p', 'lead', 'Leia o conteúdo integral de cada documento. O registro de aceite é apenas evidência de leitura e NÃO substitui a assinatura eletrônica.'));

    const prov = el('div', 'aviso');
    prov.appendChild(el('strong', '', 'Modalidade ativa: '));
    prov.appendChild(document.createTextNode(estado.provedor.descricao));
    if (estado.provedor.codigo === 'A_DEFINIR') {
      prov.appendChild(document.createTextNode(' — a assinatura permanece bloqueada até homologação pela PGE/PR.'));
    }
    c.appendChild(prov);

    if (!estado.sessao.fator_extra_verificado) {
      c.appendChild(renderOtp());
    } else {
      const ok = el('div', 'msg is-ok', 'Identidade confirmada por código de segurança.');
      c.appendChild(ok);
    }

    estado.documentos.forEach(function (doc) {
      const bloco = el('div', 'doc');
      const head = el('div', 'doc-head');
      const tituloWrap = el('div');
      tituloWrap.appendChild(el('div', 'doc-title', doc.titulo));
      tituloWrap.appendChild(el('div', 'doc-meta', 'Versão ' + doc.versao + ' · Código ' + doc.codigo_modelo));
      tituloWrap.appendChild(el('div', 'doc-meta', 'SHA-256 do conteúdo: ' + doc.sha256_conteudo));
      head.appendChild(tituloWrap);
      const tag = el('span', 'tag' + (doc.assinatura_status === 'CONCLUIDA' ? ' ok' : ' warn'),
        doc.assinatura_status === 'CONCLUIDA' ? 'Assinado' : 'Aguardando assinatura');
      head.appendChild(tag);
      bloco.appendChild(head);

      const body = el('div', 'doc-body');
      textoDoHtml(doc.conteudo_html).split(/(?<=[.!?])\s+(?=[A-ZÀ-Ý])/).forEach(function (p) {
        if (p) body.appendChild(el('p', '', p));
      });
      bloco.appendChild(body);

      const acoes = el('div', 'acoes');
      acoes.style.padding = '12px 14px';
      if (doc.assinatura_status === 'CONCLUIDA') {
        const link = el('a', 'btn-secondary', 'Baixar PDF assinado');
        link.href = '/api/v1/processo/documento/' + encodeURIComponent(doc.codigo_modelo);
        link.target = '_blank';
        link.rel = 'noopener';
        acoes.appendChild(link);
        if (doc.uuid_verificacao) {
          acoes.appendChild(el('span', 'doc-meta', 'UUID de verificação: ' + doc.uuid_verificacao));
        }
      } else {
        const lbl = el('label', 'checkbox-row');
        const chk = el('input');
        chk.type = 'checkbox';
        lbl.appendChild(chk);
        lbl.appendChild(document.createTextNode('Li integralmente o documento versão ' + doc.versao + ' e registro meu aceite (ato de leitura, não assinatura).'));
        const btnAceite = el('button', 'btn-secondary', 'Registrar leitura e aceite');
        btnAceite.type = 'button';
        btnAceite.disabled = !doc.aceite_registrado_em;
        if (doc.aceite_registrado_em) {
          lbl.appendChild(el('span', 'tag ok', 'Leitura registrada'));
          chk.checked = true;
          chk.disabled = true;
        }
        chk.addEventListener('change', function () { btnAceite.disabled = !chk.checked; });
        btnAceite.addEventListener('click', async function () {
          btnAceite.disabled = true;
          try {
            const r = await api('/api/v1/processo/aceitar-documento', 'POST',
              { codigo_modelo: doc.codigo_modelo, aceite: true });
            aviso(r.message, 'ok');
            await recarregar();
          } catch (e) { aviso(e.message, 'error'); btnAceite.disabled = false; }
        });
        const btnAssinar = el('button', 'btn-primary', 'Assinar eletronicamente');
        btnAssinar.type = 'button';
        btnAssinar.disabled = !doc.aceite_registrado_em || !estado.sessao.fator_extra_verificado;
        btnAssinar.addEventListener('click', async function () {
          btnAssinar.disabled = true;
          try {
            const r = await api('/api/v1/processo/assinar-documento', 'POST', { codigo_modelo: doc.codigo_modelo });
            aviso(r.message, r.documentos_encaminhados ? 'ok' : 'info');
            await recarregar();
          } catch (e) { aviso(e.message, 'error'); btnAssinar.disabled = false; }
        });
        acoes.appendChild(lbl);
        acoes.appendChild(btnAceite);
        acoes.appendChild(btnAssinar);
      }
      bloco.appendChild(acoes);
      c.appendChild(bloco);
    });
    return c;
  }

  function renderConclusao() {
    const c = card('Etapa 5 · Confirmação e conclusão');
    const ok = el('div', 'msg is-ok', 'Todas as etapas obrigatórias foram concluídas e os documentos assinados foram encaminhados ao Gestão de Lotação.');
    c.appendChild(ok);
    c.appendChild(el('p', 'lead', 'Os administradores do Gestão de Lotação receberam a notificação e prosseguirão com a criação da sua conta institucional e a liberação dos acessos conforme seu setor e atribuições. A assinatura dos termos não libera acessos automaticamente.'));
    estado.documentos.forEach(function (doc) {
      if (doc.assinatura_status === 'CONCLUIDA') {
        const l = el('a', 'btn-secondary', 'PDF assinado: ' + doc.titulo + ' (v' + doc.versao + ')');
        l.href = '/api/v1/processo/documento/' + encodeURIComponent(doc.codigo_modelo);
        l.target = '_blank';
        l.rel = 'noopener';
        l.style.margin = '6px 6px 6px 0';
        c.appendChild(l);
      }
    });
    return c;
  }

  function render() {
    conteudo.textContent = '';
    marcarEtapas();
    const st = estado.pre_cadastro.status;
    if (estado.pre_cadastro.correcao_pendente || st === 'CORRECAO_SOLICITADA') {
      conteudo.appendChild(renderBloqueioCorrecao());
      return;
    }
    if (st === 'AGUARDANDO_CONFERENCIA' || st === 'ACESSO_REALIZADO') {
      conteudo.appendChild(renderConferencia());
      return;
    }
    if (st === 'AGUARDANDO_ASSINATURA') {
      const resumo = card('Dados confirmados');
      const kv = el('div', 'kv');
      kv.appendChild(linhaDados('Nome completo', estado.pre_cadastro.nome));
      kv.appendChild(linhaDados('CPF', formatarCpf(estado.pre_cadastro.cpf)));
      kv.appendChild(linhaDados('Setor de lotação', estado.pre_cadastro.setor_sigla));
      kv.appendChild(linhaDados('E-mail externo', estado.pre_cadastro.email_externo));
      resumo.appendChild(kv);
      conteudo.appendChild(resumo);
      conteudo.appendChild(renderDocumentos());
      return;
    }
    if (st === 'ASSINATURA_CONCLUIDA' || st === 'DOCUMENTOS_ENCAMINHADOS' ||
        st === 'AGUARDANDO_ADMINISTRACAO' || st === 'CADASTRO_INSTITUCIONAL_CONCLUIDO' ||
        st === 'PROCESSO_FINALIZADO') {
      conteudo.appendChild(renderConclusao());
      return;
    }
    conteudo.appendChild(el('div', 'aviso', 'Situação atual do processo: ' + st + '. Entre em contato com o RH para orientações.'));
  }

  async function recarregar() {
    estado = await api('/api/v1/processo', 'GET');
    render();
  }

  btnSair.addEventListener('click', async function () {
    try { await api('/api/v1/processo/encerrar', 'POST', {}); } catch (_) {}
    window.location.replace('/');
  });

  recarregar().catch(function (e) { aviso(e.message, 'error'); });
})();
