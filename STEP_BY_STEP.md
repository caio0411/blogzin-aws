# Guia passo a passo  Blog AWS (Parte 1 em ambiente local)

Este roteiro explica como executar toda a Parte 1 usando apenas servicos simulados (Postgres, S3, SNS/SQS e DynamoDB em LocalStack) e descreve o caminho para migrar gradualmente para a AWS real.

---

## 0. Visao geral do projeto

| Camada   | Tecnologia                   | Papel                                                                 |
|----------|------------------------------|-----------------------------------------------------------------------|
| Frontend | React + Vite (`frontend/`)   | UI bonita para informar autor opcional, legenda, anexar imagem e ver posts. |
| Backend  | FastAPI + SQLAlchemy (`backend/`) | API REST (porta 8000) que grava no Postgres, envia arquivos ao S3, publica mensagens no SNS e registra logs no DynamoDB. |
| Worker   | Python (`worker/`)           | Simula a Lambda: le fila SQS, processa/otimiza imagens e atualiza banco/S3. |
| Infra    | Docker Compose               | Orquestra Postgres, LocalStack e os tres servicos da aplicacao.       |

---

## 1. Pre-requisitos

1. **Docker Desktop** (Windows/macOS) ou Docker Engine (Linux).
2. **WSL 2** habilitado (no Windows) para melhor performance do Docker.
3. **Node.js 20+** se quiser rodar o frontend fora dos containers (`npm install` ja foi executado).
4. **AWS CLI** opcional para inspecionar S3/SQS/SNS/DynamoDB no LocalStack (`awslocal` tambem funciona via `docker compose exec localstack awslocal ...`).

---

## 2. Estrutura de pastas

```
aws_local/
 backend/            # FastAPI
 worker/             # Worker/Lambda
 frontend/           # React + Vite
 docker-compose.yml  # Infra local
 .env / .env.example # Variaveis compartilhadas
 STEP_BY_STEP.md     # Este guia
```

---

## 3. Configuracao inicial

- O arquivo `.env` ja esta preenchido para o ambiente local. Altere somente se quiser outros nomes de bucket/fila ou quando migrar para AWS real.
- Caso tenha rodado uma versao anterior **com cadastro/login**, apague os volumes para que a nova estrutura de tabelas seja criada:
  ```powershell
  docker compose down -v
  ```
  (Isso remove os dados do Postgres e buckets simulados, necessarios porque o schema agora possui `author_name` e nao ha mais tabela de usuarios.)

---

## 4. Subindo tudo com Docker

1. **Build + up**
   ```powershell
   docker compose up --build
   ```
   - Servicos expostos: Postgres (`localhost:5432`), LocalStack (`localhost:4566`), backend (`localhost:8000`), frontend (`localhost:5173`). O worker roda em background sem porta exposta.
   - Deixe esta janela aberta para acompanhar os logs. Para rodar em segundo plano use `-d`.

2. **Provisionar recursos do LocalStack**
   ```powershell
   docker compose exec backend python -m app.bootstrap_local
   ```
   - Cria buckets (brutos/processados), topicos SNS, filas SQS, assinaturas e a tabela DynamoDB `BlogAuditLogs`.
   - Rode novamente se alterar nomes em `.env`.

3. **Checar saude**
   ```powershell
   curl http://localhost:8000/health
   ```
   Deve retornar `{"status":"ok"}`.

4. **Abrir frontend**
   - Navegue ate <http://localhost:5173>. Se nao carregar, execute `docker compose logs -f frontend`.

---

## 5. Teste completo sem autenticacao

1. **Nova postagem**
   - Preencha Autor (opcional) ou deixe vazio (o backend usara Visitante).
   - Escreva a legenda.
   - Escolha um arquivo `.png` ou `.jpg`.
   - Clique em Enviar para processamento.

2. **Editar um post existente**
   - Clique em “Editar” no cartão desejado. O formulário muda para “Editar Postagem” já preenchido com autor e legenda.
   - Ajuste o texto, troque a imagem se quiser (campo “Trocar imagem (opcional)”) e clique em “Salvar alterações”. Quando uma nova imagem é enviada o backend reapaga os arquivos antigos, reenvia para o bucket *unprocessed* e dispara o SNS novamente.
   - Use “Cancelar edição” para voltar ao modo de criação.

3. **Excluir um post**
   - Clique em “Excluir” no cartão correspondente e confirme no alerta.
   - O backend remove o registro e os arquivos vinculados dos buckets S3 simulados.

