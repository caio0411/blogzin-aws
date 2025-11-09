# Guia “Step-by-Step” – Migração do Blog local para AWS

Este roteiro descreve, em detalhes, tudo o que você precisa fazer para transformar o ambiente local (Docker + LocalStack) em uma implantação 100% AWS atendendo aos requisitos do trabalho. Siga na ordem sugerida para evitar retrabalho.

---

## 0. Pré-requisitos gerais

1. **Conta AWS ativa** com acesso administrativo ou perfil com permissões para EC2, S3, RDS, DynamoDB, SNS, SQS, IAM, CloudWatch, CloudFormation, Lambda e VPC (CloudFront não será utilizado).
2. **Ferramentas locais instaladas**
   - AWS CLI v2 (`aws --version`)
   - Node.js 20+, Python 3.11+, Docker (apenas para build/local tests)
3. **Credenciais configuradas** (`aws configure`) apontando para a conta onde o projeto será criado.
4. **Repositório Git** atualizado com o código atual (backend, worker, frontend e documentação).

> Dica: use uma região padrão para tudo (ex.: `us-east-1`). Evite misturar regiões sem necessidade.

---

## 1. Planejamento e rede

1. **Anote nomes e variáveis** do `.env` local (buckets, tópicos, filas). Vamos reutilizá-los na AWS real para minimizar mudanças no código.
2. **VPC e Sub-redes**
   - Se já usar a VPC default, pode reaproveitar. Caso contrário, crie uma VPC com duas sub-redes públicas e duas privadas.
   - Sub-redes públicas: para ALB e (se necessário) NAT.
   - Sub-redes privadas: para EC2 backend, RDS e Lambda/worker.
3. **Security Groups**
   - `sg-backend`: permite tráfego da porta 8000 vindo apenas do SG do ALB.
   - `sg-alb`: permite HTTP (80) da internet.
   - `sg-rds`: permite 5432/tcp apenas de `sg-backend` e do SG usado pelas Lambdas.
   - `sg-lambda`: permite tráfego para o RDS.

---

## 2. Armazenamento de arquivos – Amazon S3

1. Acesse **S3 Console** → **Create bucket** (botão laranja).
2. Crie dois buckets:
   - `blog-unprocessed` (sem acesso público).
   - `blog-processed` (pode permitir leitura pública diretamente pelo endpoint static website do S3).
3. Ative versionamento apenas se quiser rollback de arquivos (não obrigatório).
4. Caso opte por acesso público no bucket de processados:
   - Em **Permissions** → **Bucket Policy**, cole:
     ```json
     {
       "Version": "2012-10-17",
       "Statement": [
         {
           "Sid": "AllowPublicRead",
           "Effect": "Allow",
           "Principal": "*",
           "Action": "s3:GetObject",
           "Resource": "arn:aws:s3:::blog-processed/*"
         }
       ]
     }
     ```
5. Anote os nomes. Atualize `S3_UNPROCESSED_BUCKET`, `S3_PROCESSED_BUCKET` e `PUBLIC_ASSET_BASE_URL` no `.env` (quando migrar o código).

---

## 3. Logs de auditoria – Amazon DynamoDB

1. Console **DynamoDB** → **Create table**:
   - Table name: `BlogAuditLogs`
   - Partition key: `id (String)`
   - Sort key: `timestamp (String)`
   - Billing mode: `On-demand (pay per request)`
2. Sem secondary indexes, sem TTL por enquanto.
3. Atualize `DDB_AUDIT_TABLE` no `.env` (mesmo nome).

---

## 4. Desacoplamento – SNS e SQS

### 4.1 SNS Tópicos
1. Console **SNS** → **Topics** → **Create topic** (Standard):
   - `blog-image-topic`
   - `blog-audit-topic`
2. Anote os ARNs. Atualize `SNS_IMAGE_TOPIC_ARN` e `SNS_AUDIT_TOPIC_ARN`.

### 4.2 Filas SQS
1. Console **SQS** → **Create queue** (Standard):
   - `blog-image-queue`
   - `blog-audit-queue`
