from flask import current_app, session
from flask_socketio import SocketIO

from app.config import Config

# CORS dibatasi konfigurasi aplikasi; tidak pernah memakai "*" untuk handshake.
# Nilai diisi di app/__init__.py melalui Config.CORS_ALLOWED_ORIGINS.
socketio = SocketIO(cors_allowed_origins=Config.CORS_ALLOWED_ORIGINS)


def _authenticated_user_id():
    """Kembalikan user_id dari session bila sesi masih valid di database."""
    user_id = session.get("user_id")
    if not user_id:
        return None

    # Import di dalam fungsi agar tidak terjadi circular import saat startup.
    from app.models.parkir_model import ParkirModel

    user = ParkirModel.get_user_by_id(str(user_id))
    if not user:
        return None

    return str(user.id)


@socketio.on("connect")
def handle_connect():
    """Tolak handshake anonim; hanya pengguna login yang boleh terhubung."""
    if _authenticated_user_id() is None:
        return False
    return True


@socketio.on("connect_error")
def handle_connect_error(err):
    # Error handshake ditangani diam-diam agar tidak membocorkan detail internal.
    current_app.logger.warning("Socket.IO connect_error: %s", err)
