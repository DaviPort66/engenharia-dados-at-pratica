"""Menu do CRUD da Parte 2 (MongoDB): usuário, estudante, vínculo e curso.
Rodar:  python -m nosql.main"""
from nosql import curso, estudante, integridade, usuario, vinculo
from nosql.conexao import banco, tratar_erros
from nosql.esquema import GRAU, NIVEL, STATUS, TURNO
from nosql.tipos import para_exibir


# ---------- leitura do teclado (mesmo comportamento do menu da Parte 1) ----------

def ask(msg, conv=str, obrigatorio=False):
    """Lê um valor. Enter vazio devolve None (ou dá erro, se o campo for obrigatório)."""
    txt = input(msg).strip()
    if not txt:
        if obrigatorio:
            raise ValueError("Campo obrigatório.")
        return None
    try:
        return conv(txt)
    except ValueError:
        raise ValueError(f"Valor inválido: '{txt}'.")


def pedir_lista(msg):
    """Lê valores separados por vírgula (e-mails, telefones)."""
    valores = []
    for parte in input(msg).split(","):
        if parte.strip():
            valores.append(parte.strip())
    return valores


def coletar(campos):
    """campos: lista de (campo, pergunta, conversor). Devolve só os que foram preenchidos."""
    preenchidos = {}
    for campo, pergunta, conversor in campos:
        valor = ask(f"{pergunta} (Enter mantém): ", conversor)
        if valor is not None:
            preenchidos[campo] = valor
    return preenchidos


# ---------- saída na tela ----------

def mostrar(docs):
    if not docs:
        print("Nenhum documento encontrado.")
    for doc in docs:
        print(para_exibir(doc))


def resultado(n, mensagem_ok, mensagem_vazio):
    if n:
        print(f"OK: {mensagem_ok}")
    else:
        print(mensagem_vazio)


def resultado_exclusao(retorno, mensagem_vazio):
    """Os deletar devolvem (excluídos, efeitos): mostra o que mais mudou no banco."""
    excluidos, efeitos = retorno
    if not excluidos:
        print(mensagem_vazio)
        return
    print("OK: excluído.")
    for efeito in efeitos:
        print(f"   efeito: {efeito}")


def rodar_menu(titulo, acoes):
    """acoes: dicionário {'1': ('Descrição', função)}."""
    while True:
        print(f"\n--- {titulo} ---")
        for opcao, (descricao, _) in acoes.items():
            print(f"{opcao}) {descricao}")
        print("0) Voltar")

        op = input("Opção: ").strip()
        if op == "0":
            return
        if op not in acoes:
            print("Opção inválida.")
            continue

        # Os erros de validação e de integridade chegam como ValueError com a mensagem pronta
        _, funcao = acoes[op]
        try:
            funcao()
        except ValueError as e:
            print(f"Erro: {e}")


# ---------- usuário (fica dentro de um estudante ou professor) ----------

def u_inserir():
    cpf = ask("CPF (só números): ", int, True)
    nome = ask("Nome: ", obrigatorio=True)
    nascimento = ask("Data de nascimento (AAAA-MM-DD, opcional): ")
    emails = pedir_lista("E-mails (separados por vírgula): ")
    telefones = pedir_lista("Telefones (separados por vírgula): ")
    login = ask("Login: ")
    senha = ask("Senha: ")

    # O usuário não tem coleção própria: é preciso dizer em qual documento ele vai ficar
    onde = ask("Incorporar em: 1) estudante  2) professor: ", obrigatorio=True)
    if onde == "1":
        colecao = "estudante"
    elif onde == "2":
        colecao = "professor"
    else:
        raise ValueError("Escolha 1 ou 2.")
    matricula = ask(f"Matrícula do {colecao}: ", obrigatorio=True)

    usuario.inserir(cpf, nome, nascimento, emails, telefones, login, senha, colecao, matricula)
    print(f"OK: usuário inserido no {colecao} {matricula}.")


def u_listar():
    mostrar(usuario.listar())


def u_buscar():
    mostrar(usuario.buscar(ask("CPF: ", int, True)))


def u_atualizar():
    cpf = ask("CPF do usuário: ", int, True)
    campos = coletar([("nome", "Novo nome", str), ("data_nascimento", "Nova data (AAAA-MM-DD)", str),
                      ("login", "Novo login", str), ("senha", "Nova senha", str)])
    emails = pedir_lista("Novos e-mails (Enter mantém): ")
    if emails:
        campos["email"] = emails
    telefones = pedir_lista("Novos telefones (Enter mantém): ")
    if telefones:
        campos["telefone"] = telefones

    n = usuario.atualizar(cpf, campos)
    resultado(n, f"usuário atualizado em {n} documento(s).", "Nenhum usuário com esse CPF.")


def u_deletar():
    resultado_exclusao(usuario.deletar(ask("CPF do usuário: ", int, True)), "Nenhum usuário com esse CPF.")


# ---------- estudante ----------

def e_inserir():
    mat = ask("Matrícula (até 7 caracteres): ", obrigatorio=True)
    cpf = ask("CPF de um usuário já cadastrado (Enter = sem usuário): ", int)
    mc = ask("MC (média de conclusão): ", float)
    ano = ask("Ano de ingresso: ", int)
    n = estudante.inserir(mat, cpf, mc, ano)
    print(f"OK: {n} estudante inserido.")


def e_listar():
    mostrar(estudante.listar())


def e_buscar():
    mostrar(estudante.buscar(ask("Matrícula: ", obrigatorio=True)))


