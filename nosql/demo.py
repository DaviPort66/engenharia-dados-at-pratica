"""Evidências da Parte 2: executa cada método do CRUD e mostra o efeito dele no MongoDB, além
das restrições de chave, domínio, NOT NULL e integridade referencial sendo aplicadas.

Os dados de teste (matrículas EDEMO1-3 e PDEMO, CPFs 99999999901-02 e o campus "Campus Demo")
são removidos no fim, e o banco volta às mesmas contagens do início.

Rodar:  python -m nosql.demo                      (saída na tela)
        python -m nosql.demo > evidencias_parte2.txt
"""
from datetime import datetime

from nosql import curso, estudante, integridade, usuario, vinculo
from nosql.conexao import banco
from nosql.tipos import para_exibir

# Dados de teste: valores que não existem no script, para não mexer nos dados reais
CPF_1, CPF_2 = 99999999901, 99999999902
MAT, MAT_2, MAT_3, PROF = "EDEMO1", "EDEMO2", "EDEMO3", "PDEMO"
CAMPUS = "Campus Demo"
TURMA = 5  # turma com poucos alunos, usada para mostrar o CASCADE de cursa


# ---------- ajudantes de saída ----------

def no_banco(colecao, filtro, projecao=None):
    """Mostra os documentos exatamente como estão gravados no MongoDB."""
    docs = list(banco()[colecao].find(filtro, projecao))
    if not docs:
        print(f"   no banco ({colecao}): nenhum documento")
        return
    textos = []
    for doc in docs:
        textos.append(para_exibir(doc))
    print(f"   no banco ({colecao}): " + " | ".join(textos))


def so(*campos):
    """Projeção com só alguns campos (e sem o _id), para a saída ficar curta."""
    projecao = {"_id": 0}
    for campo in campos:
        projecao[campo] = 1
    return projecao


def passo(rotulo, chamada, funcao, *argumentos):
    """Executa uma operação do CRUD e mostra o que ela devolveu (ou por que foi recusada)."""
    print(f"\n[{rotulo}] {chamada}")
    try:
        retorno = funcao(*argumentos)
    except ValueError as e:
        print(f"   recusado -> {e}")
        return None

    if isinstance(retorno, tuple):
        # Os deletar devolvem (excluídos, efeitos em outros documentos)
        excluidos, efeitos = retorno
        print(f"   excluídos: {excluidos}")
        for efeito in efeitos:
            print(f"   efeito: {efeito}")
    elif isinstance(retorno, list):
        # Listar e buscar devolvem documentos
        for doc in retorno:
            print("   " + para_exibir(doc))
    else:
        print(f"   retorno: {retorno}")
    return retorno


def tres_primeiros(funcao):
    """Para as listagens não ocuparem a tela toda."""
    return funcao()[:3]


# ---------- estado do banco ----------

def contagens():
    """Quantidade de cada coisa no banco, para comparar o início com o fim."""
    db = banco()

    # Quem é professor e estudante tem duas cópias do usuário: contamos CPFs diferentes
    cpfs = set(db.professor.distinct("usuario.cpf")) | set(db.estudante.distinct("usuario.cpf"))
    cpfs.discard(None)

    vinculos = 0
    for doc in db.estudante.find():
        vinculos += len(doc["vinculos"])
    matriculas_em_turmas = 0
    for doc in db.turma.find():
        matriculas_em_turmas += len(doc["alunos"])

    return {
        "professor": db.professor.count_documents({}),
        "estudante": db.estudante.count_documents({}),
        "curso": db.curso.count_documents({}),
        "turma": db.turma.count_documents({}),
        "usuários": len(cpfs),
        "vínculos": vinculos,
        "cursa": matriculas_em_turmas,
    }


def mostrar_contagens(contagem):
    partes = []
    for nome, quantidade in contagem.items():
        partes.append(f"{nome}: {quantidade}")
    print(", ".join(partes))


