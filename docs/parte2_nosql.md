# Parte 2 — Esquema `universidade` no MongoDB

Este documento cobre a Parte 2 do trabalho: a pesquisa sobre SGBDs NoSQL, o método usado para levar o
esquema relacional para o MongoDB, o mapeamento de **todas** as tabelas do script `sql/universidade.sql`,
como cada restrição (chave, integridade referencial, domínio e NOT NULL) é garantida e o CRUD de
usuário, estudante, vínculo e curso. O código está na pasta `nosql/`.

| Arquivo | Conteúdo |
|---|---|
| `nosql/esquema.py` | coleções, validadores `$jsonSchema` e índices (o "DDL" do MongoDB) |
| `nosql/integridade.py` | chaves estrangeiras e ações `ON DELETE`, garantidas pela aplicação |
| `nosql/usuario.py`, `estudante.py`, `vinculo.py`, `curso.py` | CRUD |
| `nosql/carga.py` | migração de todas as tabelas do PostgreSQL (Parte 1) para o MongoDB |
| `nosql/main.py` | menu do CRUD (mesmo estilo do menu da Parte 1) |
| `nosql/demo.py` | roda cada método e mostra o efeito no banco (evidências para a apresentação) |
| `nosql/conexao.py`, `tipos.py` | conexão, transações, tradução de erros e conversão de tipos |

---

## 1. Pesquisa: SGBDs NoSQL e suas representações

NoSQL (*Not Only SQL*) reúne SGBDs não relacionais que surgiram das limitações dos bancos relacionais
diante de novos tipos de dados e de problemas de escalabilidade e desempenho. Em geral são distribuídos,
escalam horizontalmente, têm suporte a replicação, API simples e esquema flexível (aula 26). As
categorias diferem principalmente em **como representam os dados**:

| Categoria | Representação dos dados | Acesso típico | Exemplos |
|---|---|---|---|
| Chave-valor | tabela *hash*: uma chave única aponta para um valor opaco (vetor de bytes) | `get`/`put` pela chave | Redis, Amazon DynamoDB, Riak |
| Colunas (tabular, *wide-column*) | linhas identificadas por chave, com colunas agrupadas em famílias que podem variar de linha para linha; cada célula tem *timestamp* | pela chave da linha e faixas de colunas | Apache Cassandra, HBase, Amazon Keyspaces |
| Documentos | documentos JSON/BSON com subdocumentos e listas, agrupados em coleções; o SGBD enxerga a estrutura do valor | consulta por qualquer campo, índices secundários, agregações | MongoDB, Couchbase, CouchDB, Amazon DocumentDB |
| Grafos | nós e arestas rotulados e direcionados, ambos com propriedades | travessias (vizinhos, caminhos) | Neo4j, Amazon Neptune, JanusGraph |

Também são classificados como NoSQL os bancos de busca (OpenSearch/Elasticsearch), de séries temporais
(InfluxDB, Amazon Timestream) e em memória (Redis, Amazon ElastiCache).

Nos modelos chave-valor e de colunas, o projeto parte da chave de acesso; no de grafos, os
relacionamentos são o dado principal. No modelo de documentos, a unidade de projeto é o **agregado**:
o conjunto de dados lido e gravado junto vira um documento, com o que é "parte dele" incorporado.

## 2. Por que MongoDB

Além de ser o SGBD pedido no enunciado, o MongoDB tem o que é preciso para reproduzir as restrições do
script relacional:

- **documentos BSON** com subdocumentos e listas, o que permite incorporar tabelas dependentes (aula 26);
- **validação de esquema** com `$jsonSchema` (draft 4 do JSON Schema, mais a palavra-chave `bsonType`),
  que cobre tipos, tamanhos, enumerações, faixas de valores e campos obrigatórios;
- **índices únicos** simples, compostos, parciais e *multikey* (em listas), para chaves primárias e `UNIQUE`;
- **transações ACID com vários documentos** em *replica set* e *sharded cluster*, usadas quando o
  servidor permite, para que um DELETE e suas ações em cascata aconteçam juntos ou não aconteçam;
- **`$lookup`** no *aggregation pipeline*, o equivalente ao JOIN para as referências;
- ferramentas (Compass, mongosh) e hospedagem na AWS — o banco do grupo é configurado em `MONGO_URI`.

