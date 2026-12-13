from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
import uuid

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from app.game import gestor
from app.drive_sync import sincronizar_drive


from app.auth import (
    ADMIN_PATH,
    COOKIE_NAME,
    SESSION_MAX_AGE,
    crear_token_sesion,
    require_admin,
    sesion_valida,
    verificar_credenciales,
)
from app.database import (
    UPLOADS_DIR,
    crear_personaje,
    eliminar_personaje,
    init_db,
    listar_categorias,
    listar_personajes,
    actualizar_personaje,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Adivina el Personaje", lifespan=lifespan)

init_db()
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")


@app.get("/")
async def home():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return HTMLResponse("<h2>Servidor funcionando. En la Parte 3 montaremos el juego aquí.</h2>")


@app.get(ADMIN_PATH)
async def panel_admin():
    return FileResponse(STATIC_DIR / "admin.html")


@app.get("/api/categorias")
async def api_categorias():
    return {"categorias": listar_categorias()}

@app.post("/api/admin/sync-drive", dependencies=[Depends(require_admin)])
async def admin_sync_drive():
    try:
        resultado = sincronizar_drive()
        return resultado
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/admin/personajes/{personaje_id}", dependencies=[Depends(require_admin)])
async def admin_actualizar_personaje(
    personaje_id: int,
    nombre: str = Form(...),
    categoria: str = Form("General"),
):
    nombre = nombre.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre es obligatorio.")
    actualizado = actualizar_personaje(personaje_id, nombre=nombre, categoria=categoria)
    if not actualizado:
        raise HTTPException(status_code=404, detail="Personaje no encontrado.")
    return {"personaje": actualizado}

# --- Endpoints privados del gestor ---

@app.post("/api/admin/login")
async def admin_login(
    response: Response,
    usuario: str = Form(...),
    password: str = Form(...),
):
    if not verificar_credenciales(usuario, password):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos.")

    token = crear_token_sesion(usuario)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
    )
    return {"ok": True}


@app.post("/api/admin/logout")
async def admin_logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@app.get("/api/admin/me")
async def admin_me(request: Request):
    return {"authenticated": sesion_valida(request)}


@app.get("/api/admin/personajes", dependencies=[Depends(require_admin)])
async def admin_listar_personajes():
    return {
        "personajes": listar_personajes(),
        "categorias": listar_categorias(),
    }


@app.post("/api/admin/personajes", dependencies=[Depends(require_admin)])
async def admin_crear_personaje(
    nombre: str = Form(...),
    categoria: str = Form("General"),
    imagen: UploadFile = File(...),
):
    nombre = nombre.strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="El nombre es obligatorio.")

    contenido = await imagen.read()
    if not contenido or len(contenido) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="La imagen está vacía o supera 10 MB.")

    try:
        with Image.open(BytesIO(contenido)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            img.thumbnail((1000, 1000))

            filename = f"{uuid.uuid4().hex}.webp"
            destino = UPLOADS_DIR / filename
            img.save(destino, format="WEBP", quality=85)
    except UnidentifiedImageError:
        raise HTTPException(status_code=400, detail="El archivo subido no es una imagen válida.")

    creado = crear_personaje(nombre=nombre, categoria=categoria, imagen=filename)
    return {"personaje": creado}


@app.delete("/api/admin/personajes/{personaje_id}", dependencies=[Depends(require_admin)])
async def admin_eliminar_personaje(personaje_id: int):
    eliminado = eliminar_personaje(personaje_id)
    if not eliminado:
        raise HTTPException(status_code=404, detail="Personaje no encontrado.")

    ruta_img = UPLOADS_DIR / eliminado["imagen"]
    if ruta_img.exists():
        ruta_img.unlink()

    return {"ok": True, "id": personaje_id}

@app.get("/api/personajes")
async def api_personajes(categoria: str = "Todas"):
    return {"personajes": listar_personajes(categoria)}

# --- Endpoints de salas multijugador ---

@app.post("/api/salas")
async def api_crear_sala():
    sala = gestor.crear_sala()
    return {"codigo": sala.codigo}


@app.get("/api/salas/{codigo}")
async def api_verificar_sala(codigo: str):
    sala = gestor.obtener_sala(codigo)
    if not sala:
        raise HTTPException(status_code=404, detail="Sala no encontrada.")
    return {"existe": True, "codigo": sala.codigo, "estado": sala.estado}


@app.websocket("/ws/{codigo}")
async def ws_sala(websocket: WebSocket, codigo: str, nombre: str = "Jugador"):
    sala = gestor.obtener_sala(codigo)
    if not sala:
        await websocket.close(code=4004, reason="Sala no encontrada")
        return

    await websocket.accept()
    jugador = await gestor.unir_jugador(sala, nombre, websocket)
    try:
        while True:
            data = await websocket.receive_json()
            await gestor.manejar_accion(sala, jugador, data)
    except WebSocketDisconnect:
        await gestor.quitar_jugador(sala, jugador.id)