def limpar():
    """Remove os dados de teste, inclusive os que sobraram de uma execução interrompida."""
    db = banco()
    matriculas_de_teste = [MAT, MAT_2, MAT_3]
    db.turma.update_many({"alunos.mat_estudante": {"$in": matriculas_de_teste}},
                         {"$pull": {"alunos": {"mat_estudante": {"$in": matriculas_de_teste}}}})
    db.estudante.delete_many({"mat_estudante": {"$in": matriculas_de_teste}})
    db.professor.delete_many({"mat_professor": PROF})
    db.curso.delete_many({"campus": CAMPUS})


# ---------- demonstrações ----------

def demo_curso():
    print("\n=== CURSO ===")
    id_curso = passo("inserir", f"curso.inserir('Curso Demonstração', 'Bacharelado', 'Noturno', '{CAMPUS}', "
                                "'Graduação')",
                     curso.inserir, "Curso Demonstração", "Bacharelado", "Noturno", CAMPUS, "Graduação")
    no_banco("curso", {"idCurso": id_curso})
    passo("buscar", f"curso.buscar({id_curso})", curso.buscar, id_curso)
    passo("listar", "curso.listar()", curso.listar)
    passo("atualizar", f"curso.atualizar({id_curso}, {{'turno': 'Vespertino'}})",
          curso.atualizar, id_curso, {"turno": "Vespertino"})
    no_banco("curso", {"idCurso": id_curso})

    # Restrições recusadas pelo MongoDB: validador (ENUM e NOT NULL) e índice único
    passo("domínio (ENUM)", f"curso.inserir('Curso X', 'Bacharelado', 'Integral', '{CAMPUS}', 'Graduação')",
          curso.inserir, "Curso X", "Bacharelado", "Integral", CAMPUS, "Graduação")
    passo("NOT NULL", f"curso.inserir('Curso X', 'Bacharelado', None, '{CAMPUS}', 'Graduação')",
          curso.inserir, "Curso X", "Bacharelado", None, CAMPUS, "Graduação")
    passo("UNIQUE uq_curso (nome, turno, campus, nivel)", "repetir o curso 1",
          curso.inserir, "Ciência da Computação", "Bacharelado", "Vespertino", "São Cristóvão", "Graduação")
    return id_curso


def demo_estudante():
    print("\n=== ESTUDANTE ===")
    passo("inserir", f"estudante.inserir('{MAT}', None, 7.5, 2026)  (sem usuário; MC é DECIMAL(2): vira 8)",
          estudante.inserir, MAT, None, 7.5, 2026)
    no_banco("estudante", {"mat_estudante": MAT})
    passo("buscar", f"estudante.buscar('{MAT}')", estudante.buscar, MAT)
    passo("listar", "estudante.listar()  (3 primeiros)", tres_primeiros, estudante.listar)
    passo("atualizar", f"estudante.atualizar('{MAT}', {{'MC': 9}})", estudante.atualizar, MAT, {"MC": 9})
    no_banco("estudante", {"mat_estudante": MAT}, so("mat_estudante", "MC"))

    # Restrições: chave primária, domínio e integridade referencial
    passo("chave primária", f"estudante.inserir('{MAT}', None, 5, 2026)", estudante.inserir, MAT, None, 5, 2026)
    passo("domínio", f"estudante.inserir('{MAT_2}', None, 150, 2026)  (MC acima de 2 dígitos)",
          estudante.inserir, MAT_2, None, 150, 2026)
    passo("domínio", "estudante.inserir('EDEMO001', None, 5, 2026)  (matrícula com mais de 7 caracteres)",
          estudante.inserir, "EDEMO001", None, 5, 2026)
    passo("integridade referencial", f"estudante.inserir('{MAT_2}', 12345678900, 5, 2026)  (CPF sem usuário)",
          estudante.inserir, MAT_2, 12345678900, 5, 2026)


