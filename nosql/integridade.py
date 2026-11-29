"""Integridade referencial do esquema universidade no MongoDB.

O MongoDB não tem chave estrangeira (FOREIGN KEY). No modelo da aula 22:
- algumas FKs do script somem, porque o filho fica dentro do pai e não tem como apontar para
  um pai que não existe: professor.cpf e estudante.cpf (usuário incorporado),
  vinculo.mat_estudante (vínculo dentro do estudante), leciona.id_turma e cursa.id_turma
  (listas dentro da turma);
- as outras viram referências (o documento guarda a chave do outro) e estão em REFERENCIAS,
  com a mesma ação ON DELETE do script.

Quem garante as referências é este módulo:
- ao inserir ou atualizar, a referência precisa existir (exigir_referencias);
- ao excluir, quem aponta para o documento recebe a ação da FK: CASCADE, SET NULL ou
  NO ACTION (excluir). Se alguma FK impedir, nada é alterado.
As chaves não são editáveis no CRUD, então o ON UPDATE CASCADE não é necessário.
"""
from dataclasses import dataclass

from nosql.esquema import CHAVE_PRIMARIA, ESQUEMA


@dataclass
class FK:
    nome: str        # nome da restrição no script (tabela.restrição)
    filha: str       # coleção que guarda a referência
    lista: str       # lista incorporada onde a referência fica (None = campo do próprio documento)
    campos: list     # campo(s) com a referência; vazio quando o item da lista já é a matrícula
    pai: str         # coleção referenciada
    campos_pai: list  # campo(s) da chave no pai
    acao: str        # ON DELETE: "CASCADE", "SET NULL" ou "NO ACTION"


REFERENCIAS = [
    FK("professor.fk_alocacao", "professor", None, ["departamento"], "departamento", ["cod_depto"], "SET NULL"),
    FK("departamento.fk_chefia", "departamento", None, ["chefe"], "professor", ["mat_professor"], "SET NULL"),
    FK("vinculo.fk_curso", "estudante", "vinculos", ["curso"], "curso", ["idCurso"], "SET NULL"),
    FK("plano.fk_projeto", "plano", None, ["id_projeto"], "projeto", ["id_projeto"], "CASCADE"),
    FK("plano.fk_professor", "plano", None, ["mat_professor"], "professor", ["mat_professor"], "SET NULL"),
    FK("plano.fk_mat_estudante", "plano", None, ["mat_estudante"], "estudante", ["mat_estudante"], "SET NULL"),
    FK("disciplina.fk_pre_req", "disciplina", None, ["pre_req"], "disciplina", ["cod_disc"], "SET NULL"),
    FK("disciplina.fk_responsavel", "disciplina", None, ["depto_responsavel"], "departamento", ["cod_depto"],
       "SET NULL"),
    FK("turma.fk_disciplina", "turma", None, ["cod_disc"], "disciplina", ["cod_disc"], "CASCADE"),
    FK("turma.fk_semestre", "turma", None, ["ano", "semestre"], "semestre", ["ano", "semestre"], "NO ACTION"),
    FK("leciona.fk_professor", "turma", "professores", [], "professor", ["mat_professor"], "CASCADE"),
    FK("cursa.fk_estudante", "turma", "alunos", ["mat_estudante"], "estudante", ["mat_estudante"], "CASCADE"),
]

# O que está incorporado em cada coleção (sai junto quando o documento é excluído)
INCORPORADOS = {
    "estudante": ["usuario", "vinculos"],
    "professor": ["usuario"],
    "turma": ["professores", "alunos"],
}


def _caminho(fk):
    """Onde a referência fica no documento filho, ex.: 'departamento', 'vinculos.curso', 'professores'."""
    partes = []
    if fk.lista:
        partes.append(fk.lista)
    partes.extend(fk.campos)
    return ".".join(partes)


def _identificar(colecao, doc):
    """Identifica o documento pela chave do script, ex.: 'turma 12' ou 'plano E103/2019'."""
    valores = []
    for campo in CHAVE_PRIMARIA[colecao]:
        valores.append(str(doc.get(campo)))
    return f"{colecao} " + "/".join(valores)