4. **Aguardando processamento**
   - A lista mostrara o novo post com status `PENDING` ou `PROCESSING`.
   - Em alguns segundos, o worker consumira a fila, transformara a imagem em JPEG otimizado e mudara o status para `ACTIVE`.
   - Clique em Atualizar para recarregar a lista.

5. **O que acontece nos bastidores**
   - O backend grava a metadata no Postgres e sobe o arquivo original para o bucket `blog-unprocessed`.
   - Publica uma mensagem no SNS  SQS (`blog-image-queue`).
   - O worker baixa o arquivo, redimensiona, sobe para `blog-processed`, apaga o original e atualiza o Postgres com `public_url`.
   - Cada acao dispara um log no DynamoDB `BlogAuditLogs`.

---

## 6. Validando cada servico manualmente

| Servico                | Comando sugerido |
|------------------------|------------------|
| **Postgres**           | `docker compose exec postgres psql -U blog_app -d blogdb -c "select id, author_name, caption, status from posts;"` |
| **S3 (LocalStack)**    | `awslocal s3 ls s3://blog-unprocessed` e `awslocal s3 ls s3://blog-processed` |
| **DynamoDB**           | `awslocal dynamodb scan --table-name BlogAuditLogs` |
| **SNS/SQS**            | `awslocal sns list-topics`, `awslocal sqs list-queues` |
| **Worker**             | `docker compose logs -f worker` para ver mensagens de processamento |

> Substitua `awslocal` por `aws --endpoint-url http://localhost:4566` se preferir usar a CLI oficial.

---

## 7. Reiniciar ou limpar ambiente

- **Reiniciar mantendo dados**  
  `docker compose down` (ou `docker compose stop` e depois `docker compose start`).

- **Limpar tudo (banco + buckets + filas)**  
  `docker compose down -v` e depois repita a secao 4 (build, up e bootstrap do LocalStack).

---

## 8. Migrando gradualmente para a AWS real

Siga esta ordem para minimizar custos e facilitar debug. Em cada etapa, troque apenas as variaveis necessarias no `.env` e republique o servico (backend/worker).

1. **S3**  Crie dois buckets reais (por exemplo, `blog-unprocessed` e `blog-processed`), atualize `S3_UNPROCESSED_BUCKET`, `S3_PROCESSED_BUCKET` e `PUBLIC_ASSET_BASE_URL`. Remova `AWS_ENDPOINT_URL`.
2. **DynamoDB**  Crie a tabela `BlogAuditLogs` (HASH=id, RANGE=timestamp). Ajuste permissoes IAM para `dynamodb:PutItem`.
3. **SNS + SQS**  Crie topicos e filas, aplique politicas permitindo publicacao somente do SNS e atualize `SNS_*` e `SQS_*` no `.env`.
4. **RDS**  Provisione um PostgreSQL `db.t3.micro`, atualize `DATABASE_URL`. Lembre de liberar acesso somente para a VPC correta.
5. **Worker/Lambda**  Empacote o codigo da pasta `worker/` como Lambda (runtime Python 3.11) ou rode em ECS/Fargate apontando para a fila real.
6. **Backend em EC2**  Utilize Amazon Linux 2023, instale o app (Docker ou venv) e configure as variaveis reais. De a instancia um IAM Role com acesso a S3/SNS.
7. **Frontend**  Hospede em S3 + CloudFront ou Amplify; apenas ajuste `VITE_API_URL` para o endereco do ALB/CloudFront.
8. **Elasticidade (Parte 2)**  Com o backend estavel em EC2, crie Launch Template, Target Group, Application Load Balancer e Auto Scaling Group com as regras de CPU (scale out >70%, scale in <25%) conforme o PDF da disciplina.

> Use IaC (CloudFormation/Terraform/CDK) para repetir a infraestrutura real com facilidade e controlar custos.

---

## 9. Comandos uteis pos-alteracao

Sempre que modificar o codigo do backend, worker ou frontend:

```powershell
docker compose build backend worker frontend
docker compose up -d
```

Se alterar somente o frontend:

```powershell
docker compose build frontend
docker compose up -d frontend
```

Depois do build, nao esqueca de rodar `docker compose exec backend python -m app.bootstrap_local` quando estiver usando LocalStack e tiver trocado nomes de recursos.

---

Pronto! Agora o fluxo local nao depende mais de usuario/senha e voce consegue validar cada requisito do trabalho antes de migrar para a nuvem. Quando estiver pronto para a Parte 2, basta seguir os passos de elasticidade na AWS real usando o mesmo codigo.