2. Em **Access policy** selecione **Advanced** e cole:
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Principal": {"Service": "sns.amazonaws.com"},
         "Action": "sqs:SendMessage",
         "Resource": "QUEUE_ARN",
         "Condition": {
           "ArnEquals": {"aws:SourceArn": "TOPIC_ARN"}
         }
       }
     ]
   }
   ```
   - Substitua `QUEUE_ARN`/`TOPIC_ARN` pelos valores corretos de cada par.
3. **Subscriptions**
   - Vá ao tópico SNS correspondente → **Create subscription** → Protocol `SQS` → selecione a fila.
   - Ative “Raw message delivery”.
4. Anote as URLs das filas (ex.: `https://sqs.us-east-1.amazonaws.com/123456789012/blog-image-queue`) e coloque em `SQS_IMAGE_QUEUE_URL` e `SQS_AUDIT_QUEUE_URL`.

---

## 5. Banco relacional – Amazon RDS (PostgreSQL)

1. Console **RDS** → **Create database**.
2. Escolha **Standard create** → Engine **PostgreSQL** (versão 15+).
3. Template: **Free tier** (se disponível).
4. Configurações principais:
   - DB identifier: `blogdb`
   - Master username/password: defina valores seguros (anote).
   - Instance class: `db.t3.micro`.
   - Storage: 20 GB (General Purpose SSD).
5. Networking:
   - VPC: a mesma usada para EC2.
   - Subnet group: selecione sub-redes privadas.
   - Public access: **No**.
   - Security group: `sg-rds` (só permitirá tráfego dos serviços internos).
6. Configurações adicionais:
   - Backup retention: 1 dia (ajuste conforme necessidade).
   - Desativar deletion protection durante desenvolvimento.
7. Após o provisionamento, copie o endpoint gerado e atualize `DATABASE_URL`, exemplo:
   ```
   postgresql+psycopg2://blog_user:senha@blogdb.xxxxxx.us-east-1.rds.amazonaws.com:5432/blogdb
   ```
8. Para criar tabelas:
   - Localmente, exporte o schema (ou use `alembic`/`Base.metadata.create_all`).
   - Rode `python -m app.create_schema` (crie um script). Alternativamente, conecte via `psql` usando o endpoint.

---

## 6. IAM (restrições do AWS Academy)

No laboratório Vocareum, as roles e instance profiles já vêm pré-configurados (por exemplo `LabRole`, `LabInstanceProfile`). Como não é permitido criar ou alterar roles:

1. **Identifique as roles liberadas**
   - No painel “AWS Details” do laboratório há o nome do role que deve ser usado em EC2/Lambda. Anote exatamente.
2. **Associe recursos existentes**
   - Ao criar instâncias EC2 ou funções Lambda, escolha o role disponibilizado pelo laboratório (ex.: `LabInstanceProfile`). Ele já inclui permissões genéricas para S3, SNS, SQS, DynamoDB etc.
3. **Escopo mínimo**
   - Como você não pode editar políticas, mantenha o uso dos serviços limitado aos exigidos. Caso algum acesso falhe, verifique primeiro se o role default possui permissão; se não tiver, registre a limitação na entrega.
4. **Segredos**
   - Continue utilizando variáveis de ambiente ou Parameter Store para armazenar senhas/segredos, mas sem criar novos roles. Use os recursos permitidos pelo ambiente do Academy.

---

## 7. Worker de processamento

### Opção A – AWS Lambda
1. Empacote o diretório `worker/`:
   ```bash
   cd worker
   pip install -r requirements.txt -t package
   cp -r app package/
   cd package && zip -r ../worker.zip .
   ```
2. Console **Lambda** → **Create function** (Author from scratch).
   - Nome: `imageProcessorLambda`
   - Runtime: Python 3.11
   - Architecture: x86_64
   - Role: `ImageProcessor-Lambda-Role` (criada acima)
3. Em **Configuration**:
   - **Environment variables**: copiar os valores de produção do `.env` (AWS_REGION, DB_HOST, etc.).
   - **VPC**: escolha sub-redes privadas e o SG com acesso ao RDS.