def _aceita_nulo(fk):
    """O campo da referência aceita null? Só assim o SET NULL é possível."""
    campos = ESQUEMA[fk.filha]["campos"]
    # Referência dentro de uma lista: as regras estão no esquema do item da lista
    if fk.lista:
        campos = campos[fk.lista]["items"]["properties"]

    for campo in fk.campos:
        tipos_aceitos = campos[campo]["bsonType"]
        if isinstance(tipos_aceitos, str):
            tipos_aceitos = [tipos_aceitos]
        if "null" not in tipos_aceitos:
            return False
    return True


# ---------- inserir e atualizar: a referência precisa existir ----------

def exigir(db, fk, valores, sessao=None):
    """Recusa a operação se a referência não existir no pai, como a FK faria no Postgres."""
    # Referência com null não é conferida (MATCH SIMPLE, o padrão do Postgres)
    if None in valores:
        return

    filtro = {}
    for campo_pai, valor in zip(fk.campos_pai, valores):
        filtro[campo_pai] = valor

    existe = db[fk.pai].count_documents(filtro, limit=1, session=sessao) > 0
    if not existe:
        procurado = ", ".join(f"{campo} = {valor}" for campo, valor in filtro.items())
        raise ValueError(f"Violação de integridade referencial ({fk.nome}): {procurado} não existe em {fk.pai}.")


def exigir_referencias(db, colecao, doc, sessao=None, lista=None):
    """Confere as referências de um documento de `colecao` ou, com `lista`, de um item da lista.

    Só olha as referências cujos campos estão em `doc`. Assim serve também no update,
    em que `doc` tem só os campos alterados."""
    for fk in REFERENCIAS:
        # Só as FKs desta coleção (e desta lista, quando é um item incorporado)
        if fk.filha != colecao or fk.lista != lista:
            continue
        # Lista de matrículas (leciona): não há campo para conferir
        if not fk.campos:
            continue
        # No update, a referência pode não ter sido alterada
        if not all(campo in doc for campo in fk.campos):
            continue

        valores = [doc[campo] for campo in fk.campos]
        exigir(db, fk, valores, sessao)


# ---------- excluir: ações ON DELETE ----------

def _filtro_dos_filhos(fk, pais):
    """Filtro que acha, na coleção filha, os documentos que apontam para algum dos `pais`."""
    # FK composta (turma -> semestre): o filho precisa bater nos dois campos do mesmo pai
    if len(fk.campos) > 1:
        alternativas = []
        for pai in pais:
            condicao = {}
            for campo, campo_pai in zip(fk.campos, fk.campos_pai):
                condicao[campo] = pai[campo_pai]
            alternativas.append(condicao)
        return {"$or": alternativas}

    # FK simples: o campo do filho tem a chave de um dos pais. O mesmo filtro serve para campo
    # comum e para lista: {"vinculos.curso": ...} acha o documento se algum item da lista bater
    chaves = [pai[fk.campos_pai[0]] for pai in pais]
    return {_caminho(fk): {"$in": chaves}}


def _contar_itens(db, fk, filtro, chaves, sessao):
    """Quantos itens das listas incorporadas apontam para as chaves que vão sair."""
    total = 0
    for doc in db[fk.filha].find(filtro, session=sessao):
        for item in doc[fk.lista]:
            # Em professores o item já é a matrícula; nas outras listas, a chave é um campo do item
            if fk.campos:
                valor = item[fk.campos[0]]
            else:
                valor = item
            if valor in chaves:
                total += 1
    return total


def _procurar_bloqueios(db, colecao, docs, sessao):
    """1ª passada, sem alterar nada: alguma FK impede excluir `docs`?
    Desce pelas cascatas, porque um neto também pode bloquear."""
    for fk in REFERENCIAS:
        if fk.pai != colecao:
            continue

        filtro = _filtro_dos_filhos(fk, docs)
        quantidade = db[fk.filha].count_documents(filtro, session=sessao)
        if quantidade == 0:
            continue

        # NO ACTION: não pode excluir enquanto houver filhos
        if fk.acao == "NO ACTION":
            raise ValueError(f"Violação de integridade referencial ({fk.nome}): {quantidade} documento(s) de "
                             f"{fk.filha} ainda apontam para este registro.")

        # SET NULL num campo que não aceita null, por ser parte da chave: o Postgres também recusa
        if fk.acao == "SET NULL" and not _aceita_nulo(fk):
            raise ValueError(f"Violação de integridade referencial ({fk.nome}): a FK é ON DELETE SET NULL, "
                             f"mas {'/'.join(fk.campos)} faz parte da chave de {fk.filha} e não pode ser nulo "
                             f"({quantidade} documento(s) apontam para este registro).")

        # CASCADE de documentos inteiros: os filhos também vão sair, então olhamos os filhos deles
        if fk.acao == "CASCADE" and not fk.lista:
            filhos = list(db[fk.filha].find(filtro, session=sessao))
            _procurar_bloqueios(db, fk.filha, filhos, sessao)


