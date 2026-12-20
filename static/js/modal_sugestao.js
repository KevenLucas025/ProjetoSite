
document.addEventListener("DOMContentLoaded", () => {

    const btnSugestao = document.getElementById("btnSugestao");
    const btnSugestaoMobile = document.getElementById("btnSugestaoMobile");

    const modal = document.getElementById("modalSugestao");
    const modalIndisponibilidade = document.getElementById("modalIndisponibilidade");

    const btnFechar = document.getElementById("fecharSugestao");
    const btnFecharIndisponibilidade = document.getElementById("fecharIndisponibilidade");
    const btnFecharIndisponibilidadeFooter = document.getElementById("btnFecharIndisponibilidade");
    const btnIrContato = document.getElementById("btnIrContato");

    // ==================================================
    // MODAL DISPONÍVEL
    // ==================================================

    function abrirModal(e) {
        e.preventDefault();

        if (!modal) return;

        modal.classList.add("ativo");
        document.body.classList.add("modal-open");

        btnFechar?.focus();
    }
    


    // ==================================================
    // MODAL INDISPONÍVEL
    // ==================================================

    /*
    function abrirModalIndisponivel(e) {
        e.preventDefault();

        if (!modalIndisponibilidade) return;

        modalIndisponibilidade.classList.add("ativo");
        document.body.classList.add("modal-open");

        btnFecharIndisponibilidadeFooter?.focus();
    }
    */


    // ==================================================
    // FECHAMENTO DOS MODAIS
    // ==================================================

    function fecharModalSugestao() {
        if (!modal) return;

        modal.classList.remove("ativo");
        document.body.classList.remove("modal-open");
    }

    function fecharModalIndisponivel() {
        if (!modalIndisponibilidade) return;

        modalIndisponibilidade.classList.remove("ativo");
        document.body.classList.remove("modal-open");
    }


    // ==================================================
    // BOTÕES DESKTOP E MOBILE
    // ==================================================

    // DISPONÍVEL:
    btnSugestao?.addEventListener("click", abrirModal);
    btnSugestaoMobile?.addEventListener("click", abrirModal);

    // INDISPONÍVEL:
    //btnSugestao?.addEventListener("click", abrirModalIndisponivel);
    //btnSugestaoMobile?.addEventListener("click", abrirModalIndisponivel);


    // ==================================================
    // FECHAR MODAL NORMAL
    // ==================================================

    btnFechar?.addEventListener("click", fecharModalSugestao);

    document.querySelector("#modalSugestao .btn-cancelar")
        ?.addEventListener("click", fecharModalSugestao);

    modal?.addEventListener("click", (e) => {
        if (e.target === modal) {
            fecharModalSugestao();
        }
    });


    // ==================================================
    // FECHAR MODAL DE INDISPONIBILIDADE
    // ==================================================

    btnFecharIndisponibilidade?.addEventListener("click", fecharModalIndisponivel);

    btnFecharIndisponibilidadeFooter?.addEventListener("click", fecharModalIndisponivel);

    modalIndisponibilidade?.addEventListener("click", (e) => {
        if (e.target === modalIndisponibilidade) {
            fecharModalIndisponivel();
        }
    });


    // ==================================================
    // BOTÃO IR PARA CONTATO
    // ==================================================
    btnIrContato?.addEventListener("click", () => {
        fecharModalIndisponivel();

        window.location.href = "/contato/";
    });


    // ==================================================
    // FECHAR COM ESC
    // ==================================================

    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            if (modal?.classList.contains("ativo")) {
                fecharModalSugestao();
            }

            if (modalIndisponibilidade?.classList.contains("ativo")) {
                fecharModalIndisponivel();
            }
        }
    });

});