def demo_usuario():
    print("\n=== USUÁRIO (incorporado no estudante ou no professor) ===")

    # Não há CRUD de professor na Parte 2: o professor de teste é gravado direto na coleção
    print(f"\n[preparação] professor {PROF} sem usuário, gravado direto na coleção professor")
    professor = {"mat_professor": PROF, "usuario": None, "departamento": "DCOMP", "formacao": "Mestrado",
                 "data_admissao": datetime(2026, 2, 1), "tipo_jornada_trabalho": "40h", "salario": 5000.0}
    integridade.exigir_referencias(banco(), "professor", professor)  # o departamento precisa existir
    banco().professor.insert_one(professor)
    no_banco("professor", {"mat_professor": PROF})

    passo("inserir", f"usuario.inserir({CPF_1}, 'Usuária Demo', '2001-05-10', ['demo@ufs.br'], ['79999990000'], "
                     f"'demo', 'segredo', 'estudante', '{MAT}')",
          usuario.inserir, CPF_1, "Usuária Demo", "2001-05-10", ["demo@ufs.br"], ["79999990000"], "demo",
          "segredo", "estudante", MAT)
    no_banco("estudante", {"mat_estudante": MAT})
    passo("buscar", f"usuario.buscar({CPF_1})", usuario.buscar, CPF_1)
    passo("listar", "usuario.listar()  (3 primeiros por nome)", tres_primeiros, usuario.listar)
    passo("atualizar", f"usuario.atualizar({CPF_1}, {{'nome': 'Usuária Demo Atualizada', "
                       "'telefone': ['79988887777']})",
          usuario.atualizar, CPF_1, {"nome": "Usuária Demo Atualizada", "telefone": ["79988887777"]})
    no_banco("estudante", {"mat_estudante": MAT}, so("mat_estudante", "usuario"))

    # Restrições: chave primária e UNIQUE (conferidas nas duas coleções), NOT NULL e domínio
    passo("chave primária", f"usuario.inserir({CPF_1}, 'Outra', ..., 'professor', '{PROF}')",
          usuario.inserir, CPF_1, "Outra", None, [], [], None, None, "professor", PROF)
    passo("UNIQUE login", f"usuario.inserir({CPF_2}, 'Professora Demo', ..., login='demo', 'professor', '{PROF}')",
          usuario.inserir, CPF_2, "Professora Demo", None, [], [], "demo", None, "professor", PROF)
    passo("NOT NULL", f"usuario.inserir({CPF_2}, None, ..., 'professor', '{PROF}')",
          usuario.inserir, CPF_2, None, None, [], [], None, None, "professor", PROF)
    passo("domínio", f"usuario.inserir({CPF_2}, 'Professora Demo', ..., login com 50 caracteres, 'professor', "
                     f"'{PROF}')",
          usuario.inserir, CPF_2, "Professora Demo", None, [], [], "x" * 50, None, "professor", PROF)
    passo("documento que já tem usuário", f"usuario.inserir({CPF_2}, 'Professora Demo', ..., 'estudante', '{MAT}')",
          usuario.inserir, CPF_2, "Professora Demo", None, [], [], None, None, "estudante", MAT)

    passo("inserir", f"usuario.inserir({CPF_2}, 'Professora Demo', '1990-01-20', ['prof.demo@ufs.br'], [], "
                     f"'demo2', 'segredo2', 'professor', '{PROF}')",
          usuario.inserir, CPF_2, "Professora Demo", "1990-01-20", ["prof.demo@ufs.br"], [], "demo2", "segredo2",
          "professor", PROF)
    no_banco("professor", {"mat_professor": PROF}, so("mat_professor", "usuario"))


