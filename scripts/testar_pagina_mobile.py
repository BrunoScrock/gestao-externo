"""Teste automatizado da demonstração estática em viewport mobile (Playwright/Chromium).

Verifica:
- ausência de rolagem horizontal em todas as etapas (375x812);
- renderização dos ícones Lucide;
- estabilidade dimensional dos botões antes/durante o estado de carregamento;
- fluxo completo até a assinatura de demonstração, comprovantes SHA-256 e conclusão.
"""
import functools
import http.server
import re
import socketserver
import sys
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
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, f"http://127.0.0.1:{porta}/index.html"


def checar_layout(page, rotulo):
    info = page.evaluate("""() => ({
      scrollW: document.documentElement.scrollWidth,
      innerW: window.innerWidth,
      svgs: document.querySelectorAll('svg.lucide').length,
      step: document.querySelector('.step.is-active')?.textContent.trim()
    })""")
    assert info["scrollW"] <= info["innerW"] + 1, (
        f"Rolagem horizontal em {rotulo}: scrollWidth={info['scrollW']} > innerWidth={info['innerW']}")
    assert info["svgs"] >= 10, f"Ícones Lucide não renderizados em {rotulo}: {info['svgs']}"
    print(f"  [{rotulo}] etapa={info['step']} | largura={info['scrollW']}/{info['innerW']} | icones={info['svgs']}")
    return info


def clicar_estavel(page, texto, rotulo):
    """Clica no botão e confere que largura/altura não mudam durante o loading."""
    botao = page.locator('.btn[data-rotulo="' + texto + '"]').first
    botao.scroll_into_view_if_needed()
    antes = botao.bounding_box()
    botao.click()
    page.wait_for_timeout(120)
    during = botao.bounding_box()
    dw = abs(antes["width"] - during["width"])
    dh = abs(antes["height"] - during["height"])
    assert dw <= 0.6 and dh <= 0.6, (
        f"Botão '{texto}' ({rotulo}) mudou tamanho no loading: "
        f"{antes['width']:.1f}x{antes['height']:.1f} -> {during['width']:.1f}x{during['height']:.1f}")
    return botao


def main():
    httpd, url = iniciar_servidor()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 375, "height": 812},
                                      device_scale_factor=2, is_mobile=True, has_touch=True)
            page = ctx.new_page()
            erros = []
            page.on("pageerror", lambda e: erros.append(str(e)))
            page.goto(url, wait_until="networkidle")
            page.wait_for_timeout(400)

            print("MOBILE 375x812:")
            checar_layout(page, "Etapa 1")
            page.screenshot(path=str(SAIDA / "mobile_step1.png"), full_page=True)

            clicar_estavel(page, "Preencher chave de demonstração", "preencher")
            clicar_estavel(page, "Validar chave e continuar", "validar")
            page.get_by_text("Conferência dos dados").wait_for(timeout=5000)
            checar_layout(page, "Etapa 2")

            clicar_estavel(page, "Confirmar dados e continuar", "confirmar")
            page.get_by_text("Verificação de identidade").wait_for(timeout=5000)
            checar_layout(page, "Etapa 3")

            clicar_estavel(page, "Enviar código de demonstração", "otp-enviar")
            page.wait_for_function("() => /\\d{6}/.test(document.getElementById('alerta').textContent)", timeout=5000)
            texto_alerta = page.locator("#alerta").inner_text()
            m = re.search(r"(\d{6})", texto_alerta)
            assert m, "Código OTP de demonstração não encontrado: " + texto_alerta
            page.get_by_placeholder("Digite o código de 6 dígitos").fill(m.group(1))
            clicar_estavel(page, "Confirmar identidade", "otp-verificar")
            page.get_by_text("Identidade confirmada por código").wait_for(timeout=5000)

            for i in range(3):
                cb = page.locator(".checkbox-row input[type=checkbox]").first
                cb.check()
                clicar_estavel(page, "Registrar leitura e aceite", f"aceite-{i+1}")
                clicar_estavel(page, "Assinar eletronicamente", f"assinatura-{i+1}")
                page.wait_for_function("(n) => document.querySelectorAll('.receipt').length >= n", arg=i+1, timeout=8000)
                sha = page.locator(".receipt").last.locator("code").nth(3).inner_text()
                assert re.fullmatch(r"[0-9a-f]{64}", sha), f"SHA-256 inválido: {sha}"
                print(f"  Comprovante {i+1}/3: SHA-256={sha[:16]}... OK")

            hashes = page.evaluate("() => Array.from(document.querySelectorAll('.receipt')).map(r => r.querySelectorAll('code')[3].textContent)")
            assert len(set(hashes)) == 3, f"Hashes de comprovantes repetidos: {hashes}"
            checar_layout(page, "Etapa 4 (assinaturas)")
            page.screenshot(path=str(SAIDA / "mobile_step4.png"), full_page=True)

            clicar_estavel(page, "Concluir e encaminhar ao Gestão de Lotação", "concluir")
            page.get_by_text("Conclusão do processo").wait_for(timeout=5000)
            checar_layout(page, "Etapa 5")
            clicar_estavel(page, "Verificar integridade (simulado)", "integridade")
            page.get_by_text("Integridade dos documentos confirmada").wait_for(timeout=5000)
            page.screenshot(path=str(SAIDA / "mobile_step5.png"), full_page=True)

            assert not erros, "Erros de JS: " + "; ".join(erros)
            print("MOBILE OK: fluxo completo, botões estáveis, sem overflow, sem erros JS.")

            # Verificação desktop (1280x900)
            ctx2 = browser.new_context(viewport={"width": 1280, "height": 900})
            pg2 = ctx2.new_page()
            pg2.goto(url, wait_until="networkidle")
            pg2.wait_for_timeout(300)
            checar_layout(pg2, "Desktop Etapa 1")
            pg2.screenshot(path=str(SAIDA / "desktop_step1.png"), full_page=True)
            browser.close()
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
