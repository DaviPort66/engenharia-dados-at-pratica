"""CRUD de curso: {_id (ObjectId), idCurso, nome, grau, turno, campus, nivel}."""
from nosql import integridade
from nosql.conexao import banco, proximo_id, transacao, tratar_erros

COLECAO = "curso"
SEQUENCIA = "curso_idcurso_seq"
EDITAVEIS = {"nome", "grau", "turno", "campus", "nivel"}


def inserir(nome, grau, turno, campus, nivel):
    """Cria o curso e devolve o idCurso dele."""
    with tratar_erros(), transacao() as s:
        # idCurso é SERIAL no script: o próximo número vem da coleção contadores
        doc = {
            "idCurso": proximo_id(SEQUENCIA, s),
            "nome": nome,
            "grau": grau,
            "turno": turno,
            "campus": campus,
            "nivel": nivel,
        }
        # O validador confere os ENUMs e o NOT NULL; o índice uq_curso recusa curso repetido
        banco()[COLECAO].insert_one(doc, session=s)
    return doc["idCurso"]


def listar():
    # {"_id": 0} esconde o ObjectId: na tela, o que identifica o curso é o idCurso
    with tratar_erros():
        return list(banco()[COLECAO].find({}, {"_id": 0}).sort("idCurso", 1))


def buscar(id_curso):
    with tratar_erros():
        return list(banco()[COLECAO].find({"idCurso": id_curso}, {"_id": 0}))


def atualizar(id_curso, campos):
    """Altera os campos informados. O idCurso é a chave e não muda."""
    campos = {campo: valor for campo, valor in campos.items() if campo in EDITAVEIS}
    if not campos:
        raise ValueError("Nenhum campo para atualizar.")
    with tratar_erros():
        resultado = banco()[COLECAO].update_one({"idCurso": id_curso}, {"$set": campos})
        return resultado.matched_count


def deletar(id_curso):
    """vinculo.curso é ON DELETE SET NULL no script: os vínculos (dentro dos estudantes) que
    apontavam para o curso ficam com curso = null."""
    with tratar_erros(), transacao() as s:
        return integridade.excluir(banco(), COLECAO, {"idCurso": id_curso}, s)
