# Parte 3 — Integração de dados: esquema estrela das turmas

Este documento cobre a Parte 3 do trabalho: o esquema estrela que modela as turmas da UFS, as
fontes que o alimentam (o PostgreSQL da Parte 1, o MongoDB da Parte 2 e os CSVs do dados.ufs.br), as
regras usadas para integrar essas fontes e o passo a passo para rodar os pipelines do Apache Hop, na
máquina local e na AWS.

| Arquivo | Conteúdo |
|---|---|
| `sql/estrela.sql` | DDL do esquema estrela (database `dw`, esquema `estrela`) |
| `sql/estrela_usuario_etl.sql` | usuário `etl_user`, usado pelos pipelines, e as permissões dele |
| `etl/hop-projeto/` | projeto do Apache Hop: conexões, pipelines e workflow |
| `etl/hop-projeto/workflows/workflow_estrela.hwf` | roda todos os pipelines na ordem certa |
| `etl/hop-projeto/pipelines/` | um pipeline por dimensão e um por fonte do fato |
| `etl/hop-projeto/ambiente-exemplo.json` | as variáveis que o Hop precisa, sem senhas |
| `docs/evidencias_parte3.txt` | carga do zero no RDS: tempo e linhas de cada pipeline |

---

## 1. O modelo estrela

O fato é a **turma**, com uma linha por **turma e professor**: o enunciado descreve as turmas como
associações de professores, e uma turma pode ter mais de um. As dimensões são as quatro que o enunciado
define.

```mermaid
erDiagram
    dim_professor ||--o{ fato_turma : "sk_professor"
    dim_disciplina ||--o{ fato_turma : "sk_disciplina"
    dim_departamento ||--o{ fato_turma : "sk_departamento (responsável pela disciplina)"
    dim_semestre ||--o{ fato_turma : "sk_semestre"
    fato_turma {
        varchar codigo_turma
        varchar campus_turma
        date data_inicio
        varchar fonte "postgres, mongo ou csv"
        int qtd_matriculados
        numeric media_notas
        int qtd_aprovados "nota >= 5"
        int qtd_reprovados "nota < 5"
    }
    dim_professor {
        varchar nome
        varchar tipo_jornada
        varchar formacao
        varchar nome_depto_lot "departamento de lotação"
    }
    dim_disciplina {
        varchar codigo
        varchar nome
        varchar sigla_depto_resp "departamento responsável"
        smallint cr_total
    }
    dim_departamento {
        varchar sigla
        varchar nome
    }
    dim_semestre {
        smallint ano
        smallint periodo
    }
```

- **Chaves.** Cada dimensão tem uma chave substituta `sk_*` (IDENTITY), que é a que o fato usa, e uma
  chave natural UNIQUE, que é por onde os pipelines acham a linha: a sigla do departamento, o código da
  disciplina, o ano e período do semestre e o nome normalizado do professor (seção 2).
- **Métricas.** Matriculados, média das notas, aprovados e reprovados. Média, aprovados e reprovados
  ficam nulos quando a turma não tem notas, como o "quando disponível" do enunciado permite: é o caso de
  todas as turmas da UFS, porque os CSVs não trazem notas. Turma sem aluno tem 0 matriculados.
- **Rodar de novo.** Um índice único no fato (disciplina, semestre, código da turma, campus, data de
  início, horário e professor) impede linhas repetidas. As dimensões são gravadas com *Insert / Update*, e
  o fato é apagado e recarregado a cada execução.
- **Somar por turma.** Como uma turma com dois professores vira duas linhas com as mesmas métricas, para
  somar matriculados cada turma deve ser contada uma vez só.

## 2. Fontes e regras de integração

| Tabela | PostgreSQL (Parte 1) | MongoDB (Parte 2) | CSVs do dados.ufs.br | Chave de integração |
|---|---|---|---|---|
| `dim_semestre` | `semestre` | — | ano e período de todas as turmas | ano e período |
| `dim_departamento` | `departamento` | — | Unidades Acadêmicas (só departamentos) | sigla |
| `dim_disciplina` | `disciplina` | — | Todos os Componentes Curriculares, de qualquer nível (graduação, residência etc.) | código |
| `dim_professor` | `professor` + `usuario` | coleção `professor` (só o que falta no Postgres) | Docentes e os nomes da coluna `docentes` das Turmas | nome normalizado |
| `fato_turma` | `turma`, `leciona` e `cursa` | coleção `turma` (só turmas que não vieram do Postgres) | Turmas de 2020 a 2026, de todos os níveis, em qualquer situação menos EXCLUIDA | — |

