"""Coleções do banco no MongoDB (modelo da aula 22), com validadores e índices.

Este arquivo faz o papel do CREATE TABLE do script universidade.sql:
- domínio e NOT NULL viram regras do validador $jsonSchema de cada coleção;
- chave primária e UNIQUE viram índices únicos, com o mesmo nome da restrição no Postgres;
- a integridade referencial não existe no MongoDB e fica em nosql/integridade.py.

Onde ficou cada tabela:
- usuario   -> dentro de professor e de estudante (campo "usuario", ou null)
- vinculo   -> dentro de estudante (lista "vinculos"), apontando para o curso
- leciona   -> dentro de turma (lista "professores", com as matrículas)
- cursa     -> dentro de turma (lista "alunos", com matrícula e nota)
- as demais -> uma coleção cada

Rodar sozinho cria (ou atualiza) as coleções, sem dados:  python -m nosql.esquema
"""
from pymongo import ASCENDING

# ---------- valores dos tipos ENUM do script ----------
JORNADA = ["20h", "40h", "DE"]
FORMACAO = ["Graduação", "Especialização", "Mestrado", "Doutorado"]
GRAU = ["Bacharelado", "Licenciatura Plena"]
NIVEL = ["Graduação", "Mestrado", "Doutorado", "Lato"]
TURNO = ["Matutino", "Vespertino", "Noturno", "Turno Indefinido"]
STATUS = ["Ativo", "Cancelada", "Formando", "Graduado"]


# ---------- regra do validador para cada tipo de coluna do SQL ----------
# Em todas as funções, nulo=True quer dizer que a coluna aceita NULL e nulo=False é o NOT NULL.

def _tipos(tipo_bson, nulo):
    """Tipo aceito pelo campo; com nulo, o campo também pode ser null."""
    if nulo:
        return [tipo_bson, "null"]
    return tipo_bson


def texto(tamanho_maximo=None, nulo=True):
    """VARCHAR(n)."""
    regra = {"bsonType": _tipos("string", nulo)}
    if tamanho_maximo:
        regra["maxLength"] = tamanho_maximo
    return regra


def inteiro(nulo=True, minimo=None, maximo=None):
    """INT e SERIAL, com a faixa de valores quando há um CHECK."""
    regra = {"bsonType": _tipos("int", nulo)}
    if minimo is not None:
        regra["minimum"] = minimo
    if maximo is not None:
        regra["maximum"] = maximo
    return regra


def smallint(nulo=True):
    """SMALLINT: inteiro de -32768 a 32767."""
    return inteiro(nulo, minimo=-32768, maximo=32767)


def numero(nulo=True, maior_que=None):
    """FLOAT e REAL. Aceita também int e long, porque 2000 e 2000.0 são o mesmo salário."""
    tipos = ["double", "int", "long"]
    if nulo:
        tipos.append("null")
    regra = {"bsonType": tipos}

    # CHECK (x > n): no draft 4 do JSON Schema, que o MongoDB usa, é minimum + exclusiveMinimum
    if maior_que is not None:
        regra["minimum"] = maior_que
        regra["exclusiveMinimum"] = True
    return regra


def data(nulo=True):
    """DATE (o BSON guarda data e hora; usamos a meia-noite do dia)."""
    return {"bsonType": _tipos("date", nulo)}


def opcoes(valores, nulo=True):
    """Tipo ENUM: só aceita os valores da lista."""
    permitidos = list(valores)
    # No enum, o null também precisa estar na lista para ser aceito
    if nulo:
        permitidos.append(None)
    return {"bsonType": _tipos("string", nulo), "enum": permitidos}


def lista_de_textos(nulo=True):
    """VARCHAR[] (e-mails e telefones)."""
    return {"bsonType": _tipos("array", nulo), "items": {"bsonType": "string"}}


def matricula(nulo=True):
    """DOMAIN matricula AS VARCHAR(7)."""
    return texto(7, nulo)


def cpf(nulo=True):
    """DOMAIN tipo_cpf AS NUMERIC(13): inteiro de até 13 dígitos (acima de 2^31 o BSON usa long)."""
    tipos = ["int", "long"]
    if nulo:
        tipos.append("null")
    return {"bsonType": tipos, "minimum": 0, "maximum": 9999999999999}


