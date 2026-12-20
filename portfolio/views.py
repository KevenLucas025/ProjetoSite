from django.shortcuts import render
from .models import Projeto
from django.views.decorators.csrf import csrf_exempt
from django.core.mail import send_mail
from django.core.mail import EmailMultiAlternatives
from django.utils.html import strip_tags
from django.http import JsonResponse
from django.conf import settings
import json
import traceback
from django.shortcuts import render, redirect,get_object_or_404
from .models import Comentario
from .forms import ComentarioForm
import logging
import requests
import hashlib
import hmac
import secrets
import os
from pathlib import Path
from datetime import datetime
from django.utils import timezone
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.utils.html import escape
from email.mime.image import MIMEImage
import mimetypes
from django.views.decorators.csrf import ensure_csrf_cookie
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import base64
from .comentarios_storage import (
    listar_comentarios,
    obter_comentario,
    criar_comentario,
    editar_comentario as editar_comentario_remoto,
    ComentariosStorageError,
)


logger = logging.getLogger(__name__)



@ensure_csrf_cookie
def home(request):
    destaques = Projeto.objects.filter(ativo=True, destaque=True)[:6]
    return render(request, "home.html", {"destaques": destaques})


def sobre(request):
    return render(request, "sobre.html")


def projetos(request):
    itens = Projeto.objects.filter(ativo=True)
    
    context = {
        "projetos": itens,
        "total_projetos": itens.count(),
    }
    
    return render(request, "projetos.html", context)


def contato(request):
    return render(request, "contato.html")



# ==========================================================
# CONFIGURAÇÃO DO ARMAZENAMENTO DE COMENTÁRIOS
# ==========================================================
def usar_cloudflare_comentarios():
    """
    Produção: Cloudflare D1.
    Desenvolvimento local: SQLite do Django.
    """

    return (
        os.environ.get("RENDER", "").lower() == "true"
        or os.environ.get(
            "COMENTARIOS_CLOUDFLARE", ""
        ).lower() == "true"
    )




def comentarios(request):

    # ======================================================
    # CADASTRAR COMENTÁRIO
    # ======================================================

    if request.method == "POST":

        form = ComentarioForm(request.POST)

        if form.is_valid():

            # Proteção contra bots (honeypot).
            if form.cleaned_data.get("website"):
                return redirect("comentarios")

            token = secrets.token_urlsafe(32)

            token_hash = hashlib.sha256(
                token.encode("utf-8")
            ).hexdigest()

            try:

                if usar_cloudflare_comentarios():

                    # --------------------------------------
                    # CLOUDFLARE D1
                    # --------------------------------------

                    comentario = criar_comentario(
                        nome=form.cleaned_data["nome"],
                        texto=form.cleaned_data["texto"],
                        avaliacao=form.cleaned_data["avaliacao"],
                        tipo=form.cleaned_data["tipo"],
                        token_edicao_hash=token_hash,
                    )

                else:

                    # --------------------------------------
                    # SQLITE LOCAL
                    # --------------------------------------

                    comentario = form.save(commit=False)

                    comentario.token_edicao_hash = token_hash

                    comentario.save()

                    form.save_m2m()

                # ------------------------------------------
                # NOTIFICAÇÃO TELEGRAM
                # ------------------------------------------

                notificar_novo_comentario(comentario)

                # ------------------------------------------
                # COOKIE DE EDIÇÃO
                # ------------------------------------------

                resposta = redirect("comentarios")

                resposta.set_cookie(
                    key=f"comentario_edicao_{comentario.pk}",
                    value=token,
                    max_age=60 * 60 * 24 * 365,
                    httponly=True,
                    secure=request.is_secure(),
                    samesite="Lax",
                    path="/",
                )

                return resposta

            except ComentariosStorageError:

                logger.exception(
                    "Erro ao cadastrar comentário."
                )

                form.add_error(
                    None,
                    "Não foi possível enviar seu comentário. "
                    "Tente novamente mais tarde."
                )

    else:
        form = ComentarioForm()

    # ======================================================
    # LISTAR COMENTÁRIOS
    # ======================================================

    try:

        if usar_cloudflare_comentarios():

            lista_comentarios = listar_comentarios()

        else:

            lista_comentarios = list(
                Comentario.objects.filter(
                    publico=True
                ).order_by("-criado_em")
            )

    except ComentariosStorageError:

        logger.exception(
            "Erro ao carregar comentários."
        )

        lista_comentarios = []

    # ======================================================
    # IDENTIFICAR COMENTÁRIOS EDITÁVEIS
    # ======================================================

    comentarios_editaveis = []

    for item in lista_comentarios:

        token_cookie = request.COOKIES.get(
            f"comentario_edicao_{item.pk}",
            "",
        )

        if not token_cookie or not item.token_edicao_hash:
            continue

        hash_token = hashlib.sha256(
            token_cookie.encode("utf-8")
        ).hexdigest()

        if hmac.compare_digest(
            hash_token,
            item.token_edicao_hash,
        ):
            comentarios_editaveis.append(item.pk)

    # ======================================================
    # RENDERIZAR PÁGINA
    # ======================================================

    return render(
        request,
        "comentarios.html",
        {
            "form": form,
            "comentarios": lista_comentarios,
            "comentarios_editaveis": comentarios_editaveis,
            "enviado": request.GET.get("enviado") == "1",
        },
    )