def demo_mesma_pessoa():
    print("\n=== A MESMA PESSOA COMO PROFESSOR E ESTUDANTE (duas cópias do usuário) ===")
    passo("inserir", f"estudante.inserir('{MAT_2}', {CPF_2}, 6, 2026)  (copia o usuário do professor {PROF})",
          estudante.inserir, MAT_2, CPF_2, 6, 2026)
    no_banco("estudante", {"mat_estudante": MAT_2}, so("mat_estudante", "usuario"))
    passo("buscar", f"usuario.buscar({CPF_2})", usuario.buscar, CPF_2)

    # Uma atualização altera as duas cópias
    passo("atualizar", f"usuario.atualizar({CPF_2}, {{'telefone': ['79911112222']}})  (atualiza as duas cópias)",
          usuario.atualizar, CPF_2, {"telefone": ["79911112222"]})
    no_banco("professor", {"mat_professor": PROF}, so("mat_professor", "usuario.telefone"))
    no_banco("estudante", {"mat_estudante": MAT_2}, so("mat_estudante", "usuario.telefone"))

    passo("UNIQUE uq_cpf", f"estudante.inserir('{MAT_3}', {CPF_2}, 5, 2026)  (CPF já usado pelo estudante {MAT_2})",
          estudante.inserir, MAT_3, CPF_2, 5, 2026)
    passo("UNIQUE login entre coleções", f"usuario.atualizar({CPF_1}, {{'login': 'demo2'}})  (login do {CPF_2})",
          usuario.atualizar, CPF_1, {"login": "demo2"})


def demo_vinculo(id_curso):
    print("\n=== VÍNCULO (incorporado no estudante) ===")
    id_vinculo = passo("inserir", f"vinculo.inserir('{MAT}', {id_curso}, '2026-03-01', 'Ativo', None)",
                       vinculo.inserir, MAT, id_curso, "2026-03-01", "Ativo", None)
    no_banco("estudante", {"mat_estudante": MAT}, so("mat_estudante", "vinculos"))
    passo("buscar", f"vinculo.buscar({id_vinculo})  (com o nome do estudante e o do curso)",
          vinculo.buscar, id_vinculo)
    passo("listar", "vinculo.listar()  (3 primeiros)", tres_primeiros, vinculo.listar)
    passo("atualizar", f"vinculo.atualizar({id_vinculo}, {{'status': 'Formando'}})",
          vinculo.atualizar, id_vinculo, {"status": "Formando"})
    no_banco("estudante", {"mat_estudante": MAT}, so("mat_estudante", "vinculos"))

    # Restrições: o curso e o estudante precisam existir; o status é um ENUM
    passo("integridade referencial", f"vinculo.inserir('{MAT}', 999, '2026-03-01', 'Ativo', None)  "
                                     "(curso inexistente)",
          vinculo.inserir, MAT, 999, "2026-03-01", "Ativo", None)
    passo("integridade referencial", "vinculo.inserir('X999', 1, '2026-03-01', 'Ativo', None)  "
                                     "(estudante inexistente)",
          vinculo.inserir, "X999", 1, "2026-03-01", "Ativo", None)
    passo("domínio (ENUM)", f"vinculo.atualizar({id_vinculo}, {{'status': 'Trancado'}})",
          vinculo.atualizar, id_vinculo, {"status": "Trancado"})

    # Mudar o estudante move o item de um documento para o outro
    passo("atualizar", f"vinculo.atualizar({id_vinculo}, {{'mat_estudante': '{MAT_2}'}})  "
                       "(move para outro estudante)",
          vinculo.atualizar, id_vinculo, {"mat_estudante": MAT_2})
    no_banco("estudante", {"mat_estudante": {"$in": [MAT, MAT_2]}}, so("mat_estudante", "vinculos"))

    id_extra = passo("inserir", f"vinculo.inserir('{MAT}', 2, '2026-03-01', 'Ativo', None)",
                     vinculo.inserir, MAT, 2, "2026-03-01", "Ativo", None)
    passo("deletar", f"vinculo.deletar({id_extra})", vinculo.deletar, id_extra)
    no_banco("estudante", {"mat_estudante": MAT}, so("mat_estudante", "vinculos"))


