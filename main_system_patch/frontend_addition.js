/**
 * MÓDULO ADITIVO DE FRONTEND PARA O GESTÃO DE LOTAÇÃO (?v=1.0)
 * Incluir <script src="/static/js/js.pre_cadastro.js?v=1.0"></script> em
 * frontend/templates/index.html sem alterar os scripts existentes.
 * Expor botões apenas para perfis RH / administrador / master.
 */
(function () {
  'use strict';
  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const req = (method, path, data) => ApiService._request(path, method, data || null);

  function modalShell(id, titulo, corpo) {
    document.getElementById(id)?.remove();
    const overlay = document.createElement('div');
    overlay.id = id;
    overlay.className = 'fixed inset-0 z-[999900] flex items-center justify-center bg-slate-900/60 p-4';
    overlay.innerHTML = `<div class="bg-white rounded-2xl shadow-2xl w-full max-w-3xl max-h-[90vh] flex flex-col overflow-hidden">
      <div class="px-5 py-4 bg-[#3168a6] text-white flex items-center justify-between">
        <h3 class="font-bold text-[15px]">${esc(titulo)}</h3>
        <button type="button" id="${id}-x" class="text-white/90 font-bold text-lg px-2">&times;</button>
      </div>
      <div class="p-5 overflow-y-auto">${corpo}</div>
    </div>`;
    document.body.appendChild(overlay);
    overlay.querySelector(`#${id}-x`).onclick = () => overlay.remove();
    return overlay;
  }

  window.openRHPreCadastroModal = function () {
    const body = `
      <p class="text-[13px] text-slate-600 mb-4">Realize o pré-cadastro e envie o convite individual ao e-mail externo do novo servidor/colaborador.</p>
      <form id="rh-pre-form" class="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label class="md:col-span-2 text-[12px] font-bold text-slate-700">Nome completo
          <input name="nome" required class="mt-1 w-full border rounded-lg px-3 py-2 text-[13px]"></label>
        <label class="text-[12px] font-bold text-slate-700">CPF
          <input name="cpf" required maxlength="14" class="mt-1 w-full border rounded-lg px-3 py-2 text-[13px]"></label>
        <label class="text-[12px] font-bold text-slate-700">Setor de lotação (sigla)
          <input name="setor_sigla" required class="mt-1 w-full border rounded-lg px-3 py-2 text-[13px]" placeholder="Ex.: CGTI"></label>
        <label class="md:col-span-2 text-[12px] font-bold text-slate-700">E-mail externo (pessoal)
          <input name="email_externo" type="email" required class="mt-1 w-full border rounded-lg px-3 py-2 text-[13px]"></label>
        <div id="rh-pre-msg" class="md:col-span-2 text-[12.5px]"></div>
        <button type="submit" class="md:col-span-2 bg-[#3168a6] hover:bg-[#255487] text-white font-bold rounded-lg py-2.5 text-[13px]">Confirmar pré-cadastro e enviar convite</button>
      </form>
      <div class="mt-6 border-t pt-4">
        <div class="flex items-center justify-between mb-2">
          <h4 class="font-bold text-[13px] text-slate-700">Pré-cadastros recentes</h4>
          <button type="button" id="rh-pre-refresh" class="text-[#3168a6] text-[12px] font-bold">Atualizar</button>
        </div>
        <div id="rh-pre-lista" class="text-[12px] text-slate-600">Carregando...</div>
      </div>`;
    const ov = modalShell('rh-pre-cadastro-modal', 'RH · Pré-cadastro e convite de primeiro acesso', body);

    async function carregar() {
      const el = ov.querySelector('#rh-pre-lista');
      const res = await req('GET', '/pre-cadastro?per_page=10');
      if (!res.data || !res.data.length) { el.textContent = 'Nenhum pré-cadastro registrado.'; return; }
      el.innerHTML = '<table class="w-full text-left"><thead><tr class="border-b text-[11px] uppercase text-slate-500"><th>Nome</th><th>Setor</th><th>Status</th><th>Ações</th></tr></thead><tbody>' +
        res.data.map(u => `<tr class="border-b"><td class="py-1.5">${esc(u.nome)}</td><td>${esc(u.setor_sigla)}</td><td>${esc(u.status)}</td><td><button data-reemit="${u.id}" class="text-[#3168a6] font-bold">Reemitir</button></td></tr>`).join('') +
        '</tbody></table>';
      el.querySelectorAll('[data-reemit]').forEach(b => b.onclick = async () => {
        const r = await req('POST', `/pre-cadastro/${b.dataset.reemit}/reemitir-token`);
        ov.querySelector('#rh-pre-msg').textContent = r.message;
        await carregar();
      });
    }
    ov.querySelector('#rh-pre-refresh').onclick = carregar;
    ov.querySelector('#rh-pre-form').onsubmit = async (e) => {
      e.preventDefault();
      const f = e.target, m = ov.querySelector('#rh-pre-msg');
      m.textContent = 'Enviando...';
      try {
        const r = await req('POST', '/pre-cadastro', {
          nome: f.nome.value, cpf: f.cpf.value,
          setor_sigla: f.setor_sigla.value, email_externo: f.email_externo.value
        });
        m.textContent = r.message;
        f.reset();
        await carregar();
      } catch (err) { m.textContent = err.message || 'Erro ao registrar pré-cadastro.'; }
    };
    carregar().catch(() => {});
  };

  window.openAdminPreCadastroModal = function () {
    const body = `<div id="adm-pre-lista" class="text-[13px] text-slate-600">Carregando processos...</div>`;
    const ov = modalShell('adm-pre-cadastro-modal', 'Administração · Processos de pré-cadastro e assinatura', body);
    (async () => {
      const el = ov.querySelector('#adm-pre-lista');
      const res = await req('GET', '/admin/pre-cadastro');
      if (!res.data || !res.data.length) { el.textContent = 'Nenhum processo registrado.'; return; }
      el.innerHTML = '<table class="w-full text-left"><thead><tr class="border-b text-[11px] uppercase text-slate-500"><th>Nome</th><th>CPF</th><th>Setor</th><th>Status</th><th>Docs</th><th>Verificar</th></tr></thead><tbody>' +
        res.data.map(u => `<tr class="border-b"><td class="py-2">${esc(u.nome)}</td><td>${esc(u.cpf)}</td><td>${esc(u.setor_sigla)}</td><td>${esc(u.status)}</td><td>${u.qtd_documentos}</td><td><button data-det="${u.id}" class="text-[#3168a6] font-bold">Detalhes</button></td></tr>`).join('') +
        '</tbody></table>';
      el.querySelectorAll('[data-det]').forEach(b => b.onclick = async () => {
        const d = await req('GET', `/admin/pre-cadastro/${b.dataset.det}`);
        const docs = (d.documentos || []).map(x =>
          `<li class="py-1 border-b">${esc(x.titulo)} v${esc(x.versao)} · ${esc(x.modalidade || '-')} · SHA-256: <code class="text-[10px]">${esc(x.sha256_documento || '')}</code></li>`).join('');
        const box = ov.querySelector('#adm-pre-detalhes') || document.createElement('div');
        box.id = 'adm-pre-detalhes';
        box.className = 'mt-4 bg-slate-50 border rounded-lg p-4 text-[12.5px]';
        box.innerHTML = `<h4 class="font-bold mb-2">${esc(d.pre_cadastro.nome)} · ${esc(d.pre_cadastro.status)}</h4>` +
          `<p>Concluído em: ${esc(d.pre_cadastro.data_conclusao || '-')} · Pendências de correção: ${d.correcoes.filter(c => c.status === 'ABERTA').length}</p>` +
          `<h5 class="font-bold mt-3">Documentos assinados</h5><ul>${docs || '<li>Nenhum documento recebido</li>'}</ul>` +
          `<p class="mt-3 text-slate-500">A criação da conta institucional e a liberação de acessos permanecem sob responsabilidade dos administradores.</p>`;
        ov.querySelector('.p-5').appendChild(box);
      });
    })().catch(() => { el.textContent = 'Falha ao consultar processos.'; });
  };
})();