def editar_comentario(request, pk):

    usando_cloudflare = usar_cloudflare_comentarios()

    # ======================================================
    # LOCALIZAR COMENTÁRIO
    # ======================================================

    try:

        if usando_cloudflare:

            comentario = obter_comentario(pk)

            if comentario is None:
                return JsonResponse(
                    {
                        "sucesso": False,
                        "erro": "Comentário não encontrado.",
                    },
                    status=404,
                )

        else:

            comentario = get_object_or_404(
                Comentario,
                pk=pk,
            )

    except ComentariosStorageError:

        logger.exception(
            "Erro ao localizar comentário para edição."
        )

        return JsonResponse(
            {
                "sucesso": False,
                "erro": "Não foi possível acessar o comentário.",
            },
            status=503,
        )

    # ======================================================
    # VALIDAR COOKIE DE EDIÇÃO
    # ======================================================

    token_cookie = request.COOKIES.get(
        f"comentario_edicao_{comentario.pk}",
        "",
    )

    if not token_cookie or not comentario.token_edicao_hash:

        return JsonResponse(
            {
                "sucesso": False,
                "erro": "Sem permissão para editar.",
            },
            status=403,
        )

    hash_token = hashlib.sha256(
        token_cookie.encode("utf-8")
    ).hexdigest()

    if not hmac.compare_digest(
        hash_token,
        comentario.token_edicao_hash,
    ):

        return JsonResponse(
            {
                "sucesso": False,
                "erro": "Token de edição inválido.",
            },
            status=403,
        )

    # ======================================================
    # VALIDAR MÉTODO HTTP
    # ======================================================

    if request.method != "POST":

        return JsonResponse(
            {
                "sucesso": False,
                "erro": "Método não permitido.",
            },
            status=405,
        )

    # ======================================================
    # VALIDAR FORMULÁRIO
    # ======================================================

    form = ComentarioForm(
        request.POST,
        instance=None if usando_cloudflare else comentario,
    )

    if not form.is_valid():

        return JsonResponse(
            {
                "sucesso": False,
                "erros": form.errors.get_json_data(),
            },
            status=400,
        )

    # ======================================================
    # PROTEÇÃO HONEYPOT
    # ======================================================

    if form.cleaned_data.get("website"):

        return JsonResponse(
            {
                "sucesso": False,
                "erro": "Envio inválido.",
            },
            status=400,
        )

    # ======================================================
    # ATUALIZAR COMENTÁRIO
    # ======================================================

    try:

        if usando_cloudflare:

            # ----------------------------------------------
            # CLOUDFLARE D1
            # ----------------------------------------------

            comentario = editar_comentario_remoto(
                pk=pk,
                nome=form.cleaned_data["nome"],
                texto=form.cleaned_data["texto"],
                avaliacao=form.cleaned_data["avaliacao"],
                tipo=form.cleaned_data["tipo"],
            )

        else:

            # ----------------------------------------------
            # SQLITE LOCAL
            # ----------------------------------------------

            comentario = form.save()

    except ComentariosStorageError:

        logger.exception(
            "Erro ao atualizar comentário no armazenamento."
        )

        return JsonResponse(
            {
                "sucesso": False,
                "erro": "Não foi possível atualizar o comentário. "
                        "Tente novamente.",
            },
            status=503,
        )

    # ======================================================
    # RESPOSTA
    # ======================================================

    return JsonResponse(
        {
            "sucesso": True,
            "nome": comentario.nome,
            "texto": comentario.texto,
            "avaliacao": comentario.avaliacao,
            "tipo": comentario.get_tipo_display(),
            "editado": comentario.editado,
            "editado_em": (
                timezone.localtime(
                    comentario.editado_em
                ).strftime("%d/%m/%Y %H:%M")
                if comentario.editado_em
                else ""
            ),
        }
    )