def documento(campos, nulo=False):
    """Documento ou subdocumento: todas as colunas presentes e nenhum campo a mais."""
    return {
        "bsonType": _tipos("object", nulo),
        "required": list(campos),       # toda coluna precisa estar no documento, nem que seja null
        "additionalProperties": False,  # campo que não está no esquema é recusado
        "properties": campos,
    }


def lista_de_documentos(campos):
    """Tabela incorporada como lista de subdocumentos (ex.: os vínculos dentro do estudante)."""
    return {"bsonType": "array", "items": documento(campos)}


OBJECT_ID = {"bsonType": "objectId"}  # todo documento tem _id ObjectId, como pede a aula 22


# ---------- tabelas que ficam dentro de outras coleções ----------

# usuario: dentro de professor e de estudante (null quando não há usuário, o SET NULL do script)
USUARIO = {
    "cpf": cpf(nulo=False),      # chave primária de usuario
    "nome": texto(100, nulo=False),
    "data_nascimento": data(),
    "email": lista_de_textos(),
    "telefone": lista_de_textos(),
    "login": texto(45),          # UNIQUE
    "senha": texto(32),
}

# vinculo: lista dentro de estudante
VINCULO = {
    "idVinculo": inteiro(nulo=False),  # chave primária (SERIAL)
    "curso": inteiro(),                # referência a curso.idCurso
    "data_entrada": data(),
    "status": opcoes(STATUS),
    "data_saida": data(),
}

# cursa: lista dentro de turma (chave primária: mat_estudante + id_turma)
CURSA = {
    "mat_estudante": matricula(nulo=False),  # referência a estudante
    "nota": numero(),
}


# ---------- índices ----------

def indice_unico(nome, campos, so_com_valor=None):
    """Índice único: faz o papel da chave primária ou do UNIQUE.

    so_com_valor deixa de fora do índice os documentos com null nesses campos (índice parcial):
    no Postgres, UNIQUE aceita vários NULLs, mas no MongoDB o null contaria como valor repetido."""
    opcoes_do_indice = {"name": nome, "unique": True}
    if so_com_valor:
        opcoes_do_indice["partialFilterExpression"] = so_com_valor
    return {"campos": campos, "opcoes": opcoes_do_indice}


def indice_comum(campos):
    """Índice só para as buscas ficarem rápidas (ex.: achar quem aponta para um registro)."""
    return {"campos": campos, "opcoes": {}}


# Filtros dos índices parciais: só entra no índice quem tem número (ou texto) no campo
E_NUMERO = {"$type": "number"}
E_TEXTO = {"$type": "string"}


