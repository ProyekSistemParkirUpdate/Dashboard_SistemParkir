import os
from flask import Flask, Response, jsonify, request
from flask_wtf.csrf import CSRFProtect
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
import mongoengine

from app.config import Config
from app.controllers.socket_controller import socketio

csrf = CSRFProtect()


def create_app(config_object=None):
    app = Flask(
        __name__,
        template_folder="views/templates",
        static_folder="views/static",
    )

    if config_object is None:
        app.config.from_object(Config)
        if not app.config.get("SECRET_KEY"):
            app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
        if not app.config.get("TESTING") and os.getenv("TESTING") == "1":
            app.config["TESTING"] = True
    else:
        app.config.from_object(config_object)

    Config.validate_secret_key(
        app.config.get("SECRET_KEY"),
        testing=bool(app.config.get("TESTING", False)),
    )

    mongo_cfg = app.config.get("MONGODB_SETTINGS", {})
    mongoengine.connect(
        db=mongo_cfg.get("db", "sistem_parkir"),
        host=mongo_cfg.get("host", "mongodb://127.0.0.1:27017/sistem_parkir"),
        username=mongo_cfg.get("username"),
        password=mongo_cfg.get("password"),
        uuidRepresentation="standard",
        serverSelectionTimeoutMS=5000,
    )

    csrf.init_app(app)

    socketio.init_app(app)

    def _wants_json():
        if request.path.startswith("/api/"):
            return True
        accept = request.headers.get("Accept", "")
        return "application/json" in accept

    @app.errorhandler(404)
    def handle_404(error):
        if _wants_json():
            return jsonify({"success": False, "message": "Tidak ditemukan."}), 404
        return Response("404 - Halaman tidak ditemukan.", status=404)

    @app.errorhandler(RequestEntityTooLarge)
    def handle_413(error):
        if _wants_json():
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Ukuran file melebihi batas yang diizinkan.",
                    }
                ),
                413,
            )
        return Response(
            "413 - Ukuran file melebihi batas yang diizinkan.", status=413
        )

    @app.errorhandler(500)
    def handle_500(error):
        app.logger.exception("Internal server error: %s", error)
        if _wants_json():
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Terjadi kesalahan pada server.",
                    }
                ),
                500,
            )
        return Response("500 - Terjadi kesalahan pada server.", status=500)

    @app.errorhandler(Exception)
    def handle_unexpected(error):
        if isinstance(error, HTTPException):
            return error
        app.logger.exception("Unhandled exception: %s", error)
        if _wants_json():
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Terjadi kesalahan pada server.",
                    }
                ),
                500,
            )
        return Response("500 - Terjadi kesalahan pada server.", status=500)

    from app.controllers.dashboard_controller import dashboard_bp
    app.register_blueprint(dashboard_bp)
    
    from app.controllers.api_controller import api_bp
    app.register_blueprint(api_bp)

    return app