## 3. Métodos de mapeamento (modelo conceitual/relacional → documentos)

A documentação do MongoDB descreve duas técnicas para ligar dados relacionados:

- **Incorporar** (*embedding*): o dado relacionado fica dentro do mesmo documento, como subdocumento ou
  lista. A leitura é uma operação só e a escrita é atômica, porque "uma operação de escrita é atômica
  no nível de um único documento". Indicado quando há relação de "tem um"/"contém", quando as partes
  são consultadas, atualizadas e arquivadas juntas.
- **Referenciar** (*referencing*): o documento guarda a chave do outro, como uma FK, e a junção é feita na
  leitura (`$lookup`) ou pela aplicação. Indicado quando o lado filho tem cardinalidade alta, quando
  os dados incorporados cresceriam sem limite, quando a duplicação seria difícil de manter ou quando o
  filho existe sozinho, sem o pai.

Regras usadas para cada tipo de relacionamento do esquema:

| Situação no modelo relacional | Mapeamento | Exemplo neste esquema |
|---|---|---|
| 1:1 ou especialização (tabela que estende outra) | subdocumento | `usuario` dentro de `professor` e de `estudante` |
| 1:N com N pequeno e limitado, lido com o pai, sem vida própria | lista de subdocumentos no lado 1 | vínculos no estudante; `cursa` e `leciona` na turma |
| 1:N com N grande ou crescente, ou filho com vida própria | referência no lado N (guarda a chave do lado 1) | `professor.departamento`, `turma.cod_disc`, `plano.id_projeto` |
| N:N com atributos | lista de subdocumentos num dos lados, com referência ao outro | vínculo (estudante–curso, com datas e status) |
| N:N sem atributos | lista de referências num dos lados | `leciona` → `turma.professores` |
| tabela associativa com chave própria e consultada sozinha | coleção própria com referências | `plano` (projeto, professor e estudante; chave `(mat_estudante, ano)`) |
| autorrelacionamento | referência na mesma coleção | `disciplina.pre_req` |

O método seguido:

1. levantar como os dados são lidos e escritos (o CRUD pedido e as consultas da disciplina);
2. agrupar em agregados o que é lido e gravado junto;
3. decidir, para cada FK do script, incorporar ou referenciar (tabela acima), pesando o crescimento do
   documento (o limite é 16 MB) e o custo de manter cópias;
4. traduzir tipos e restrições do SQL para `$jsonSchema` e índices únicos (seção 5);
5. deixar com a aplicação o que o MongoDB não garante sozinho: as FKs que viraram referências, a
   unicidade entre coleções e a sincronia das cópias.

**Alternativas consideradas.** A aula 26 mostra o usuário como documento raiz, com o estudante
incorporado (`{cpf, nome, ..., estudante: {mat_estudante, MC, ano_ingresso}}`). Isso evita a cópia do
usuário de quem é professor e estudante, mas transforma o estudante num pedaço do usuário: plano e
cursa passariam a apontar para um subdocumento, e um estudante sem usuário (o script permite
`cpf` nulo) não teria onde ficar. O exercício da aula 22 pede o sentido contrário — usuário incorporado
em professor e em estudante —, que é o adotado. Vínculo como coleção própria (como no SQL) também foi
descartado, porque o item 10 do exercício pede o vínculo como documento incorporado, e turma
incorporada em disciplina foi descartada porque as turmas crescem a cada semestre e são consultadas
sozinhas.

## 4. Modelo adotado (aula 22)

