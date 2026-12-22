"""Teste automatizado da demonstração estática em mobile (375x812) e desktop (1280x900).

Verifica:
- tela inicial de login isolada (com pré-preenchimento via ?token= e sem auto-validação);
- ausência dos blocos de inconsistência e verificação de identidade (OTP);
- ausência de rolagem horizontal e espaçamento entre botões e avisos amarelos;
- estabilidade dimensional dos botões antes/durante o carregamento;
- fluxo completo até a assinatura de demonstração, comprovantes SHA-256 e conclusão.
"""
import functools
import http.server
import re
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parent.parent
DOCS = RAIZ / "docs"
SAIDA = Path(r"C:\Users\BruNo\AppData\Local\Temp\opencode")


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def iniciar_servidor():
    handler = functools.partial(Handler, directory=str(DOCS))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    porta = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{porta}/index.html"


def checar_layout(page, rotulo):
    info = page.evaluate("""() => ({
      scrollW: document.documentElement.scrollWidth,
      innerW: window.innerWidth,
      svgs: document.querySelectorAll('svg.lucide').length,
      step: document.querySelector('.step.is-active')?.textContent.trim()
    })""")
    assert info["scrollW"] <= info["innerW"] + 1, (
        f"Rolagem horizontal em {rotulo}: {info['scrollW']} > {info['innerW']}")
    assert info["svgs"] >= 10, f"Ícones Lucide não renderizados em {rotulo}: {info['svgs']}"
    print(f"  [{rotulo}] etapa={info['step']} | largura={info['scrollW']}/{info['innerW']} | icones={info['svgs']}")
    return info


def clicar_estavel(page, texto, rotulo):
    seletor = '.btn[data-rotulo="' + texto + '"]'
    botao = page.locator(seletor).first
    botao.scroll_into_view_if_needed()
    antes = botao.bounding_box()
    botao.click()
    js = """(rot) => {
      const b = document.querySelector('.btn[data-rotulo="' + rot + '"]');
      return !!b && b.classList.contains('is-loading');
    }"""
    page.wait_for_function(js, arg=texto, timeout=3000)
    during = botao.bounding_box()
    dw = abs(antes["width"] - during["width"])
    dh = abs(antes["height"] - during["height"])
    assert dw <= 0.6 and dh <= 0.6, (
        f"Botão '{texto}' ({rotulo}) mudou tamanho no loading: "
        f"{antes['width']:.1f}x{antes['height']:.1f} -> {during['width']:.1f}x{during['height']:.1f}")
    page.wait_for_function("(rot) => { const b = document.querySelector('.btn[data-rotulo=\"' + rot + '\"]'); return !b || !b.classList.contains('is-loading'); }",
                           arg=texto, timeout=8000)
    return botao


def checar_espacamento_avisos(page, rotulo):
    """Garante que nenhum .acoes fica colado em .aviso amarelo."""
    gaps = page.evaluate("""() => {
      const res = [];
      document.querySelectorAll('.acoes').forEach(a => {
        const prox = a.nextElementSibling;
        if (prox && prox.classList.contains('aviso')) {
          res.push(Math.round(prox.getBoundingClientRect().top - a.getBoundingClientRect().bottom));
        }
      });
      return res;
    }""")
    assert all(g >= 16 for g in gaps), f"Botões colados no aviso amarelo em {rotulo}: gaps={gaps}"
    if gaps:
        print(f"  [Espaçamento {rotulo}] gaps botão→aviso={gaps}px OK")