def notificar_novo_comentario(comentario):
    token = settings.TELEGRAM_BOT_TOKEN
    chat_id = settings.TELEGRAM_CHAT_ID

    if not token or not chat_id:
        logger.warning("Telegram não configurado.")
        return

    
    mensagem = (
        "🔔 <b>NOVO COMENTÁRIO NO PORTFÓLIO</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 <b>Nome:</b> {comentario.nome}\n"
        f"📌 <b>Tipo:</b> {comentario.get_tipo_display()}\n"
        f"⭐ <b>Avaliação:</b> {comentario.avaliacao}/5\n\n"
        "💬 <b>Comentário:</b>\n"
        f"<blockquote>{comentario.texto}</blockquote>\n\n"
        f"🕒 <b>Data:</b> {comentario.criado_em:%d/%m/%Y %H:%M}\n"
        "━━━━━━━━━━━━━━━━━━"
    )


    try:
        resposta = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={
                "chat_id": chat_id,
                "text": mensagem,
                "parse_mode": "HTML",
            },
            timeout=5,
        )
        resposta.raise_for_status()

        if not resposta.json().get("ok"):
            logger.warning("Telegram não confirmou o envio.")

    except (requests.RequestException, ValueError):
        logger.exception("Falha ao enviar notificação ao Telegram.")
        