def e_atualizar():
    mat = ask("Matrícula do estudante: ", obrigatorio=True)
    campos = coletar([("cpf", "CPF do usuário", int), ("MC", "Nova MC", float),
                      ("ano_ingresso", "Novo ano de ingresso", int)])
    n = estudante.atualizar(mat, campos)
    resultado(n, f"{n} estudante atualizado.", "Nenhum estudante com essa matrícula.")


def e_deletar():
    resultado_exclusao(estudante.deletar(ask("Matrícula do estudante: ", obrigatorio=True)),
                       "Nenhum estudante com essa matrícula.")


# ---------- curso ----------

def c_inserir():
    # Mostra as opções dos ENUMs antes de perguntar
    print(f"Grau: {', '.join(GRAU)} | Turno: {', '.join(TURNO)} | Nível: {', '.join(NIVEL)}")
    nome = ask("Nome: ", obrigatorio=True)
    grau = ask("Grau: ")
    turno = ask("Turno: ", obrigatorio=True)
    campus = ask("Campus: ")
    nivel = ask("Nível: ")
    id_novo = curso.inserir(nome, grau, turno, campus, nivel)
    print(f"OK: curso inserido com idCurso = {id_novo}.")


def c_listar():
    mostrar(curso.listar())


def c_buscar():
    mostrar(curso.buscar(ask("idCurso: ", int, True)))


def c_atualizar():
    id_curso = ask("idCurso: ", int, True)
    campos = coletar([("nome", "Novo nome", str), ("grau", "Novo grau", str), ("turno", "Novo turno", str),
                      ("campus", "Novo campus", str), ("nivel", "Novo nível", str)])
    n = curso.atualizar(id_curso, campos)
    resultado(n, f"{n} curso atualizado.", "Nenhum curso com esse id.")


def c_deletar():
    resultado_exclusao(curso.deletar(ask("idCurso: ", int, True)), "Nenhum curso com esse id.")


# ---------- vínculo (fica dentro do estudante) ----------

def v_inserir():
    print(f"Status: {', '.join(STATUS)}")
    mat = ask("Matrícula do estudante: ", obrigatorio=True)
    id_curso = ask("idCurso: ", int)
    entrada = ask("Data de entrada (AAAA-MM-DD): ")
    status = ask("Status: ")
    saida = ask("Data de saída (AAAA-MM-DD): ")
    id_novo = vinculo.inserir(mat, id_curso, entrada, status, saida)
    print(f"OK: vínculo inserido com idVinculo = {id_novo}.")


def v_listar():
    mostrar(vinculo.listar())


def v_buscar():
    mostrar(vinculo.buscar(ask("idVinculo: ", int, True)))


def v_atualizar():
    id_vinculo = ask("idVinculo: ", int, True)
    campos = coletar([("mat_estudante", "Mover para a matrícula", str), ("curso", "Novo idCurso", int),
                      ("data_entrada", "Nova data de entrada", str), ("status", "Novo status", str),
                      ("data_saida", "Nova data de saída", str)])
    n = vinculo.atualizar(id_vinculo, campos)
    resultado(n, f"{n} vínculo atualizado.", "Nenhum vínculo com esse id.")


def v_deletar():
    resultado_exclusao(vinculo.deletar(ask("idVinculo: ", int, True)), "Nenhum vínculo com esse id.")


def verificar_integridade():
    """Procura o que o MongoDB sozinho não impede: referências órfãs, chaves repetidas nas
    listas e cópias diferentes do mesmo usuário."""
    with tratar_erros():
        problemas = integridade.verificar(banco())
    if not problemas:
        print("Nenhum problema de integridade.")
    for problema in problemas:
        print(problema)


MENUS = {
    "1": ("Usuário", {
        "1": ("Inserir", u_inserir),
        "2": ("Listar", u_listar),
        "3": ("Buscar por CPF", u_buscar),
        "4": ("Atualizar", u_atualizar),
        "5": ("Deletar", u_deletar)}),
    "2": ("Estudante", {
        "1": ("Inserir", e_inserir),
        "2": ("Listar", e_listar),
        "3": ("Buscar por matrícula", e_buscar),
        "4": ("Atualizar", e_atualizar),
        "5": ("Deletar", e_deletar)}),
    "3": ("Vínculo", {
        "1": ("Inserir", v_inserir),
        "2": ("Listar", v_listar),
        "3": ("Buscar por id", v_buscar),
        "4": ("Atualizar", v_atualizar),
        "5": ("Deletar", v_deletar)}),
    "4": ("Curso", {
        "1": ("Inserir", c_inserir),
        "2": ("Listar", c_listar),
        "3": ("Buscar por id", c_buscar),
        "4": ("Atualizar", c_atualizar),
        "5": ("Deletar", c_deletar)}),
}


def main():
    while True:
        print("\n=== CRUD UNIVERSIDADE (MongoDB) ===")
        for opcao, (nome, _) in MENUS.items():
            print(f"{opcao}) {nome}")
        print("5) Verificar integridade referencial")
        print("0) Sair")

        op = input("Opção: ").strip()
        if op == "0":
            break
        if op == "5":
            try:
                verificar_integridade()
            except ValueError as e:
                print(f"Erro: {e}")
        elif op in MENUS:
            nome, acoes = MENUS[op]
            rodar_menu(nome.upper(), acoes)
        else:
            print("Opção inválida.")


if __name__ == "__main__":
    main()
