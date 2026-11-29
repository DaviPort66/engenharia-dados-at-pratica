"""Copia todas as tabelas do esquema universidade (PostgreSQL da Parte 1) para o MongoDB,
no modelo da aula 22:

- usuario  -> dentro de professor e de estudante (campo usuario)
- vinculo  -> dentro de estudante (lista vinculos)
- leciona  -> dentro de turma (lista professores)
- cursa    -> dentro de turma (lista alunos)
- as demais -> uma coleção por tabela, um documento por linha

Rodar:  python -m nosql.carga          (pede confirmação, porque apaga as coleções)
        python -m nosql.carga --sim    (sem perguntar)
"""
import sys

from relacional.conexao import conectar
from nosql import esquema, integridade
from nosql.conexao import banco
from nosql.tipos import do_postgres

# Colunas de cada tabela, na ordem do script
COLUNAS = {
    "usuario": ["cpf", "nome", "data_nascimento", "email", "telefone", "login", "senha"],
    "professor": ["mat_professor", "cpf", "departamento", "formacao", "data_admissao",
                  "tipo_jornada_trabalho", "salario"],
    "departamento": ["cod_depto", "nome", "chefe", "orcamento", "comissal"],
    "curso": ["idCurso", "nome", "grau", "turno", "campus", "nivel"],
    "estudante": ["mat_estudante", "cpf", "MC", "ano_ingresso"],
    "vinculo": ["idVinculo", "mat_estudante", "curso", "data_entrada", "status", "data_saida"],
    "projeto": ["id_projeto", "descricao"],
    "plano": ["id_projeto", "mat_professor", "mat_estudante", "ano"],
    "disciplina": ["cod_disc", "nome", "pre_req", "creditos", "depto_responsavel"],
    "semestre": ["ano", "semestre", "data_inicio", "data_fom"],
    "sala": ["id_sala", "descricao"],
    "horario": ["id_horario", "dia", "slot"],
    "turma": ["id_turma", "cod_disc", "numero", "ano", "semestre"],
    "leciona": ["id_turma", "mat_professor"],
    "alocacao": ["id_turma", "id_horario", "id_sala"],
    "cursa": ["mat_estudante", "id_turma", "nota"],
}

# Tabelas que foram para dentro de outra coleção, e onde ficaram
ONDE_FICOU = {
    "usuario": "professor.usuario e estudante.usuario",
    "vinculo": "estudante.vinculos",
    "leciona": "turma.professores",
    "cursa": "turma.alunos",
}

# As que viraram listas: (coleção, lista), para contar os itens
LISTAS = {
    "vinculo": ("estudante", "vinculos"),
    "leciona": ("turma", "professores"),
    "cursa": ("turma", "alunos"),
}

# Sequências do Postgres -> (coleção, campo) de onde sai o maior número já usado
SEQUENCIAS = {
    "seq_turma": ("turma", "id_turma"),
    "curso_idcurso_seq": ("curso", "idCurso"),
    "vinculo_idvinculo_seq": ("estudante", "vinculos.idVinculo"),
    "sala_id_sala_seq": ("sala", "id_sala"),
    "horario_id_horario_seq": ("horario", "id_horario"),
}


# ---------- 1. leitura do Postgres ----------

def ler_tabela(cursor, tabela):
    """Lê todas as linhas da tabela como dicionários {coluna: valor}."""
    colunas = COLUNAS[tabela]
    # Ordena pelas duas primeiras colunas, para a carga sair sempre na mesma ordem
    cursor.execute(f"SELECT {', '.join(colunas)} FROM universidade.{tabela} ORDER BY 1, 2")

    linhas = []
    for registro in cursor.fetchall():
        linha = {}
        for coluna, valor in zip(colunas, registro):
            linha[coluna] = do_postgres(valor)  # Decimal e date viram tipos que o MongoDB grava
        linhas.append(linha)
    return linhas


def ler_todas_as_tabelas():
    conexao = conectar()
    try:
        with conexao.cursor() as cursor:
            linhas = {}
            for tabela in COLUNAS:
                linhas[tabela] = ler_tabela(cursor, tabela)
            return linhas
    finally:
        conexao.close()


