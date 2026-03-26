"""
Coletor da API do Senado Federal (OpenData).
Base URL: https://legis.senado.leg.br/dadosabertos

A API do Senado retorna XML por padrao, mas aceita JSON com header Accept.
Alguns endpoints tem estrutura diferente da Camara.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from typing import Any, Optional

import httpx

from .models import FonteDados, Parlamentar, Proposicao, Tramitacao

logger = logging.getLogger(__name__)

BASE_URL = "https://legis.senado.leg.br/dadosabertos"
HEADERS = {"Accept": "application/json"}
RATE_LIMIT_DELAY = 1.0  # Senado e mais restritivo


class FetcherSenado:
    def __init__(self, timeout: float = 30.0):
        self._timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=BASE_URL,
                headers=HEADERS,
                timeout=self._timeout,
                follow_redirects=True,
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def _get(self, endpoint: str, params: dict | None = None) -> dict[str, Any]:
        """GET com rate limiting e retry."""
        client = await self._get_client()
        max_retries = 3

        for tentativa in range(max_retries):
            try:
                resp = await client.get(endpoint, params=params)

                if resp.status_code == 429:
                    wait = 5 * (tentativa + 1)
                    logger.warning(f"Rate limit Senado (429). Aguardando {wait}s...")
                    await asyncio.sleep(wait)
                    continue

                resp.raise_for_status()
                await asyncio.sleep(RATE_LIMIT_DELAY)
                return resp.json()

            except httpx.HTTPStatusError as e:
                if e.response.status_code >= 500 and tentativa < max_retries - 1:
                    logger.warning(f"Erro {e.response.status_code}, retry {tentativa+1}...")
                    await asyncio.sleep(3 * (tentativa + 1))
                    continue
                raise
            except httpx.RequestError as e:
                if tentativa < max_retries - 1:
                    logger.warning(f"Erro de conexao Senado: {e}, retry {tentativa+1}...")
                    await asyncio.sleep(3)
                    continue
                raise

        return {}

    # ─── Materias (Proposicoes do Senado) ──────────────────────────────

    async def buscar_materias(
        self,
        ano: Optional[int] = None,
        tipo: str = "",
        keywords: Optional[str] = None,
        tramitando: bool = True,
    ) -> list[Proposicao]:
        """
        Busca materias legislativas no Senado.
        A API do Senado usa o endpoint /materia/pesquisa/lista
        """
        params: dict[str, Any] = {"v": "7"}

        if ano:
            params["ano"] = ano
        if tipo:
            params["sigla"] = tipo
        if keywords:
            params["palavraChave"] = keywords
        if tramitando:
            params["tramitando"] = "S"

        try:
            data = await self._get("/materia/pesquisa/lista", params)
        except httpx.HTTPStatusError as e:
            logger.error(f"Erro ao buscar materias do Senado: {e}")
            return []

        # Navegar na estrutura do JSON do Senado (bastante aninhada)
        pesquisa = data.get("PesquisaBasicaMateria", {})
        materias_container = pesquisa.get("Materias", {})
        materias = materias_container.get("Materia", [])

        # A API pode retornar um dict se so houver 1 resultado
        if isinstance(materias, dict):
            materias = [materias]

        proposicoes = []
        for m in materias:
            prop = self._parse_materia(m)
            if prop:
                proposicoes.append(prop)

        return proposicoes

    async def buscar_materias_recentes(
        self,
        dias: int = 30,
        keywords: Optional[str] = None,
    ) -> list[Proposicao]:
        """Busca materias dos ultimos N dias."""
        hoje = date.today()
        ano = hoje.year
        return await self.buscar_materias(ano=ano, keywords=keywords)

    async def detalhar_materia(self, codigo: str) -> Optional[dict]:
        """Busca detalhes de uma materia especifica."""
        try:
            data = await self._get(f"/materia/{codigo}")
            return data.get("DetalheMateria", {}).get("Materia", {})
        except Exception as e:
            logger.error(f"Erro ao detalhar materia {codigo}: {e}")
            return None

    async def buscar_tramitacao(self, codigo: str) -> list[Tramitacao]:
        """Busca tramitacao de uma materia."""
        try:
            data = await self._get(f"/materia/movimentacoes/{codigo}")
        except Exception as e:
            logger.error(f"Erro ao buscar tramitacao {codigo}: {e}")
            return []

        materia = data.get("MovimentacaoMateria", {}).get("Materia", {})
        movimentacoes = materia.get("Autuacoes", {}).get("Autuacao", [])
        if isinstance(movimentacoes, dict):
            movimentacoes = [movimentacoes]

        tramitacoes = []
        for mov in movimentacoes:
            situacoes = mov.get("Situacoes", {}).get("Situacao", [])
            if isinstance(situacoes, dict):
                situacoes = [situacoes]
            for sit in situacoes:
                tram = Tramitacao(
                    proposicao_id=codigo,
                    data=_parse_datetime(sit.get("DataSituacao")),
                    descricao=sit.get("DescricaoSituacao", ""),
                    orgao=sit.get("SiglaLocal"),
                )
                tramitacoes.append(tram)

        return tramitacoes

    # ─── Senadores ─────────────────────────────────────────────────────

    async def listar_senadores_atuais(self) -> list[Parlamentar]:
        """Lista senadores em exercicio."""
        try:
            data = await self._get("/senador/lista/atual")
        except Exception as e:
            logger.error(f"Erro ao listar senadores: {e}")
            return []

        lista = data.get("ListaParlamentarEmExercicio", {})
        parlamentares = lista.get("Parlamentares", {}).get("Parlamentar", [])
        if isinstance(parlamentares, dict):
            parlamentares = [parlamentares]

        senadores = []
        for p in parlamentares:
            id_parlamentar = p.get("IdentificacaoParlamentar", {})
            mandato = p.get("Mandato", {})

            sen = Parlamentar(
                source_id=str(id_parlamentar.get("CodigoParlamentar", "")),
                source=FonteDados.SENADO,
                nome_civil=id_parlamentar.get("NomeCompletoParlamentar", ""),
                nome_parlamentar=id_parlamentar.get("NomeParlamentar", ""),
                partido=id_parlamentar.get("SiglaPartidoParlamentar"),
                uf=id_parlamentar.get("UfParlamentar"),
                foto_url=id_parlamentar.get("UrlFotoParlamentar"),
                email=id_parlamentar.get("EmailParlamentar"),
            )
            senadores.append(sen)

        return senadores

    # ─── Parsers ───────────────────────────────────────────────────────

    def _parse_materia(self, item: dict) -> Optional[Proposicao]:
        """Converte materia do Senado para Proposicao."""
        try:
            codigo = str(item.get("CodigoMateria", ""))
            sigla = item.get("SiglaSubtipoMateria", item.get("DescricaoSubtipoMateria", ""))
            numero = int(item.get("NumeroMateria", 0))
            ano = int(item.get("AnoMateria", 0))
            ementa = item.get("EmentaMateria", item.get("DadosBasicosMateria", {}).get("EmentaMateria", ""))

            data_apres = item.get("DataApresentacao",
                                  item.get("DadosBasicosMateria", {}).get("DataApresentacao"))

            return Proposicao(
                source_id=codigo,
                source=FonteDados.SENADO,
                tipo=sigla,
                numero=numero,
                ano=ano,
                ementa=ementa or "",
                data_apresentacao=_parse_date(data_apres),
            )
        except Exception as e:
            logger.warning(f"Erro ao parsear materia do Senado: {e}")
            return None


# ─── Utilidades ────────────────────────────────────────────────────────

def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except (ValueError, AttributeError):
        return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (ValueError, AttributeError):
        try:
            return datetime.strptime(value[:10], "%Y-%m-%d")
        except (ValueError, AttributeError):
            return None
