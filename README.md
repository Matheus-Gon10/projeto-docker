# API Flask com Docker, observabilidade e DevSecOps

Projeto acadêmico das Práticas 3 a 6: API Flask conteinerizada, testes automatizados, métricas, logs e traces, análises de segurança na CI e exemplo de implantação Blue-Green com rollback.

## Aplicação

| Rota | Descrição | Exemplo |
|---|---|---|
| `GET /` | Mensagem de boas-vindas | `{"mensagem":"Olá, Docker!"}` |
| `GET /health` | Verificação de saúde | `{"status":"ok"}` |
| `GET /soma?a=2&b=3` | Soma dois números | `{"resultado":5.0}` |
| `GET /metrics` | Métricas no formato Prometheus | Contadores e histograma HTTP |

A rota `/soma` responde HTTP 400 quando os parâmetros estão ausentes ou não são numéricos.

## Executar a aplicação

Para executar somente a API:

```powershell
docker build -t projeto-docker .
docker run -d --name projeto-docker-app -p 5000:5000 projeto-docker
```

Confira as rotas em outro terminal:

```powershell
curl.exe http://localhost:5000/
curl.exe http://localhost:5000/health
curl.exe "http://localhost:5000/soma?a=2&b=3"
curl.exe http://localhost:5000/metrics
```

Para encerrar essa execução independente:

```powershell
docker rm -f projeto-docker-app
```

Com a aplicação em execução, os testes HTTP podem ser rodados em uma máquina com Python:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

## Prática 5 — Monitoramento e observabilidade

O projeto implementa os três pilares:

- **Métricas:** `/metrics` expõe quantidade e duração das requisições HTTP. O Prometheus coleta as métricas dos dois slots.
- **Logs:** cada requisição gera uma linha JSON no stdout com método, rota, status, duração e identificador da requisição. A aplicação não grava corpo, parâmetros ou dados sensíveis.
- **Traces distribuídos:** OpenTelemetry cria um trace por requisição, aceita contexto W3C `traceparent` e associa o `trace_id` ao log. Com Jaeger configurado, os traces aparecem na interface de busca.

Para iniciar a API com Prometheus, Jaeger e o proxy:

Se a aplicação independente acima ainda estiver ocupando a porta 5000, encerre-a antes de iniciar o Compose:

```powershell
docker rm -f projeto-docker-app
```

Inicie então o ambiente de observabilidade:

```powershell
docker compose up -d --build
```

Gere tráfego pelas rotas e abra:

- Aplicação: <http://localhost:5000>
- Métricas Prometheus: <http://localhost:9090>
- Traces Jaeger: <http://localhost:16686>

No Prometheus, exemplos de consulta:

```promql
sum(rate(projeto_http_requests_total[1m])) by (route)
histogram_quantile(0.95, sum(rate(projeto_http_request_duration_seconds_bucket[5m])) by (le))
```

No Jaeger, procure o serviço `projeto-docker-blue` ou `projeto-docker-green`. Os traces são exportados por OTLP/HTTP. Sem um endpoint OTLP configurado, a aplicação envia traces ao log do contêiner.

Para conferir logs:

```powershell
docker compose logs -f app-blue
```

Os dados do Jaeger desta configuração ficam em armazenamento em memória e são perdidos quando seu contêiner é recriado; a configuração é para demonstração local.

## Prática 6 — Shift-Left e segurança na CI

O workflow `.github/workflows/ci.yml` roda em pushes para `main` e em Pull Requests. As verificações de código e dependências ocorrem antes da construção e do teste dinâmico da imagem:

1. **SAST — Bandit:** procura padrões de código Python com risco de segurança.
2. **SCA — pip-audit:** consulta vulnerabilidades conhecidas nas dependências de produção e desenvolvimento.
3. **Build e testes:** constrói a imagem, inicia o contêiner e verifica o comportamento das rotas e dos cabeçalhos de segurança.
4. **DAST — OWASP ZAP Baseline:** analisa a aplicação em execução e anexa o relatório `relatorio-zap` à execução. Os avisos do scan ficam disponíveis para revisão e não bloqueiam o PR; falhas de execução do scanner continuam visíveis no check.

Os testes automatizados cobrem as respostas das rotas, as métricas HTTP e cabeçalhos básicos de segurança. Falhas no SAST, no SCA ou nos testes interrompem o workflow.

Na primeira execução da Prática 6, SAST e SCA passaram. O ZAP encontrou `0 FAIL` e `5 WARN`; `fail_action: true` tratou os avisos como falha. A etapa de relatório também procurou `report_json.json`, mas os nomes personalizados configurados para a execução eram diferentes. A configuração foi ajustada para manter o relatório padrão e anexá-lo sem bloquear o PR por avisos.

### Evidências da Prática 4

- **Execução com falha proposital:** [workflow que falhou](https://github.com/Matheus-Gon10/projeto-docker/actions/runs/43782713652/job/133023320804?pr=1)
- **Execução após correção:** [workflow aprovado](https://github.com/Matheus-Gon10/projeto-docker/actions/runs/43783215884/job/133024940907?pr=1)
- **Causa registrada:** a operação da rota `/soma` foi alterada temporariamente de adição para subtração; `test_soma_valida` recebeu `-1` em vez de `5`. A adição foi restaurada e os testes foram mantidos.

### Evidência da aplicação

![Aplicação funcionando no Docker](docs/Evidencia.png)

### Evidência da nova CI de segurança

Após executar o workflow desta prática, adicione aqui o link da execução aprovada e do artefato `relatorio-zap`:

- **Execução SAST, SCA, testes e DAST aprovada:** pendente após a correção do workflow.
- **Execução inicial com falha:** pendente — registrar o link da execução que apresentou `0 FAIL` e `5 WARN`.
- **Relatório DAST:** artefato `relatorio-zap` na execução aprovada.

## Estratégia de implantação — Blue-Green

O Compose mantém dois slots da aplicação (`app-blue` e `app-green`), enquanto o Nginx envia tráfego para apenas um deles. A configuração inicial encaminha para Blue. Para preparar uma nova versão no slot inativo, valide sua saúde antes de mudar o tráfego:

```powershell
docker compose up -d --build app-green
docker compose exec app-green python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:5000/health').read().decode())"
```

Se a verificação passar, promova Green com uma troca de configuração e recarga graciosa do Nginx:

```powershell
Copy-Item .\deploy\nginx-green.conf .\deploy\nginx-active.conf -Force
docker compose exec proxy nginx -s reload
curl.exe http://localhost:5000/health
```

O slot Blue continua ativo durante a validação de Green e permite rollback rápido:

```powershell
Copy-Item .\deploy\nginx-blue.conf .\deploy\nginx-active.conf -Force
docker compose exec proxy nginx -s reload
```

Essa demonstração local ilustra a estratégia; ela não publica uma versão em um ambiente de produção.

## Encerrar o ambiente Compose

```powershell
docker compose down
```

## Arquivos principais

- `app.py`: API, métricas, logs JSON, traces e cabeçalhos de segurança.
- `Dockerfile`: imagem Python com usuário sem privilégios.
- `tests/test_app.py`: testes de integração.
- `.github/workflows/ci.yml`: SAST, SCA, build, testes e DAST.
- `compose.yaml`: API Blue-Green, proxy, Prometheus e Jaeger.
- `monitoring/prometheus.yml`: configuração de coleta.
- `deploy/nginx-*.conf`: configuração ativa e arquivos para promoção/rollback.