# ---------- 2. montagem dos documentos ----------

def agrupar_por(linhas, coluna):
    """Separa as linhas pelo valor de uma coluna, ex.: os vínculos de cada estudante."""
    grupos = {}
    for linha in linhas:
        chave = linha[coluna]
        if chave not in grupos:
            grupos[chave] = []
        grupos[chave].append(linha)
    return grupos


def montar_professores(linhas, usuarios):
    documentos = []
    for professor in linhas["professor"]:
        documentos.append({
            "mat_professor": professor["mat_professor"],
            # A coluna cpf vira o próprio usuário (ou null, se o professor não tem usuário)
            "usuario": usuarios.get(professor["cpf"]),
            "departamento": professor["departamento"],
            "formacao": professor["formacao"],
            "data_admissao": professor["data_admissao"],
            "tipo_jornada_trabalho": professor["tipo_jornada_trabalho"],
            "salario": professor["salario"],
        })
    return documentos


def montar_estudantes(linhas, usuarios, vinculos_por_estudante):
    documentos = []
    for estudante in linhas["estudante"]:
        # Os vínculos entram como lista, sem a coluna mat_estudante (o dono é o próprio documento)
        vinculos = []
        for vinculo in vinculos_por_estudante.get(estudante["mat_estudante"], []):
            vinculos.append({
                "idVinculo": vinculo["idVinculo"],
                "curso": vinculo["curso"],
                "data_entrada": vinculo["data_entrada"],
                "status": vinculo["status"],
                "data_saida": vinculo["data_saida"],
            })

        documentos.append({
            "mat_estudante": estudante["mat_estudante"],
            "usuario": usuarios.get(estudante["cpf"]),
            "MC": estudante["MC"],
            "ano_ingresso": estudante["ano_ingresso"],
            "vinculos": vinculos,
        })
    return documentos


def montar_turmas(linhas):
    leciona_por_turma = agrupar_por(linhas["leciona"], "id_turma")
    cursa_por_turma = agrupar_por(linhas["cursa"], "id_turma")

    documentos = []
    for turma in linhas["turma"]:
        id_turma = turma["id_turma"]

        # leciona: basta a matrícula de cada professor
        professores = []
        for linha in leciona_por_turma.get(id_turma, []):
            professores.append(linha["mat_professor"])

        # cursa: matrícula e nota de cada aluno
        alunos = []
        for linha in cursa_por_turma.get(id_turma, []):
            alunos.append({"mat_estudante": linha["mat_estudante"], "nota": linha["nota"]})

        documentos.append({
            "id_turma": id_turma,
            "cod_disc": turma["cod_disc"],
            "numero": turma["numero"],
            "ano": turma["ano"],
            "semestre": turma["semestre"],
            "professores": professores,
            "alunos": alunos,
        })
    return documentos


def conferir_o_que_nao_cabe(linhas, usuarios, vinculos_por_estudante):
    """No modelo incorporado, usuário que não é professor nem estudante, e vínculo sem estudante,
    não têm onde ficar. Nos dados do script isso não acontece, mas a carga confere e avisa."""
    cpfs_com_dono = set()
    for professor in linhas["professor"]:
        cpfs_com_dono.add(professor["cpf"])
    for estudante in linhas["estudante"]:
        cpfs_com_dono.add(estudante["cpf"])

    avisos = []
    for cpf in usuarios:
        if cpf not in cpfs_com_dono:
            avisos.append(f"usuário {cpf} não é professor nem estudante: não há onde incorporá-lo")
    for vinculo in vinculos_por_estudante.get(None, []):
        avisos.append(f"vínculo {vinculo['idVinculo']} sem estudante (mat_estudante NULL): "
                      "não há onde incorporá-lo")
    return avisos


# ---------- 3. conferência e contadores ----------

