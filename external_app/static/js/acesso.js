/* Primeiro acesso: somente inserção da chave recebida por e-mail. */
(function () {
  'use strict';
  const tokenInput = document.getElementById('token');
  const mensagem = document.getElementById('mensagem');
  const acoes = document.getElementById('acoes');
  const toasts = document.getElementById('toasts');

  function icone(nome, classe) {
    return '<i data-lucide="' + nome + '"' + (classe ? ' class="' + classe + '"' : '') + '></i>';
  }
  function paint(root) {
    if (window.lucide) window.lucide.createIcons({ root: root || document });
  }
  function msg(texto, tipo) {
    mensagem.textContent = '';
    mensagem.className = 'msg' + (texto ? ' is-' + tipo : '');
    if (texto) {
      const span = document.createElement('span');
      span.innerHTML = icone(tipo === 'error' ? 'circle-alert' : 'info');
      mensagem.appendChild(span);
      mensagem.appendChild(document.createTextNode(texto));
      paint(mensagem);
    }
  }

  const botao = document.createElement('button');
  botao.type = 'submit';
  botao.className = 'btn btn-primary';
  botao.dataset.rotulo = 'Validar chave e continuar';
  const icBox = document.createElement('span');
  icBox.className = 'btn-ic';
  icBox.innerHTML = icone('arrow-right', 'i-btn') + icone('loader-circle', 'i-spin');
  const txt = document.createElement('span');
  txt.className = 'btn-label';
  txt.textContent = 'Validar chave e continuar';
  botao.appendChild(icBox);
  botao.appendChild(txt);
  acoes.appendChild(botao);
  paint(botao);
  botao.style.width = botao.style.minWidth = Math.ceil(botao.getBoundingClientRect().width) + 'px';
  botao.style.height = botao.style.minHeight = Math.ceil(botao.getBoundingClientRect().height) + 'px';

  async function validar() {
    if (botao.disabled) return;
    msg('');
    botao.disabled = true;
    botao.classList.add('is-loading');
    txt.textContent = 'Validando chave...';
    try {
      const resp = await fetch('/api/v1/acesso/validar-token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: tokenInput.value.trim() }),
        credentials: 'same-origin'
      });
      const data = await resp.json();
      if (resp.ok && data.success) {
        window.location.replace(data.redirect || '/processo');
        return;
      }
      msg(data.message || 'Link de acesso inválido ou expirado. Solicite um novo convite ao RH.', 'error');
      tokenInput.value = '';
      tokenInput.focus();
    } catch (e) {
      msg('Não foi possível validar a chave no momento. Tente novamente.', 'error');
    } finally {
      botao.disabled = false;
      botao.classList.remove('is-loading');
      txt.textContent = 'Validar chave e continuar';
    }
  }

  botao.addEventListener('click', validar);
  tokenInput.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') { e.preventDefault(); validar(); }
  });

  // Se o link veio do e-mail com ?token=..., preenche o campo e limpa a URL,
  // sem autenticar automaticamente: o usuário confirma clicando em Validar.
  const url = new URL(window.location.href);
  const tokenUrl = url.searchParams.get('token');
  if (tokenUrl) {
    tokenInput.value = tokenUrl;
    url.searchParams.delete('token');
    window.history.replaceState({}, '', url.pathname + (url.hash || ''));
  }
  paint(document);
})();
