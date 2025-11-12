"""
Public (sanitized) version of a MySQL -> Azure Blob backup script
Suitable for publishing in a portfolio. THIS FILE DOES NOT CONTAIN
any real credentials or environment-specific paths.

This sanitized script keeps the core logic but uses generic names and safer defaults.
"""

from datetime import datetime, timedelta, timezone
import os
import sys
import gzip
import shutil
import logging
from typing import List

# Third-party imports (keep in requirements.txt)
# pip install pymysql azure-storage-blob cryptography keyring python-dotenv
try:
    import pymysql
    from azure.storage.blob import BlobServiceClient
    from cryptography.fernet import Fernet
    import keyring
    from dotenv import load_dotenv, find_dotenv
except Exception:  # pragma: no cover - import failures should be explicit in prod
    # If running the public example without installing deps, avoid crashing loudly
    pass

# -------------------------------
# Logging configuration (suitable for public repo)
# -------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# -------------------------------
# Load environment variables (sanitized)
# -------------------------------
# This example looks for a .env file if present but will NOT fail the script
# in the public repo. In production you should ensure required variables exist.
env_path = find_dotenv()
if env_path:
    logger.info(".env detected and loaded from %s", env_path)
    load_dotenv(env_path)
else:
    logger.info("No .env file detected; relying on environment variables.")

# -------------------------------
# Environment configuration (generic names)
# -------------------------------
MYSQL_HOST = os.getenv("MYSQL_HOST")
MYSQL_USER = os.getenv("MYSQL_USER")
MYSQL_DB = os.getenv("MYSQL_DB")
BACKUP_DIR = os.getenv("BACKUP_DIR", os.path.join(os.getcwd(), "backups"))
AZURE_CONNECTION_STRING = os.getenv("AZURE_CONNECTION_STRING")
AZURE_CONTAINER_NAME = os.getenv("AZURE_CONTAINER_NAME")
DIAS_MANUTENCAO = int(os.getenv("DIAS_MANUTENCAO", "2"))

# Encrypted password is expected to be stored encrypted in an env var; the key
# should live in the system keyring or a managed secret store. In this public
# example we won't raise if missing - but production scripts should validate.
MYSQL_PASSWORD_ENCRYPTED = os.getenv("MYSQL_PASSWORD_ENCRYPTED")

# -------------------------------
# Helper to obtain decrypted password (example only)
# -------------------------------
def get_db_password_from_keyring(key_name: str = "FERNET_KEY", secret_id: str = "app") -> str:
    """Attempt to retrieve a Fernet key from the system keyring and decrypt
    MYSQL_PASSWORD_ENCRYPTED. Returns None if not available (public example).
    In production, use a robust secrets manager and fail fast if credentials
    are missing."""
    if not MYSQL_PASSWORD_ENCRYPTED:
        logger.warning("No encrypted DB password found in environment; continuing without it.")
        return None

    try:
        fernet_key = keyring.get_password(key_name, secret_id)
        if not fernet_key:
            logger.warning("Fernet key not found in keyring (%s/%s)", key_name, secret_id)
            return None

        f = Fernet(fernet_key.encode())
        pwd = f.decrypt(MYSQL_PASSWORD_ENCRYPTED.encode()).decode()
        return pwd
    except Exception as exc:
        logger.exception("Error while trying to decrypt DB password: %s", exc)
        return None


# -------------------------------
# Database and Azure helpers (kept generic)
# -------------------------------

def create_db_connection(host: str, user: str, password: str, database: str):
    """Create and return a pymysql connection. Caller must close the connection."""
    conn = pymysql.connect(host=host, user=user, password=password, database=database, charset="utf8")
    return conn


def listar_tabelas(mysql_host, mysql_user, mysql_pass, mysql_db) -> List[str]:
    """Return a list of table names. In public example, return an empty list if
    credentials are missing to avoid accidental exposure."""
    if not all([mysql_host, mysql_user, mysql_db, mysql_pass]):
        logger.info("Database credentials incomplete; returning empty table list (public example).")
        return []

    conn = create_db_connection(mysql_host, mysql_user, mysql_pass, mysql_db)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES;")
            return [row[0] for row in cur.fetchall()]
    finally:
        conn.close()


