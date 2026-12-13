import sqlite3
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "juego.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS personajes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                categoria TEXT NOT NULL DEFAULT 'General',
                imagen TEXT NOT NULL,
                drive_file_id TEXT,
                creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(personajes)").fetchall()}
        if "drive_file_id" not in cols:
            conn.execute("ALTER TABLE personajes ADD COLUMN drive_file_id TEXT")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_drive_file_id ON personajes(drive_file_id)"
        )
        conn.commit()


def listar_personajes(categoria: Optional[str] = None) -> list[dict]:
    with get_connection() as conn:
        if categoria and categoria != "Todas":
            rows = conn.execute(
                "SELECT id, nombre, categoria, imagen, drive_file_id, creado_en "
                "FROM personajes WHERE categoria = ? ORDER BY id DESC",
                (categoria,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, nombre, categoria, imagen, drive_file_id, creado_en "
                "FROM personajes ORDER BY id DESC"
            ).fetchall()
    return [dict(r) for r in rows]


def listar_categorias() -> list[str]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT categoria FROM personajes ORDER BY categoria ASC"
        ).fetchall()
    return [r["categoria"] for r in rows]


def obtener_personaje(personaje_id: int) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, nombre, categoria, imagen, drive_file_id, creado_en "
            "FROM personajes WHERE id = ?",
            (personaje_id,),
        ).fetchone()
    return dict(row) if row else None


def existe_drive_id(drive_file_id: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM personajes WHERE drive_file_id = ?",
            (drive_file_id,),
        ).fetchone()
    return row is not None


def crear_personaje(
    nombre: str,
    categoria: str,
    imagen: str,
    drive_file_id: Optional[str] = None,
) -> dict:
    categoria_limpia = (categoria or "General").strip() or "General"
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO personajes (nombre, categoria, imagen, drive_file_id) "
            "VALUES (?, ?, ?, ?)",
            (nombre.strip(), categoria_limpia, imagen, drive_file_id),
        )
        conn.commit()
        personaje_id = cur.lastrowid
    return obtener_personaje(personaje_id)


def actualizar_personaje(personaje_id: int, nombre: str, categoria: str) -> Optional[dict]:
    if not obtener_personaje(personaje_id):
        return None
    categoria_limpia = (categoria or "General").strip() or "General"
    with get_connection() as conn:
        conn.execute(
            "UPDATE personajes SET nombre = ?, categoria = ? WHERE id = ?",
            (nombre.strip(), categoria_limpia, personaje_id),
        )
        conn.commit()
    return obtener_personaje(personaje_id)


def eliminar_personaje(personaje_id: int) -> Optional[dict]:
    personaje = obtener_personaje(personaje_id)
    if not personaje:
        return None
    with get_connection() as conn:
        conn.execute("DELETE FROM personajes WHERE id = ?", (personaje_id,))
        conn.commit()
    return personaje