"""CRUD de usuário.

No modelo da aula 22 o usuário não tem coleção própria: ele fica dentro do professor e/ou do
estudante, no campo "usuario". Quem é professor e estudante tem duas cópias iguais. Por isso:
- inserir  : grava o usuário dentro de um estudante ou professor que ainda não tem usuário;
- buscar e listar: procuram nas duas coleções;
- atualizar: altera todas as cópias, para elas continuarem iguais;
- deletar  : deixa usuario = null onde ele estiver (o ON DELETE SET NULL de professor.cpf
             e de estudante.cpf no script).
"""
import hashlib

from nosql.conexao import banco, transacao, tratar_erros
from nosql.tipos import para_data

# Coleções onde o usuário pode estar, com o campo de matrícula de cada uma
DONOS = {"estudante": "mat_estudante", "professor": "mat_professor"}
EDITAVEIS = {"nome", "data_nascimento", "email", "telefone", "login", "senha"}


def _hash(senha):
    # Igual à Parte 1: a coluna senha tem 32 caracteres, o tamanho de um MD5 em hexadecimal
    return hashlib.md5(senha.encode()).hexdigest()


def localizar(cpf, sessao=None):
    """Onde o usuário está: lista de (coleção, matrícula, subdocumento usuario)."""
    achados = []
    for colecao, campo_matricula in DONOS.items():
        for doc in banco()[colecao].find({"usuario.cpf": cpf}, session=sessao):
            achados.append((colecao, doc[campo_matricula], doc["usuario"]))
    return achados


def copia(cpf, sessao=None):
    """Subdocumento do usuário com esse CPF, para incorporar em outro documento.
    Faz o papel da FK estudante.cpf -> usuario.cpf: o usuário precisa existir."""
    achados = localizar(cpf, sessao)
    if not achados:
        raise ValueError(f"Violação de integridade referencial (fk_usuario): não existe usuário com cpf {cpf}.")

    # As cópias são iguais, então qualquer uma serve
    _, _, usuario = achados[0]
    return usuario


def _exigir_login_livre(login, cpf, sessao):
    """UNIQUE(login): nenhum outro usuário (outro CPF) pode ter esse login.
    Os índices únicos garantem isso dentro de cada coleção; entre as duas, quem garante é este teste."""
    if not login:
        return
    for colecao in DONOS:
        outro = banco()[colecao].find_one({"usuario.login": login, "usuario.cpf": {"$ne": cpf}}, session=sessao)
        if outro:
            raise ValueError(f"Violação de chave/unicidade (usuario_login_key): o login '{login}' já é do "
                             f"usuário de cpf {outro['usuario']['cpf']}.")


def _sem_senha(usuario):
    """Cópia do usuário sem a senha, para mostrar na tela."""
    resultado = {}
    for campo, valor in usuario.items():
        if campo != "senha":
            resultado[campo] = valor
    return resultado


def inserir(cpf, nome, data_nascimento, emails, telefones, login, senha, colecao, matricula):
    """Cria o usuário dentro do estudante ou professor `matricula`, que ainda não pode ter usuário."""
    if colecao not in DONOS:
        raise ValueError("O usuário fica incorporado em 'estudante' ou em 'professor'.")

    # Campos digitados em branco ficam nulos
    if not login:
        login = None
    senha_guardada = None
    if senha:
        senha_guardada = _hash(senha)

    # O subdocumento tem as colunas da tabela usuario
    novo = {
        "cpf": cpf,
        "nome": nome,
        "data_nascimento": para_data(data_nascimento),
        "email": emails,
        "telefone": telefones,
        "login": login,
        "senha": senha_guardada,
    }

    campo_matricula = DONOS[colecao]
    with tratar_erros(), transacao() as s:
        # Chave primária de usuario: o CPF não pode existir em nenhuma das duas coleções
        if localizar(cpf, s):
            raise ValueError(f"Violação de chave/unicidade (pk_usuario): já existe usuário com cpf {cpf}. "
                             "Para ligar esse usuário a um estudante, informe o CPF no cadastro do estudante.")

        _exigir_login_livre(login, cpf, s)

        # O documento que vai receber o usuário precisa existir e estar sem usuário
        dono = banco()[colecao].find_one({campo_matricula: matricula}, session=s)
        if dono is None:
            raise ValueError(f"Não existe {colecao} com matrícula {matricula}.")
        if dono["usuario"] is not None:
            raise ValueError(f"O {colecao} {matricula} já tem usuário (cpf {dono['usuario']['cpf']}).")

        # Grava o subdocumento; o validador da coleção confere domínio e NOT NULL de cada campo
        banco()[colecao].update_one({"_id": dono["_id"]}, {"$set": {"usuario": novo}}, session=s)
    return 1


