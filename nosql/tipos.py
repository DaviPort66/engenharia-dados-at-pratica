"""Conversões entre os valores digitados no menu (ou lidos do Postgres) e os tipos do MongoDB."""
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from bson import ObjectId


def para_data(valor):
    """Converte 'AAAA-MM-DD' (ou um date) para o tipo de data que o MongoDB guarda."""
    # Campo vazio vira nulo (as colunas DATE do script aceitam NULL)
    if valor is None or valor == "":
        return None

    # datetime já está pronto. Ele vem antes do teste de date porque todo datetime também é um date
    if isinstance(valor, datetime):
        return valor

    # O BSON não tem um tipo só de data: guardamos a meia-noite daquele dia
    if isinstance(valor, date):
        return datetime(valor.year, valor.month, valor.day)

    # Texto digitado no menu
    try:
        return datetime.strptime(str(valor).strip(), "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"Data inválida: '{valor}' (use AAAA-MM-DD).")


def para_decimal_escala0(valor):
    """Arredonda como a coluna DECIMAL(2) do Postgres, que não tem casas decimais: 8.3 vira 8."""
    if valor is None:
        return None

    # O round() do Python levaria 4.5 para 4 (arredondamento bancário). O Postgres leva o meio
    # para longe do zero (4.5 vira 5), por isso usamos ROUND_HALF_UP
    numero = Decimal(str(valor))
    arredondado = numero.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(arredondado)


def do_postgres(valor):
    """Ajusta um valor lido pelo psycopg2 para um tipo que o pymongo sabe gravar."""
    # NUMERIC chega como Decimal, que o pymongo não grava. No script, cpf e MC não têm casas
    # decimais, então viram int
    if isinstance(valor, Decimal):
        if valor == valor.to_integral_value():
            return int(valor)
        return float(valor)

    # DATE chega como date
    if isinstance(valor, date):
        return para_data(valor)

    return valor


def para_exibir(valor):
    """Transforma um valor do MongoDB em texto curto para mostrar no terminal."""
    if valor is None:
        return "null"
    if isinstance(valor, datetime):
        return valor.strftime("%Y-%m-%d")
    if isinstance(valor, ObjectId):
        return f"ObjectId('{valor}')"

    # Subdocumento: mostra cada campo, convertendo o valor dele do mesmo jeito
    if isinstance(valor, dict):
        partes = []
        for campo, conteudo in valor.items():
            partes.append(f"{campo}: {para_exibir(conteudo)}")
        return "{" + ", ".join(partes) + "}"

    # Lista: converte cada item
    if isinstance(valor, list):
        partes = []
        for item in valor:
            partes.append(para_exibir(item))
        return "[" + ", ".join(partes) + "]"

    return str(valor)