# ---------- as coleções: campos (validador) e índices ----------
ESQUEMA = {
    "curso": {
        "campos": {
            "_id": OBJECT_ID,
            "idCurso": inteiro(nulo=False),  # chave primária (SERIAL)
            "nome": texto(100, nulo=False),
            "grau": opcoes(GRAU),
            "turno": opcoes(TURNO, nulo=False),
            "campus": texto(100),
            "nivel": opcoes(NIVEL),
        },
        "indices": [
            indice_unico("curso_pkey", ["idCurso"]),
            indice_unico("uq_curso", ["nome", "turno", "campus", "nivel"],
                         so_com_valor={"campus": E_TEXTO, "nivel": E_TEXTO}),
        ],
    },

    "departamento": {
        "campos": {
            "_id": OBJECT_ID,
            "cod_depto": texto(5, nulo=False),  # chave primária
            "nome": texto(50, nulo=False),
            "chefe": matricula(),               # referência a professor
            "orcamento": numero(maior_que=0),   # CHECK (orcamento > 0)
            "comissal": numero(),
        },
        "indices": [
            indice_unico("pk_departamento", ["cod_depto"]),
            indice_comum(["chefe"]),
        ],
    },

    "professor": {
        "campos": {
            "_id": OBJECT_ID,
            "mat_professor": matricula(nulo=False),   # chave primária
            "usuario": documento(USUARIO, nulo=True),  # usuário incorporado
            "departamento": texto(5),                  # referência a departamento.cod_depto
            "formacao": opcoes(FORMACAO),
            "data_admissao": data(),
            "tipo_jornada_trabalho": opcoes(JORNADA),
            "salario": numero(),
        },
        "indices": [
            indice_unico("pk_professor", ["mat_professor"]),
            indice_unico("professor_cpf_key", ["usuario.cpf"], so_com_valor={"usuario.cpf": E_NUMERO}),
            indice_unico("usuario_login_key", ["usuario.login"], so_com_valor={"usuario.login": E_TEXTO}),
            indice_comum(["departamento"]),
        ],
    },

    "estudante": {
        "campos": {
            "_id": OBJECT_ID,
            "mat_estudante": matricula(nulo=False),    # chave primária
            "usuario": documento(USUARIO, nulo=True),  # usuário incorporado
            "MC": inteiro(minimo=-99, maximo=99),      # DECIMAL(2): até 2 dígitos, sem casas decimais
            "ano_ingresso": inteiro(),
            "vinculos": lista_de_documentos(VINCULO),  # vínculos incorporados
        },
        "indices": [
            indice_unico("pk_estudante", ["mat_estudante"]),
            indice_unico("uq_cpf", ["usuario.cpf"], so_com_valor={"usuario.cpf": E_NUMERO}),
            indice_unico("usuario_login_key", ["usuario.login"], so_com_valor={"usuario.login": E_TEXTO}),
            # índice sobre um campo de lista: vale entre estudantes diferentes (ver integridade.verificar)
            indice_unico("vinculo_pkey", ["vinculos.idVinculo"],
                         so_com_valor={"vinculos.idVinculo": {"$exists": True}}),
            indice_comum(["vinculos.curso"]),
        ],
    },

    "projeto": {
        "campos": {
            "_id": OBJECT_ID,
            "id_projeto": inteiro(nulo=False),  # chave primária
            "descricao": texto(),
        },
        "indices": [
            indice_unico("pk_projeto", ["id_projeto"]),
        ],
    },

    "plano": {
        "campos": {
            "_id": OBJECT_ID,
            "id_projeto": inteiro(),                 # referência a projeto
            "mat_professor": matricula(),            # referência a professor
            "mat_estudante": matricula(nulo=False),  # chave (mat_estudante, ano) e referência a estudante
            "ano": inteiro(nulo=False),
        },
        "indices": [
            indice_unico("pk_plano", ["mat_estudante", "ano"]),
            indice_comum(["id_projeto"]),
            indice_comum(["mat_professor"]),
        ],
    },

    "disciplina": {
        "campos": {
            "_id": OBJECT_ID,
            "cod_disc": texto(8, nulo=False),         # chave primária
            "nome": texto(40, nulo=False),
            "pre_req": texto(8),                      # referência a outra disciplina
            "creditos": inteiro(minimo=1, maximo=11),  # SMALLINT com CHECK (1 <= creditos < 12)
            "depto_responsavel": texto(5),            # referência a departamento
        },
        "indices": [
            indice_unico("pk_disciplina", ["cod_disc"]),
            indice_comum(["pre_req"]),
            indice_comum(["depto_responsavel"]),
        ],
    },

    "semestre": {
        "campos": {
            "_id": OBJECT_ID,
            "ano": smallint(nulo=False),       # chave (ano, semestre)
            "semestre": smallint(nulo=False),
            "data_inicio": data(),
            "data_fom": data(),                # o nome da coluna está assim no script
        },
        "indices": [
            indice_unico("pk_semestre", ["ano", "semestre"]),
        ],
    },

    "sala": {
        "campos": {
            "_id": OBJECT_ID,
            "id_sala": inteiro(nulo=False),  # chave primária (SERIAL)
            "descricao": texto(),
        },
        "indices": [
            indice_unico("pk_sala", ["id_sala"]),
        ],
    },

    "horario": {
        "campos": {
            "_id": OBJECT_ID,
            "id_horario": inteiro(nulo=False),  # chave primária (SERIAL)
            "dia": texto(15, nulo=False),
            "slot": smallint(nulo=False),
        },
        "indices": [
            indice_unico("pk_horario", ["id_horario"]),
        ],
    },

    "turma": {
        "campos": {
            "_id": OBJECT_ID,
            "id_turma": inteiro(nulo=False),   # chave primária (seq_turma)
            "cod_disc": texto(8, nulo=False),  # referência a disciplina
            "numero": inteiro(),
            "ano": smallint(),                 # (ano, semestre) é referência a semestre
            "semestre": smallint(),
            # leciona incorporada: só as matrículas. A chave (id_turma, mat_professor) vira
            # "matrícula não nula e sem repetir na lista" (uniqueItems)
            "professores": {"bsonType": "array", "uniqueItems": True, "items": matricula(nulo=False)},
            "alunos": lista_de_documentos(CURSA),  # cursa incorporada
        },
        "indices": [
            indice_unico("pk_turma", ["id_turma"]),
            indice_unico("uq_turma", ["cod_disc", "numero", "semestre", "ano"],
                         so_com_valor={"numero": E_NUMERO, "semestre": E_NUMERO, "ano": E_NUMERO}),
            indice_comum(["ano", "semestre"]),
            indice_comum(["professores"]),
            indice_comum(["alunos.mat_estudante"]),
        ],
    },

    "alocacao": {
        "campos": {
            "_id": OBJECT_ID,
            "id_turma": inteiro(nulo=False),  # chave (id_turma, id_horario); o script não define FKs
            "id_horario": inteiro(nulo=False),
            "id_sala": inteiro(),
        },
        "indices": [
            indice_unico("pk_alocacao", ["id_turma", "id_horario"]),
            indice_unico("uq_alocacao", ["id_horario", "id_sala"], so_com_valor={"id_sala": E_NUMERO}),
        ],
    },

    # Faz o papel das sequências do Postgres (SERIAL e seq_turma): um documento por sequência
    "contadores": {
        "campos": {
            "_id": texto(nulo=False),  # nome da sequência, ex.: "curso_idcurso_seq"
            "valor": inteiro(nulo=False, minimo=0),
        },
        "indices": [],
    },
}