```mermaid
flowchart TB
    turma["<b>turma</b><br/>id_turma, cod_disc, numero, ano, semestre<br/><i>professores</i> [mat_professor]<br/><i>alunos</i> [{mat_estudante, nota}]"]
    plano["<b>plano</b><br/>mat_estudante, ano, id_projeto, mat_professor"]
    soltas["<b>sala</b>, <b>horario</b>, <b>alocacao</b><br/>(o script não define FKs)"]
    semestre["<b>semestre</b><br/>ano, semestre, datas"]
    disciplina["<b>disciplina</b><br/>cod_disc, nome, pre_req, creditos"]
    estudante["<b>estudante</b><br/>mat_estudante, MC, ano_ingresso<br/><i>usuario</i> {cpf, nome, ...}<br/><i>vinculos</i> [{idVinculo, curso, status, ...}]"]
    professor["<b>professor</b><br/>mat_professor, formacao, salario, ...<br/><i>usuario</i> {cpf, nome, ...}<br/>departamento"]
    projeto["<b>projeto</b><br/>id_projeto, descricao"]
    curso["<b>curso</b><br/>idCurso, nome, turno, campus, nivel"]
    departamento["<b>departamento</b><br/>cod_depto, nome, chefe, orcamento"]

    estudante -->|"vinculos[].curso"| curso
    professor -->|departamento| departamento
    departamento -->|chefe| professor
    plano -->|id_projeto| projeto
    plano -->|mat_professor| professor
    plano -->|mat_estudante| estudante
    disciplina -->|pre_req| disciplina
    disciplina -->|depto_responsavel| departamento
    turma -->|cod_disc| disciplina
    turma -->|"ano, semestre"| semestre
    turma -->|"professores[]"| professor
    turma -->|"alunos[].mat_estudante"| estudante
```

Em itálico, o que está incorporado; as setas são referências (a ação `ON DELETE` de cada uma está na
seção 5.3). Todas as 16 tabelas do script estão representadas:

| Tabela | No MongoDB | Por quê |
|---|---|---|
| `usuario` | subdocumento `usuario` em `professor` e em `estudante` (ou `null`) | 1:1 com a especialização e sempre lido junto (aula 22, itens 8.1, 8.2 e 9) |
| `professor` | coleção `professor` | referência ao departamento: 1:N, do lado N para o lado 1 (item 8.3) |
| `departamento` | coleção `departamento` | `chefe` é referência ao professor |
| `curso` | coleção `curso` | compartilhado por muitos estudantes: referenciado, não copiado |
| `estudante` | coleção `estudante` | contém o usuário e a lista de vínculos |
| `vinculo` | lista `vinculos` em `estudante` | N:N estudante–curso incorporado (item 10), com o curso por referência |
| `projeto` | coleção `projeto` | — |
| `plano` | coleção `plano` | associa três entidades e tem chave própria `(mat_estudante, ano)` |
| `disciplina` | coleção `disciplina` | `pre_req` é autorreferência |
| `semestre` | coleção `semestre` | chave composta `(ano, semestre)` |
| `sala`, `horario` | coleções `sala` e `horario` | `SERIAL` → coleção `contadores` |
| `turma` | coleção `turma` | contém `leciona` e `cursa` |
| `leciona` | lista `professores` em `turma` | N:N sem atributos, poucos por turma; `fk_turma` já era CASCADE |
| `cursa` | lista `alunos` em `turma` | poucos alunos por turma, lidos juntos (diário); `fk_turma` já era CASCADE |
| `alocacao` | coleção `alocacao` | o script não define FKs para ela |
| (sequências) | coleção `contadores` | substitui `SERIAL` e `seq_turma` |

Documentos como ficam no banco depois da carga:

```js
// estudante
{
  _id: ObjectId("..."),
  mat_estudante: "E101",
  usuario: {
    cpf: 22222222201,                       // long
    nome: "Steve Jobs",
    data_nascimento: ISODate("1990-03-05T00:00:00Z"),
    email: ["steve@email.com", "steve@apple.com"],
    telefone: null,
    login: "steve",
    senha: "s1"
  },
  MC: 7,
  ano_ingresso: 2021,
  vinculos: [
    { idVinculo: 1, curso: 3, data_entrada: null, status: "Ativo", data_saida: null }
  ]
}

// professor
{
  _id: ObjectId("..."),
  mat_professor: "P100",
  usuario: { cpf: 11111111100, nome: "Prof A", data_nascimento: ISODate("1980-03-05T00:00:00Z"),
             email: ["profA@email.com"], telefone: ["99998888", "88889999"], login: "profa", senha: "senha1" },
  departamento: "DCOMP",
  formacao: "Doutorado",
  data_admissao: null,
  tipo_jornada_trabalho: "20h",
  salario: 2000.0
}

// turma (leciona e cursa incorporadas)
{
  _id: ObjectId("..."),
  id_turma: 5, cod_disc: "COMP0199", numero: 1, ano: 2017, semestre: 2,
  professores: ["P200"],
  alunos: [ { mat_estudante: "E104", nota: 8.7 }, { mat_estudante: "E109", nota: null } ]
}

// curso
{ _id: ObjectId("..."), idCurso: 1, nome: "Ciência da Computação", grau: "Bacharelado",
  turno: "Vespertino", campus: "São Cristóvão", nivel: "Graduação" }
```