4. **Trigger SQS**
   - Em **Add trigger**, selecione a fila `blog-image-queue`.
   - Batch size: 1–5 (ajuste).
5. Carregue o `worker.zip` no editor.

### Opção B – AWS Fargate/ECS
1. Crie uma imagem Docker do worker e publique no ECR.
2. Defina uma Task Definition com container rodando `python -m app.main`.
3. Configure Service para zero tasks (usará EventBridge + SQS) ou um serviço em execução contínua lendo a fila.

---

## 8. Backend em EC2 + Auto Scaling

1. **Criar instância base (será usada no Launch Template)**
   1. Console **EC2** → **Instances** → **Launch instances**.
   2. Nome da instância: `blog-backend-base`.
   3. **AMI**: Amazon Linux 2023 (64-bit x86).
   4. **Instance type**: `t3.micro`.
   5. **Key pair**: escolha o par fornecido pelo laboratório (ou crie um se permitido).
   6. **Network settings**:
      - VPC: a mesma dos demais recursos.
      - Subnet: privada (terá acesso através do ALB e NAT).
      - Auto-assign public IP: desative.
      - Security group: selecione `sg-backend`.
   7. **IAM instance profile**: selecione o profile padrão do laboratório (ex.: `LabInstanceProfile`).
   8. **User Data** (cole o script abaixo para que tudo seja configurado automaticamente):
      ```bash
      #!/bin/bash
      yum update -y
      yum install -y git python3.11
      amazon-linux-extras enable python3.11
      pip3 install --upgrade pip
      cd /opt
      git clone https://github.com/SEU_USUARIO/blog-aws-local.git blogzin
      cd blogzin/backend
      pip3 install -r requirements.txt
      cat > /opt/blogzin/backend/.env <<'EOF'
      # copie o conteúdo do seu .env de produção aqui
      EOF
      cat > /etc/systemd/system/blog-backend.service <<'EOF'
      [Unit]
      Description=Blog Backend
      After=network.target

      [Service]
      Type=simple
      WorkingDirectory=/opt/blogzin/backend
      ExecStart=/usr/bin/env python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
      Restart=always

      [Install]
      WantedBy=multi-user.target
      EOF
      systemctl enable blog-backend
      systemctl start blog-backend
      ```
   9. Lance a instância e aguarde iniciar.
2. **Criar Launch Template**
   1. Console **EC2** → **Launch Templates** → **Create template from instance**.
   2. Selecione a instância `blog-backend-base`, dê o nome `blog-app-template`.
   3. Confirme que o User Data e o profile IAM estão incluídos.
   4. Após criar, você pode encerrar a instância base para economizar.
2. **Application Load Balancer**
   - Console EC2 → Load Balancers → Create ALB.
   - Scheme: Internet-facing.
   - Listeners: HTTP/80.
   - Target Group: Instances, protocolo HTTP/8000, health check em `/health`.
3. **Auto Scaling Group**
   - Nome: `blog-app-asg`.
   - Launch Template: o criado acima.
   - Sub-redes privadas.
   - Capacity: min 1, desired 1, max 3.
   - Scaling policies:
     - Scale-out: métrica `CPUUtilization > 70%` por 1 minuto.
     - Scale-in: `CPUUtilization < 25%` por 1 minuto.
4. **Security**
   - SG do ALB aceita tráfego público.
   - SG do backend aceita tráfego apenas do SG do ALB.
5. **Logs**
   - Instale o CloudWatch Agent ou use `awslogs` driver para enviar logs do backend para CloudWatch.

---

## 9. Frontend (React) em S3 Static Website

> CloudFront não está disponível no laboratório, portanto o site ficará acessível diretamente pelo endpoint “Static website hosting” do S3 (HTTP).