Regras de padronização aplicadas pelos pipelines:

- **Nome do professor.** Para casar os docentes das turmas com o CSV de docentes, o nome é normalizado:
  sem acento, em maiúsculas e com espaços simples. Os professores do banco da universidade ganham a
  matrícula no fim (`PROF A #P100`), porque o script tem nomes repetidos para professores diferentes.
  Professor sem usuário entra com a matrícula no lugar do nome.
- **Jornada e formação.** Os valores da UFS são convertidos para o vocabulário do script: `DEDICAÇÃO
  EXCLUSIVA` vira `DE`, `40 HORAS SEMANAIS` vira `40h`, `DOUTORADO` vira `Doutorado` e assim por diante.
- **Lotação.** O CSV de docentes traz o nome do departamento, não a sigla, e 531 dos 1.810 docentes estão
  lotados num nome que pertence a mais de uma unidade (`DEPARTAMENTO DE MATEMÁTICA` é o DMA, do CCET, e o
  DMAI, de Itabaiana). Por isso a dimensão guarda o nome, e a sigla só quando o nome é de um único
  departamento.
- **Docentes da turma.** A coluna `docentes` das Turmas lista os nomes separados por vírgula. Cada nome
  vira uma linha do fato; um nome repetido na mesma turma conta uma vez. Docentes que não estão no CSV de
  docentes (que só lista os ativos) entram na dimensão só com o nome.

### 2.1 Decisões que valem explicar na apresentação

- **O catálogo da UFS tem prioridade.** Quando o mesmo código ou sigla aparece no script e na UFS, valem
  os dados da UFS, por serem os oficiais. Os 19 códigos de disciplina do script existem no catálogo da
  UFS, e quase todos são as mesmas disciplinas. A diferença mais clara é a COMP0222: no script é Inteligência
  Artificial, na UFS é LABORATÓRIO DE CIRCUITOS DIGITAIS II, e é esse o nome que aparece no esquema
  estrela. Os créditos também diferem em três (COMP0196, COMP0212 e COMP0280).
- **O MongoDB completa o PostgreSQL.** O MongoDB da Parte 2 foi carregado a partir do mesmo script, então
  as duas fontes têm os mesmos professores e turmas. Os pipelines leem as duas, e o PostgreSQL tem
  prioridade: do MongoDB entra só o professor ou a turma que não existe no PostgreSQL. Com os dados do
  script, o MongoDB devolve 15 professores e 27 turmas e não acrescenta nenhuma linha. Uma turma apagada
  do PostgreSQL pelo CRUD da Parte 1 continuaria chegando pelo MongoDB.
- **Todos os níveis entram.** A dimensão disciplina e o fato não filtram por nível, então turmas de
  residência e de outros níveis aparecem junto com a graduação (por exemplo, a RMUEPH0042). O esquema não
  guarda o nível do componente; para separar a graduação nas consultas, o caminho é acrescentar a coluna
  `nivel` em `dim_disciplina`.
- **Turmas EXCLUIDA ficam de fora.** Na situação EXCLUIDA o CSV traz o registro de uma turma apagada, que
  duplica a turma real (CONSOLIDADA) com 0 matriculados. Todas as outras situações entram.
- **Turmas sem professor.** As 5 turmas do script sem registro em `leciona` e as turmas do CSV sem docente
  informado entram com o professor nulo. Por isso as consultas devem usar `LEFT JOIN dim_professor`: com
  `JOIN` essas turmas somem do resultado.
- **Turmas sem departamento.** Algumas turmas têm como responsável uma unidade que não é do tipo
  Departamento (por exemplo, a PRMU-EPH), e a `dim_departamento` só tem departamentos. Elas entram no fato
  com `sk_departamento` nulo, em vez de serem descartadas. Também pede `LEFT JOIN dim_departamento`.
- **Semestres.** A dimensão semestre é montada com todas as turmas da UFS, então traz também o período 0
  de cada ano, usado por turmas de outros níveis, como a residência.