Os nomes dos campos são os das colunas do script (`idCurso`, `MC`, `data_fom`...).

## 5. Como cada restrição é garantida

### 5.1 Domínio e NOT NULL: validador `$jsonSchema`

Cada coleção é criada com `validator: {$jsonSchema: ...}`, `validationLevel: "strict"` (vale para todo
insert e update) e `validationAction: "error"` (o documento inválido é recusado). O MongoDB implementa o
draft 4 do JSON Schema e não tem o tipo `integer`: os tipos BSON são indicados com `bsonType`
(`int`, `long`, `double`, `date`...).

| No script SQL | No `$jsonSchema` | Exemplos |
|---|---|---|
| `VARCHAR(n)` | `bsonType: "string"`, `maxLength: n` | nomes, códigos |
| `DOMAIN matricula` (`VARCHAR(7)`) | `string`, `maxLength: 7` | `mat_estudante`, `mat_professor`, `chefe` |
| `DOMAIN tipo_cpf` (`NUMERIC(13)`) | `int`/`long`, `minimum: 0`, `maximum: 9999999999999` | `usuario.cpf` |
| `INT`, `SERIAL` | `int` | `idCurso`, `idVinculo`, `numero` |
| `SMALLINT` | `int`, de −32768 a 32767 | `ano`, `semestre`, `slot` |
| `FLOAT`, `REAL` | `double` (aceita também `int`/`long`) | `salario`, `orcamento`, `nota` |
| `DECIMAL(2)` | `int`, de −99 a 99 | `MC` (escala 0: a aplicação arredonda como o Postgres, 8.3 → 8 e 4.5 → 5) |
| `DATE` | `date` (meia-noite UTC; o BSON não tem tipo só de data) | datas |
| `VARCHAR[]` | `array` com `items: {bsonType: "string"}` | `email`, `telefone` |
| `CREATE TYPE ... AS ENUM` | `enum` com os valores (e `null` se a coluna aceita nulo) | `grau`, `turno`, `nivel`, `status`, `formacao`, `tipo_jornada_trabalho` |
| `CHECK (orcamento > 0)` | `minimum: 0`, `exclusiveMinimum: true` | `departamento.orcamento` |
| `CHECK (1 <= creditos AND creditos < 12)` | `minimum: 1`, `maximum: 11` | `disciplina.creditos` |
| `NOT NULL` | `bsonType` sem `"null"` | `nome`, `turno`, `dia`, `slot`, chaves |
| coluna que aceita nulo | `bsonType: [tipo, "null"]` | as demais |
| colunas da tabela | `required` com todas + `additionalProperties: false` | todo documento tem exatamente as colunas do script, nem mais nem menos |
| tabela incorporada | subesquema `object` (ou `array` + `items`) com as mesmas regras | `usuario`, `vinculos`, `alunos`, `professores` |

Trecho do validador de `curso` (o `_id` é um ObjectId, como pede a aula 22):

```json
{
  "$jsonSchema": {
    "bsonType": "object",
    "required": ["_id", "idCurso", "nome", "grau", "turno", "campus", "nivel"],
    "additionalProperties": false,
    "properties": {
      "_id":     { "bsonType": "objectId" },
      "idCurso": { "bsonType": "int" },
      "nome":    { "bsonType": "string", "maxLength": 100 },
      "grau":    { "bsonType": ["string", "null"], "enum": ["Bacharelado", "Licenciatura Plena", null] },
      "turno":   { "bsonType": "string", "enum": ["Matutino", "Vespertino", "Noturno", "Turno Indefinido"] },
      "campus":  { "bsonType": ["string", "null"], "maxLength": 100 },
      "nivel":   { "bsonType": ["string", "null"], "enum": ["Graduação", "Mestrado", "Doutorado", "Lato", null] }
    }
  }
}
```

