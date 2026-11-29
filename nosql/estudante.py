"""CRUD de estudante. Cada documento guarda o usuário (incorporado) e a lista de vínculos:

    {mat_estudante, usuario: {cpf, nome, ...} ou null, MC, ano_ingresso, vinculos: [...]}
"""
from nosql import integridade, usuario
from nosql.conexao import banco, transacao, tratar_erros
from nosql.tipos import para_decimal_escala0

COLECAO = "estudante"
EDITAVEIS = {"cpf", "MC", "ano_ingresso"}

# Etapa da listagem: em vez do documento inteiro, uma linha com o nome do usuário e quantos
# vínculos o estudante tem ($ifNull porque o estudante pode estar sem usuário)
RESUMO = {"$replaceRoot": {"newRoot": {
    "mat_estudante": "$mat_estudante",
    "cpf": {"$ifNull": ["$usuario.cpf", None]},
    "nome": {"$ifNull": ["$usuario.nome", None]},
    "MC": "$MC",
    "ano_ingresso": "$ano_ingresso",
    "vinculos": {"$size": "$vinculos"},
}}}


def inserir(mat, cpf, mc, ano_ingresso):
    """Com CPF, o usuário (que já precisa existir, por exemplo como professor) é copiado para dentro
    do estudante. Sem CPF, o estudante começa sem usuário; dá para criar um depois em usuario.inserir."""
    with tratar_erros(), transacao() as s:
        usuario_do_estudante = None
        if cpf is not None:
            usuario_do_estudante = usuario.copia(cpf, s)

        doc = {
            "mat_estudante": mat,
            "usuario": usuario_do_estudante,
            "MC": para_decimal_escala0(mc),
            "ano_ingresso": ano_ingresso,
            "vinculos": [],  # os vínculos entram depois, por vinculo.inserir
        }
        # Os índices únicos recusam matrícula repetida (pk_estudante) e CPF de outro estudante (uq_cpf)
        banco()[COLECAO].insert_one(doc, session=s)
    return 1


def listar():
    etapas = [
        {"$sort": {"mat_estudante": 1}},
        RESUMO,
    ]
    with tratar_erros():
        return list(banco()[COLECAO].aggregate(etapas))


def buscar(mat):
    """O documento completo (com o usuário e os vínculos incorporados), sem a senha."""
    with tratar_erros():
        return list(banco()[COLECAO].find({"mat_estudante": mat}, {"_id": 0, "usuario.senha": 0}))


def atualizar(mat, campos):
    """Altera MC, ano de ingresso ou o usuário do estudante (pelo CPF). A matrícula é a chave e não muda."""
    campos = {campo: valor for campo, valor in campos.items() if campo in EDITAVEIS}
    if not campos:
        raise ValueError("Nenhum campo para atualizar.")

    novos_valores = {}
    with tratar_erros(), transacao() as s:
        # Trocar o CPF troca o subdocumento usuario, copiado de onde esse usuário já existe
        if "cpf" in campos:
            if campos["cpf"] is None:
                novos_valores["usuario"] = None
            else:
                novos_valores["usuario"] = usuario.copia(campos["cpf"], s)

        if "MC" in campos:
            novos_valores["MC"] = para_decimal_escala0(campos["MC"])
        if "ano_ingresso" in campos:
            novos_valores["ano_ingresso"] = campos["ano_ingresso"]

        resultado = banco()[COLECAO].update_one({"mat_estudante": mat}, {"$set": novos_valores}, session=s)
        return resultado.matched_count


def deletar(mat):
    """Exclui o estudante com as mesmas regras do Postgres:
    - se ele tem plano, nada é excluído (plano.mat_estudante faz parte da chave e não pode virar null);
    - as matrículas dele em turmas (cursa) saem junto (CASCADE).
    Os vínculos e o usuário incorporados saem com o documento."""
    with tratar_erros(), transacao() as s:
        # Guarda o documento antes, para saber depois se ele tinha usuário
        doc = banco()[COLECAO].find_one({"mat_estudante": mat}, session=s)
        excluidos, efeitos = integridade.excluir(banco(), COLECAO, {"mat_estudante": mat}, s)

        # Se a pessoa também é professor, a outra cópia do usuário continua existindo
        if excluidos and doc["usuario"] is not None:
            cpf = doc["usuario"]["cpf"]
            outros_lugares = usuario.localizar(cpf, s)
            if outros_lugares:
                colecao, matricula, _ = outros_lugares[0]
                efeitos.append(f"usuário cpf {cpf}: continua incorporado em {colecao} {matricula}")
            else:
                efeitos.append(f"usuário cpf {cpf}: não estava em outro documento e deixou de existir")
    return excluidos, efeitos