## 3. Usuário do ETL

O `sql/estrela_usuario_etl.sql` cria o `etl_user` com SELECT, INSERT, UPDATE e DELETE nas tabelas do
esquema `estrela` e permissão nas sequências das chaves IDENTITY. Ele não cria nem apaga tabelas. A senha
não fica no arquivo: é definida depois, pelo pgAdmin (*Login/Group Roles* > `etl_user` > *Properties* >
*Definition*) ou com `ALTER ROLE etl_user PASSWORD '...'` rodado à parte.

Os pipelines leem o PostgreSQL da Parte 1 com o usuário das variáveis `PG_*`. Pode ser o próprio
`etl_user`, desde que ele tenha leitura no banco da Parte 1 (rodar conectado a esse banco):

```sql
GRANT CONNECT ON DATABASE nome_do_banco_da_parte1 TO etl_user;
GRANT USAGE ON SCHEMA universidade TO etl_user;
GRANT SELECT ON ALL TABLES IN SCHEMA universidade TO etl_user;
```

## 4. Como rodar

### 4.1 Pré-requisitos

- **Java 21 ou mais novo.** Se o Hop disser "O sistema não pode encontrar o caminho especificado", o
  `JAVA_HOME` do Windows aponta para um Java que não existe mais. Para corrigir só na janela do Prompt:
  `set HOP_JAVA_HOME=C:\Program Files\Java\jdk-21...` (o caminho do Java instalado).
- **Apache Hop** (hop.apache.org), descompactado numa pasta como `Downloads\hop`.
- **Plugin do MongoDB.** A partir do Hop 2.19 ele não vem no download e precisa ser instalado, com
  internet, na pasta do Hop: `hop.bat marketplace install hop-tech-mongodb`. Sem ele, o workflow para no
  pipeline `dim_professor_mongo` com erro de plugin ausente.

### 4.2 Dados da UFS

Os CSVs ficam fora do git (a pasta `dados/` está no `.gitignore`). Na pasta do repositório:

```bat
mkdir etl\dados
cd etl\dados
curl -L -o unidades.csv https://dados.ufs.br/dataset/unidades_academicas/resource/uni-csv-unidades-academicas-da-ufs/download/uni-csv-unidades-academicas-da-ufs.csv
curl -L -o componentes.csv https://dados.ufs.br/dataset/componentes_curriculares/resource/com-csv-componentes-curriculares-da-ufs/download/com-csv-componentes-curriculares-da-ufs.csv
curl -L -o docentes.csv https://dados.ufs.br/dataset/docentes/resource/doc-csv-docentes-da-ufs/download/doc-csv-docentes-da-ufs.csv
for %a in (2020 2021 2022 2023 2024 2025 2026) do curl -L -o turmas_%a.csv https://dados.ufs.br/dataset/turmas/resource/tur-csv-turmas-de-%a/download/tur-csv-turmas-de-%a.csv
cd ..\..
```

Os pipelines procuram exatamente estes nomes: `unidades.csv`, `componentes.csv`, `docentes.csv` e
`turmas_2020.csv` a `turmas_2026.csv`.

### 4.3 Banco do esquema estrela

1. Conectado ao banco `postgres`, rode só `CREATE DATABASE dw;` (o PostgreSQL não cria banco junto com
   outros comandos).
2. Conectado ao `dw`, rode `sql/estrela.sql` e depois `sql/estrela_usuario_etl.sql`.
3. Defina a senha do `etl_user` (seção 3).

### 4.4 Ambiente do Hop

1. Copie `etl/hop-projeto/ambiente-exemplo.json` para `etl/hop-projeto/.env-local.json` e preencha os
   valores, com as senhas. O nome começa com `.env`, então o `.gitignore` deixa o arquivo fora do git. No
   MongoDB da AWS, `MONGO_HOST` é o IP público da instância EC2, que muda quando o laboratório reinicia.
2. Registre o projeto e o ambiente. No Prompt, com o caminho completo da pasta `etl\hop-projeto`:

```bat
set PROJ=C:\caminho\do\repositorio\etl\hop-projeto
cd /d "%USERPROFILE%\Downloads\hop"
hop-conf.bat --project-create --project=etl-estrela --project-home="%PROJ%"
hop-conf.bat --environment-create --environment=local --environment-project=etl-estrela --environment-purpose=Development --environment-config-files="%PROJ%\.env-local.json"
```