Quando um documento é recusado, o MongoDB devolve o erro 121 com os detalhes (`errInfo`);
`conexao.tratar_erros()` resume esses detalhes por campo, inclusive dentro de subdocumentos e listas.
Exemplo: `usuario.nome: não pode ser nulo (NOT NULL)` ou `vinculos[0].status: valor fora da lista de opções`.

### 5.2 Chave primária e UNIQUE: índices únicos

Todo documento tem `_id` do tipo ObjectId. A chave primária do script continua como campo comum, com um
índice único que leva o **nome da restrição no Postgres**, para o erro mostrar o mesmo nome:

| Coleção | Índice único | Campos | Parcial (só entram documentos com) |
|---|---|---|---|
| `curso` | `curso_pkey` | `idCurso` | — |
| `curso` | `uq_curso` | `nome, turno, campus, nivel` | `campus` e `nivel` preenchidos |
| `departamento` | `pk_departamento` | `cod_depto` | — |
| `professor` | `pk_professor` | `mat_professor` | — |
| `professor` | `professor_cpf_key` | `usuario.cpf` | `usuario.cpf` preenchido |
| `professor`, `estudante` | `usuario_login_key` | `usuario.login` | `usuario.login` preenchido |
| `estudante` | `pk_estudante` | `mat_estudante` | — |
| `estudante` | `uq_cpf` | `usuario.cpf` | `usuario.cpf` preenchido |
| `estudante` | `vinculo_pkey` | `vinculos.idVinculo` (*multikey*) | algum vínculo na lista |
| `projeto` | `pk_projeto` | `id_projeto` | — |
| `plano` | `pk_plano` | `mat_estudante, ano` | — |
| `disciplina` | `pk_disciplina` | `cod_disc` | — |
| `semestre` | `pk_semestre` | `ano, semestre` | — |
| `sala`, `horario` | `pk_sala`, `pk_horario` | `id_sala`, `id_horario` | — |
| `turma` | `pk_turma` | `id_turma` | — |
| `turma` | `uq_turma` | `cod_disc, numero, semestre, ano` | `numero`, `semestre` e `ano` preenchidos |
| `alocacao` | `pk_alocacao` | `id_turma, id_horario` | — |
| `alocacao` | `uq_alocacao` | `id_horario, id_sala` | `id_sala` preenchido |

- **Por que índices parciais.** No Postgres, `UNIQUE` considera os nulos diferentes entre si (várias
  linhas podem ter `campus` nulo). No MongoDB, um índice único guarda o nulo (ou o campo ausente) como
  um valor, e só um documento poderia tê-lo. Com `partialFilterExpression` (`$type`), quem tem nulo
  fica fora do índice e a regra fica igual à do Postgres.
- **Listas (*multikey*).** Um índice único sobre um campo de lista vale *entre* documentos, não dentro
  do mesmo documento. Por isso o `idVinculo` vem de um contador (nunca se repete) e
  `integridade.verificar()` confere repetições dentro das listas.
- **Chaves das tabelas incorporadas.**
  - `usuario.cpf` (PK de usuario): índice único em cada coleção (`uq_cpf` e `professor_cpf_key`, as
    restrições de CPF do script) e, entre as duas coleções, a aplicação: `usuario.inserir` procura o CPF
    em professor e em estudante antes de criar. O mesmo CPF nas duas coleções é a mesma pessoa (cópias).
  - `login` (`UNIQUE`): índice em cada coleção e, entre elas, teste da aplicação.
  - `leciona` (PK `id_turma, mat_professor`): `uniqueItems: true` na lista `turma.professores`.
  - `cursa` (PK `mat_estudante, id_turma`): o item só entra com o filtro
    `{"alunos.mat_estudante": {$ne: mat}}`, e `verificar()` confere.
- **`SERIAL` e `SEQUENCE`.** A coleção `contadores` guarda o último número de cada sequência
  (`{_id: "curso_idcurso_seq", valor: 5}`); o próximo sai de um `$inc` atômico
  (`find_one_and_update` com `upsert`), o papel do `nextval`. A carga começa cada contador no maior
  valor já usado, que é o mesmo valor que o script deixa nas sequências do Postgres (o `setval` no
  fim de `universidade.sql`).

### 5.3 Integridade referencial: na aplicação (`nosql/integridade.py`)

