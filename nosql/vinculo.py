"""CRUD de vínculo.

Vínculo é o relacionamento muitos-para-muitos entre estudante e curso. No modelo da aula 22 ele
fica dentro do estudante (lista "vinculos") e aponta para o curso pelo idCurso:

    estudante: {mat_estudante, ..., vinculos: [{idVinculo, curso, data_entrada, status, data_saida}]}
"""
from nosql import integridade
from nosql.conexao import banco, proximo_id, transacao, tratar_erros
from nosql.tipos import para_data

SEQUENCIA = "vinculo_idvinculo_seq"
EDITAVEIS = {"mat_estudante", "curso", "data_entrada", "status", "data_saida"}


def _consulta(id_vinculo=None):
    """Etapas que mostram uma linha por vínculo, com o nome do estudante e o do curso
    (o equivalente ao JOIN de vinculo com estudante, usuario e curso)."""
    etapas = []

    # Para buscar um vínculo só, começa pelos estudantes que têm esse vínculo
    if id_vinculo is not None:
        etapas.append({"$match": {"vinculos.idVinculo": id_vinculo}})

    # $unwind abre a lista: um documento para cada vínculo do estudante
    etapas.append({"$unwind": "$vinculos"})

    # Depois de abrir a lista, fica só o vínculo procurado
    if id_vinculo is not None:
        etapas.append({"$match": {"vinculos.idVinculo": id_vinculo}})

    # $lookup busca o curso pelo idCurso (como um JOIN); o resultado vem numa lista "c"
    etapas.append({"$lookup": {"from": "curso", "localField": "vinculos.curso",
                               "foreignField": "idCurso", "as": "c"}})

    # Monta a linha final, na ordem das colunas da tabela vinculo
    etapas.append({"$replaceRoot": {"newRoot": {
        "idVinculo": "$vinculos.idVinculo",
        "mat_estudante": "$mat_estudante",
        "estudante": {"$ifNull": ["$usuario.nome", None]},
        "curso": "$vinculos.curso",
        "nome_curso": {"$ifNull": [{"$arrayElemAt": ["$c.nome", 0]}, None]},
        "data_entrada": "$vinculos.data_entrada",
        "status": "$vinculos.status",
        "data_saida": "$vinculos.data_saida",
    }}})
    etapas.append({"$sort": {"idVinculo": 1}})
    return etapas


def _converter_datas(campos):
    for campo in ["data_entrada", "data_saida"]:
        if campo in campos:
            campos[campo] = para_data(campos[campo])
    return campos


def _exigir_estudante(mat, sessao):
    """O vínculo vive dentro do estudante, então o estudante precisa existir."""
    if mat is None:
        raise ValueError("Informe a matrícula: o vínculo fica incorporado no documento do estudante.")
    existe = banco().estudante.count_documents({"mat_estudante": mat}, limit=1, session=sessao) > 0
    if not existe:
        raise ValueError(f"Violação de integridade referencial: não existe estudante com matrícula {mat}.")


def inserir(mat_estudante, curso, data_entrada, status, data_saida):
    """Acrescenta o vínculo na lista do estudante e devolve o idVinculo criado."""
    data_entrada = para_data(data_entrada)
    data_saida = para_data(data_saida)

    with tratar_erros(), transacao() as s:
        # Confere as referências: o estudante (dono da lista) e o curso
        _exigir_estudante(mat_estudante, s)
        integridade.exigir_referencias(banco(), "estudante", {"curso": curso}, s, lista="vinculos")

        # idVinculo é SERIAL no script: o próximo número vem da coleção contadores
        id_vinculo = proximo_id(SEQUENCIA, s)
        item = {
            "idVinculo": id_vinculo,
            "curso": curso,
            "data_entrada": data_entrada,
            "status": status,
            "data_saida": data_saida,
        }

        # $push acrescenta o item no fim da lista; o validador confere o status e as datas
        banco().estudante.update_one({"mat_estudante": mat_estudante}, {"$push": {"vinculos": item}}, session=s)
    return id_vinculo


def listar():
    with tratar_erros():
        return list(banco().estudante.aggregate(_consulta()))


def buscar(id_vinculo):
    with tratar_erros():
        return list(banco().estudante.aggregate(_consulta(id_vinculo)))


def atualizar(id_vinculo, campos):
    """Altera os campos do vínculo. Trocar mat_estudante move o vínculo para outro estudante."""
    campos = _converter_datas({campo: valor for campo, valor in campos.items() if campo in EDITAVEIS})
    if not campos:
        raise ValueError("Nenhum campo para atualizar.")

    # O vínculo vive dentro do estudante: não dá para deixá-lo sem estudante
    if "mat_estudante" in campos and campos["mat_estudante"] is None:
        raise ValueError("O vínculo não pode ficar sem estudante: ele está incorporado no documento do estudante.")
    novo_estudante = campos.pop("mat_estudante", None)

    with tratar_erros(), transacao() as s:
        dono = banco().estudante.find_one({"vinculos.idVinculo": id_vinculo}, session=s)
        if dono is None:
            return 0

        # Primeiro tudo o que pode recusar a operação; só depois as escritas
        integridade.exigir_referencias(banco(), "estudante", campos, s, lista="vinculos")
        vai_mudar_de_estudante = novo_estudante is not None and novo_estudante != dono["mat_estudante"]
        if vai_mudar_de_estudante:
            _exigir_estudante(novo_estudante, s)

        # Altera os campos do item. "vinculos.$" é o item da lista que casou com o filtro
        if campos:
            novos_valores = {}
            for campo, valor in campos.items():
                novos_valores[f"vinculos.$.{campo}"] = valor
            banco().estudante.update_one({"_id": dono["_id"], "vinculos.idVinculo": id_vinculo},
                                         {"$set": novos_valores}, session=s)

        # Mudar de estudante = tirar o item de um documento e acrescentar no outro
        if vai_mudar_de_estudante:
            atualizado = banco().estudante.find_one({"_id": dono["_id"]}, session=s)
            item = None
            for vinculo in atualizado["vinculos"]:
                if vinculo["idVinculo"] == id_vinculo:
                    item = vinculo

            # Tira antes de acrescentar: o índice vinculo_pkey não deixa o mesmo id em dois estudantes
            banco().estudante.update_one({"_id": dono["_id"]},
                                         {"$pull": {"vinculos": {"idVinculo": id_vinculo}}}, session=s)
            banco().estudante.update_one({"mat_estudante": novo_estudante},
                                         {"$push": {"vinculos": item}}, session=s)
    return 1


def deletar(id_vinculo):
    """Tira o vínculo da lista do estudante. Nenhuma tabela aponta para vinculo, então nada mais muda."""
    with tratar_erros():
        # $pull remove da lista o item com esse idVinculo; o retorno é o documento antes da mudança
        antes = banco().estudante.find_one_and_update({"vinculos.idVinculo": id_vinculo},
                                                      {"$pull": {"vinculos": {"idVinculo": id_vinculo}}})
    if antes is None:
        return 0, []
    return 1, [f"item removido de estudante {antes['mat_estudante']}.vinculos"]