# Chave primária do script em cada coleção (usada para identificar documentos nas mensagens)
CHAVE_PRIMARIA = {
    "curso": ["idCurso"],
    "departamento": ["cod_depto"],
    "professor": ["mat_professor"],
    "estudante": ["mat_estudante"],
    "projeto": ["id_projeto"],
    "plano": ["mat_estudante", "ano"],
    "disciplina": ["cod_disc"],
    "semestre": ["ano", "semestre"],
    "sala": ["id_sala"],
    "horario": ["id_horario"],
    "turma": ["id_turma"],
    "alocacao": ["id_turma", "id_horario"],
}


def validador(campos):
    """Validador $jsonSchema da coleção com esses campos."""
    return {"$jsonSchema": documento(campos)}


def criar(db, recriar=False):
    """Cria as coleções que faltam e atualiza o validador das que já existem.
    Com recriar=True, apaga as coleções antes (é o que a carga usa)."""
    existentes = db.list_collection_names()

    for nome, definicao in ESQUEMA.items():
        # Na carga, cada coleção começa do zero
        if recriar and nome in existentes:
            db.drop_collection(nome)
            existentes.remove(nome)

        # strict: a regra vale para todo insert e update; error: o documento inválido é recusado
        regras = validador(definicao["campos"])
        if nome in existentes:
            # A coleção já existe: só troca o validador (comando collMod)
            db.command("collMod", nome, validator=regras, validationLevel="strict", validationAction="error")
        else:
            db.create_collection(nome, validator=regras, validationLevel="strict", validationAction="error")

        for indice in definicao["indices"]:
            chaves = [(campo, ASCENDING) for campo in indice["campos"]]
            # As opções já estão no formato do create_index (name, unique, partialFilterExpression)
            db[nome].create_index(chaves, **indice["opcoes"])


if __name__ == "__main__":
    from nosql.conexao import banco

    db = banco()
    criar(db)
    print(f"Coleções e índices prontos no banco '{db.name}':", ", ".join(ESQUEMA))