def buscar(cpf):
    """O usuário (sem a senha) e os documentos onde ele está."""
    with tratar_erros():
        achados = localizar(cpf)
    if not achados:
        return []

    # As cópias são iguais: mostra a primeira e diz onde estão todas
    _, _, usuario = achados[0]
    resultado = _sem_senha(usuario)
    resultado["incorporado_em"] = []
    for colecao, matricula, _ in achados:
        resultado["incorporado_em"].append(f"{colecao} {matricula}")
    return [resultado]


def listar():
    """Um item por usuário (CPF), mesmo que ele esteja em professor e em estudante."""
    usuarios_por_cpf = {}
    with tratar_erros():
        for colecao, campo_matricula in DONOS.items():
            for doc in banco()[colecao].find({"usuario": {"$ne": None}}):
                usuario = doc["usuario"]
                cpf = usuario["cpf"]

                # Primeira vez que o CPF aparece: guarda o usuário
                if cpf not in usuarios_por_cpf:
                    usuarios_por_cpf[cpf] = _sem_senha(usuario)
                    usuarios_por_cpf[cpf]["incorporado_em"] = []

                # Anota onde ele está (a mesma pessoa pode estar nas duas coleções)
                usuarios_por_cpf[cpf]["incorporado_em"].append(f"{colecao} {doc[campo_matricula]}")

    # Em ordem de nome, como numa listagem comum
    usuarios = list(usuarios_por_cpf.values())
    usuarios.sort(key=lambda usuario: usuario["nome"])
    return usuarios


def atualizar(cpf, campos):
    """Atualiza o usuário em todas as cópias. O CPF é a chave e não muda.
    Devolve em quantos documentos o usuário foi atualizado."""
    campos = {campo: valor for campo, valor in campos.items() if campo in EDITAVEIS}
    if not campos:
        raise ValueError("Nenhum campo para atualizar.")

    # Mesmos tratamentos do inserir
    if "senha" in campos:
        campos["senha"] = _hash(campos["senha"])
    if "data_nascimento" in campos:
        campos["data_nascimento"] = para_data(campos["data_nascimento"])

    # "usuario.nome" altera só o campo nome dentro do subdocumento
    novos_valores = {}
    for campo, valor in campos.items():
        novos_valores[f"usuario.{campo}"] = valor

    copias_atualizadas = 0
    with tratar_erros(), transacao() as s:
        _exigir_login_livre(campos.get("login"), cpf, s)

        # As duas coleções na mesma transação, para as cópias nunca ficarem diferentes
        for colecao in DONOS:
            resultado = banco()[colecao].update_many({"usuario.cpf": cpf}, {"$set": novos_valores}, session=s)
            copias_atualizadas += resultado.matched_count
    return copias_atualizadas


def deletar(cpf):
    """Equivale ao DELETE FROM usuario: como professor.cpf e estudante.cpf são ON DELETE SET NULL,
    o campo usuario fica null nos documentos onde ele estava."""
    efeitos = []
    with tratar_erros(), transacao() as s:
        for colecao, campo_matricula in DONOS.items():
            # Guarda as matrículas antes, para dizer na tela onde o usuário estava
            matriculas = []
            for doc in banco()[colecao].find({"usuario.cpf": cpf}, session=s):
                matriculas.append(doc[campo_matricula])

            if matriculas:
                banco()[colecao].update_many({"usuario.cpf": cpf}, {"$set": {"usuario": None}}, session=s)
                efeitos.append(f"fk_usuario (ON DELETE SET NULL): usuario = null em {colecao} "
                               f"{', '.join(matriculas)}")

    # Devolve 1 se o usuário existia (estava em algum documento)
    if efeitos:
        return 1, efeitos
    return 0, efeitos
