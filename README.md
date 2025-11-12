# Azure Database Backup Script (Public Example)

This repository contains a **sanitized version** of a MySQL → Azure Blob Storage backup automation.

✅ Demonstrates:
- Secure environment variable handling with `.env`
- Encrypted secrets management via `keyring` + `cryptography`
- Table dump generation and upload to Azure Blob
- Automatic cleanup of old backups

⚠️ **No real credentials or data** are included here.