O MongoDB não tem chave estrangeira. No modelo adotado, as FKs do script tiveram dois destinos.

**FKs que deixaram de existir**, porque o filho ficou dentro do pai e não tem como apontar para um pai
que não existe: `professor.cpf` e `estudante.cpf` → `usuario`; `vinculo.mat_estudante` → `estudante`;
`leciona.id_turma` e `cursa.id_turma` → `turma`.

**FKs que viraram referências**, listadas em `REFERENCIAS` com a ação do script:

| FK no script | Referência no MongoDB | `ON DELETE` | O que a aplicação faz ao excluir o pai |
|---|---|---|---|
| `professor.fk_alocacao` | `professor.departamento` → `departamento.cod_depto` | SET NULL | `$set: {departamento: null}` |
| `departamento.fk_chefia` | `departamento.chefe` → `professor` | SET NULL | `$set: {chefe: null}` |
| `vinculo.fk_curso` | `estudante.vinculos[].curso` → `curso.idCurso` | SET NULL | `$set: {"vinculos.$[item].curso": null}` com `arrayFilters`, só nos itens do curso excluído |
| `plano.fk_projeto` | `plano.id_projeto` → `projeto` | CASCADE | exclui os planos |
| `plano.fk_professor` | `plano.mat_professor` → `professor` | SET NULL | `$set: {mat_professor: null}` |
| `plano.fk_mat_estudante` | `plano.mat_estudante` → `estudante` | SET NULL, mas a coluna é chave | **bloqueia** a exclusão, como o Postgres (que falha por violar o NOT NULL da chave) |
| `disciplina.fk_pre_req` | `disciplina.pre_req` → `disciplina` | SET NULL | `$set: {pre_req: null}` |
| `disciplina.fk_responsavel` | `disciplina.depto_responsavel` → `departamento` | SET NULL | `$set: {depto_responsavel: null}` |
| `turma.fk_disciplina` | `turma.cod_disc` → `disciplina` | CASCADE | exclui as turmas (e o que está incorporado nelas) |
| `turma.fk_semestre` | `turma.(ano, semestre)` → `semestre` | NO ACTION | **bloqueia** se houver turma |
| `leciona.fk_professor` | `turma.professores[]` → `professor` | CASCADE | `$pull` da matrícula na lista |
| `cursa.fk_estudante` | `turma.alunos[].mat_estudante` → `estudante` | CASCADE | `$pull` do item na lista |

Como é garantido:

- **Inserir e atualizar:** toda referência não nula precisa existir no pai (`exigir_referencias`). Numa
  FK composta com algum campo nulo nada é verificado (`MATCH SIMPLE`, o padrão do Postgres).
- **Excluir:** em duas passadas. A primeira, sem alterar nada, percorre a cadeia (inclusive CASCADE de
  CASCADE) atrás de bloqueios: `NO ACTION` com filhos, ou `SET NULL` num campo que não pode ser nulo.
  Se houver um, nada é alterado e o erro diz qual FK impediu. A segunda aplica as ações e exclui.
- **Transação:** em *replica set* (o Atlas é um), cada operação — por exemplo, o delete com seus
  SET NULL e CASCADE, ou o contador mais o insert — roda numa transação com vários documentos
  (`conexao.transacao()`): ou tudo vale, ou nada. Num `mongod` isolado (o serviço `mongo` do
  `docker-compose`, por exemplo) não há transação, e uma queda no meio poderia deixar a operação pela
  metade; a opção 5 do menu (`verificar()`) acha esses restos. É o caso do servidor do grupo, um
  MongoDB isolado numa instância EC2: lá cada escrita vale sozinha. Como todas as verificações vêm
  antes da primeira escrita, uma operação recusada, como a exclusão bloqueada de um estudante com
  plano, não muda nada.
- **`ON UPDATE CASCADE`:** não é necessário, porque o CRUD não permite editar chaves (CPF, matrícula,
  `idCurso`, `idVinculo`), como na Parte 1.
- **Conferência geral:** `integridade.verificar()` procura referências órfãs em todas as FKs, chaves
  repetidas dentro das listas (`cursa`, vínculo) e cópias diferentes do mesmo usuário. A carga e a
  demonstração rodam a conferência no fim.

### 5.4 O que muda em relação ao SQL