O projeto herda do projeto `default` do Hop a configuração de execução `local`, que o workflow usa.

### 4.5 Executar

```bat
hop-run.bat --project=etl-estrela --environment=local --runconfig=local --file="%PROJ%\workflows\workflow_estrela.hwf" --level=Basic > "%PROJ%\..\dados\execucao_hop.log" 2>&1
```

O workflow roda, nesta ordem: as dimensões de semestre, departamento e disciplina; as três etapas da
dimensão professor (Docentes, nomes das Turmas e MongoDB); a limpeza do fato; e o fato do CSV, do
PostgreSQL e do MongoDB. Na máquina local leva cerca de 30 segundos; no RDS da AWS, uns 11 minutos
(seção 5.2). No log, cada transformação termina com uma linha
`Processamento terminado (I=..., O=..., R=..., W=...)` com a quantidade de linhas.

Pelo Hop GUI, o caminho equivalente é: selecionar o projeto `etl-estrela` e o ambiente `local` na barra
de cima, abrir `workflows/workflow_estrela.hwf` e executar com a configuração `local`.

### 4.6 Conferir

```sql
SELECT 'dim_semestre' AS tabela, count(*) FROM estrela.dim_semestre
UNION ALL SELECT 'dim_departamento', count(*) FROM estrela.dim_departamento
UNION ALL SELECT 'dim_disciplina', count(*) FROM estrela.dim_disciplina
UNION ALL SELECT 'dim_professor', count(*) FROM estrela.dim_professor
UNION ALL SELECT 'fato_turma (' || fonte || ')', count(*) FROM estrela.fato_turma GROUP BY fonte;
```

Resultado com os CSVs baixados em 29/11/2026 e os dados do script (o arquivo de turmas de 2026 muda ao
longo do semestre, então um download mais novo pode dar números um pouco diferentes):

| Tabela | Linhas |
|---|---|
| `dim_semestre` | 36 |
| `dim_departamento` | 111 |
| `dim_disciplina` | 19.606 |
| `dim_professor` | 3.559 (1.810 do CSV de docentes, 15 do script, 1.734 só com o nome) |
| `fato_turma` | 103.433 (103.406 do CSV, em 80.407 turmas; 27 do PostgreSQL; 0 do MongoDB) |

No fato do CSV, 168 linhas ficam sem professor (turma sem docente informado) e 10.515 sem departamento (unidade responsável que não é departamento). No PostgreSQL, 5 linhas ficam sem professor.

## 5. Rodar na AWS e no dia da avaliação

Na avaliação, as tabelas do esquema estrela estarão vazias, e os pipelines serão executados num computador
da UFS com o Apache Hop, gravando no `dw` do RDS. As fontes também ficam na AWS: o banco da Parte 1 no
mesmo RDS e o MongoDB da Parte 2 numa instância EC2.

### 5.1 Ambiente `aws` do Hop

Copie `etl/hop-projeto/ambiente-exemplo.json` para `etl/hop-projeto/.env-aws.json`, que também fica fora
do git, e preencha:

| Variável | Valor |
|---|---|
| `DW_HOST` e `PG_HOST` | o endpoint do RDS |
| `DW_DB` e `PG_DB` | `dw` e o banco da Parte 1 no RDS (`universidade`) |
| `DW_USER` e `PG_USER` | `etl_user`, com a senha definida no RDS |
| `MONGO_HOST` | o IP público da instância EC2, que muda quando o laboratório reinicia |

No Prompt, na pasta do Hop e com o `PROJ` da seção 4.4, registre o ambiente e rode o workflow com ele:

```bat
hop-conf.bat --environment-create --environment=aws --environment-project=etl-estrela --environment-purpose=Production --environment-config-files="%PROJ%\.env-aws.json"
hop-run.bat --project=etl-estrela --environment=aws --runconfig=local --file="%PROJ%\workflows\workflow_estrela.hwf" --level=Basic > "%PROJ%\..\dados\execucao_hop_aws.log" 2>&1
```