1. Rode `npm run build` e gere o conteúdo em `frontend/dist`.
2. Crie um bucket S3 dedicado (ex.: `blogzin-frontend`) **na mesma região** do restante dos serviços.
3. Aba **Properties** → **Static website hosting** → Enable → informe `index.html`.
4. Aba **Permissions** → ative **Block Public Access** = OFF para permitir leitura anônima. Depois insira uma bucket policy:
   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Principal": "*",
         "Action": "s3:GetObject",
         "Resource": "arn:aws:s3:::blogzin-frontend/*"
       }
     ]
   }
   ```
5. Faça upload da pasta `dist` com `aws s3 sync dist/ s3://blogzin-frontend`.
6. O endpoint aparecerá na seção de static hosting (formato `http://blogzin-frontend.s3-website-us-east-1.amazonaws.com`). Use esse URL na apresentação.
7. Ajuste `VITE_API_URL` para apontar para o DNS do ALB, rebuild e reenviar.

---

## 10. Variáveis de ambiente e deploy final

Monte um arquivo `.env.production` (ou use Parameter Store) com:

```
DATABASE_URL=postgresql+psycopg2://blog_user:senha@blogdb.xxxx.us-east-1.rds.amazonaws.com:5432/blogdb
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID= (não necessário se usar IAM Roles)
AWS_SECRET_ACCESS_KEY=
S3_UNPROCESSED_BUCKET=blog-unprocessed
S3_PROCESSED_BUCKET=blog-processed
PUBLIC_ASSET_BASE_URL=http://blogzin-frontend.s3-website-us-east-1.amazonaws.com
SNS_IMAGE_TOPIC_ARN=arn:aws:sns:us-east-1:123:blog-image-topic
SNS_AUDIT_TOPIC_ARN=...
SQS_IMAGE_QUEUE_URL=https://sqs.us-east-1.amazonaws.com/123/blog-image-queue
SQS_AUDIT_QUEUE_URL=...
DDB_AUDIT_TABLE=BlogAuditLogs
JWT_SECRET=valor_secreto
```

No EC2/Lambda, injete esses valores via SSM/Secrets Manager (recomendado) ou `.env` local (com segurança).

---

## 11. Testes de ponta a ponta

1. **API**
   - Use Postman/curl contra o DNS do ALB: criar post, listar, editar (com troca de imagem) e deletar.
2. **S3**
   - Verifique se objetos aparecem nos buckets reais (`aws s3 ls s3://blog-unprocessed` etc.).
3. **SNS/SQS**
   - No console, cheque métricas/CloudWatch para ver se mensagens estão fluindo.
4. **Lambda/Worker**
   - Observe os logs (CloudWatch Logs) para confirmar processamento de imagens.
5. **RDS**
   - Conecte via `psql` à instância e consulte a tabela `posts`.
6. **DynamoDB**
   - Console → `BlogAuditLogs` → `Explore table items` para ver os registros de CREATE/UPDATE/DELETE.
7. **Frontend**
   - Acesse o endpoint “Static website hosting” do S3 e confirme que a UI funciona usando a API do ALB.

---

## 12. Operação e custos

1. **Encerrar recursos fora do horário** (RDS e EC2 geram a maior parte do custo).
2. **CloudWatch Alarms**
   - Configure alarmes para uso de RDS (CPU/storage), SQS (mensagens em atraso), Lambda (erros) e EC2 (status checks).
3. **Backups**
   - Mantenha snapshots automáticos do RDS.
   - Ative versionamento nos buckets se precisar recuperar arquivos.
4. **Limpeza**
   - Quando concluir o trabalho, delete buckets, instâncias e filas se não forem mais necessários.

---

## 13. Resumo rápido de execução

1. Provisionar S3 → DynamoDB → SNS/SQS → RDS.
2. Criar Roles IAM com permissões mínimas.
3. Empacotar Worker (Lambda ou ECS) consumindo a fila real.
4. Subir backend em EC2 (Launch Template) e expor via ALB + ASG.
5. Fazer deploy do frontend (S3 static website) apontando para o ALB.
6. Atualizar `.env`/SSM com endpoints reais.
7. Rodar testes CRUD+upload e validar logs em todos os serviços.

Seguindo este guia você migrará gradualmente sem perder o que já foi validado localmente e cumprirá cada requisito do enunciado (EC2, S3, RDS, DynamoDB/DocumentDB, SNS/SQS, Auto Scaling/LB, interface web completa). Documente os recursos criados e capture telas para apresentar ao professor.