def enviar_sugestao(request):
    if request.method != "POST":
        return JsonResponse(
            {
                "status": "erro",
                "mensagem": "Método não permitido.",
            },
            status=405,
        )

    try:
        # ==================================================
        # RECEBER DADOS
        # ==================================================

        dados = json.loads(request.body)

        assunto = str(dados.get("assunto", "")).strip()
        nome = str(dados.get("nome", "")).strip()
        email_usuario = str(dados.get("email", "")).strip()
        mensagem = str(dados.get("mensagem", "")).strip()

        if not all([assunto, nome, email_usuario, mensagem]):
            return JsonResponse(
                {
                    "status": "erro",
                    "mensagem": "Preencha todos os campos.",
                },
                status=400,
            )

        # ==================================================
        # VALIDAR E-MAIL
        # ==================================================

        try:
            validate_email(email_usuario)
        except ValidationError:
            return JsonResponse(
                {
                    "status": "erro",
                    "mensagem": "Informe um e-mail válido.",
                },
                status=400,
            )


        # ==================================================
        # AUTENTICAÇÃO OAUTH 2.0
        # ==================================================

        token_json = os.getenv("GOOGLE_TOKEN_JSON")

        if not token_json:
            raise ValueError(
                "GOOGLE_TOKEN_JSON não configurado no ambiente."
            )

        dados_token = json.loads(token_json)

        escopos = [
            "https://www.googleapis.com/auth/gmail.send"
        ]

        credenciais = Credentials.from_authorized_user_info(
            dados_token,
            escopos,
        )

        # Renovar token automaticamente
        if not credenciais.valid:

            if credenciais.expired and credenciais.refresh_token:

                logger.info("Token OAuth expirado. Renovando...")

                credenciais.refresh(Request())

                logger.info("Token OAuth renovado com sucesso.")

            else:
                raise RuntimeError(
                    "Credenciais Gmail inválidas. "
                    "É necessária uma nova autorização OAuth."
                )

        # ==================================================
        # CONECTAR À GMAIL API
        # ==================================================

        servico = build(
            "gmail",
            "v1",
            credentials=credenciais,
            cache_discovery=False,
        )

        # ==================================================
        # CONTEÚDO EM TEXTO PURO
        # ==================================================

        corpo = (
            "Nova sugestão recebida pelo portfólio.\n\n"
            f"Assunto: {assunto}\n"
            f"Nome: {nome}\n"
            f"E-mail do visitante: {email_usuario}\n\n"
            f"Mensagem:\n{mensagem}"
        )

        # ==================================================
        # LOCALIZAR IMAGEM
        # ==================================================

        pasta_static = Path(settings.BASE_DIR) / "static"

        caminho_imagem = (
            pasta_static
            / "imagem_navegador"
            / "logo_site.png"
        )

        if not caminho_imagem.is_file():
            logger.warning(
                "Imagem do e-mail não encontrada: %s",
                caminho_imagem,
            )
            caminho_imagem = None

        imagem_html = ""

        if caminho_imagem:
            imagem_html = """
                <img
                    src="cid:imagem_navegador"
                    alt="Logo do portfólio"
                    style="
                        display:block;
                        width:100%;
                        max-width:100%;
                        height:auto;
                        border-radius:12px;
                        margin-bottom:24px;
                    "
                >
            """

        # ==================================================
        # HTML DO E-MAIL
        # ==================================================

        html_corpo = f"""
        <!DOCTYPE html>
        <html lang="pt-BR">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport"
                  content="width=device-width, initial-scale=1.0">
            <title>Nova sugestão recebida</title>
        </head>

        <body style="
            margin: 0;
            padding: 24px 10px;
            background-color: #f1f5f9;
            font-family: Arial, Helvetica, sans-serif;
            color: #1e293b;
        ">

            <div style="
                max-width: 600px;
                margin: 0 auto;
                background-color: #ffffff;
                border-radius: 16px;
                overflow: hidden;
                border: 1px solid #e2e8f0;
            ">

                <div style="
                    background-color: #4dd0e1;
                    padding: 28px 24px;
                    text-align: center;
                ">
                    <h1 style="
                        margin: 0;
                        color: #CECFD2;
                        font-size: 24px;
                    ">
                        Nova sugestão recebida
                    </h1>

                    <p style="
                        margin: 10px 0 0;
                        color: #CECFD2;
                        font-size: 14px;
                    ">
                        Uma nova mensagem chegou pelo seu portfólio.
                    </p>
                </div>

                <div style="padding: 28px 24px;">

                    {imagem_html}

                    <p style="
                        margin: 0 0 8px;
                        color: #CECFD2;
                        font-size: 12px;
                        text-transform: uppercase;
                        letter-spacing: 1px;
                    ">
                        Assunto
                    </p>

                    <h2 style="
                        margin: 0 0 24px;
                        color: #CECFD2;
                        font-size: 21px;
                        overflow-wrap: anywhere;
                    ">
                        {escape(assunto)}
                    </h2>

                    <div style="
                        padding: 18px;
                        background-color: #f8fafc;
                        border: 1px solid #e2e8f0;
                        border-radius: 10px;
                        margin-bottom: 24px;
                    ">
                        <p style="margin: 0 0 12px; font-size: 14px;">
                            <strong>Nome:</strong>
                            {escape(nome)}
                        </p>

                        <p style="margin: 0; font-size: 14px;">
                            <strong>E-mail:</strong>
                            <a
                                href="mailto:{escape(email_usuario)}"
                                style="
                                    color: #047857;
                                    text-decoration: none;
                                "
                            >
                                {escape(email_usuario)}
                            </a>
                        </p>
                    </div>

                    <h3 style="
                        margin: 0 0 12px;
                        font-size: 16px;
                        color: #CECFD2;
                    ">
                        Mensagem
                    </h3>

                    <div style="
                        padding: 18px;
                        background-color: #ffffff;
                        border-left: 4px solid #10b981;
                        border-radius: 4px;
                        color: #CECFD2;
                        font-size: 15px;
                        line-height: 1.7;
                        overflow-wrap: anywhere;
                    ">
                        {escape(mensagem).replace(chr(13), '').replace(chr(10), '<br>')}
                    </div>

                </div>

                <div style="
                    padding: 18px 24px;
                    background-color: #f8fafc;
                    border-top: 1px solid #e2e8f0;
                    text-align: center;
                ">
                    <p style="
                        margin: 0;
                        color: #CECFD2;
                        font-size: 12px;
                        line-height: 1.6;
                    ">
                        E-mail enviado automaticamente pelo formulário
                        de sugestões do portfólio.
                    </p>
                </div>

            </div>

        </body>
        </html>
        """

        # ==================================================
        # CRIAR MENSAGEM
        # ==================================================

        email_remetente = settings.EMAIL_HOST_USER

        if not email_remetente:
            raise ValueError(
                "EMAIL_HOST_USER não está configurado."
            )

        email_envio = EmailMultiAlternatives(
            subject=f"[Portfólio] {assunto}",
            body=corpo,
            from_email=email_remetente,
            to=["sitepessoal2027@hotmail.com"],
            reply_to=[email_usuario],
        )

        # Adicionar versão HTML
        email_envio.attach_alternative(
            html_corpo,
            "text/html",
        )

        # ==================================================
        # IMAGEM INCORPORADA
        # ==================================================

        if caminho_imagem:

            mime_type, _ = mimetypes.guess_type(
                str(caminho_imagem)
            )

            subtipo = (
                mime_type.split("/", 1)[1]
                if mime_type
                else "png"
            )

            with caminho_imagem.open("rb") as arquivo:
                imagem = MIMEImage(
                    arquivo.read(),
                    _subtype=subtipo,
                )

            imagem.add_header(
                "Content-ID",
                "<imagem_navegador>",
            )

            imagem.add_header(
                "Content-Disposition",
                "inline",
                filename=caminho_imagem.name,
            )

            email_envio.attach(imagem)

        # ==================================================
        # CODIFICAR MENSAGEM PARA A GMAIL API
        # ==================================================

        mensagem_bytes = email_envio.message().as_bytes()

        mensagem_codificada = base64.urlsafe_b64encode(
            mensagem_bytes
        ).decode("utf-8")

        # ==================================================
        # ENVIAR PELA GMAIL API
        # ==================================================

        resultado = servico.users().messages().send(
            userId="me",
            body={
                "raw": mensagem_codificada
            },
        ).execute()

        logger.info(
            "Sugestão enviada pela Gmail API. ID: %s",
            resultado.get("id"),
        )

        return JsonResponse(
            {
                "status": "ok",
            }
        )

    # ==================================================
    # TRATAMENTO DE ERROS
    # ==================================================

    except json.JSONDecodeError:
        return JsonResponse(
            {
                "status": "erro",
                "mensagem": "Dados enviados em formato inválido.",
            },
            status=400,
        )

    except Exception:
        logger.exception(
            "Erro ao enviar sugestão pela Gmail API."
        )

        return JsonResponse(
            {
                "status": "erro",
                "mensagem": "Não foi possível enviar a sugestão.",
            },
            status=500,
        )