Se uma etapa falhar no meio (o MongoDB recusar a senha, por exemplo), corrija e rode o workflow de novo
desde o início: as dimensões usam *Insert / Update* e o fato é apagado no começo, então nada se duplica.

### 5.2 Desempenho

Na máquina local, a carga do zero leva cerca de 35 segundos; no RDS, uns 11 minutos. A diferença é a
distância: o RDS fica em us-east-1 (Virgínia, EUA), e cada ida e volta até ele leva cerca de 0,12 s. O
*Insert / Update* faz duas idas por linha, uma para procurar a chave e outra para gravar, o que somava 49
minutos só nas 13.002 disciplinas. Por isso os pipelines têm dois ajustes:

- **16 cópias em paralelo do *Insert / Update*** em `dim_disciplina`, `dim_professor` e
  `dim_professor_turmas`, cada uma com a sua conexão. É seguro porque o *Unique rows* que vem antes
  compara a mesma chave do *Insert / Update*: cada disciplina ou professor chega uma vez só e vai para
  uma cópia só.
- **Tabela inteira em memória nas consultas às dimensões pequenas.** O *Database lookup* da
  `dim_departamento` (em `dim_disciplina`) e o da `dim_professor` (em `fato_turma_csv`) carregam a tabela
  uma vez (*Load all data from table*), em vez de consultar o RDS a cada linha.

Tempos medidos em 05/12/2026, na carga do zero no RDS a partir de um PC em Sergipe
(`docs/evidencias_parte3.txt`):

| Etapa | Antes | Com os ajustes |
|---|---|---|
| `dim_disciplina` | 48 min 55 s | 3 min 38 s |
| `dim_professor` | 7 min 7 s | 1 min 10 s |
| `dim_professor_turmas` | 8 min 10 s | 36 s |
| `fato_turma_csv` | 7 min 26 s | 2 min 35 s |
| Workflow inteiro | cerca de 1 h 15 min | 10 min 52 s |

### 5.3 Roteiro do dia da avaliação

Antes do dia:

- Perguntar ao professor que versão do Hop o computador tem, se ele tem internet (para instalar o plugin
  do MongoDB) e se o grupo pode usar um notebook próprio.
- Levar num pen drive o repositório e a pasta `etl/dados` com os CSVs, para não depender do download.
- Conferir que os *security groups* do RDS (porta 5432) e da EC2 (porta 27017) aceitam o IP do computador
  da avaliação, e testar a conexão a partir da rede da UFS, que pode bloquear essas portas. O roteador do
  celular serve de plano B. Se as portas forem abertas para qualquer IP, usar senhas fortes.

No dia:

1. Iniciar o laboratório da AWS. O RDS precisa estar *Disponível* (se estiver *Interrompido*: *Ações* >
   *Iniciar*, e esperar alguns minutos) e a EC2, em execução. Anotar o IP público da EC2 para o
   `MONGO_HOST`.
2. Esvaziar o esquema estrela: conectado ao `dw` do RDS como admin, rodar `sql/estrela.sql` e
   `sql/estrela_usuario_etl.sql`. A senha do `etl_user` continua a mesma. A consulta da seção 4.6 deve
   voltar sem linhas do fato e com as dimensões zeradas.
3. Preparar o Hop no computador: Java 21, plugin do MongoDB, projeto (seção 4.4) e ambiente `aws`
   (seção 5.1).
4. Rodar o workflow. Pelo Hop GUI, a tela mostra o andamento de cada pipeline enquanto a carga roda.
5. Mostrar o efeito no banco com a consulta da seção 4.6.

Linhas inseridas pelo CRUD da Parte 1 antes da carga também entram: um professor novo vai para a
`dim_professor`, e uma turma nova vira linha do fato com fonte `postgres`, ligada ao professor que estiver
em `leciona`. O CRUD da Parte 2 trabalha com usuário, estudante, vínculo e curso, que não fazem parte do
esquema estrela.

## 6. Referências

- Enunciado do trabalho prático (Parte 3: integração de dados).
- Aula 23 (modelagem multidimensional) e aula 27 (Apache Hop) da disciplina.
- Dados abertos da UFS, grupo Ensino: https://dados.ufs.br/group/ensino
- Apache Hop, documentação de `hop-conf`, `hop-run` e do marketplace de plugins:
  https://hop.apache.org/manual/
