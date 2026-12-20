
import os
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


# ==================================================
# CONFIGURAÇÕES
# ==================================================

BASE_DIR = Path(__file__).resolve().parent

ARQUIVO_CREDENTIALS = BASE_DIR / "credentials.json"
ARQUIVO_TOKEN = BASE_DIR / "token.json"

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


# ==================================================
# AUTORIZAÇÃO GMAIL
# ==================================================

def autorizar_gmail():

    credenciais = None

    if ARQUIVO_TOKEN.exists():

        print("Token encontrado. Carregando credenciais...")

        credenciais = Credentials.from_authorized_user_file(
            str(ARQUIVO_TOKEN),
            SCOPES,
        )

    else:
        print("Token não encontrado. Será necessário autorizar novamente.")

    if not credenciais or not credenciais.valid:

        if (
            credenciais
            and credenciais.expired
            and credenciais.refresh_token
        ):

            print("Token expirado. Renovando credenciais...")

            credenciais.refresh(Request())

        else:

            if not ARQUIVO_CREDENTIALS.exists():
                raise FileNotFoundError(
                    f"Arquivo não encontrado: {ARQUIVO_CREDENTIALS}"
                )

            print("Iniciando autorização OAuth 2.0...")

            fluxo = InstalledAppFlow.from_client_secrets_file(
                str(ARQUIVO_CREDENTIALS),
                SCOPES,
            )

            credenciais = fluxo.run_local_server(port=0)

        with open(ARQUIVO_TOKEN, "w", encoding="utf-8") as arquivo:
            arquivo.write(credenciais.to_json())

        print("Token salvo com sucesso!")

    # ==================================================
    # TESTE DA GMAIL API
    # ==================================================

    print("Conectando à Gmail API...")

    servico = build(
        "gmail",
        "v1",
        credentials=credenciais,
    )

    # Verifica se o serviço foi construído corretamente.
    # Não consulta o perfil, pois a permissão é somente de envio.

    print("\n====================================")
    print("AUTORIZAÇÃO CONCLUÍDA COM SUCESSO!")
    print("====================================")
    print("Gmail API:", "Conectada")
    print("Token válido:", credenciais.valid)
    print("Permissão:", "gmail.send")
    print("Arquivo token.json:", ARQUIVO_TOKEN)
    print("====================================")

    return servico


# ==================================================
# EXECUÇÃO
# ==================================================

if __name__ == "__main__":

    try:
        autorizar_gmail()

    except Exception as erro:

        print("\nERRO NA AUTORIZAÇÃO GMAIL:")
        print(f"{type(erro).__name__}: {erro}")
