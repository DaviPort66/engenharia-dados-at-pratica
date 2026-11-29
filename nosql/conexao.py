"""Conexão com o MongoDB e o que todos os módulos da Parte 2 usam: transações,
tradução dos erros do banco em mensagens claras e contadores (o SERIAL do Postgres)."""
import os
import re
from contextlib import contextmanager

from dotenv import load_dotenv
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError, WriteError

# Mesmo arquivo de configuração da Parte 1: o .env, ou o indicado em ENV_FILE (ex.: .env.rds)
load_dotenv(os.getenv("ENV_FILE", ".env"))

# Criados na primeira vez que forem usados e reaproveitados pelo programa todo
_cliente = None
_suporta_transacao = None


def cliente():
    """Devolve o MongoClient do programa (sempre o mesmo)."""
    global _cliente
    if _cliente is None:
        # O MongoClient já mantém um conjunto de conexões abertas, então basta um para tudo
        uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
        _cliente = MongoClient(uri, serverSelectionTimeoutMS=10000, tz_aware=False)
    return _cliente


def banco():
    """Banco configurado em MONGO_DB no .env (padrão: universidade)."""
    return cliente()[os.getenv("MONGO_DB", "universidade")]


def suporta_transacao():
    """Diz se o servidor aceita transações com vários documentos."""
    global _suporta_transacao
    if _suporta_transacao is None:
        # Só replica set (o Atlas é um) e cluster fragmentado têm transação. O comando "hello"
        # diz qual é o caso; perguntamos uma vez e guardamos a resposta
        try:
            hello = cliente().admin.command("hello")
            eh_replica_set = "setName" in hello
            eh_cluster_fragmentado = hello.get("msg") == "isdbgrid"
            _suporta_transacao = eh_replica_set or eh_cluster_fragmentado
        except Exception:
            _suporta_transacao = False
    return _suporta_transacao


@contextmanager
def transacao():
    """Agrupa as escritas de uma operação: ou todas valem, ou nenhuma.

    Uso:  with transacao() as s:  ...  (passando session=s em cada operação)
    Num mongod isolado não há transação: s fica None e cada escrita vale sozinha."""
    if not suporta_transacao():
        yield None
        return

    # Se der erro dentro do with, a transação é desfeita (abort); se terminar bem, é confirmada (commit)
    with cliente().start_session() as sessao:
        with sessao.start_transaction():
            yield sessao


# ---------- erros do banco -> mensagens claras (ValueError), como na Parte 1 ----------

# Motivos que o MongoDB informa quando o validador recusa um documento
MOTIVOS = {
    "comparison failed": "valor fora do intervalo permitido",
    "type did not match": "tipo de dado inválido",
    "value was not found in enum": "valor fora da lista de opções",
    "found a duplicate item": "item repetido na lista",
}
NAO_PODE_SER_NULO = "não pode ser nulo (NOT NULL)"


def _juntar(caminho, campo):
    """Nome do campo com o caminho até ele, ex.: 'usuario' + 'nome' = 'usuario.nome'."""
    if caminho:
        return f"{caminho}.{campo}"
    return campo


def _listar_falhas(regras, caminho, falhas):
    """Acrescenta em `falhas` um par (campo, motivo) para cada regra do validador que falhou.

    Os detalhes do erro vêm aninhados como o documento: um subdocumento aparece em
    'propertiesNotSatisfied' e um item de lista em 'items' (com o índice do item).
    Por isso a função chama a si mesma para descer cada nível."""
    for regra in regras:
        # Campos obrigatórios que não vieram
        for campo in regra.get("missingProperties", []):
            falhas.append((_juntar(caminho, campo), "campo obrigatório ausente"))

        # Campos que não existem no esquema
        if regra.get("operatorName") == "additionalProperties":
            for campo in regra.get("additionalProperties", []):
                falhas.append((_juntar(caminho, campo), "campo não previsto no esquema"))

        # Campos com problema: desce um nível, levando o nome do campo
        for propriedade in regra.get("propertiesNotSatisfied", []):
            caminho_do_campo = _juntar(caminho, propriedade["propertyName"])
            _listar_falhas(propriedade.get("details", []), caminho_do_campo, falhas)

        if regra.get("operatorName") == "items":
            # Item de lista com problema: desce um nível, levando a posição do item
            caminho_do_item = f"{caminho}[{regra.get('itemIndex', '?')}]"
            _listar_falhas(regra.get("details", []), caminho_do_item, falhas)
        elif "reason" in regra:
            # Regra simples (tipo, enum, tamanho...): é aqui que está o motivo
            valor_era_nulo = regra.get("consideredValue", "") is None
            if regra["reason"] == "type did not match" and valor_era_nulo:
                falhas.append((caminho, NAO_PODE_SER_NULO))
            elif regra.get("operatorName") == "maxLength":
                # O servidor só diz "specified string length was not satisfied"; o limite vem em specifiedAs
                limite = (regra.get("specifiedAs") or {}).get("maxLength")
                motivo = "texto maior que o tamanho máximo"
                if limite is not None:
                    motivo += f" ({limite} caracteres)"
                falhas.append((caminho, motivo))
            else:
                falhas.append((caminho, MOTIVOS.get(regra["reason"], regra["reason"])))


