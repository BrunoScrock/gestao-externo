"""Factory da aplicação Flask do Sistema Externo de Primeiro Acesso."""
import logging
import os

from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix

from . import config
from .routes import integration as integration_routes
from .routes import public as public_routes

logger = logging.getLogger(__name__)


def create_app(config_object=None) -> Flask:
    cfg = config_object or config.Config
    config.Config = cfg
    config.validate_production_config(cfg)

    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["MAX_CONTENT_LENGTH"] = 256 * 1024
    app.config["JSON_SORT_KEYS"] = True
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    CORS(app, origins=cfg.ALLOWED_ORIGINS, supports_credentials=True,
         allow_headers=["Content-Type", "X-CSRF-Token", "Authorization",
                        "X-Request-Timestamp", "X-Request-Nonce", "Idempotency-Key"],
         methods=["GET", "POST", "PATCH", "OPTIONS"])

    limiter = Limiter(
        get_remote_address, app=app,
        default_limits=[cfg.RATE_IP_MINUTE],
        storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"),
    )
    limiter.limit(cfg.RATE_TOKEN_MINUTE)(public_routes.validar_token)

    @app.after_request
    def headers_seguranca(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        resp.headers["Cache-Control"] = "no-store, max-age=0"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'self'; frame-ancestors 'none'; "
            "form-action 'self'; object-src 'none'; "
            "style-src 'self'; script-src 'self'; img-src 'self' data:; "
            "connect-src 'self'"
        )
        if cfg.COOKIE_SECURE:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
        return resp

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok", "service": "gestao-externo"}), 200

    @app.errorhandler(404)
    def erro404(_):
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "message": "Recurso não encontrado."}), 404
        return "Página não encontrada.", 404

    @app.errorhandler(413)
    def erro413(_):
        return jsonify({"success": False, "message": "Requisição excede o tamanho permitido."}), 413

    @app.errorhandler(429)
    def erro429(_):
        return jsonify({"success": False, "message": "Muitas tentativas. Aguarde alguns instantes."}), 429

    @app.errorhandler(500)
    def erro500(exc):
        logger.error("Erro interno: %s", type(exc).__name__)
        return jsonify({"success": False, "message": "Erro interno. Tente novamente mais tarde."}), 500

    app.register_blueprint(public_routes.bp)
    app.register_blueprint(integration_routes.bp)

    if os.environ.get("AUTO_CREATE_SCHEMA", "").lower() == "true":
        from .db import create_all
        create_all()

    return app


application = create_app()

if __name__ == "__main__":
    application.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8081)), debug=False)
