# Vigilia Legislativa Abrasel - Bot Beta v0.1

Bot beta de teste do **Projeto Monitor Legislativo** da [Abrasel](https://abrasel.com.br/) (Associacao Brasileira de Bares e Restaurantes).

Prototipo funcional que demonstra a coleta automatizada de proposicoes legislativas das APIs publicas da Camara dos Deputados e do Senado Federal, com classificacao automatica de relevancia para o setor de alimentacao fora do lar.

## O que faz

- **Coleta** proposicoes da API da Camara dos Deputados (REST/JSON)
- **Coleta** materias legislativas da API do Senado Federal (OpenData)
- **Classifica** automaticamente cada proposicao por relevancia ao setor de A&B usando um motor de scoring com palavras-chave ponderadas
- **Exibe** resultados coloridos no terminal com nivel de relevancia (Alta / Media / Baixa / Irrelevante)

## Motor de Scoring

O sistema classifica proposicoes usando tres camadas de palavras-chave:

| Tipo | Peso | Exemplos |
|------|------|----------|
| **Primarias** | 3 pts | restaurante, bar, lanchonete, food truck, delivery, garcom, Abrasel |
| **Secundarias** | 1 pt | ANVISA, vigilancia sanitaria, reforma tributaria, lei seca, alvara |
| **Temas (API Camara)** | 2 pts | Industria/Comercio (40), Trabalho (46), Tributacao (47), Turismo (49) |

**Classificacao:** Score >= 5 = Alta | 3-4 = Media | 1-2 = Baixa | 0 = Irrelevante

Termos de exclusao (alimentacao escolar, merenda, etc.) rebaixam o score quando nao ha contexto positivo do setor.

## Estrutura do Projeto

```
BetaBotPL/
├── main.py                  # CLI interativo com menu de 9 opcoes
├── requirements.txt         # Dependencias Python
├── config/
│   └── keywords.yaml        # Taxonomia de palavras-chave (configuravel)
└── src/
    ├── models.py            # Modelos Pydantic (Proposicao, Parlamentar, etc.)
    ├── scoring.py           # Motor de relevancia / Scoring Engine
    ├── fetcher_camara.py    # Coletor async da API da Camara dos Deputados
    └── fetcher_senado.py    # Coletor async da API do Senado Federal
```

## Como Rodar

### Pre-requisitos
- Python 3.10+

### Instalacao

```bash
# Clonar o repositorio
git clone https://github.com/joaopedroBH04/BetaBotPL.git
cd BetaBotPL

# Instalar dependencias
pip install -r requirements.txt

# Executar o bot
python main.py
```

## Menu do Bot

```
[1] Buscar proposicoes RECENTES da Camara (ultimos 30 dias)
[2] Buscar proposicoes da Camara por PERIODO
[3] Buscar materias RECENTES do Senado
[4] Buscar por PALAVRA-CHAVE na Camara
[5] Varredura COMPLETA (Camara + Senado recentes)
[6] Listar DEPUTADOS atuais
[7] Listar SENADORES atuais
[8] Detalhar proposicao da Camara por ID
[9] Ver tramitacao de proposicao da Camara
[0] Sair
```

## APIs Utilizadas

| Fonte | Base URL | Documentacao |
|-------|----------|-------------|
| Camara dos Deputados | `https://dadosabertos.camara.leg.br/api/v2` | [Swagger](https://dadosabertos.camara.leg.br/swagger/api.html) |
| Senado Federal | `https://legis.senado.leg.br/dadosabertos` | [Docs](https://legis.senado.leg.br/dadosabertos/docs/) |

## Stack Tecnica

- **Python 3.12+** — Linguagem principal
- **httpx** — Requisicoes HTTP assincronas (async/await)
- **Pydantic v2** — Validacao e modelagem de dados
- **PyYAML** — Configuracao de keywords editavel sem codigo

## Contexto

Este bot beta e parte do **Projeto Monitor Legislativo** da Abrasel, que na versao completa incluira:

- Cobertura de 5 Assembleias Legislativas estaduais (SP, RJ, MG, RS, PR)
- Armazenamento em AWS (S3 + RDS PostgreSQL)
- Arquitetura Medallion (Bronze -> Silver -> Gold)
- Dashboard com Metabase
- Alertas automaticos via e-mail/Slack
- Modulo de monitoramento de parlamentares com indice de alinhamento
- Carga historica retroativa desde 1988

---

**Abrasel** — Associacao Brasileira de Bares e Restaurantes
Projeto interno | Autor: Joao Amaral — Estagiario de Dados
