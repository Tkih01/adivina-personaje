from io import BytesIO
import os
from pathlib import Path
import uuid

from dotenv import load_dotenv
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from PIL import Image, ImageOps, UnidentifiedImageError

from app.database import BASE_DIR, UPLOADS_DIR, crear_personaje, existe_drive_id

load_dotenv()

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
FOLDER_MIME = "application/vnd.google-apps.folder"


def _get_drive_service():
    creds_rel = os.getenv("GOOGLE_CREDENTIALS_FILE", "data/google-credentials.json")
    creds_path = Path(creds_rel)
    if not creds_path.is_absolute():
        creds_path = BASE_DIR / creds_path
    if not creds_path.exists():
        raise FileNotFoundError(
            f"No se encontró el archivo de credenciales en {creds_path}"
        )
    creds = Credentials.from_service_account_file(str(creds_path), scopes=SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _listar_hijos(service, folder_id: str) -> list[dict]:
    archivos = []
    page_token = None
    query = f"'{folder_id}' in parents and trashed = false"
    while True:
        res = (
            service.files()
            .list(
                q=query,
                fields="nextPageToken, files(id, name, mimeType)",
                pageSize=100,
                pageToken=page_token,
            )
            .execute()
        )
        archivos.extend(res.get("files", []))
        page_token = res.get("nextPageToken")
        if not page_token:
            break
    return archivos


def _descargar_archivo(service, file_id: str) -> bytes:
    request = service.files().get_media(fileId=file_id)
    buffer = BytesIO()
    downloader = MediaIoBaseDownload(buffer, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buffer.getvalue()


def sincronizar_drive() -> dict:
    root_folder_id = os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip()
    if not root_folder_id:
        raise ValueError("Falta configurar GOOGLE_DRIVE_FOLDER_ID en el archivo .env")

    service = _get_drive_service()
    nuevos = 0
    omitidos = 0
    errores = 0

    def procesar_carpeta(folder_id: str, categoria: str):
        nonlocal nuevos, omitidos, errores
        for item in _listar_hijos(service, folder_id):
            mime = item.get("mimeType", "")
            if mime == FOLDER_MIME:
                procesar_carpeta(item["id"], item["name"])
                continue
            if not mime.startswith("image/"):
                continue
            if existe_drive_id(item["id"]):
                omitidos += 1
                continue

            try:
                contenido = _descargar_archivo(service, item["id"])
                with Image.open(BytesIO(contenido)) as img:
                    img = ImageOps.exif_transpose(img)
                    if img.mode not in ("RGB", "RGBA"):
                        img = img.convert("RGBA")
                    img.thumbnail((1000, 1000))
                    filename = f"{uuid.uuid4().hex}.webp"
                    img.save(UPLOADS_DIR / filename, format="WEBP", quality=85)

                crear_personaje(
                    nombre="Sin nombre",
                    categoria=categoria,
                    imagen=filename,
                    drive_file_id=item["id"],
                )
                nuevos += 1
            except (UnidentifiedImageError, Exception):
                errores += 1

    procesar_carpeta(root_folder_id, "General")
    return {"nuevos": nuevos, "omitidos": omitidos, "errores": errores}