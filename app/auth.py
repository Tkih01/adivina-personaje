import os
import secrets
from dotenv import load_dotenv
from fastapi import HTTPException, Request, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

load_dotenv()

ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")
SECRET_KEY = os.getenv("SECRET_KEY", "cambia-esta-clave-secreta")
ADMIN_PATH = os.getenv("ADMIN_PATH", "/gestor").strip() or "/gestor"
if not ADMIN_PATH.startswith("/"):
    ADMIN_PATH = "/" + ADMIN_PATH

COOKIE_NAME = "admin_session"
SESSION_MAX_AGE = 60 * 60 * 24  # 24 horas

_serializer = URLSafeTimedSerializer(SECRET_KEY)


def verificar_credenciales(usuario: str, password: str) -> bool:
    user_ok = secrets.compare_digest(usuario, ADMIN_USER)
    pass_ok = secrets.compare_digest(password, ADMIN_PASSWORD)
    return user_ok and pass_ok


def crear_token_sesion(usuario: str) -> str:
    return _serializer.dumps({"u": usuario})


def sesion_valida(request: Request) -> bool:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return False
    try:
        data = _serializer.loads(token, max_age=SESSION_MAX_AGE)
        return secrets.compare_digest(str(data.get("u", "")), ADMIN_USER)
    except (BadSignature, SignatureExpired):
        return False


def require_admin(request: Request) -> None:
    if not sesion_valida(request):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No autorizado. Inicia sesión primero.",
        )