Incorporar tem consequências que o grupo precisa conhecer (e que a demonstração mostra):

1. **Excluir um estudante exclui também os vínculos dele.** No script, `vinculo.mat_estudante` é
   `ON DELETE SET NULL` (o vínculo ficaria com `mat_estudante` nulo); incorporado, ele não tem onde ficar.
2. **Excluir um estudante (ou professor) exclui a cópia do usuário que estava nele.** Se a pessoa também
   é professor (ou estudante), a outra cópia continua; senão, os dados do usuário deixam de existir. No
   SQL, a linha de `usuario` continuaria.
3. **Um usuário só existe dentro de um professor ou estudante, e um vínculo só existe dentro de um
   estudante.** Nos dados do script nada se perde: os 28 usuários são professores (15) ou estudantes
   (13) e os 13 vínculos têm estudante. A carga confere isso e avisa se não for assim.
4. **Quem é professor e estudante tem duas cópias do usuário.** A cópia é feita ao ligar o CPF
   (`estudante.inserir` ou `atualizar` com CPF), `usuario.atualizar` altera todas as cópias e
   `verificar()` acusa divergência. É o caso que a documentação do MongoDB chama de dado duplicado que
   precisa ficar consistente: todas as cópias são atualizadas na mesma transação.
5. **A ordem de cadastro se inverte.** No SQL, o usuário vem antes do estudante. Aqui, o estudante é
   criado sem usuário e depois `usuario.inserir` grava o usuário dentro dele; se a pessoa já existe
   (por exemplo, como professor), basta informar o CPF em `estudante.inserir`.

## 6. CRUD: o que cada método faz no banco

**Usuário** (`nosql/usuario.py`), incorporado em estudante ou professor:

| Método | Operação no MongoDB |
|---|---|
| `inserir(cpf, nome, data_nascimento, emails, telefones, login, senha, colecao, matricula)` | confere a PK (CPF em professor e estudante) e o login; `update_one({_id}, {$set: {usuario: {...}}})` no estudante ou professor indicado, que ainda não pode ter usuário; senha em MD5, como na Parte 1 |
| `listar()` | `find({usuario: {$ne: null}})` nas duas coleções; um item por CPF, sem a senha, com `incorporado_em` |
| `buscar(cpf)` | `find({"usuario.cpf": cpf})` nas duas coleções |
| `atualizar(cpf, campos)` | `update_many({"usuario.cpf": cpf}, {$set: {"usuario.nome": ...}})` nas duas coleções: todas as cópias |
| `deletar(cpf)` | `update_many({"usuario.cpf": cpf}, {$set: {usuario: null}})` nas duas coleções (o SET NULL de `fk_usuario`) |

**Estudante** (`nosql/estudante.py`):

| Método | Operação no MongoDB |
|---|---|
| `inserir(mat, cpf, mc, ano_ingresso)` | `insert_one` com `vinculos: []`; com CPF, copia o usuário (que precisa existir) |
| `listar()` | `aggregate` com `$sort` e `$replaceRoot` (nome do usuário e quantidade de vínculos) |
| `buscar(mat)` | `find` do documento completo, sem a senha |
| `atualizar(mat, campos)` | `update_one` com `$set` (MC arredondado; trocar o CPF troca o subdocumento `usuario`) |
| `deletar(mat)` | `integridade.excluir`: bloqueia se houver plano; `$pull` em `turma.alunos`; `delete_many` |

**Vínculo** (`nosql/vinculo.py`), incorporado em estudante:

| Método | Operação no MongoDB |
|---|---|
| `inserir(mat_estudante, curso, data_entrada, status, data_saida)` | `idVinculo` do contador; `update_one({mat_estudante}, {$push: {vinculos: {...}}})` |
| `listar()`, `buscar(id)` | `aggregate` com `$unwind: "$vinculos"`, `$lookup` em `curso` e `$replaceRoot` |
| `atualizar(id, campos)` | `update_one({"vinculos.idVinculo": id}, {$set: {"vinculos.$.status": ...}})` (operador posicional `$`); mudar `mat_estudante` move o item: `$pull` num estudante e `$push` no outro |
| `deletar(id)` | `$pull: {vinculos: {idVinculo: id}}` |

**Curso** (`nosql/curso.py`):

