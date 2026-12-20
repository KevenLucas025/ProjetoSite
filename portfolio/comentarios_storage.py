
import os
import logging
import requests

from datetime import datetime
from types import SimpleNamespace
from django.utils import timezone


logger = logging.getLogger(__name__)


# ==========================================================
# CONFIGURAÇÃO DA API CLOUDFLARE
# ==========================================================

API_URL = os.getenv(
    "CLOUDFLARE_COMENTARIOS_API_URL", ""
).rstrip("/")

API_SECRET = os.getenv(
    "CLOUDFLARE_COMENTARIOS_API_SECRET", ""
)

TIMEOUT = 15


# ==========================================================
# EXCEÇÕES
# ==========================================================

class ComentariosStorageError(Exception):
    """Erro na comunicação com o armazenamento de comentários."""


# ==========================================================
# OBJETO COMPATÍVEL COM O MODELO COMENTARIO
# ==========================================================

class ComentarioRemoto:
    TIPOS = {
        "elogio": "Elogio",
        "sugestao": "Sugestão",
        "critica": "Crítica ou reclamação",
    }

    def __init__(self, dados):
        self.pk = int(dados["id"])
        self.id = self.pk

        self.nome = dados["nome"]
        self.texto = dados["texto"]
        self.avaliacao = int(dados["avaliacao"])
        self.tipo = dados["tipo"]

        self.publico = bool(dados.get("publico", True))
        self.editado = bool(dados.get("editado", False))

        self.token_edicao_hash = dados.get(
            "token_edicao_hash", ""
        )

        self.criado_em = self._converter_data(
            dados.get("criado_em")
        )

        self.editado_em = self._converter_data(
            dados.get("editado_em")
        )

    @staticmethod
    def _converter_data(valor):
        if not valor:
            return None

        if isinstance(valor, datetime):
            data = valor
        else:
            data = datetime.fromisoformat(
                str(valor).replace("Z", "+00:00")
            )

        if timezone.is_naive(data):
            data = timezone.make_aware(
                data,
                timezone.get_current_timezone()
            )

        return data

    def get_tipo_display(self):
        return self.TIPOS.get(self.tipo, self.tipo)


# ==========================================================
# CONFIGURAÇÃO DAS REQUISIÇÕES
# ==========================================================

def _headers():
    if not API_URL:
        raise ComentariosStorageError(
            "CLOUDFLARE_COMENTARIOS_API_URL não configurada."
        )

    if not API_SECRET:
        raise ComentariosStorageError(
            "CLOUDFLARE_COMENTARIOS_API_SECRET não configurada."
        )

    return {
        "Authorization": f"Bearer {API_SECRET}",
        "Content-Type": "application/json",
    }


def _requisicao(metodo, endpoint, dados=None):
    url = f"{API_URL}{endpoint}"

    try:
        resposta = requests.request(
            method=metodo,
            url=url,
            headers=_headers(),
            json=dados,
            timeout=TIMEOUT,
        )

        try:
            resultado = resposta.json()
        except ValueError:
            resultado = {}

        if not resposta.ok:
            mensagem = resultado.get(
                "erro",
                f"Erro HTTP {resposta.status_code}."
            )

            raise ComentariosStorageError(mensagem)

        if not resultado.get("sucesso"):
            raise ComentariosStorageError(
                resultado.get(
                    "erro",
                    "A API não confirmou a operação."
                )
            )

        return resultado

    except requests.Timeout as erro:
        logger.exception(
            "Tempo limite excedido na API de comentários."
        )
        raise ComentariosStorageError(
            "A API de comentários demorou para responder."
        ) from erro

    except requests.RequestException as erro:
        logger.exception(
            "Falha na comunicação com a API de comentários."
        )
        raise ComentariosStorageError(
            "Não foi possível acessar o armazenamento de comentários."
        ) from erro


# ==========================================================
# LISTAR COMENTÁRIOS
# ==========================================================

def listar_comentarios():
    resultado = _requisicao(
        "GET",
        "/comentarios",
    )

    registros = resultado.get("comentarios", [])

    comentarios = [
        ComentarioRemoto(item)
        for item in registros
        if item.get("publico", True)
    ]

    return comentarios


# ==========================================================
# LOCALIZAR COMENTÁRIO
# ==========================================================

def obter_comentario(pk):
    comentarios = listar_comentarios()

    return next(
        (
            comentario
            for comentario in comentarios
            if comentario.pk == int(pk)
        ),
        None,
    )


# ==========================================================
# CADASTRAR COMENTÁRIO
# ==========================================================

def criar_comentario(
    nome,
    texto,
    avaliacao,
    tipo,
    token_edicao_hash,
):
    agora = timezone.now()

    dados = {
        "nome": nome,
        "texto": texto,
        "avaliacao": int(avaliacao),
        "tipo": tipo,
        "token_edicao_hash": token_edicao_hash,
        "criado_em": agora.isoformat(),
    }

    resultado = _requisicao(
        "POST",
        "/comentarios",
        dados,
    )

    dados["id"] = resultado["id"]
    dados["publico"] = True
    dados["editado"] = False
    dados["editado_em"] = None

    return ComentarioRemoto(dados)


# ==========================================================
# EDITAR COMENTÁRIO
# ==========================================================

def editar_comentario(
    pk,
    nome,
    texto,
    avaliacao,
    tipo,
):
    atual = obter_comentario(pk)

    if atual is None:
        raise ComentariosStorageError(
            "Comentário não encontrado."
        )

    dados = {
        "nome": nome,
        "texto": texto,
        "avaliacao": int(avaliacao),
        "tipo": tipo,
    }

    houve_alteracao = any(
        getattr(atual, campo) != valor
        for campo, valor in dados.items()
    )

    if not houve_alteracao:
        return atual

    resultado = _requisicao(
        "PATCH",
        f"/comentarios/{int(pk)}",
        dados,
    )

    if not resultado.get("sucesso"):
        raise ComentariosStorageError(
            "Não foi possível atualizar o comentário."
        )

    atualizado = {
        "id": atual.pk,
        "nome": nome,
        "texto": texto,
        "avaliacao": int(avaliacao),
        "tipo": tipo,
        "publico": atual.publico,
        "editado": True,
        "editado_em": (
            timezone.now().isoformat()
        ),
        "token_edicao_hash": atual.token_edicao_hash,
        "criado_em": atual.criado_em.isoformat(),
    }

    return ComentarioRemoto(atualizado)
