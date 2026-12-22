/* Fluxo real de primeiro acesso — Lucide Icons, largura fixa nos botões,
   conferência de dados, aceite de leitura e assinatura eletrônica. */
(function () {
  'use strict';
  const conteudo = document.getElementById('conteudo');
  const alerta = document.getElementById('alerta');
  const stepper = document.getElementById('stepper');
  const resumo = document.getElementById('resumo-etapas');
  const toasts = document.getElementById('toasts');
  const btnSair = document.getElementById('btn-sair');

  const ETAPAS = [
    { n: 1, rotulo: 'Primeiro acesso', icone: 'key-round' },
    { n: 2, rotulo: 'Conferência', icone: 'user-check' },
    { n: 3, rotulo: 'Leitura', icone: 'book-open-text' },
    { n: 4, rotulo: 'Assinatura', icone: 'pen-line' },
    { n: 5, rotulo: 'Conclusão', icone: 'circle-check-big' }
  ];
  let estado = null;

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
    n.innerHTML = conteudoHtml;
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
    return c;
  }
  function aviso(iconeNome, titulo, texto) {
    const a = el('div', 'aviso');
    a.appendChild(html('span', '', icone(iconeNome)));
    const w = el('div');
    w.appendChild(el('strong', '', titulo));
    w.appendChild(document.createTextNode(texto));
    a.appendChild(w);
    return a;
  }
  function fixarBotoes(root) {
    const medidas = Array.from((root || document).querySelectorAll('.btn')).map(function (b) {
      const r = b.getBoundingClientRect();
      return { b: b, w: Math.ceil(r.width), h: Math.ceil(r.height) };
    }).filter(function (m) { return m.w > 0 && m.h > 0; });
    medidas.forEach(function (m) {
      m.b.style.width = m.b.style.minWidth = m.w + 'px';
      m.b.style.height = m.b.style.minHeight = m.h + 'px';
      m.b.style.flex = '0 0 auto';
    });
  }
  function btn(label, iconeNome, variante, aoClicar, rotuloCarregando) {
    const b = el('button', 'btn btn-' + (variante || 'primary'));
    b.type = 'button';
    b.appendChild(html('span', 'btn-ic',
      icone(iconeNome, 'i-btn') + icone('loader-circle', 'i-spin')));
    const txt = el('span', 'btn-label', label);
    b.appendChild(txt);
    b.onclick = async function () {
      if (b.disabled) return;
      b.disabled = true;
      b.classList.add('is-loading');
      txt.textContent = rotuloCarregando || label;
      try { await aoClicar(); }
      catch (e) { toast(e.message || 'Não foi possível concluir a operação.', 'error'); }
      finally {
        b.disabled = false;
        b.classList.remove('is-loading');
        txt.textContent = label;
      }
    };
    return b;
  }
  async function api(caminho, metodo, corpo) {
    const headers = { 'Accept': 'application/json' };
    if (corpo !== undefined) headers['Content-Type'] = 'application/json';
    if (estado && estado.csrf_token) headers['X-CSRF-Token'] = estado.csrf_token;
    const resp = await fetch(caminho, {
      method: metodo || 'GET', headers: headers,
      body: corpo !== undefined ? JSON.stringify(corpo) : undefined,
      credentials: 'same-origin'
    });
    let data = {};
    try { data = await resp.json(); } catch (_) {}
    if (resp.status === 401) {
      toast('Sua sessão expirou. Solicite um novo convite ao RH.', 'error');
      setTimeout(function () { window.location.replace('/'); }, 2200);
      throw new Error(data.message || 'Sessão expirada');
    }
    if (!resp.ok || !data.success) throw new Error(data.message || 'Não foi possível concluir a operação.');
    return data;
  }
  function textoDoHtml(conteudoHtml) {
    const d = new DOMParser().parseFromString(conteudoHtml || '', 'text/html');
    return (d.body.textContent || '').replace(/\s+/g, ' ').trim();
  }
  function formatarCpf(cpf) {
    const c = String(cpf || '');
    return c.length === 11 ? c.slice(0,3) + '.' + c.slice(3,6) + '.' + c.slice(6,9) + '-' + c.slice(9) : c;
  }
  function renderNavegacao() {
    const st = estado.pre_cadastro.status;
    let atual = 2;
    if (st === 'AGUARDANDO_ASSINATURA') atual = 3;
    if (st === 'ASSINATURA_CONCLUIDA') atual = 4;
    if (['DOCUMENTOS_ENCAMINHADOS', 'AGUARDANDO_ADMINISTRACAO',
         'CADASTRO_INSTITUCIONAL_CONCLUIDO', 'PROCESSO_FINALIZADO'].includes(st)) atual = 5;
    ETAPAS.forEach(function (e) {
      const feita = e.n < atual, ativa = e.n === atual;
      const s = el('div', 'step' + (feita ? ' is-done' : ativa ? ' is-active' : ''));
      s.appendChild(html('div', 'step-dot', icone(feita ? 'check' : e.icone)));
      s.appendChild(el('span', '', e.rotulo));
      stepper.appendChild(s);
      const li = el('li', feita ? 'done' : ativa ? 'current' : '');
      li.appendChild(html('span', '', icone(feita ? 'circle-check-big' : ativa ? 'circle-dot' : 'circle')));
      li.appendChild(document.createTextNode(e.rotulo));
      resumo.appendChild(li);
    });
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

  function render() {
    stepper.textContent = '';
    resumo.textContent = '';
    conteudo.textContent = '';
    renderNavegacao();
    const pc = estado.pre_cadastro;
    const st = pc.status;
    if (st === 'AGUARDANDO_CONFERENCIA' || st === 'ACESSO_REALIZADO') return telaConferencia(pc);
    if (st === 'AGUARDANDO_ASSINATURA') return telaDocumentos(pc);
    if (['ASSINATURA_CONCLUIDA', 'DOCUMENTOS_ENCAMINHADOS', 'AGUARDANDO_ADMINISTRACAO',
         'CADASTRO_INSTITUCIONAL_CONCLUIDO', 'PROCESSO_FINALIZADO'].includes(st)) return telaConclusao(pc);
    conteudo.appendChild(aviso('info', 'Situação do processo', 'Status atual: ' + st + '. Entre em contato com o RH para orientações.'));
    paint(document);
    fixarBotoes(conteudo);
  }

  function telaConferencia(pc) {
    const c = card('user-check', 'Conferência dos dados', 'Confira as informações registradas previamente pelo RH antes de prosseguir');
    const grid = el('div', 'kv-grid');
    grid.appendChild(kvItem('user', 'Nome completo', pc.nome));
    grid.appendChild(kvItem('fingerprint', 'CPF', formatarCpf(pc.cpf)));
    grid.appendChild(kvItem('building-2', 'Setor de lotação', (pc.setor_sigla || '') + (pc.setor_nome ? ' — ' + pc.setor_nome : '')));
    grid.appendChild(kvItem('mail', 'E-mail externo (pessoal)', pc.email_externo));
    c.appendChild(grid);
    const acoes = el('div', 'acoes');
    acoes.appendChild(btn('Confirmar dados e continuar', 'check-circle-2', 'primary', async function () {
      await api('/api/v1/processo/confirmar-dados', 'POST', { confirmar: true });
      toast('Dados confirmados. Documentos liberados para leitura.', 'ok');
      await recarregar();
    }, 'Confirmando dados...'));
    c.appendChild(acoes);
    c.appendChild(aviso('shield-check', 'Dados validados pelo RH',
      ' As informações exibidas foram cadastradas previamente pelo RH e vinculadas à sua chave individual de primeiro acesso.'));
    conteudo.appendChild(c);
  }

  function telaDocumentos(pc) {
    const c = card('file-text', 'Leitura, aceite e assinatura', 'Etapas 3 e 4 · Consulte o conteúdo integral de cada documento obrigatório');
    c.appendChild(aviso('shield-alert', 'Modalidade de assinatura: ' + estado.provedor.descricao,
      ' O registro de aceite é evidência de leitura e não substitui a assinatura eletrônica exigida pela PGE/PR.'));

    estado.documentos.forEach(function (doc) {
      const assinado = doc.assinatura_status === 'CONCLUIDA';
      const bloco = el('div', 'doc');
      const head = el('div', 'doc-head');
      const hm = el('div', 'doc-head-main');
      hm.appendChild(html('div', 'doc-head-icon', icone(assinado ? 'file-check-2' : 'file-text')));
      const ht = el('div');
      ht.appendChild(el('div', 'doc-title', doc.titulo));
      ht.appendChild(el('div', 'doc-meta', 'v' + doc.versao + ' · ' + doc.codigo_modelo));
      hm.appendChild(ht);
      head.appendChild(hm);
      head.appendChild(html('span', 'tag ' + (assinado ? 'ok' : 'warn'),
        icone(assinado ? 'circle-check-big' : 'clock') + (assinado ? ' Assinado' : ' Aguardando assinatura')));
      bloco.appendChild(head);
      const body = el('div', 'doc-body');
      textoDoHtml(doc.conteudo_html).split(/(?<=[.!?])\s+(?=[A-ZÀ-Ý])/).forEach(function (p) {
        if (p) body.appendChild(el('p', '', p));
      });
      bloco.appendChild(body);

      const footer = el('div', 'doc-footer');
      if (!assinado) {
        if (!doc.aceite_registrado_em) {
          const lbl = el('label', 'checkbox-row');
          const chk = el('input');
          chk.type = 'checkbox';
          lbl.appendChild(chk);
          lbl.appendChild(document.createTextNode('Li integralmente o documento versão ' + doc.versao + ' e registro meu aceite (ato de leitura, não assinatura).'));
          footer.appendChild(lbl);
          const btnAceite = btn('Registrar leitura e aceite', 'check', 'secondary', async function () {
            await api('/api/v1/processo/aceitar-documento', 'POST',
              { codigo_modelo: doc.codigo_modelo, aceite: true });
            toast('Leitura e aceite registrados — não é assinatura.', 'ok');
            await recarregar();
          }, 'Registrando aceite...');
          btnAceite.disabled = true;
          chk.onchange = function () { btnAceite.disabled = !chk.checked; };
          footer.appendChild(btnAceite);
        } else {
          footer.appendChild(html('span', 'tag ok', icone('eye') + ' Leitura e aceite registrados'));
        }
        const btnAssinar = btn('Assinar eletronicamente', 'pen-line', 'primary', async function () {
          const r = await api('/api/v1/processo/assinar-documento', 'POST', { codigo_modelo: doc.codigo_modelo });
          toast(r.message || 'Documento assinado.', r.documentos_encaminhados ? 'ok' : 'info');
          await recarregar();
        }, 'Assinando documento...');
        btnAssinar.disabled = !doc.aceite_registrado_em;
        footer.appendChild(btnAssinar);
      } else {
        footer.appendChild(html('span', 'tag ok', icone('badge-check') + ' Assinado em ' + (doc.assinada_em ? doc.assinada_em.slice(0, 19).replace('T', ' ') + ' UTC' : '-')));
        if (doc.uuid_verificacao) {
          const link = el('a', 'btn btn-secondary', '');
          link.href = '/verificar/' + encodeURIComponent(doc.uuid_verificacao);
          link.target = '_blank';
          link.rel = 'noopener';
          link.appendChild(html('span', 'btn-ic', icone('shield-check', 'i-btn')));
          link.appendChild(el('span', 'btn-label', 'Verificar integridade'));
          footer.appendChild(link);
        }
        const baixar = el('a', 'btn btn-primary', '');
        baixar.href = '/api/v1/processo/documento/' + encodeURIComponent(doc.codigo_modelo);
        baixar.target = '_blank';
        baixar.rel = 'noopener';
        baixar.appendChild(html('span', 'btn-ic', icone('download', 'i-btn')));
        baixar.appendChild(el('span', 'btn-label', 'Baixar PDF assinado'));
        footer.appendChild(baixar);
      }
      bloco.appendChild(footer);
      c.appendChild(bloco);
    });
    conteudo.appendChild(c);
  }

  function telaConclusao(pc) {
    const c = card('circle-check-big', 'Conclusão do processo', 'Etapa 5 · Encaminhamento ao Gestão de Lotação');
    const ok = el('div', 'msg is-ok');
    ok.appendChild(html('span', '', icone('check-circle-2')));
    ok.appendChild(document.createTextNode(' Todas as etapas obrigatórias foram concluídas e seus documentos assinados foram encaminhados ao Gestão de Lotação.'));
    c.appendChild(ok);
    c.appendChild(el('p', 'lead', 'Os administradores do Gestão de Lotação receberam a notificação e prosseguirão com a criação da sua conta institucional e a liberação dos acessos conforme seu setor e atribuições. A assinatura dos termos não libera acessos automaticamente.'));
    const lista = el('ul', 'timeline');
    estado.documentos.filter(function (d) { return d.assinatura_status === 'CONCLUIDA'; }).forEach(function (d) {
      const li = el('li');
      li.appendChild(html('span', '', icone('circle-check-big')));
      li.appendChild(document.createTextNode(d.titulo + ' · v' + d.versao + ' · ' + (d.assinatura_modalidade || 'Assinado')));
      lista.appendChild(li);
    });
    c.appendChild(lista);
    const acoes = el('div', 'acoes');
    acoes.appendChild(btn('Encerrar sessão', 'log-out', 'secondary', async function () {
      try { await api('/api/v1/processo/encerrar', 'POST', {}); } catch (_) {}
      window.location.replace('/');
    }, 'Encerrando...'));
    c.appendChild(acoes);
    conteudo.appendChild(c);
  }

  async function recarregar() {
    estado = await api('/api/v1/processo', 'GET');
    render();
  }

  btnSair.addEventListener('click', async function () {
    try { await api('/api/v1/processo/encerrar', 'POST', {}); } catch (_) {}
    window.location.replace('/');
  });

  recarregar().catch(function (e) { msg(e.message, 'error'); });
})();