def _aplicar_acoes(db, colecao, docs, sessao, efeitos):
    """2ª passada: aplica a ação de cada FK que aponta para os documentos que vão sair.
    Cada efeito é anotado em `efeitos`, para mostrar ao usuário."""
    for fk in REFERENCIAS:
        if fk.pai != colecao:
            continue

        filtro = _filtro_dos_filhos(fk, docs)
        quantidade = db[fk.filha].count_documents(filtro, session=sessao)
        if quantidade == 0:
            continue

        # Chaves dos documentos que vão sair (as FKs que chegam até aqui são de um campo só)
        chaves = [doc[fk.campos_pai[0]] for doc in docs]

        if fk.lista and fk.acao == "CASCADE":
            # Tirar o item da lista é o mesmo que apagar a linha da tabela incorporada
            itens = _contar_itens(db, fk, filtro, chaves, sessao)
            if fk.campos:
                condicao_do_item = {fk.campos[0]: {"$in": chaves}}
            else:
                condicao_do_item = {"$in": chaves}
            db[fk.filha].update_many(filtro, {"$pull": {fk.lista: condicao_do_item}}, session=sessao)
            efeitos.append(f"{fk.nome} (ON DELETE CASCADE): {itens} item(ns) removido(s) de "
                           f"{fk.filha}.{fk.lista} ({quantidade} documento(s))")

        elif fk.lista and fk.acao == "SET NULL":
            # Anula o campo só nos itens que apontam para o excluído: "$[item]" é cada item que
            # passa no filtro de array_filters
            itens = _contar_itens(db, fk, filtro, chaves, sessao)
            campo = fk.campos[0]
            db[fk.filha].update_many(filtro, {"$set": {f"{fk.lista}.$[item].{campo}": None}},
                                     array_filters=[{f"item.{campo}": {"$in": chaves}}], session=sessao)
            efeitos.append(f"{fk.nome} (ON DELETE SET NULL): {campo} = null em {itens} item(ns) de "
                           f"{fk.filha}.{fk.lista} ({quantidade} documento(s))")

        elif fk.acao == "SET NULL":
            novos_valores = {}
            for campo in fk.campos:
                novos_valores[campo] = None
            db[fk.filha].update_many(filtro, {"$set": novos_valores}, session=sessao)
            efeitos.append(f"{fk.nome} (ON DELETE SET NULL): {'/'.join(fk.campos)} = null em {quantidade} "
                           f"documento(s) de {fk.filha}")

        elif fk.acao == "CASCADE":
            # Os filhos saem inteiros, mas antes as FKs que apontam para eles também agem
            filhos = list(db[fk.filha].find(filtro, session=sessao))
            _aplicar_acoes(db, fk.filha, filhos, sessao, efeitos)
            ids_dos_filhos = [filho["_id"] for filho in filhos]
            db[fk.filha].delete_many({"_id": {"$in": ids_dos_filhos}}, session=sessao)
            efeitos.append(f"{fk.nome} (ON DELETE CASCADE): {quantidade} documento(s) de {fk.filha} excluído(s)")
            efeitos.extend(_o_que_saiu_junto(fk.filha, filhos))


def _o_que_saiu_junto(colecao, docs):
    """Descreve o que estava incorporado nos documentos excluídos e saiu junto com eles."""
    efeitos = []
    for campo in INCORPORADOS.get(colecao, []):
        itens_de_lista = 0
        subdocumentos = 0
        for doc in docs:
            valor = doc.get(campo)
            if isinstance(valor, list):
                itens_de_lista += len(valor)
            elif valor is not None:
                subdocumentos += 1

        if itens_de_lista:
            efeitos.append(f"incorporado: {itens_de_lista} item(ns) de {colecao}.{campo} saíram junto")
        if subdocumentos:
            efeitos.append(f"incorporado: {subdocumentos} subdocumento(s) {colecao}.{campo} saíram junto")
    return efeitos


