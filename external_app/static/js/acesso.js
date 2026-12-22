(function () {
  'use strict';
  const form = document.getElementById('form-acesso');
  const input = document.getElementById('token');
  const btn = document.getElementById('btn-acessar');
  const msg = document.getElementById('mensagem');

  function mostrar(texto, tipo) {
    msg.textContent = texto;
    msg.className = 'msg is-' + tipo;
  }

  async function validar() {
    const token = input.value.trim();
    btn.disabled = true;
    mostrar('Validando chave de acesso...', 'info');
    try {
      const resp = await fetch('/api/v1/acesso/validar-token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: token }),
        credentials: 'same-origin'
      });
      const data = await resp.json();
      if (resp.ok && data.success) {
        window.location.replace(data.redirect || '/processo');
      } else {
        mostrar(data.message || 'Link de acesso inválido ou expirado. Solicite um novo convite ao RH.', 'error');
        input.value = '';
        btn.disabled = false;
      }
    } catch (e) {
      mostrar('Não foi possível validar a chave no momento. Tente novamente.', 'error');
      btn.disabled = false;
    }
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    validar();
  });

  const url = new URL(window.location.href);
  const tokenUrl = url.searchParams.get('token');
  if (tokenUrl) {
    input.value = tokenUrl;
    // Remove o token da barra de endereço e do histórico imediatamente após leitura.
    url.searchParams.delete('token');
    window.history.replaceState({}, '', url.pathname + (url.hash || ''));
    validar();
  }
})();