def _resumo_validacao(detalhes):
    """Resume o erro 121 (documento recusado pelo validador) em frases curtas, uma por campo."""
    # O que interessa fica em errInfo -> details -> schemaRulesNotSatisfied
    info = (detalhes or {}).get("errInfo") or {}
    regras = (info.get("details") or {}).get("schemaRulesNotSatisfied", [])

    falhas = []
    _listar_falhas(regras, "", falhas)

    # Junta os motivos de cada campo, sem repetir
    motivos_por_campo = {}
    for campo, motivo in falhas:
        if campo not in motivos_por_campo:
            motivos_por_campo[campo] = []
        if motivo not in motivos_por_campo[campo]:
            motivos_por_campo[campo].append(motivo)

    partes = []
    for campo, motivos in motivos_por_campo.items():
        # Um null num enum NOT NULL também falha na lista de opções: basta dizer que não pode ser nulo
        if NAO_PODE_SER_NULO in motivos:
            motivos = [NAO_PODE_SER_NULO]
        for motivo in motivos:
            partes.append(f"{campo}: {motivo}")

    if not partes:
        return "documento não satisfaz o validador da coleção"
    return "; ".join(partes)


@contextmanager
def tratar_erros():
    """Troca as exceções do pymongo por ValueError com mensagens claras.

    Uso:  with tratar_erros():  ... operações no banco ..."""
    try:
        yield
    # DuplicateKeyError é um tipo de WriteError, por isso precisa vir antes dele
    except DuplicateKeyError as e:
        # A mensagem do servidor traz o nome do índice ("index: uq_cpf"), que é o nome da restrição
        restricao = ""
        achado = re.search(r"index: (\S+)", str(e))
        if achado:
            nome_do_indice = achado.group(1)
            if nome_do_indice == "_id_":
                nome_do_indice = "chave primária _id"
            restricao = f" ({nome_do_indice})"

        # keyValue traz o valor repetido, ex.: {'mat_estudante': 'E101'}
        valor_repetido = (e.details or {}).get("keyValue")
        final = "."
        if valor_repetido:
            final = f" {valor_repetido}."

        raise ValueError(f"Violação de chave/unicidade{restricao}: já existe um registro com esse valor{final}")
    except WriteError as e:
        # Código 121: o validador $jsonSchema recusou o documento (domínio ou NOT NULL)
        if e.code == 121:
            raise ValueError("Valor viola o domínio ou o NOT NULL da coleção: " + _resumo_validacao(e.details))
        raise ValueError(f"Erro no MongoDB: {e}")
    except PyMongoError as e:
        raise ValueError(f"Erro no MongoDB: {e}")


def proximo_id(nome_sequencia, sessao=None):
    """Próximo número de uma sequência (o nextval do Postgres), guardado na coleção contadores."""
    # O $inc soma 1 de forma atômica: dois inserts ao mesmo tempo nunca recebem o mesmo número.
    # upsert=True cria o contador na primeira vez que ele é usado
    contador = banco().contadores.find_one_and_update(
        {"_id": nome_sequencia},
        {"$inc": {"valor": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,  # devolve o valor já somado
        session=sessao,
    )
    return contador["valor"]