def demo_exclusoes(id_curso):
    print("\n=== AÇÕES REFERENCIAIS NO DELETE ===")
    # SET NULL dentro de uma lista: o vínculo continua, sem o curso
    passo("deletar curso", f"curso.deletar({id_curso})  (vinculo.curso é ON DELETE SET NULL)",
          curso.deletar, id_curso)
    no_banco("estudante", {"mat_estudante": MAT_2}, so("mat_estudante", "vinculos"))

    # SET NULL do usuário incorporado
    passo("deletar usuário", f"usuario.deletar({CPF_1})  (estudante.cpf é ON DELETE SET NULL)",
          usuario.deletar, CPF_1)
    no_banco("estudante", {"mat_estudante": MAT}, so("mat_estudante", "usuario"))

    # Bloqueio: o plano não deixa excluir o estudante, como no Postgres
    passo("deletar estudante com plano", "estudante.deletar('E103')  (plano.mat_estudante faz parte da chave)",
          estudante.deletar, "E103")
    no_banco("estudante", {"mat_estudante": "E103"}, so("mat_estudante", "MC"))

    # CASCADE de cursa: matricula o estudante de teste numa turma e depois exclui o estudante
    print(f"\n[preparação] {MAT_2} matriculado na turma {TURMA} (tabela cursa, incorporada em turma.alunos)")
    integridade.exigir_referencias(banco(), "turma", {"mat_estudante": MAT_2}, lista="alunos")
    # O filtro com $ne garante a chave de cursa: o mesmo estudante não entra duas vezes na turma
    banco().turma.update_one({"id_turma": TURMA, "alunos.mat_estudante": {"$ne": MAT_2}},
                             {"$push": {"alunos": {"mat_estudante": MAT_2, "nota": 9.0}}})
    no_banco("turma", {"id_turma": TURMA}, so("id_turma", "alunos"))
    passo("deletar estudante", f"estudante.deletar('{MAT_2}')  (cursa: CASCADE; o vínculo e o usuário "
                               "incorporados saem junto)",
          estudante.deletar, MAT_2)
    no_banco("turma", {"id_turma": TURMA}, so("id_turma", "alunos"))

    # A cópia do usuário que estava no professor continua
    passo("buscar", f"usuario.buscar({CPF_2})  (a cópia do professor continua)", usuario.buscar, CPF_2)
    passo("deletar usuário", f"usuario.deletar({CPF_2})", usuario.deletar, CPF_2)
    no_banco("professor", {"mat_professor": PROF}, so("mat_professor", "usuario"))
    passo("deletar estudante", f"estudante.deletar('{MAT}')", estudante.deletar, MAT)
    no_banco("estudante", {"mat_estudante": MAT})


def main():
    # Começa limpo, mesmo que uma execução anterior tenha parado no meio
    limpar()
    inicio = contagens()
    print("=== Estado inicial ===")
    mostrar_contagens(inicio)

    id_curso = demo_curso()
    demo_estudante()
    demo_usuario()
    demo_mesma_pessoa()
    demo_vinculo(id_curso)
    demo_exclusoes(id_curso)

    # Remove o que sobrou e confere se o banco voltou ao que era
    limpar()
    fim = contagens()
    print("\n=== Estado final ===")
    mostrar_contagens(fim)
    if fim == inicio:
        print("Igual ao estado inicial.")
    else:
        print("ATENÇÃO: contagens diferentes do início.")
    print("(Os contadores de idCurso e idVinculo avançaram, como as sequências do Postgres.)")

    problemas = integridade.verificar(banco())
    if not problemas:
        print("Integridade: nenhum problema encontrado.")
    else:
        print("Integridade: " + "; ".join(problemas))


if __name__ == "__main__":
    main()