| Método | Operação no MongoDB |
|---|---|
| `inserir(nome, grau, turno, campus, nivel)` | `idCurso` do contador; `insert_one` |
| `listar()`, `buscar(id)` | `find` (sem o `_id`) |
| `atualizar(id, campos)` | `update_one` com `$set` |
| `deletar(id)` | `integridade.excluir`: `$set: {"vinculos.$[item].curso": null}` com `arrayFilters`; depois `delete_many` |

## 7. Como executar

```bash
pip install -r requirements.txt
cp .env.example .env     # DB_* = PostgreSQL da Parte 1 (RDS); MONGO_URI e MONGO_DB = MongoDB na AWS

python -m nosql.carga            # recria as coleções e copia todas as tabelas do Postgres (pede confirmação)
python -m nosql.main             # menu do CRUD
python -m nosql.demo > evidencias_parte2.txt   # cada método e o efeito dele no banco
python -m nosql.esquema          # só cria/atualiza coleções, validadores e índices, sem dados
```

- **Outro arquivo de configuração:** como na Parte 1, os comandos leem o `.env` ou o arquivo indicado
  em `ENV_FILE`. Com a configuração da AWS num `.env.rds`, por exemplo:
  `ENV_FILE=.env.rds python -m nosql.carga` (no PowerShell, rodem antes `$env:ENV_FILE=".env.rds"`).
- **Use um banco só para o trabalho** (`MONGO_DB=universidade`). A carga apaga e recria as coleções do
  modelo: `curso`, `departamento`, `professor`, `estudante`, `projeto`, `plano`, `disciplina`,
  `semestre`, `sala`, `horario`, `turma`, `alocacao` e `contadores`.
- **Permissões do usuário do MongoDB:** a carga precisa de `createCollection`, `dropCollection`,
  `createIndex` e escrita (papel `readWrite`). `python -m nosql.esquema` em coleções que já existem usa
  `collMod`, que está no papel `dbAdmin`, não no `readWrite`.
- **Demonstração:** usa dados de teste (matrículas `EDEMO1`–`EDEMO3` e `PDEMO`, CPFs `99999999901` e
  `99999999902`, campus `Campus Demo`) e os remove no fim; as contagens finais devem ser iguais às
  iniciais. Os contadores de `idCurso` e `idVinculo` avançam, como as sequências do Postgres.
- **Compass:** depois da carga, a aba *Validation* de cada coleção mostra o validador, e a aba
  *Indexes*, os índices da seção 5.2.

## 8. Referências

- Enunciado do Trabalho Prático de Engenharia de Dados (UFS/DCOMP, 2026-2).
- Aula 22 — Exercícios MongoDB (modelagem e validação de esquema).
- Aula 26 — Modelos de dados (NoSQL, MongoDB, JSON e BSON).
- MongoDB Manual — *Data Modeling Best Practices* (incorporar × referenciar, duplicação de dados):
  https://www.mongodb.com/docs/manual/data-modeling/best-practices/
- MongoDB Manual — *Model Relationships Between Documents*:
  https://www.mongodb.com/docs/manual/applications/data-models-relationships/
- MongoDB Manual — *Model Many-to-Many Relationships with Embedded Documents*:
  https://www.mongodb.com/docs/manual/tutorial/model-embedded-many-to-many-relationships-between-documents/
- MongoDB Manual — *Schema Validation*: https://www.mongodb.com/docs/manual/core/schema-validation/
- MongoDB Manual — `$jsonSchema`: https://www.mongodb.com/docs/manual/reference/operator/query/jsonSchema/
- MongoDB Manual — *Unique Indexes*: https://www.mongodb.com/docs/manual/core/index-unique/
- MongoDB Manual — *Partial Indexes*: https://www.mongodb.com/docs/manual/core/index-partial/
- MongoDB Manual — *Transactions*: https://www.mongodb.com/docs/manual/core/transactions/
- MongoDB Manual — operador `$[<identifier>]` e `arrayFilters`:
  https://www.mongodb.com/docs/manual/reference/operator/update/positional-filtered/
- MongoDB Manual — *Built-In Roles*: https://www.mongodb.com/docs/manual/reference/built-in-roles/
- AWS — *What is NoSQL?*: https://aws.amazon.com/nosql/