def gerar_dump_tabela_python(tabela: str, backup_dir: str, mysql_host, mysql_user, mysql_pass, mysql_db) -> str:
    """Generate a .sql dump for a table and return its path. In the public
    example the function will not run if DB creds are missing."""
    if not all([mysql_host, mysql_user, mysql_db, mysql_pass]):
        raise RuntimeError("Database credentials unavailable; cannot generate dump in public example.")

    conn = create_db_connection(mysql_host, mysql_user, mysql_pass, mysql_db)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    nome_arquivo = f"{tabela}_{timestamp}.sql"
    caminho_arquivo = os.path.join(backup_dir, nome_arquivo)

    logger.info("Generating dump for table: %s", tabela)
    with conn.cursor() as cur, open(caminho_arquivo, "w", encoding="utf-8") as f:
        cur.execute(f"SHOW CREATE TABLE `{tabela}`;")
        create_sql = cur.fetchone()[1]
        f.write(f"DROP TABLE IF EXISTS `{tabela}`;\n")
        f.write(f"{create_sql};\n\n")

        cur.execute(f"SELECT * FROM `{tabela}`;")
        rows = cur.fetchall()
        if rows:
            columns = [desc[0] for desc in cur.description]
            for row in rows:
                values = []
                for val in row:
                    if val is None:
                        values.append("NULL")
                    elif isinstance(val, str):
                        escaped = val.replace("'", "\\'")
                        values.append(f"'{escaped}'")
                    else:
                        values.append(str(val))
                f.write(f"INSERT INTO `{tabela}` ({', '.join(columns)}) VALUES ({', '.join(values)});\n")
    conn.close()
    logger.info("Dump generated: %s", caminho_arquivo)
    return caminho_arquivo


def compactar_arquivo(caminho_arquivo: str) -> str:
    arquivo_gz = caminho_arquivo + ".gz"
    logger.info("Compressing %s -> %s", caminho_arquivo, arquivo_gz)
    with open(caminho_arquivo, "rb") as f_in:
        with gzip.open(arquivo_gz, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
    os.remove(caminho_arquivo)
    return arquivo_gz


def enviar_para_blob(caminho_arquivo: str, connection_string: str, container_name: str):
    if not all([connection_string, container_name]):
        logger.warning("Azure config incomplete; skipping upload in public example.")
        return

    blob_service_client = BlobServiceClient.from_connection_string(connection_string)
    blob_client = blob_service_client.get_blob_client(container=container_name, blob=os.path.basename(caminho_arquivo))
    logger.info("Uploading %s to Azure Blob container %s", caminho_arquivo, container_name)
    with open(caminho_arquivo, "rb") as data:
        blob_client.upload_blob(data, overwrite=True)
    logger.info("Upload finished: %s", caminho_arquivo)


def remover_local(caminho_arquivo: str):
    if os.path.exists(caminho_arquivo):
        os.remove(caminho_arquivo)
        logger.info("Removed local file: %s", caminho_arquivo)


def limpar_antigos(connection_string: str, container_name: str, dias_manutencao: int):
    if not all([connection_string, container_name]):
        logger.info("Azure config incomplete; skipping cleanup in public example.")
        return

    blob_service_client = BlobServiceClient.from_connection_string(connection_string)
    container_client = blob_service_client.get_container_client(container_name)
    limite_data = datetime.now(timezone.utc) - timedelta(days=dias_manutencao)

    for blob in container_client.list_blobs():
        if blob.last_modified < limite_data:
            logger.info("Deleting old backup: %s", blob.name)
            container_client.delete_blob(blob.name)


# -------------------------------
# Main execution (public-safe)
# -------------------------------
if __name__ == "__main__":
    os.makedirs(BACKUP_DIR, exist_ok=True)

    # Retrieve DB password securely (public example may return None)
    MYSQL_PASSWORD = get_db_password_from_keyring()

    logger.info("Starting backup process (public example)")

    try:
        tables = listar_tabelas(MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB)
        logger.info("Tables found: %s", tables)

        for tabela in tables:
            dump_path = gerar_dump_tabela_python(tabela, BACKUP_DIR, MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB)
            gz_path = compactar_arquivo(dump_path)
            enviar_para_blob(gz_path, AZURE_CONNECTION_STRING, AZURE_CONTAINER_NAME)
            remover_local(gz_path)

        limpar_antigos(AZURE_CONNECTION_STRING, AZURE_CONTAINER_NAME, DIAS_MANUTENCAO)
        logger.info("Backup complete. Keeping last %s days in blob storage.", DIAS_MANUTENCAO)

    except Exception as e:
        logger.exception("Backup process failed: %s", e)

    logger.info("Finished")