def excluir(db, colecao, filtro, sessao=None):
    """DELETE com as ações referenciais do script.
    Devolve (quantos documentos saíram, efeitos em outros documentos)."""
    docs = list(db[colecao].find(filtro, session=sessao))
    if not docs:
        return 0, []

    # Primeiro só confere: se alguma FK bloquear, sai daqui sem ter mudado nada
    _procurar_bloqueios(db, colecao, docs, sessao)

    # Depois aplica as ações nos filhos e, por último, exclui os documentos
    efeitos = []
    _aplicar_acoes(db, colecao, docs, sessao, efeitos)
    ids = [doc["_id"] for doc in docs]
    excluidos = db[colecao].delete_many({"_id": {"$in": ids}}, session=sessao).deleted_count

    efeitos.extend(_o_que_saiu_junto(colecao, docs))
    return excluidos, efeitos


# ---------- conferência geral ----------

def verificar(db):
    """Procura problemas que o MongoDB sozinho não impede. Devolve a lista (vazia = tudo certo)."""
    problemas = []
    problemas.extend(_referencias_orfas(db))
    problemas.extend(_chaves_repetidas_nas_listas(db))
    problemas.extend(_copias_diferentes_do_usuario(db))
    return problemas


def _referencias_orfas(db):
    """Referências que apontam para um documento que não existe."""
    problemas = []
    for fk in REFERENCIAS:
        # Lê as chaves do pai uma vez só, em vez de consultar o banco para cada filho
        chaves_do_pai = set()
        for pai in db[fk.pai].find():
            chaves_do_pai.add(tuple(pai[campo] for campo in fk.campos_pai))

        for doc in db[fk.filha].find():
            # A referência fica num campo do documento ou em cada item de uma lista
            if fk.lista:
                itens = doc[fk.lista]
            else:
                itens = [doc]

            for item in itens:
                if fk.campos:
                    referencia = tuple(item[campo] for campo in fk.campos)
                else:
                    referencia = (item,)  # em professores, o item já é a matrícula

                # Referência com null não aponta para nada
                if None in referencia:
                    continue
                if referencia not in chaves_do_pai:
                    valor = "/".join(str(parte) for parte in referencia)
                    problemas.append(f"{fk.nome}: {_identificar(fk.filha, doc)} aponta para {valor}, "
                                     f"que não existe em {fk.pai}")
    return problemas


def _chaves_repetidas_nas_listas(db):
    """Chaves de tabelas incorporadas que repetem. O índice único sobre um campo de lista só
    compara documentos diferentes, então a repetição dentro do mesmo documento é conferida aqui."""
    problemas = []

    # cursa: o mesmo estudante não pode aparecer duas vezes na mesma turma
    for turma in db.turma.find():
        vistos = set()
        for aluno in turma["alunos"]:
            mat = aluno["mat_estudante"]
            if mat in vistos:
                problemas.append(f"pk_cursa: {mat} aparece mais de uma vez em turma {turma['id_turma']}")
            vistos.add(mat)

    # vínculo: o idVinculo não pode repetir, nem no mesmo estudante nem entre estudantes
    vistos = set()
    for estudante in db.estudante.find():
        for vinculo in estudante["vinculos"]:
            id_vinculo = vinculo["idVinculo"]
            if id_vinculo in vistos:
                problemas.append(f"vinculo_pkey: idVinculo {id_vinculo} aparece mais de uma vez")
            vistos.add(id_vinculo)

    return problemas


def _copias_diferentes_do_usuario(db):
    """Quem é professor e estudante tem duas cópias do usuário, e elas precisam ser iguais."""
    copias_por_cpf = {}
    for colecao in ["professor", "estudante"]:
        for doc in db[colecao].find({"usuario": {"$ne": None}}):
            cpf = doc["usuario"]["cpf"]
            if cpf not in copias_por_cpf:
                copias_por_cpf[cpf] = []
            copias_por_cpf[cpf].append((_identificar(colecao, doc), doc["usuario"]))

    problemas = []
    for cpf, copias in copias_por_cpf.items():
        _, primeira_copia = copias[0]
        for _, outra_copia in copias[1:]:
            if outra_copia != primeira_copia:
                lugares = ", ".join(onde for onde, _ in copias)
                problemas.append(f"usuário {cpf}: cópias diferentes em {lugares}")
                break
    return problemas