def executar_fluxo(page, nome, screenshot_prefix, checar_desktop=False):
    print(f"\n{nome}:")
    checar_layout(page, "Login")
    assert page.locator("#login-screen").is_visible()
    assert not page.locator("#layout").is_visible()
    assert page.locator("#stepper").count() == 0 or not page.locator("#stepper").is_visible()
    assert "Insira sua chave de acesso" in page.locator(".login-head h1").inner_text()
    page.screenshot(path=str(SAIDA / f"{screenshot_prefix}_login.png"), full_page=True)

    clicar_estavel(page, "Validar chave e continuar", "validar")
    page.get_by_text("Conferência dos dados").wait_for(timeout=5000)
    assert page.get_by_role("button", name=re.compile("inconsistência", re.I)).count() == 0
    checar_layout(page, "Etapa 2")

    clicar_estavel(page, "Confirmar dados e continuar", "confirmar")
    page.get_by_text("Leitura, aceite e assinatura").wait_for(timeout=5000)
    assert page.get_by_text("Verificação de identidade").count() == 0
    checar_layout(page, "Etapa 3")
    if checar_desktop:
        checar_espacamento_avisos(page, "desktop Etapa 3")

    for i in range(3):
        page.locator(".checkbox-row input[type=checkbox]").first.check()
        clicar_estavel(page, "Registrar leitura e aceite", f"aceite-{i+1}")
        clicar_estavel(page, "Assinar eletronicamente", f"assinatura-{i+1}")
        page.wait_for_function("(n) => document.querySelectorAll('.receipt').length >= n", arg=i+1, timeout=8000)
        sha = page.locator(".receipt").last.locator("code").nth(3).inner_text()
        assert re.fullmatch(r"[0-9a-f]{64}", sha), f"SHA-256 inválido: {sha}"
        print(f"  Comprovante {i+1}/3: SHA-256={sha[:16]}... OK")

    hashes = page.evaluate("() => Array.from(document.querySelectorAll('.receipt')).map(r => r.querySelectorAll('code')[3].textContent)")
    assert len(set(hashes)) == 3, f"Hashes repetidos: {hashes}"
    checar_layout(page, "Etapa 4")
    if checar_desktop:
        checar_espacamento_avisos(page, "desktop Etapa 4")
    page.screenshot(path=str(SAIDA / f"{screenshot_prefix}_step4.png"), full_page=True)

    clicar_estavel(page, "Concluir e encaminhar ao Gestão de Lotação", "concluir")
    page.get_by_text("Conclusão do processo").wait_for(timeout=5000)
    checar_layout(page, "Etapa 5")
    clicar_estavel(page, "Verificar integridade (simulado)", "integridade")
    page.get_by_text("Integridade dos documentos confirmada").wait_for(timeout=5000)
    page.screenshot(path=str(SAIDA / f"{screenshot_prefix}_step5.png"), full_page=True)
    print(f"{nome} OK: fluxo completo, botões estáveis, sem overflow, sem erros JS.")


def main():
    httpd, url = iniciar_servidor()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            erros = []

            # Mobile 375x812 com token na URL ( link do e-mail )
            ctx = browser.new_context(viewport={"width": 375, "height": 812},
                                      device_scale_factor=2, is_mobile=True, has_touch=True)
            page = ctx.new_page()
            page.on("pageerror", lambda e: erros.append(str(e)))
            page.goto(url + "?token=demo-token-vindo-do-email-1234567890abcdef", wait_until="networkidle")
            page.wait_for_timeout(350)
            assert page.locator("#token").input_value() == "demo-token-vindo-do-email-1234567890abcdef"
            assert "token=" not in page.url, "Token permaneceu na URL"
            assert not page.locator("#layout").is_visible(), "Fluxo apareceu antes de validar a chave"
            executar_fluxo(page, "MOBILE 375x812 (link com token)", "mobile")

            # Desktop 1280x900
            ctx2 = browser.new_context(viewport={"width": 1280, "height": 900})
            pg2 = ctx2.new_page()
            pg2.on("pageerror", lambda e: erros.append(str(e)))
            pg2.goto(url, wait_until="networkidle")
            pg2.wait_for_timeout(300)
            clicar_estavel(pg2, "Preencher chave de demonstração", "preencher-desktop")
            executar_fluxo(pg2, "DESKTOP 1280x900", "desktop", checar_desktop=True)

            assert not erros, "Erros de JS: " + "; ".join(erros)
            browser.close()
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