def contar_no_mongo(db, tabela):
    """Quantas linhas da tabela existem no MongoDB, contando também as incorporadas."""
    if tabela == "usuario":
        # Quem é professor e estudante aparece duas vezes: contamos CPFs diferentes
        cpfs = set(db.professor.distinct("usuario.cpf")) | set(db.estudante.distinct("usuario.cpf"))
        cpfs.discard(None)
        return len(cpfs)

    if tabela in LISTAS:
        colecao, lista = LISTAS[tabela]
        total = 0
        for doc in db[colecao].find():
            total += len(doc[lista])
        return total

    return db[tabela].count_documents({})


def mostrar_resumo(db, linhas):
    """Tabela de conferência: linhas no Postgres x onde e quantas estão no MongoDB."""
    print(f"{'tabela':<14}{'linhas':>7}   no MongoDB")
    for tabela in COLUNAS:
        if tabela in ONDE_FICOU:
            onde = f"incorporada em {ONDE_FICOU[tabela]}"
        else:
            onde = f"coleção {tabela}"
        print(f"{tabela:<14}{len(linhas[tabela]):>7}   {onde} ({contar_no_mongo(db, tabela)} no banco)")


def acertar_contadores(db):
    """Cada sequência do Postgres vira um contador que começa no maior número já usado.
    É o mesmo valor que o script deixa nas sequências (o setval no fim do universidade.sql);
    calcular pelo maior número garante isso também num banco criado antes dessa correção."""
    for sequencia, (colecao, campo) in SEQUENCIAS.items():
        maior = 0
        for valor in db[colecao].distinct(campo):
            if valor is not None and valor > maior:
                maior = valor
        db.contadores.insert_one({"_id": sequencia, "valor": maior})


# ---------- carga completa ----------

def carregar():
    db = banco()

    # 1. Lê todas as tabelas do Postgres
    linhas = ler_todas_as_tabelas()

    # 2. Monta os documentos no modelo da aula 22
    usuarios = {}
    for usuario in linhas["usuario"]:
        usuarios[usuario["cpf"]] = usuario
    vinculos_por_estudante = agrupar_por(linhas["vinculo"], "mat_estudante")

    documentos = {
        "curso": linhas["curso"],
        "departamento": linhas["departamento"],
        "professor": montar_professores(linhas, usuarios),
        "estudante": montar_estudantes(linhas, usuarios, vinculos_por_estudante),
        "projeto": linhas["projeto"],
        "plano": linhas["plano"],
        "disciplina": linhas["disciplina"],
        "semestre": linhas["semestre"],
        "sala": linhas["sala"],
        "horario": linhas["horario"],
        "turma": montar_turmas(linhas),
        "alocacao": linhas["alocacao"],
    }

    # 3. Recria as coleções (validadores e índices) e grava os documentos
    esquema.criar(db, recriar=True)
    print(f"Banco MongoDB '{db.name}' recriado.\n")
    for colecao, docs in documentos.items():
        if docs:  # o insert_many não aceita lista vazia (sala, horario e alocacao estão vazias)
            db[colecao].insert_many(docs)

    # 4. Contadores, conferência das contagens e da integridade
    acertar_contadores(db)
    mostrar_resumo(db, linhas)

    contadores = []
    for contador in db.contadores.find():
        contadores.append(f"{contador['_id']} = {contador['valor']}")
    print("\nContadores (sequências):", ", ".join(contadores))

    for aviso in conferir_o_que_nao_cabe(linhas, usuarios, vinculos_por_estudante):
        print("AVISO:", aviso)

    problemas = integridade.verificar(db)
    if not problemas:
        print("Integridade: nenhum problema encontrado.")
    else:
        print("Integridade:")
        for problema in problemas:
            print("  ", problema)


if __name__ == "__main__":
    # A carga apaga as coleções: sem --sim, pede confirmação antes
    if "--sim" not in sys.argv:
        resposta = input("Isto apaga e recria todas as coleções do banco MongoDB configurado no .env. "
                         "Continuar? [s/N] ")
        if resposta.strip().lower() != "s":
            sys.exit("Cancelado.")
    carregar()
